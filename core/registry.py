"""Loader apek. Trzydzieści linii, które zastępują system pluginów.

Skanuje folder apps/, importuje app.py, czyta MANIFEST. Dodanie apki =
utworzenie folderu. Bez rejestracji, bez konfiguracji, bez restartu czegokolwiek
poza samym hubem.
"""
from __future__ import annotations

import importlib
import logging
import pkgutil
from dataclasses import dataclass
from typing import Any, Callable

log = logging.getLogger(__name__)


@dataclass
class AppSpec:
    slug: str
    name: str
    description: str
    kind: str  # "task" | "session"
    cost: int
    icon: str
    tag: str  # etykieta na kafelku, np. "whisper", "llm"
    timeout: int  # limit czasu w sekundach; 0 = wartość domyślna huba
    inputs: list[dict]
    accepts: list[str]  # typy artefaktów, które apka przyjmuje na wejściu
    produces: str | None
    uses: str  # "llm" | "asr" | "images" - z którego katalogu wybierać model
    module: Any

    # task
    run: Callable | None = None
    # session
    start: Callable | None = None
    step: Callable | None = None
    finish: Callable | None = None

    def pola(self) -> list[dict]:
        """Pola formularza z opcjami rozwiniętymi NA TERAZ.

        `options` w manifeście może być funkcją zamiast listy. Manifest czyta
        się raz, przy ładowaniu apki, więc lista wpisana wprost zamraża się
        na cały czas życia procesu - a katalog źródeł zmienia się w trakcie
        i nowy wpis miałby się pojawić bez restartu huba.
        """
        rozwiniete = []
        for pole in self.inputs:
            opcje = pole.get("options")
            if callable(opcje):
                pole = {**pole, "options": opcje()}
            rozwiniete.append(pole)
        return rozwiniete

    @property
    def quota_unit(self) -> str:
        return "sesja" if self.kind == "session" else "uruchomienie"


_apps: dict[str, AppSpec] = {}


def load_apps(package: str = "apps") -> dict[str, AppSpec]:
    if _apps:
        return _apps

    pkg = importlib.import_module(package)
    for mod_info in pkgutil.iter_modules(pkg.__path__):
        if not mod_info.ispkg:
            continue
        try:
            module = importlib.import_module(f"{package}.{mod_info.name}.app")
        except Exception:
            log.exception("Nie udało się załadować apki '%s'", mod_info.name)
            continue

        m = getattr(module, "MANIFEST", None)
        if not m:
            log.warning("Apka '%s' nie ma MANIFEST - pomijam", mod_info.name)
            continue

        spec = AppSpec(
            slug=m.get("slug", mod_info.name),
            name=m.get("name", mod_info.name),
            description=m.get("description", ""),
            kind=m.get("kind", "task"),
            cost=int(m.get("cost", 1)),
            icon=m.get("icon", "▸"),
            tag=m.get("tag", "app"),
            timeout=int(m.get("timeout", 0)),
            inputs=m.get("inputs", []),
            accepts=m.get("accepts", []),
            produces=m.get("produces"),
            uses=m.get("uses", "llm"),
            module=module,
            run=getattr(module, "run", None),
            start=getattr(module, "start", None),
            step=getattr(module, "step", None),
            finish=getattr(module, "finish", None),
        )
        _apps[spec.slug] = spec
        log.info("Załadowano apkę: %s (%s)", spec.slug, spec.kind)

    return _apps


def get_app(slug: str) -> AppSpec | None:
    return load_apps().get(slug)


def apps_accepting(artifact_type: str) -> list[AppSpec]:
    """Które apki potrafią przyjąć ten artefakt.

    To zasila przycisk 'wyślij do...' pod wynikiem - hub sam wie,
    że transkrypt można podać copywriterowi, bo copywriter to zadeklarował.
    """
    return [a for a in load_apps().values() if artifact_type in a.accepts]
