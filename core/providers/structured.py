"""Odpowiedzi strukturalne: model zwraca obiekt Pydantic, nie tekst.

Dlaczego nie `instructor`: hub rozmawia z providerami czystym httpx i nie ma
w zależnościach SDK OpenAI. Dokładanie ich obu po to, żeby dostać JSON-a, byłoby
nieproporcjonalne. Robimy to samo, co instructor, tylko wprost:

  1. do promptu systemowego dopisujemy JSON Schema wygenerowany z modelu,
  2. prosimy providera o tryb JSON, jeśli go ma,
  3. walidujemy odpowiedź Pydantikiem,
  4. przy błędzie ponawiamy, pokazując modelowi, co dokładnie było nie tak.

Punkt 4 jest tym, co odróżnia to od "poproś o JSON i módl się". Model dostaje
komunikat walidatora i zwykle poprawia się za pierwszym razem.
"""

from __future__ import annotations

import json
import logging
import re

log = logging.getLogger(__name__)

RETRIES = 2

_FENCE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.S)


class StructuredOutputError(RuntimeError):
    """Model nie zwrócił poprawnego obiektu mimo ponowień."""


def extract_json(text: str) -> str:
    """Wyłuskuje obiekt JSON z odpowiedzi.

    Modele lubią opakować JSON-a w blok ``` albo dopisać zdanie przed i po.
    Bierzemy zawartość bloku, a jeśli go nie ma - fragment od pierwszego `{`
    do ostatniego `}`.
    """
    if not text:
        return ""
    m = _FENCE.search(text)
    if m:
        return m.group(1).strip()
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        return text[start : end + 1]
    return text.strip()


def schema_instruction(schema) -> str:
    return (
        "Odpowiedz WYŁĄCZNIE obiektem JSON zgodnym z poniższym JSON Schema.\n"
        "Bez komentarza, bez wyjaśnień, bez bloku ```.\n\n"
        + json.dumps(schema.model_json_schema(), ensure_ascii=False, indent=2)
    )


class StructuredMixin:
    """Dokłada structured() do providera, który ma już complete()."""

    def _json_mode_kwargs(self) -> dict:
        """Provider-specific przełącznik trybu JSON. Domyślnie brak."""
        return {}

    def structured(self, prompt: str, *, schema, system: str | None = None, **kw):
        """Schemat idzie do OBU tur - systemowej i użytkownika.

        Zmierzone na Bieliku i długim materiale (strona firmowa, 20 tys. znaków):
        schemat wyłącznie w promptcie systemowym przegrywa ze świeżością. Model
        oddawał wtedy własny, poprawny JSON o wymyślonych kluczach
        (`{"Analiza tekstu": ...}`) - i to niezależnie od trybu JSON. Ten sam
        schemat doklejony na KOŃCU pytania trafiał w cel za pierwszym razem.

        Duplikat kosztuje kilkaset tokenów. Przy schematach, które już działały
        (krótkie prompty SEO i Shortów), nic się nie zmienia; przy długich
        materiałach to różnica między wynikiem a trzema spalonymi próbami.
        """
        instruction = schema_instruction(schema)
        sys_prompt = f"{system.strip()}\n\n{instruction}" if system else instruction
        call_kw = {**kw, **self._json_mode_kwargs()}

        last_error: str | None = None
        for attempt in range(RETRIES + 1):
            user = f"{prompt}\n\n{instruction}"
            if last_error:
                user = (
                    f"{user}\n\n---\nPoprzednia odpowiedź nie przeszła walidacji:\n"
                    f"{last_error}\nZwróć poprawiony JSON."
                )
            raw = self.complete(user, system=sys_prompt, **call_kw)
            try:
                return schema.model_validate_json(extract_json(raw))
            except Exception as e:
                last_error = str(e)[:800]
                log.warning(
                    "%s: odpowiedź niezgodna ze schematem %s (próba %s/%s)",
                    getattr(self, "name", "?"), schema.__name__, attempt + 1, RETRIES + 1,
                )

        raise StructuredOutputError(
            f"{getattr(self, 'name', '?')} nie zwrócił poprawnego {schema.__name__} "
            f"po {RETRIES + 1} próbach. Ostatni błąd walidacji: {last_error}"
        )


# --- atrapa dla profilu demo -------------------------------------------------

def stub_instance(schema):
    """Buduje poprawny obiekt danego modelu, wypełniony wartościami-zaślepkami.

    Potrzebne, żeby profil `demo` działał także dla apek zwracających struktury:
    bez tego trzeba by mieć Ollamę albo klucz, żeby w ogóle przeklikać przepływ.
    """
    import enum
    import types
    import typing

    def value_for(ann, name: str):
        origin = typing.get_origin(ann)
        args = typing.get_args(ann)

        # Literal["a", "b"] musi dostać jedną z DOZWOLONYCH wartości, nie napis
        # "[atrapa: ...]" - inaczej walidacja odrzuca własną atrapę. Pole tego
        # typu jest zwykle znacznikiem wariantu w unii, więc pierwsza wartość
        # z listy decyduje, który wariant powstanie.
        if origin is typing.Literal:
            return args[0] if args else None
        # `A | B` (składnia od 3.10) daje origin types.UnionType, nie typing.Union.
        # Bez tego drugiego warunku unia bez None przelatywała niżej i kończyła
        # się napisem tam, gdzie miał być obiekt.
        if origin in (typing.Union, types.UnionType) or (
            origin is not None and type(None) in args
        ):
            real = [a for a in args if a is not type(None)]
            return value_for(real[0], name) if real else None
        if origin in (list, set, tuple):
            inner = args[0] if args else str
            return [value_for(inner, name)]
        if origin is dict:
            return {}
        if isinstance(ann, type) and issubclass(ann, enum.Enum):
            return list(ann)[0].value
        if isinstance(ann, type) and hasattr(ann, "model_fields"):
            return stub_instance(ann)
        if ann is bool:
            return False
        if ann is int:
            return 0
        if ann is float:
            return 0.0
        return f"[atrapa: {name}]"

    def w_widelkach(value, field):
        """Wciska liczbę w ograniczenia z Field(ge=..., le=...).

        Bez tego atrapa zwracała 0 także dla pola opisanego jako `ge=1`
        i walidacja odrzucała ją tuż po wygenerowaniu. Trafia to każdą apkę,
        która numeruje cokolwiek od jedynki.
        """
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return value
        for c in field.metadata:
            if (dolne := getattr(c, "ge", None)) is not None and value < dolne:
                value = dolne
            if (ostre := getattr(c, "gt", None)) is not None and value <= ostre:
                value = ostre + 1
            if (gorne := getattr(c, "le", None)) is not None and value > gorne:
                value = gorne
            if (ostre := getattr(c, "lt", None)) is not None and value >= ostre:
                value = ostre - 1
        return value

    data = {}
    for field_name, field in schema.model_fields.items():
        data[field_name] = w_widelkach(value_for(field.annotation, field_name), field)
    return schema.model_validate(data)
