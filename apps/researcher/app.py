"""Asystent badawczy - apka wzorcowa dla łańcucha: decyzja → wywołanie → synteza.

Trzy fazy, w tej kolejności:

1. DISCOVERY  - model wybiera JEDNO narzędzie wyszukiwania i normalizuje pytanie.
                Wybór jest ograniczony typem (unia trzech klas), więc model nie
                może wymyślić własnego narzędzia ani własnych parametrów.
2. EXECUTION  - zwykły kod woła wyszukiwarkę. Żadnej magii: `if` po nazwie
                narzędzia. To tutaj jest miejsce na cache, ponowienia i limity,
                gdyby kiedyś były potrzebne.
3. SYNTHESIS  - model czyta znalezione strony i pisze odpowiedź z cytowaniami.

Podział jest celowy: model decyduje i pisze, kod wykonuje. Odwrotnie - model
składający wywołania API - to ta sama funkcjonalność za cenę nieprzewidywalności.

Wynik to synteza NA GÓRZE i pełna lista wszystkich znalezionych źródeł NIŻEJ,
także tych, których synteza nie zacytowała. Odbiorca dostaje i wniosek,
i surowy materiał do własnej oceny.
"""
from __future__ import annotations

from apps.researcher import prompts
from apps.researcher.schema import (MAX_ZRODEL, NewsSearchTool, NormalizedQuery,
                                    ResearchAnswer, WarianyZapytania, WebSearchTool,
                                    zbuduj_domain_search, zbuduj_plan)
from core import jezyki as jez
from core import zrodla

MANIFEST = {
    "slug": "researcher",
    "name": "Asystent badawczy",
    "description": "Szuka w zaufanych źródłach i streszcza znalezione strony z cytowaniami.",
    "icon": "🔎",
    "tag": "research",
    "kind": "task",
    "cost": 1,
    # Bez własnego `timeout`: wyszukiwanie plus dwa wywołania modelu mieszczą
    # się w domyślnych 900 s z zapasem.
    "accepts": ["text", "transcript"],
    "produces": "text",
    # Apka używa DWÓCH providerów (llm i search), ale `uses` decyduje tylko
    # o tym, który katalog MODELI pokazać w formularzu. Wyszukiwarka nie ma
    # modeli do wyboru, więc wybór dotyczy wyłącznie modelu językowego.
    "uses": "llm",
    "inputs": [
        {
            "name": "topic",
            "type": "textarea",
            "label": "O czym mam poszukać",
            "rows": 4,
            "required": True,
            "placeholder": "np. Co nowego w Pythonie 3.14",
            "fill_from_artifact": "content",
        },
        {
            "name": "where",
            "type": "select",
            "label": "Gdzie szukać",
            # Funkcja, nie lista: katalog źródeł zmienia się w trakcie działania,
            # a manifest czyta się raz. Hub rozwija to przy renderowaniu formularza.
            "options": zrodla.opcje_formularza,
            "default": "auto",
        },
        {
            "name": "jezyki",
            "type": "multiselect",
            "label": "Języki źródeł",
            "options": jez.JEZYKI,
            "default": jez.DOMYSLNE,
            "hint": "sam polski przy tematach lokalnych — przepisy, ogłoszenia; "
                    "angielski przy technice i nauce",
        },
        {
            "name": "max_results",
            "type": "select",
            "label": "Ile źródeł",
            "options": [{"value": str(n), "label": str(n)} for n in (3, 4, 5)],
            "default": str(MAX_ZRODEL),
        },
    ],
}

# Etykieta z formularza -> gotowe narzędzie. To jest ta część, w której
# użytkownik już powiedział, czego chce, więc model nie ma czego zgadywać.
def _narzedzie_z_wyboru(gdzie: str, query: str, ile: int, presety: dict, Domenowe):
    if gdzie == "news":
        return NewsSearchTool(query=query, time_range="day", max_results=ile)
    if gdzie in presety:
        return Domenowe(query=query, domain_preset=gdzie, max_results=ile)
    return WebSearchTool(query=query, max_results=ile)


def _plan(ctx, temat: str, gdzie: str, ile: int, presety: dict):
    """Faza Discovery.

    Dwie ścieżki, bo to dwie różne sytuacje. Przy "auto" model wybiera
    narzędzie z unii - i to jest cały sens tej apki. Przy wskazanym źródle
    zostaje mu jedna robota: zamienić zdanie na hasło do wyszukiwarki.
    Puszczanie go wtedy przez pełną unię tylko dawałoby mu szansę wybrać
    coś innego, niż wybrał użytkownik.
    """
    # Jedna klasa narzędzia na cały przebieg - patrz zbuduj_plan().
    Domenowe = zbuduj_domain_search(presety)

    if gdzie == "auto":
        # Typ planu powstaje NA TEN przebieg, z presetów, które istnieją teraz -
        # inaczej model nie mógłby wskazać źródła dopisanego po starcie huba.
        plan = ctx.llm.structured(
            temat,
            schema=zbuduj_plan(Domenowe),
            system=prompts.discovery(zrodla.opis_dla_promptu(), _rok()),
        )
        # Liczbę źródeł ustala formularz, nie model - to jest budżet, nie decyzja.
        plan.tool.max_results = ile
        return plan

    hasło = ctx.llm.structured(
        temat, schema=NormalizedQuery, system=prompts.NORMALIZACJA.format(rok=_rok())
    )
    etykieta = next(
        (o["label"] for o in zrodla.opcje_formularza() if o["value"] == gdzie), gdzie
    )
    return zbuduj_plan(Domenowe)(
        thought_process=f"Źródło wskazane przez użytkownika: {etykieta}.",
        tool=_narzedzie_z_wyboru(gdzie, hasło.query, ile, presety, Domenowe),
    )


def _rok() -> int:
    from datetime import date

    return date.today().year


def _jedno_szukanie(ctx, tool, query: str) -> list:
    """Faza Execution. Deterministyczna: `if` po nazwie narzędzia.

    Wygląda gadatliwie i taka ma być - w zamian jest jednoznaczna. To tutaj
    dokłada się kiedyś cache albo ponowienia, i dlatego ta gałąź jest po
    stronie kodu, a nie modelu.
    """
    if tool.tool_name == "news_search":
        return ctx.search.search(
            query,
            max_results=tool.max_results,
            topic="news",
            time_range=tool.time_range,
        )
    if tool.tool_name == "domain_search":
        return ctx.search.search(
            query,
            max_results=tool.max_results,
            include_domains=zrodla.domeny(tool.domain_preset),
        )
    return ctx.search.search(query, max_results=tool.max_results)


def _szukaj(ctx, tool, wybrane: list[str], ile: int) -> tuple[list, list[str]]:
    """Wyszukiwanie, w razie potrzeby w kilku językach.

    Jedno zapytanie w jednym języku odcina połowę internetu - i to zwykle tę
    ciekawszą, bo materiały techniczne, naukowe i ogłoszenia z zagranicznych
    rynków opisuje się po angielsku albo po niemiecku, nie po polsku.

    Wyniki scalamy i sortujemy po trafności, a przycinamy do tylu, ile
    użytkownik poprosił. Wielojęzyczność poprawia więc to, KTÓRE źródła
    trafią do raportu, a nie ich liczbę - i nie podnosi kosztu syntezy.
    """
    zapytania = [("oryginał", tool.query)]
    # Jeden język to zapytanie oryginalne i nic więcej - nie ma czego dokładać,
    # więc oszczędzamy wywołanie modelu.
    if len(wybrane) > 1:
        try:
            warianty = ctx.llm.structured(
                tool.query, schema=WarianyZapytania,
                system=prompts.warianty(jez.opis(wybrane)),
            )
            zapytania += [(w.jezyk, w.tekst) for w in warianty.warianty]
        except Exception:
            # Brak wariantów to gorsze wyniki, nie awaria zadania - szukamy
            # dalej w oryginalnym języku.
            pass

    widziane: set[str] = set()
    zebrane: list = []
    jezyki: list[str] = []
    for jezyk, query in zapytania:
        try:
            trafienia = _jedno_szukanie(ctx, tool, query)
        except Exception:
            if jezyk == "oryginał":
                raise          # padło zapytanie główne - to już jest awaria
            continue
        jezyki.append(jezyk)
        for h in trafienia:
            # Ten sam adres potrafi wrócić z dwóch języków. Płacenie za niego
            # drugi raz w syntezie nic nie wnosi.
            if h.url not in widziane:
                widziane.add(h.url)
                zebrane.append(h)

    zebrane.sort(key=lambda h: h.score, reverse=True)
    return zebrane[:ile], jezyki


def _raport(temat: str, plan, hits: list, odp: ResearchAnswer | None) -> str:
    """Składa markdown: najpierw wniosek, potem pełny materiał źródłowy."""
    PEWNOSC = {"high": "wysoka", "medium": "średnia", "low": "niska"}
    linie = [f"# {temat}", ""]

    if odp is None:
        linie += [
            "## Odpowiedź",
            "",
            "W przeszukanych źródłach nie znalazłem nic na ten temat. "
            "Spróbuj innego sformułowania albo zmień pole „Gdzie szukać”.",
            "",
        ]
    else:
        linie += ["## Odpowiedź", "", odp.summary, "", "## Kluczowe fakty", ""]
        linie += [f"- {f}" for f in odp.key_findings]

        # Model odwołuje się do źródeł numerem, więc tytuł i adres bierzemy
        # z WŁASNEJ listy. Numer spoza zakresu odrzucamy - to jedyny sposób,
        # żeby cytowanie nie mogło wskazać na coś, czego nie ma.
        cytowane = [c for c in odp.cited if 1 <= c.id <= len(hits)]
        if cytowane:
            linie += ["", "## Cytowane źródła", ""]
            for c in cytowane:
                h = hits[c.id - 1]
                linie += [f"[{c.id}] **{h.title}** — {h.url}", f"    {c.relevance}", ""]

        linie += ["", f"**Pewność:** {PEWNOSC.get(odp.confidence, odp.confidence)}"]
        if odp.limitations:
            linie += ["", f"**Czego nie ustaliłem:** {odp.limitations}"]

    linie += ["", f"## Wszystkie znalezione źródła ({len(hits)})", ""]
    for i, h in enumerate(hits, start=1):
        linie += [
            f"{i}. **{h.title}**",
            f"   {h.url}",
            f"   trafność: {h.score}",
            f"   {(h.content or '')[:300].strip()}",
            "",
        ]

    linie += ["---", f"Zapytanie do wyszukiwarki: `{plan.tool.query}`", f"_{plan.thought_process}_"]
    return "\n".join(linie)


def run(ctx, inputs: dict) -> dict:
    temat = (inputs.get("topic") or "").strip()
    if not temat:
        raise ValueError("Podaj temat, którego mam poszukać.")

    presety = zrodla.presety()
    gdzie = inputs.get("where") or "auto"
    # Pole formularza to dane od użytkownika, a lista presetów zmienia się
    # w trakcie - sprawdzamy przy każdym uruchomieniu, nie przy imporcie.
    if gdzie not in {"auto", "news", "web", *presety}:
        gdzie = "auto"
    try:
        ile = max(1, min(MAX_ZRODEL, int(inputs.get("max_results") or MAX_ZRODEL)))
    except (TypeError, ValueError):
        ile = MAX_ZRODEL

    ctx.progress(0.1, "wybieram, gdzie szukać")
    plan = _plan(ctx, temat, gdzie, ile, presety)

    wybrane = jez.normalizuj(inputs.get("jezyki"))
    ctx.progress(0.35, f"szukam [{', '.join(wybrane)}]: {plan.tool.query[:50]}")
    hits, jezyki = _szukaj(ctx, plan.tool, wybrane, ile)

    # Ślepy zaułek: bez źródeł nie ma czego streszczać, a wywołanie modelu
    # bez danych to zaproszenie do zmyślania. Wynik i tak zostaje w historii,
    # razem z zapytaniem, które nic nie dało.
    odp = None
    if hits:
        ctx.progress(0.6, f"czytam {len(hits)} źródeł i streszczam")
        odp = ctx.llm.structured(
            temat,
            schema=ResearchAnswer,
            system=prompts.synteza(temat, hits, plan.tool.tool_name),
        )

    ctx.progress(1.0, "gotowe")
    tresc = _raport(temat, plan, hits, odp)

    return {
        "type": "text",
        "title": temat[:80],
        "content": tresc,
        # raport bywa długi, a bywa też potrzebny poza hubem
        "path": ctx.artifacts.store_bytes(".md", tresc.encode("utf-8")),
        "meta": {
            "narzedzie": plan.tool.tool_name,
            "zapytanie": plan.tool.query,
            "zrodel": len(hits),
            "pewnosc": odp.confidence if odp else "brak",
            "gdzie": gdzie,
            "jezyki": ", ".join(jezyki),
            "wyszukiwarka": getattr(ctx.search, "name", "?"),
            "provider": getattr(ctx.llm, "name", "?"),
        },
    }
