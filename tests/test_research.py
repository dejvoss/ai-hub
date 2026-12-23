"""Asystent badawczy i to, co pod nim leży. Uruchom: python tests/test_research.py

Trzy obszary, bo trzy rzeczy mogą się tu zepsuć niezależnie:

1. Atrapa odpowiedzi strukturalnych (core/providers/structured.py). Bez niej
   profil demo nie zbuduje planu badawczego, a wtedy nie działa ani ta suita,
   ani przeklikanie apki bez klucza.
2. Provider wyszukiwania (core/providers/search.py) - w tym to, że filtr po
   zaufanych domenach faktycznie dociera do wyszukiwarki.
3. Sama apka, przez HTTP: formularz, przebieg, ślepy zaułek, cytowania.

Wszystko na profilu demo, więc bez klucza do Tavily i bez ruchu w sieci.
"""
from __future__ import annotations

import os
import re
import sys
import tempfile
import time
from pathlib import Path
from typing import Annotated, Literal, Union

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

os.environ["HUB_SKIP_ENV_FILE"] = "1"   # suita nie czyta Twojego .env
os.environ.setdefault("HUB_PROFILE", "demo")
os.environ.setdefault("HUB_DATA_DIR", tempfile.mkdtemp(prefix="hub-research-test-"))
os.environ.setdefault("HUB_DEV_LOGIN", "1")
os.environ.setdefault("HUB_DEFAULT_QUOTA", "50")
os.environ.setdefault("HUB_ADMIN_EMAILS", "")

from fastapi.testclient import TestClient  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

from main import app  # noqa: E402

ok = 0
fail = 0


def check(label: str, cond: bool, detail: str = "") -> None:
    global ok, fail
    if cond:
        ok += 1
        print(f"  OK   {label}")
    else:
        fail += 1
        print(f"  BŁĄD {label} {detail}")


def wait_for_job(client: TestClient, html: str, tries: int = 60) -> str:
    m = re.search(r'hx-get="/jobs/([a-f0-9]+)"', html)
    if not m:
        return html
    job_id = m.group(1)
    for _ in range(tries):
        r = client.get(f"/jobs/{job_id}")
        if 'data-job="w-toku"' not in r.text:
            return r.text
        time.sleep(0.25)
    return r.text


def artifact_id(html: str) -> str | None:
    m = re.search(r"/artifacts/([a-f0-9]+)", html)
    return m.group(1) if m else None


def main() -> int:
    print("\n1. Atrapa odpowiedzi strukturalnych radzi sobie z unią i Literal")
    from core.providers.structured import stub_instance

    class Web(BaseModel):
        tool_name: Literal["web_search"] = "web_search"
        query: str
        max_results: int = Field(default=5, ge=1, le=5)

    class News(BaseModel):
        tool_name: Literal["news_search"] = "news_search"
        query: str
        time_range: Literal["day", "week"] = "day"

    class PlanUnia(BaseModel):
        thought: str
        tool: Union[Web, News]

    class PlanKreska(BaseModel):
        thought: str
        tool: Web | News          # składnia z 3.10 daje inny origin niż Union

    class PlanDyskryminator(BaseModel):
        thought: str
        tool: Annotated[Union[Web, News], Field(discriminator="tool_name")]

    for nazwa, model in (("Union[A, B]", PlanUnia),
                         ("A | B", PlanKreska),
                         ("z dyskryminatorem", PlanDyskryminator)):
        try:
            wynik = stub_instance(model)
            # Literal MUSI dostać jedną z dozwolonych wartości - inaczej
            # walidacja odrzuca atrapę tuż po jej zbudowaniu.
            check(f"atrapa buduje się dla {nazwa}", wynik.tool.tool_name == "web_search")
        except Exception as e:
            check(f"atrapa buduje się dla {nazwa}", False, f"({type(e).__name__}: {e})")

    class Numerowane(BaseModel):
        # pole numerowane od jedynki - najczęstszy kształt przy cytowaniach
        id: int = Field(..., ge=1, le=5)
        ile: int = Field(..., gt=2)

    try:
        n = stub_instance(Numerowane)
        check("atrapa mieści się w widełkach ge/le/gt", n.id >= 1 and n.ile > 2, f"({n})")
    except Exception as e:
        check("atrapa mieści się w widełkach ge/le/gt", False, f"({type(e).__name__}: {e})")

    print("\n1d. Schemat idzie też do tury użytkownika, nie tylko do systemowej")
    # Zmierzone na Bieliku i długim materiale (strona firmowa, 20 tys. znaków):
    # schemat wyłącznie w promptcie systemowym przegrywa ze świeżością. Model
    # oddawał własny, poprawny JSON o wymyślonych kluczach. Ten sam schemat
    # doklejony na końcu pytania trafiał w cel za pierwszym razem.
    from core.providers.structured import StructuredMixin

    class _Podsluch(StructuredMixin):
        name = "podsluch"

        def __init__(self):
            self.widziane_user = ""
            self.widziane_system = ""

        def complete(self, prompt, *, system=None, **kw):
            self.widziane_user = prompt
            self.widziane_system = system or ""
            return '{"ile": 3}'

    class Licznik(BaseModel):
        ile: int

    podsluch = _Podsluch()
    wynik = podsluch.structured("Policz coś.", schema=Licznik, system="Jesteś licznikiem.")
    check("odpowiedź nadal się waliduje", wynik.ile == 3)
    check("schemat jest w turze UŻYTKOWNIKA",
          "JSON Schema" in podsluch.widziane_user, podsluch.widziane_user[:60])
    check("schemat został też w turze systemowej",
          "JSON Schema" in podsluch.widziane_system)
    check("treść pytania nie zginęła", "Policz coś." in podsluch.widziane_user)

    print("\n2. Provider wyszukiwania")
    from core.config import get_settings
    from core.providers import get_search
    from core.providers.search import TavilySearch

    szukacz = get_search()
    check("profil demo dostaje atrapę", szukacz.name == "dummy_search", szukacz.name)
    check("provider_for('search') zna wyszukiwarkę",
          get_settings().provider_for("search") == "dummy_search")

    trafienia = szukacz.search("MCP", max_results=3, include_domains=["news.ycombinator.com"])
    check("oddaje tyle wyników, ile poproszono", len(trafienia) == 3, str(len(trafienia)))
    # Gdyby filtr domen gubił się po drodze, apka szukałaby w całym internecie
    # mimo wybranego presetu - i nikt by tego nie zauważył po samym wyniku.
    check("filtr zaufanych domen dociera do wyszukiwarki",
          all("news.ycombinator.com" in t.url for t in trafienia))
    check("trafienie ma treść do syntezy", all(t.content for t in trafienia))

    # Komunikat ma nazwać zmienną Z KONFIGURACJI, a nie tę wpisaną w kod:
    # ten sam provider bywa podpięty pod pośrednika z własną nazwą klucza.
    bez_klucza = TavilySearch({"api_key_env": "TAVILY_TEST_BRAK_KLUCZA"})
    try:
        bez_klucza.search("cokolwiek")
        check("brak klucza to czytelny komunikat", False, "(nie rzuciło wyjątku)")
    except RuntimeError as e:
        check("brak klucza nazywa skonfigurowaną zmienną",
              "TAVILY_TEST_BRAK_KLUCZA" in str(e), str(e))
    except Exception as e:
        check("brak klucza to czytelny komunikat", False, f"({type(e).__name__})")

    # Atrapy nie mają klucza i mieć nie powinny - fałszywy alarm w logu
    # startowym uczyłby, żeby go ignorować.
    from core.providers import opis_providerow

    opis = opis_providerow()
    check("log startowy wymienia wyszukiwarkę", "wyszukiwanie: dummy_search" in opis, opis)
    check("atrapy nie zgłaszają braku klucza", "BRAK" not in opis, opis)

    print("\n2b2. Okno kontekstu Ollamy jest podawane JAWNIE")
    # Bez `num_ctx` Ollama bierze swoje 4096 i urywa prompt - bez ostrzeżenia,
    # bez błędu, bez śladu w logu. Wynik wygląda wtedy normalnie, a model nie
    # zobaczył połowy materiału. Czego to NIE naprawia: wierności cytatów -
    # zmierzone, okno nie rusza nią w przewidywalny sposób.
    from core.providers.llm import OllamaLLM as _Ollama

    wyslane = {}

    class _Odp:
        def raise_for_status(self): pass
        def json(self): return {"message": {"content": "{}"}}

    import core.providers.llm as modul_llm

    prawdziwy = modul_llm.httpx.post
    try:
        modul_llm.httpx.post = lambda url, **kw: (wyslane.update(kw.get("json") or {}), _Odp())[1]
        prov = _Ollama({"num_ctx": 12345})
        prov.chat([{"role": "user", "content": "cokolwiek"}])
        check("num_ctx trafia do żądania",
              (wyslane.get("options") or {}).get("num_ctx") == 12345, str(wyslane.get("options")))
        wyslane.clear()
        prov.chat([{"role": "user", "content": "x"}], num_ctx=999)
        check("apka może nadpisać okno per wywołanie",
              (wyslane.get("options") or {}).get("num_ctx") == 999, str(wyslane.get("options")))
    finally:
        modul_llm.httpx.post = prawdziwy

    check("domyślne okno mieści stronę firmową", _Ollama({}).num_ctx >= 8192,
          str(_Ollama({}).num_ctx))

    print("\n2c. Pobieranie strony do markdown")
    # Pobieramy przez Tavily, a nie własnym httpx, i to jest decyzja
    # bezpieczeństwa: żądanie wychodzi z ICH infrastruktury. Nasz kontener
    # widzi Ollamę, n8n i Giteę - pole "wklej adres strony", z którego serwer
    # sam robi żądanie, pozwoliłoby obejrzeć usługę wewnętrzną (SSRF).
    tekst = szukacz.pobierz("https://przyklad.pl")
    check("atrapa oddaje niepusty markdown", len(tekst) > 50, f"({len(tekst)} znaków)")
    check("atrapa wygląda jak strona firmy", "#" in tekst and "zajmujemy" in tekst)

    try:
        bez_klucza.pobierz("https://przyklad.pl")
        check("pobieranie bez klucza to czytelny komunikat", False, "(nie rzuciło)")
    except RuntimeError as e:
        check("pobieranie bez klucza nazywa skonfigurowaną zmienną",
              "TAVILY_TEST_BRAK_KLUCZA" in str(e), str(e)[:80])

    # Tavily nie zwraca błędu HTTP, gdy strona się nie otworzyła - wkłada ją
    # do `failed_results`. Bez tego apka dostałaby pusty tekst i nie wiedziała,
    # czy strona jest pusta, czy niedostępna. Sprawdzone na żywo: Facebook
    # zwraca dokładnie ten kształt odpowiedzi.
    import core.providers.search as modul_szukania

    class _Odpowiedz:
        def __init__(self, dane):
            self._dane = dane

        def raise_for_status(self):
            pass

        def json(self):
            return self._dane

    prawdziwy_post = modul_szukania.httpx.post
    z_kluczem = TavilySearch({"api_key_env": "TAVILY_TEST_KLUCZ"})
    z_kluczem.api_key = "udawany"
    try:
        modul_szukania.httpx.post = lambda *a, **k: _Odpowiedz(
            {"results": [], "failed_results": [
                {"url": "https://www.facebook.com/firma", "error": "Failed to fetch url"}]}
        )
        try:
            z_kluczem.pobierz("https://www.facebook.com/firma")
            check("strona za logowaniem to błąd, nie pusty tekst", False, "(nie rzuciło)")
        except RuntimeError as e:
            check("błąd pobierania podaje adres", "facebook.com/firma" in str(e), str(e)[:80])
            check("błąd pobierania podpowiada wklejenie tekstu",
                  "wklej" in str(e).lower(), str(e)[-80:])

        # Pusta treść przy braku `failed_results` to ten sam przypadek:
        # cicho zwrócony pusty string byłby najgorszą z możliwych odpowiedzi.
        modul_szukania.httpx.post = lambda *a, **k: _Odpowiedz(
            {"results": [{"url": "https://pusta.pl", "raw_content": "   "}]}
        )
        try:
            z_kluczem.pobierz("https://pusta.pl")
            check("pusta treść nie przechodzi po cichu", False, "(nie rzuciło)")
        except RuntimeError:
            check("pusta treść nie przechodzi po cichu", True)
    finally:
        modul_szukania.httpx.post = prawdziwy_post

    print("\n2a. Limit na połączenie jest krótki, na odpowiedź długi")
    # To dwie różne awarie. Model liczący pięć minut jest normalny; gniazdo,
    # które nie otworzyło się w dziesięć sekund, już się nie otworzy. Zlane
    # w jedno sprawiały, że zapora porzucająca pakiety wyglądała jak wolny
    # model - zadanie wisiało pełne 300 s, zanim powiedziało cokolwiek.
    from core.providers.images import AimlImages
    from core.providers.llm import OllamaLLM, OpenAICompatLLM
    from core.providers.search import TavilySearch

    for prov in (OllamaLLM({}), OpenAICompatLLM({}), AimlImages({}), TavilySearch({})):
        check(f"{prov.name}: krótki limit na połączenie",
              prov.timeout.connect == 10.0, str(prov.timeout.connect))
        check(f"{prov.name}: dłuższy limit na odpowiedź",
              prov.timeout.read > prov.timeout.connect,
              f"{prov.timeout.read} vs {prov.timeout.connect}")

    print("\n2b. Komunikat o braku klucza nazywa zmienną z konfiguracji")
    # Provider zgodny z OpenAI obsługuje też AI/ML API i Groka - wtedy klucz
    # siedzi pod inną nazwą. Komunikat wpisany na sztywno wysyłał człowieka
    # po klucz OpenAI, którego ta instancja może w ogóle nie mieć.
    from core.providers.asr import OpenAIASR
    from core.providers.llm import OpenAICompatLLM

    for etykieta, provider, wywolaj in (
        ("LLM", OpenAICompatLLM({"api_key_env": "KLUCZ_POSREDNIKA_TEST"}),
         lambda p: p.complete("cokolwiek")),
        ("ASR", OpenAIASR({"api_key_env": "KLUCZ_POSREDNIKA_TEST"}),
         lambda p: p.transcribe(__file__)),
    ):
        try:
            wywolaj(provider)
            check(f"{etykieta}: brak klucza to wyjątek", False, "(nie rzuciło)")
        except RuntimeError as e:
            check(f"{etykieta}: komunikat nazywa skonfigurowaną zmienną",
                  "KLUCZ_POSREDNIKA_TEST" in str(e), str(e))
            check(f"{etykieta}: nie wysyła po klucz OpenAI",
                  "OPENAI_API_KEY" not in str(e), str(e))
        except Exception as e:
            check(f"{etykieta}: brak klucza to czytelny błąd", False,
                  f"({type(e).__name__}: {e})")

    print("\n3. Formularz apki")
    client = TestClient(app)
    client.post("/login", data={"email": "badacz@firma.pl"}, follow_redirects=True)

    from core.db import session_scope
    from core.models import User
    from core.quota import grant

    with session_scope() as db:
        user = db.query(User).filter(User.email == "badacz@firma.pl").one()
        for slug in ("researcher", "copywriter"):
            grant(db, user, slug, 10)

    r = client.get("/apps/researcher")
    check("formularz się otwiera", r.status_code == 200, f"({r.status_code})")
    check("jest pole 'Gdzie szukać'", "Gdzie szukać" in r.text)
    check("jest opcja auto", 'value="auto"' in r.text)
    check("są zaufane źródła w opcjach", 'value="academic"' in r.text and 'value="hackernews"' in r.text)
    check("jest wybór liczby źródeł", "Ile źródeł" in r.text)

    print("\n4. Przebieg ze wskazanym źródłem")
    r = client.post("/apps/researcher/run", data={
        "topic": "Co ludzie sądzą o protokole MCP",
        "where": "hackernews",
        "max_results": "3",
    })
    html = wait_for_job(client, r.text)
    check("zadanie się zakończyło", 'data-job="w-toku"' not in html)
    art = artifact_id(html)
    check("powstał artefakt", art is not None)

    r = client.get(f"/artifacts/{art}")
    check("raport ma sekcję odpowiedzi", "## Odpowiedź" in r.text or "Odpowiedź" in r.text)
    check("raport wymienia wszystkie znalezione źródła", "Wszystkie znalezione źródła" in r.text)
    # Preset z formularza ma się przełożyć na realny filtr domen, nie tylko
    # na etykietę w interfejsie.
    check("szukało w Hacker News", "news.ycombinator.com" in r.text)
    check("raport da się pobrać jako plik", "/download" in r.text)

    print("\n4b. Wynik da się czytać, nie tylko oglądać")
    from core.markdown import do_html

    # Domyślnie widok złożony - po to jest. Surowy markdown zostaje pod
    # przyciskiem, bo bywa potrzebny do skopiowania gdzie indziej.
    check("domyślnie widok złożony", '<div class="rendered">' in r.text, r.text[:200])
    check("jest przełącznik", "Tekst źródłowy" in r.text and "Czytelnie" in r.text)

    rt = client.get(f"/artifacts/{art}/tresc?widok=tekst")
    check("przełącznik oddaje surowy markdown",
          '<pre class="output">' in rt.text and '"rendered"' not in rt.text, rt.text[:200])
    rt = client.get(f"/artifacts/{art}/tresc?widok=html")
    check("i wraca do złożonego", '<div class="rendered">' in rt.text)

    obcy = TestClient(app)
    obcy.post("/login", data={"email": "obcy@firma.pl"}, follow_redirects=True)
    check("cudzej treści nie podejrzysz przez tę trasę",
          obcy.get(f"/artifacts/{art}/tresc").status_code == 404)

    # NAJWAŻNIEJSZE w tej sekcji: tytuły i fragmenty w raporcie pochodzą
    # z cudzych stron. Renderer, który przepuszcza HTML, zamienia je w kod
    # wykonywany w przeglądarce osoby czytającej wynik.
    zlosliwe = (
        '<script>alert(1)</script>\n\n'
        '- <img src=x onerror="alert(2)">\n'
        '## <iframe src="evil"></iframe>'
    )
    html = str(do_html(zlosliwe))
    for zakazane in ("<script>", "<img", "<iframe"):
        check(f"HTML z zewnątrz nie przechodzi: {zakazane}", zakazane not in html, html[:160])
    # `onerror=` W TREŚCI jest nieszkodliwe - liczy się, że nie jest atrybutem
    # elementu, tylko tekstem. Dowodem jest ucieczka nawiasów.
    check("znaczniki zamienione na tekst", "&lt;img" in html and "&lt;script&gt;" in html, html[:160])
    check("ale treść jest widoczna jako tekst", "alert(1)" in html, html[:160])

    # To, co renderer ma umieć - dokładnie tyle, ile produkują apki.
    html = str(do_html("## Tytuł\n\nZdanie z **wagą** i https://example.com/a?b=1.\n\n- punkt\n\n1. numer\n\n---"))
    for element in ("<h3>", "<strong>", "<ul>", "<ol>", "<hr>", 'href="https://example.com/a?b=1"'):
        check(f"renderuje {element}", element in html, html[:200])
    # Kropka kończąca zdanie nie należy do adresu, ale ma zostać w tekście.
    check("interpunkcja po adresie ocalała", "</a>." in html, html[:250])

    print("\n4c. Katalog źródeł jest pamięcią, nie stałą w kodzie")
    from apps.researcher.app import run as badaj
    from apps.researcher.schema import zbuduj_domain_search
    from core import zrodla
    from core.context import notebook_context
    from core.pamiec import Katalog

    zrodla.dodaj("aukcje-test", etykieta="aukcje testowe", opis="ogłoszenia sprzętu",
                 domeny_=["Syndyk.GOV.pl ", "allegro.pl"], przez="badacz@firma.pl",
                 powod="test suity")
    check("dopisany preset jest w katalogu", "aukcje-test" in zrodla.presety())
    check("domeny znormalizowane", zrodla.domeny("aukcje-test") == ["syndyk.gov.pl", "allegro.pl"],
          str(zrodla.domeny("aukcje-test")))
    check("ślad kto i po co", zrodla.presety()["aukcje-test"]["dodane_przez"] == "badacz@firma.pl")

    # Formularz czyta opcje przy renderowaniu - bez tego nowy preset byłby
    # w typie, ale nie w interfejsie, aż do restartu huba.
    formularz = client.get("/apps/researcher")
    check("nowy preset widać w formularzu BEZ restartu",
          'value="aukcje-test"' in formularz.text)
    check("i jego etykietę", "aukcje testowe" in formularz.text)
    # ...a moduł Discovery musi o nim usłyszeć, inaczej `auto` nigdy go nie wybierze.
    check("nowy preset jest w prompcie Discovery", "aukcje-test" in zrodla.opis_dla_promptu())
    # ...i musi być dozwoloną wartością w typie wysyłanym modelowi.
    Domenowe = zbuduj_domain_search(zrodla.presety())
    dozwolone = Domenowe.model_json_schema()["properties"]["domain_preset"]["enum"]
    check("i dozwoloną wartością w schemacie", "aukcje-test" in dozwolone, str(dozwolone))

    # Przebieg na dopisanym źródle ma faktycznie w nim szukać.
    ctx = notebook_context("badacz@firma.pl")
    wynik = badaj(ctx, {"topic": "monitory poleasingowe", "where": "aukcje-test"})
    check("wyszukiwanie trafia w dopisane domeny", "syndyk.gov.pl" in wynik["content"],
          wynik["content"][:200])

    check("preset dopisany da się usunąć", zrodla.usun("aukcje-test"))
    check("wbudowanego nie da się usunąć", zrodla.usun("academic") is False)
    check("wbudowany nadal jest", "academic" in zrodla.presety())

    print("\n4c2. Źródła da się utrwalić w repozytorium, nie tylko w data/")
    # Pamięć instancji siedzi w DATA_DIR, a DATA_DIR jest wyłączony z wdrożenia
    # (rsync z --delete skasowałby bazę na serwerze). Bez warstwy w config.yaml
    # wszystko, czego agent nauczył się lokalnie, zostawało lokalnie, a serwer
    # startował z pustym katalogiem.
    from core.config import get_settings

    stary_config = get_settings().raw.get("zrodla")
    get_settings().raw["zrodla"] = {"z-repo": {
        "etykieta": "zestaw z repozytorium", "opis": "jedzie z każdym wdrożeniem",
        "domeny": ["repo-a.pl", "repo-b.pl"]}}
    try:
        check("zestaw z config.yaml jest w katalogu", "z-repo" in zrodla.presety())
        check("i widać go w formularzu", 'value="z-repo"' in client.get("/apps/researcher").text)
        # Jak wbudowanego - kasuje się go z pliku, nie z panelu.
        check("nie da się go usunąć z panelu", zrodla.usun("z-repo") is False)
        check("jest na liście nieusuwalnych", "z-repo" in zrodla.stale())

        # Pamięć instancji POSZERZA zestaw z repo, nie podmienia go.
        zrodla.dodaj("z-repo", etykieta="x", opis="x", domeny_=["lokalna.pl"],
                     przez="agent@firma.pl")
        check("agent może dołożyć domenę do zestawu z repo",
              set(zrodla.domeny("z-repo")) == {"repo-a.pl", "repo-b.pl", "lokalna.pl"},
              str(zrodla.domeny("z-repo")))
        check("etykieta z repo zachowana",
              zrodla.presety()["z-repo"]["etykieta"] == "zestaw z repozytorium",
              zrodla.presety()["z-repo"]["etykieta"])

        # Gotowiec do przeniesienia znaleziska do repo - bez przepisywania z ekranu.
        zrodla.dodaj("tylko-lokalny", etykieta="lokalny", opis="znaleziony",
                     domeny_=["znaleziona.pl"], przez="agent@firma.pl")
        gotowiec = zrodla.jako_yaml_do_configu()
        check("eksport zawiera zestaw dopisany", "tylko-lokalny" in gotowiec, gotowiec)
        check("eksport pomija wbudowane", "hackernews" not in gotowiec, gotowiec)
        check("eksport to poprawny YAML z kluczem `zrodla`",
              gotowiec.startswith("zrodla:"), gotowiec[:40])
        import yaml as _y
        wczytany = _y.safe_load(gotowiec)["zrodla"]["tylko-lokalny"]
        check("i ma komplet pól", set(wczytany) == {"etykieta", "opis", "domeny"},
              str(wczytany))
        zrodla.usun("tylko-lokalny")
        zrodla.usun("z-repo")
    finally:
        if stary_config is None:
            get_settings().raw.pop("zrodla", None)
        else:
            get_settings().raw["zrodla"] = stary_config

    print("\n4d. Pamięć jest rozdzielona między apki i agentów")
    # Bez tego pięć agentów jednej apki deptałoby sobie po jednym worku.
    for agent in ("agent-a", "agent-b"):
        Katalog(f"testowa.{agent}").zapisz("notatka", {"czyja": agent})
    check("każdy agent ma swoją pamięć",
          Katalog("testowa.agent-a").get("notatka")["czyja"] == "agent-a"
          and Katalog("testowa.agent-b").get("notatka")["czyja"] == "agent-b")
    check("agent nie widzi katalogu źródeł",
          Katalog("testowa.agent-a").get("hackernews") is None)

    # Zapis NIE MOŻE zjeść cudzych wpisów. Pamięć jest jednym plikiem
    # przepisywanym w całości, więc błąd w składaniu słownika kasuje wszystko,
    # co agent zebrał przez tygodnie - i widać to dopiero, gdy ktoś zajrzy.
    k = Katalog("testowa.calosc")
    for nazwa in ("alfa", "beta", "gamma"):
        k.zapisz(nazwa, {"co": nazwa})
    check("trzy zapisy dają trzy wpisy",
          sorted(k.dopisane()) == ["alfa", "beta", "gamma"], str(sorted(k.dopisane())))
    k.zapisz("delta", {"co": "delta"})
    check("czwarty zapis nie rusza poprzednich",
          sorted(k.dopisane()) == ["alfa", "beta", "delta", "gamma"],
          str(sorted(k.dopisane())))
    k.usun("beta")
    check("usunięcie zdejmuje DOKŁADNIE jeden wpis",
          sorted(k.dopisane()) == ["alfa", "delta", "gamma"], str(sorted(k.dopisane())))
    check("usunięcie nieistniejącego nic nie psuje",
          k.usun("nie-ma") is False and len(k.dopisane()) == 3)
    # Klucz trafia do typu Literal i do adresu URL, więc jest walidowany.
    for zly in ("a", "ŹLE", "../etc", ""):
        try:
            k.zapisz(zly, {})
            check(f"klucz {zly!r} odrzucony", False, "(przeszedł)")
        except ValueError:
            check(f"klucz {zly!r} odrzucony", True)
    for nazwa in ("alfa", "gamma", "delta"):
        k.usun(nazwa)
    # Pusto jest dozwolonym stanem - ale tylko po skasowaniu WSZYSTKIEGO
    # po kolei, nigdy jako skutek uboczny zapisu.
    check("dopiero skasowanie wszystkiego daje pustkę", k.dopisane() == {},
          str(k.dopisane()))
    check("katalog źródeł nie widzi notatek agenta",
          "notatka" not in zrodla.presety())
    # Nazwa przestrzeni staje się nazwą pliku - nie może wyjść poza katalog.
    for zla in ("../../etc/passwd", "/tmp/x", "", "ŹLE"):
        try:
            Katalog(zla)
            check(f"przestrzeń {zla!r} odrzucona", False, "(przeszła)")
        except ValueError:
            check(f"przestrzeń {zla!r} odrzucona", True)

    print("\n4d2. Pamięć rozdzielona także MIĘDZY LUDZI")
    # Oś użytkownika długo tu nie było i to było słuszne: katalog źródeł jest
    # wspólny dla instancji. Doszła przy pierwszym realnym użyciu - bohater
    # serii komiksowej należy do konkretnej firmy, więc dwie firmy na jednym
    # hubie nie mogą sobie nawzajem podmieniać Ryśka.
    from core.pamiec import Katalog

    anna = Katalog("probna-seria", uzytkownik="anna123")
    bogdan = Katalog("probna-seria", uzytkownik="bogdan99")
    wspolna = Katalog("probna-seria")

    anna.zapisz("rysiek", {"zawod": "taksówkarz"})
    check("wpis trafia do pliku tej osoby", "rysiek" in anna.dopisane())
    check("druga osoba go NIE widzi", bogdan.dopisane() == {}, str(bogdan.dopisane()))
    check("przestrzeń bez osi też go nie widzi", wspolna.dopisane() == {})
    check("plik leży w podkatalogu przestrzeni",
          anna.plik.parent.name == "probna-seria", str(anna.plik))

    bogdan.zapisz("rysiek", {"zawod": "kominiarz"})
    check("ten sam klucz u dwóch osób to dwa różne wpisy",
          anna.get("rysiek")["zawod"] == "taksówkarz"
          and bogdan.get("rysiek")["zawod"] == "kominiarz")

    # Identyfikator staje się nazwą pliku, więc musi być sprawdzony - inaczej
    # `../../` wyprowadza zapis poza katalog pamięci.
    for zly in ("../../etc", "ktoś/inny", "", "a" * 80):
        try:
            Katalog("probna-seria", uzytkownik=zly)
            check(f"ucieczka ze ścieżki odrzucona: {zly[:12]!r}", False, "(przeszło)")
        except ValueError:
            check(f"ucieczka ze ścieżki odrzucona: {zly[:12]!r}", True)

    print("\n4e. Wyszukiwarka źródeł: weryfikacja jest empiryczna, nie promptowa")
    from apps.source_scout.app import _kandydaci, run as szukaj_zrodel
    from apps.source_scout.schema import (NowyZestaw, WerdyktZrodla, Zapytanie,
                                          zbuduj_propozycje)
    from core.providers.search import SearchHit

    # Kandydatów bierzemy z ADRESÓW zwróconych przez wyszukiwarkę - model ich
    # nie wymyśla, bo zmyślonej domeny nie da się odróżnić od prawdziwej.
    trafienia = [
        SearchHit("a", "https://WWW.Syndyk.gov.pl/x", "", 0.9),
        SearchHit("b", "https://facebook.com/grupa", "", 0.9),      # serwis społecznościowy
        SearchHit("c", "https://www.google.com/search?q=x", "", 0.9),  # wyszukiwarka
        SearchHit("d", "https://syndyk.gov.pl/y", "", 0.9),          # duplikat
        SearchHit("e", "https://news.ycombinator.com/z", "", 0.9),   # już w katalogu
        SearchHit("f", "https://allegro.pl/k", "", 0.9),
    ]
    znane = {d for pr in zrodla.presety().values() for d in pr.get("domeny", [])}
    kand, znajome = _kandydaci(trafienia, znane)
    check("domena brana z adresu, bez www", "syndyk.gov.pl" in kand, str(kand))
    check("serwis społecznościowy odpada", "facebook.com" not in kand, str(kand))
    check("wyszukiwarka odpada", "google.com" not in kand, str(kand))
    check("duplikat liczony raz", kand.count("syndyk.gov.pl") == 1, str(kand))
    check("domena już w katalogu nie idzie na próbę",
          "news.ycombinator.com" not in kand, str(kand))
    # ...ale ma być WYMIENIONA, nie pominięta po cichu - inaczej raport wygląda,
    # jakby agent przeoczył oczywistą stronę.
    check("domena już znana jest zgłoszona osobno",
          znajome == ["news.ycombinator.com"], str(znajome))

    class UdawanyLLM:
        """Model, który przyjmuje wszystko. Sprawdzamy, czy kod i tak odrzuci
        domenę bez wyników - to jest ta część weryfikacji, której model nie
        ma prawa obejść."""
        name = "udawany"

        def structured(self, prompt, *, schema, system=None, **kw):
            if schema.__name__ == "PropozycjaPresetu":
                return zbuduj_propozycje({})(
                    zestaw=NowyZestaw(nazwa="aukcje-sprzetu", etykieta="aukcje sprzętu", opis="ogłoszenia sprzętu z likwidacji"),
                    zapytania=[Zapytanie(jezyk="pl", szukanie=["aukcje syndyk sprzęt serwis", "syndyk ruchomości ogłoszenia"], proba=["licytacja komputery", "sprzedaż majątku upadłego"]),
                               Zapytanie(jezyk="de", szukanie=["Insolvenzverwertung IT Portal", "Insolvenz Versteigerung Portal"], proba=["Insolvenz Computer Auktion", "Insolvenz Hardware Verkauf"])])
            return WerdyktZrodla(przydatne=True, pewnosc="high",
                                 dowod="Licytacja sprzętu IT z likwidacji",
                                 powod="wyniki na temat")

    class UdawanaSzukajka:
        name = "udawana"

        def __init__(self):
            self.zapytania = []

        def search(self, q, *, max_results=5, include_domains=None, **kw):
            self.zapytania.append(include_domains[0] if include_domains else "SZEROKIE")
            if include_domains:
                d = include_domains[0]
                if d == "pustka.pl":
                    return []          # domena, która nic nie zwraca
                return [SearchHit(f"Aukcja {i}", f"https://{d}/a/{i}", "sprzęt", 0.9)
                        for i in range(3)]
            domeny = ["dobra.pl", "pustka.pl", "facebook.com"]
            return [SearchHit(f"w{i}", f"https://{domeny[i % 3]}/x/{i}", "t", 0.9)
                    for i in range(6)]

    ctx = notebook_context("badacz@firma.pl")
    ctx.llm, ctx.search = UdawanyLLM(), UdawanaSzukajka()
    wynik = szukaj_zrodel(ctx, {"topic": "aukcje sprzętu z likwidacji",
                                "nazwa": "aukcje-sprzetu", "zapisz": "tak"})

    check("domena z wynikami przyjęta", "dobra.pl" in zrodla.domeny("aukcje-sprzetu"),
          str(zrodla.domeny("aukcje-sprzetu")))
    # NAJWAŻNIEJSZE: model powiedział "przydatne", a kod i tak odrzucił.
    check("domena BEZ wyników odrzucona mimo zgody modelu",
          "pustka.pl" not in zrodla.domeny("aukcje-sprzetu"),
          str(zrodla.domeny("aukcje-sprzetu")))
    check("powód odrzucenia jest w raporcie", "pustka.pl" in wynik["content"])
    check("każdy kandydat dostał PRÓBNE wyszukiwanie",
          "dobra.pl" in ctx.search.zapytania and "pustka.pl" in ctx.search.zapytania,
          str(ctx.search.zapytania))
    check("nowe źródło od razu w formularzu asystenta",
          'value="aukcje-sprzetu"' in client.get("/apps/researcher").text)
    check("ślad kto dopisał", zrodla.presety()["aukcje-sprzetu"]["dodane_przez"] == "badacz@firma.pl")

    # Tryb bez zapisu ma NIC nie ruszyć.
    zrodla.usun("aukcje-sprzetu")
    ctx.search = UdawanaSzukajka()
    wynik = szukaj_zrodel(ctx, {"topic": "aukcje sprzętu", "nazwa": "aukcje-sprzetu",
                                "zapisz": "nie"})
    check("tryb 'tylko pokaż' nie zapisuje", "aukcje-sprzetu" not in zrodla.presety())
    check("ale propozycję pokazuje", "dobra.pl" in wynik["content"])
    check("i mówi, że nie zapisał", wynik["meta"]["zapisano"] is False)

    # Nazwa trafia do typu Literal i do konfiguracji - musi być sprawdzona.
    class ZlaNazwa(UdawanyLLM):
        def structured(self, prompt, *, schema, system=None, **kw):
            if schema.__name__ == "PropozycjaPresetu":
                return zbuduj_propozycje({})(
                    zestaw=NowyZestaw(nazwa="../../etc/passwd", etykieta="x", opis="x"),
                    zapytania=[Zapytanie(jezyk="pl", szukanie=["x", "syndyk ruchomości ogłoszenia"], proba=["x", "sprzedaż majątku upadłego"])])
            return WerdyktZrodla(przydatne=True, pewnosc="high", dowod="tytuł", powod="x")

    ctx.llm, ctx.search = ZlaNazwa(), UdawanaSzukajka()
    try:
        szukaj_zrodel(ctx, {"topic": "cokolwiek", "zapisz": "tak"})
        check("zła nazwa od modelu odrzucona", False, "(przeszła)")
    except ValueError as e:
        check("zła nazwa od modelu odrzucona", "nazw" in str(e).lower(), str(e))

    print("\n4f. Wielojęzyczność, pamięć i ręczne dodawanie źródeł")

    class WieleJezykow(UdawanyLLM):
        """Zapytanie polskie i niemieckie trafiają w INNE strony - o to chodzi."""

        def structured(self, prompt, *, schema, system=None, **kw):
            if schema.__name__ == "PropozycjaPresetu":
                return zbuduj_propozycje({})(
                    zestaw=NowyZestaw(nazwa="licytacje", etykieta="licytacje", opis="aukcje sprzętu"),
                    zapytania=[Zapytanie(jezyk="pl", szukanie=["aukcje syndyka serwis", "syndyk ruchomości ogłoszenia"], proba=["licytacja sprzęt", "sprzedaż majątku upadłego"]),
                               Zapytanie(jezyk="de", szukanie=["Insolvenzverwertung IT Portal", "Insolvenz Versteigerung Portal"], proba=["Insolvenz Computer Auktion", "Insolvenz Hardware Verkauf"])])
            return WerdyktZrodla(przydatne=True, pewnosc="high",
                                 dowod="Aukcja sprzętu", powod="na temat")

    class SzukajkaJezykowa:
        name = "jezykowa"

        def __init__(self):
            self.wywolania = []

        def search(self, q, *, max_results=5, include_domains=None, **kw):
            self.wywolania.append((q, include_domains[0] if include_domains else None))
            if include_domains:
                d = include_domains[0]
                # Niemiecka giełda odpowiada TYLKO na niemieckie zapytanie.
                if d == "insolvenz.de":
                    # odpowiada tylko na niemieckie zapytanie o treść
                    if "Insolvenz" not in q:
                        return []
                    return [SearchHit(f"Los {i}", f"https://{d}/l/{i}", "IT", 0.9)
                            for i in range(3)]
                return [SearchHit(f"a{i}", f"https://{d}/a/{i}", "sprzęt", 0.9)
                        for i in range(3)]
            # Szerokie: polskie zapytanie daje polską stronę, niemieckie - niemiecką.
            d = "insolvenz.de" if "Insolvenz" in q else "syndyk.pl"
            return [SearchHit(f"w{i}", f"https://{d}/x/{i}", "t", 0.9) for i in range(3)]

    ctx = notebook_context("badacz@firma.pl")
    ctx.llm, ctx.search = WieleJezykow(), SzukajkaJezykowa()
    wynik = szukaj_zrodel(ctx, {"topic": "aukcje sprzętu", "nazwa": "licytacje",
                                "zapisz": "tak", "jezyki": ["pl", "de"]})

    szerokie = [q for q, dom in ctx.search.wywolania if dom is None]
    # Kilka zapytań na język, nie jedno. Sprawdzone na żywym API: jedno hasło
    # zwraca w kółko te same portale, a inna kombinacja tych samych wymiarów
    # trafia gdzie indziej.
    check("kilka RÓŻNYCH zapytań szukających stron", len(szerokie) == 4, str(szerokie))
    check("żadne się nie powtarza", len(set(szerokie)) == len(szerokie), str(szerokie))
    check("oba języki użyte",
          any("Insolvenz" in q for q in szerokie) and any("syndyk" in q for q in szerokie),
          str(szerokie))
    check("polskie zapytanie znalazło polską stronę",
          "syndyk.pl" in zrodla.domeny("licytacje"), str(zrodla.domeny("licytacje")))
    # To jest sedno: bez wielojęzycznej PRÓBY niemiecka strona wypadłaby jako
    # "bezużyteczna", bo na polskie zapytanie nie zwraca nic.
    check("zagraniczna strona przetrwała próbę w swoim języku",
          "insolvenz.de" in zrodla.domeny("licytacje"), str(zrodla.domeny("licytacje")))
    proby_de = [q for q, dom in ctx.search.wywolania if dom == "insolvenz.de"]
    # Próba przechodzi najpierw sformułowania w jednym języku, potem następny
    # język - i przerywa przy pierwszym trafieniu. Oba wymiary są konieczne:
    # bez języków wypadają źródła zagraniczne, bez sformułowań wypadają dobre
    # strony, do których akurat nie pasowało jedno hasło.
    check("próba zaczyna od własnych słów użytkownika",
          proby_de[0] == "aukcje sprzętu", str(proby_de))
    check("potem wyczerpuje sformułowania w pierwszym języku",
          len([q for q in proby_de if "Insolvenz" not in q]) == 3, str(proby_de))
    check("i dopiero potem sięgnęła po drugi język",
          any("Insolvenz" in q for q in proby_de), str(proby_de))
    check("przerwała przy pierwszym trafieniu",
          len([q for q in proby_de if "Insolvenz" in q]) == 1, str(proby_de))
    check("raport podaje języki", "`pl`" in wynik["content"] and "`de`" in wynik["content"])
    check("meta liczy języki", wynik["meta"]["jezykow"] == 2, str(wynik["meta"]))

    # Drugie uruchomienie na ten sam temat: hub ma POWIEDZIEĆ, że już to zna,
    # a nie po cichu pominąć i wyglądać, jakby przeoczył oczywiste strony.
    ctx.search = SzukajkaJezykowa()
    wynik = szukaj_zrodel(ctx, {"topic": "aukcje sprzętu", "nazwa": "licytacje",
                                "zapisz": "tak", "jezyki": ["pl", "de"]})
    check("sprawdza pamięć przed próbą", wynik["meta"]["juz_w_katalogu"] == 2,
          str(wynik["meta"]))
    check("i mówi o tym w raporcie", "są już w katalogu" in wynik["content"])
    check("nie płaci za powtórną próbę znanych domen",
          all(dom is None for _, dom in ctx.search.wywolania),
          str(ctx.search.wywolania))
    zrodla.usun("licytacje")

    print("\n4f2. Wybór języków należy do użytkownika, nie do modelu")
    from core import jezyki as jez

    check("puste = wartości domyślne, nie brak szukania", jez.normalizuj([]) == ["pl", "en"],
          str(jez.normalizuj([])))
    # Pole formularza to dane od użytkownika - kod spoza listy ma wypaść.
    check("nieznany kod odrzucony", jez.normalizuj(["xx", "pl", "../etc"]) == ["pl"],
          str(jez.normalizuj(["xx", "pl", "../etc"])))
    check("duplikaty liczone raz", jez.normalizuj(["pl", "pl", "en"]) == ["pl", "en"])
    # Każdy język to osobne wyszukiwanie i osobna próba - koszt rośnie wprost.
    check("nadmiar przycięty do limitu",
          len(jez.normalizuj(["pl", "en", "de", "fr", "es", "it"])) == jez.MAKS)
    check("z ciągu z przecinkami też", jez.normalizuj("pl,de") == ["pl", "de"])

    for slug in ("researcher", "source-scout"):
        f = client.get(f"/apps/{slug}").text
        check(f"{slug}: pole wielokrotnego wyboru", 'name="jezyki" multiple' in f, f[:0])
        check(f"{slug}: wszystkie języki na liście",
              all(f'value="{k}"' in f for k in ("pl", "en", "de", "uk")))

    # Wiele wartości pod jedną nazwą - form.get() zwróciłby ostatnią.
    wielojez = client.post("/apps/researcher/run",
                           data={"topic": "test wielojęzyczny", "where": "web",
                                 "jezyki": ["pl", "de", "en"], "max_results": "3"})
    wait_for_job(client, wielojez.text)
    job_id = re.search(r'/jobs/([a-f0-9]+)', wielojez.text)
    from core.models import Job
    with session_scope() as db:
        zapisane = db.get(Job, job_id.group(1)).inputs.get("jezyki") if job_id else ""
    check("wszystkie zaznaczone języki dojechały do zadania", zapisane == "pl,de,en",
          repr(zapisane))

    print("\n4f3. Próba sprawdza TREŚĆ strony, nie szuka stron")
    # Ten podział wziął się z prawdziwego odrzucenia: zapytanie szukające
    # portali ("serwis ogłoszeń"), zawężone do jednej małej strony, nie
    # zwracało nic - i strona wypadała, choć miała dokładnie to, czego szukamy.
    zapytania_proby = []

    class RozrozniajacaSzukajka:
        name = "rozrozniajaca"

        def search(self, q, *, max_results=5, include_domains=None, **kw):
            if include_domains:
                zapytania_proby.append(q)
                # Jedno trafienie - kod ma to PRZEPUŚCIĆ do oceny modelu.
                return [SearchHit("wynik", f"https://{include_domains[0]}/a", "t", 0.9)]
            return [SearchHit("w", "https://mala-strona.pl/x", "t", 0.9)]

    ctx = notebook_context("badacz@firma.pl")
    ctx.llm, ctx.search = WieleJezykow(), RozrozniajacaSzukajka()
    szukaj_zrodel(ctx, {"topic": "aukcje", "nazwa": "proba-tresci", "zapisz": "tak"})
    check("próba użyła zapytania o TREŚĆ, nie o strony",
          all("Portal" not in q and "serwis" not in q for q in zapytania_proby),
          str(zapytania_proby))
    # Próg jednego trafienia: kod odrzuca tylko stronę, która nie ma NIC.
    # O tym, czy jeden wynik wystarczy, decyduje model - widzi ich liczbę.
    check("jedno trafienie idzie do oceny, nie odpada w kodzie",
          "mala-strona.pl" in zrodla.domeny("proba-tresci"),
          str(zrodla.domeny("proba-tresci")))
    zrodla.usun("proba-tresci")

    print("\n4f3b. Bramka przyjęcia wymaga wskazania konkretnego znaleziska")
    # Z prawdziwego przebiegu: model przyjmował domeny, o których sam pisał
    # "potencjalnie oferuje" i "nie specjalizuje się" - bo średnia pewność
    # mieści w sobie niepewność. Jeśli nie potrafi nazwać znaleziska
    # potwierdzającego temat, to znaczy, że go nie ma.
    class BezDowodu(UdawanyLLM):
        def structured(self, prompt, *, schema, system=None, **kw):
            if schema.__name__ == "PropozycjaPresetu":
                return zbuduj_propozycje({})(
                    zestaw=NowyZestaw(nazwa="bez-dowodu", etykieta="bez dowodu", opis="test bramki"),
                    zapytania=[Zapytanie(
                        jezyk="pl",
                        szukanie=["laptopy licytacja portal", "komputery aukcje serwis"],
                        proba=["laptopy komputery licytacja",
                               "sprzęt IT sprzedaż upadłość"])])
            # "przydatne" i średnia pewność, ale ani jednego konkretu
            return WerdyktZrodla(przydatne=True, pewnosc="medium", dowod="",
                                 powod="potencjalnie oferuje, nie jest to wyraźnie określone")

    class Zawsze:
        name = "zawsze"

        def search(self, q, *, max_results=5, include_domains=None, **kw):
            d = include_domains[0] if include_domains else "maszyny.pl"
            return [SearchHit("wiertnica XCMG", f"https://{d}/a", "maszyny", 0.9)]

    ctx = notebook_context("badacz@firma.pl")
    ctx.llm, ctx.search = BezDowodu(), Zawsze()
    wynik = szukaj_zrodel(ctx, {"topic": "aukcje sprzętu komputerowego",
                                "nazwa": "bez-dowodu", "zapisz": "tak"})
    check("'potencjalnie' bez dowodu nie przechodzi", "bez-dowodu" not in zrodla.presety(),
          str(list(zrodla.presety())))
    check("powód odrzucenia mówi o braku dowodu",
          "potwierdzającego temat" in wynik["content"], wynik["content"][:400])

    # Ten sam werdykt, ale ze wskazanym znaleziskiem - ma przejść.
    class ZDowodem(BezDowodu):
        def structured(self, prompt, *, schema, system=None, **kw):
            w = super().structured(prompt, schema=schema, system=system, **kw)
            if isinstance(w, WerdyktZrodla):
                return WerdyktZrodla(przydatne=True, pewnosc="medium",
                                     dowod="Licytacja 40 laptopów Dell z likwidacji",
                                     powod="konkretna oferta na temat")
            return w

    ctx.llm, ctx.search = ZDowodem(), Zawsze()
    wynik = szukaj_zrodel(ctx, {"topic": "aukcje sprzętu komputerowego",
                                "nazwa": "z-dowodem", "zapisz": "tak"})
    check("ten sam werdykt Z dowodem przechodzi", "z-dowodem" in zrodla.presety())
    check("dowód widać w raporcie", "Licytacja 40 laptopów" in wynik["content"])
    zrodla.usun("z-dowodem")

    print("\n4f3c. Kod poprawia to, czego prompt nie dopilnował")
    from apps.source_scout.app import _dopilnuj_zapytan

    class Nadgorliwy(UdawanyLLM):
        """Poproszony o polski oddaje cztery języki - tak zrobił prawdziwy model."""

        def structured(self, prompt, *, schema, system=None, **kw):
            if schema.__name__ == "PropozycjaPresetu":
                return zbuduj_propozycje({})(
                    zestaw=NowyZestaw(nazwa="nadmiar", etykieta="nadmiar", opis="test"),
                    zapytania=[Zapytanie(jezyk=j, szukanie=[f"{j} a", f"{j} b"],
                                         proba=[f"{j} p1", f"{j} p2"])
                               for j in ("pl", "en", "de", "fr")])
            return WerdyktZrodla(przydatne=True, pewnosc="high", dowod="t", powod="x")

    P = zbuduj_propozycje({})
    prop = Nadgorliwy().structured("x", schema=P)
    _dopilnuj_zapytan(prop, ["pl"], "aukcje sprzętu komputerowego")
    check("języki spoza wyboru odcięte", [z.jezyk for z in prop.zapytania] == ["pl"],
          str([z.jezyk for z in prop.zapytania]))
    # Model gubi przedmiot w co drugim zapytaniu, a próba bez przedmiotu
    # potwierdza, że strona sprzedaje cokolwiek - nie że sprzedaje TO.
    check("własne słowa użytkownika idą jako pierwsza próba",
          prop.zapytania[0].proba[0] == "aukcje sprzętu komputerowego",
          str(prop.zapytania[0].proba))
    check("propozycje modelu zostają za nią", "pl p1" in prop.zapytania[0].proba)

    prop2 = Nadgorliwy().structured("x", schema=P)
    _dopilnuj_zapytan(prop2, ["cs"], "temat")   # model nie trafił w żaden wybrany
    check("brak trafionego języka nie zostawia pustki", len(prop2.zapytania) >= 1)

    print("\n4f3d. Zestaw wybiera się z katalogu, nie wymyśla za każdym razem")
    # Z prawdziwego przebiegu: model przy każdym uruchomieniu wymyślał nazwę
    # od nowa - „likwidacje-firm", „likwidacje-sprzetu-komputerowego",
    # „sprzet-komputerowy-licytacje". Trzy zestawy po trzy domeny są gorsze
    # niż jeden z dziewięcioma, bo agent szuka w JEDNYM naraz.
    zrodla.dodaj("licytacje-it", etykieta="licytacje IT", opis="aukcje sprzętu IT",
                 domeny_=["stara.pl"], przez="test", powod="test")
    P = zbuduj_propozycje(zrodla.presety())
    dozwolone = (P.model_json_schema()["$defs"]["IstniejacyZestaw"]
                 ["properties"]["nazwa"]["enum"])
    check("istniejące zestawy są w TYPIE, nie w prośbie",
          "licytacje-it" in dozwolone and "hackernews" in dozwolone, str(dozwolone))
    check("wybór jest zwrotnicą, nie polem tekstowym",
          "discriminator" in P.model_json_schema()["properties"]["zestaw"])

    class DopiszDoIstniejacego(UdawanyLLM):
        def structured(self, prompt, *, schema, system=None, **kw):
            if schema.__name__ == "PropozycjaPresetu":
                Istniejacy = schema.model_fields["zestaw"].annotation.__args__[0]
                return schema(
                    zestaw=Istniejacy(nazwa="licytacje-it"),
                    zapytania=[Zapytanie(jezyk="pl", szukanie=["a serwis", "b portal"],
                                         proba=["p1", "p2"])])
            return WerdyktZrodla(przydatne=True, pewnosc="high", dowod="t", powod="x")

    class Cokolwiek:
        name = "cokolwiek"

        def search(self, q, *, max_results=5, include_domains=None, **kw):
            d = include_domains[0] if include_domains else "nowa.pl"
            return [SearchHit("t", f"https://{d}/a", "x", 0.9)]

    ctx = notebook_context("badacz@firma.pl")
    ctx.llm, ctx.search = DopiszDoIstniejacego(), Cokolwiek()
    wynik = szukaj_zrodel(ctx, {"topic": "aukcje sprzętu IT", "zapisz": "tak",
                                "jezyki": ["pl"]})
    check("nie powstał czwarty zestaw o podobnej nazwie",
          wynik["meta"]["preset"] == "licytacje-it", wynik["meta"]["preset"])
    check("domeny dopisane do istniejącego, nie zamiast",
          set(zrodla.domeny("licytacje-it")) >= {"stara.pl", "nowa.pl"},
          str(zrodla.domeny("licytacje-it")))
    # Etykieta z katalogu, nie kolejna parafraza modelu - inaczej ten sam
    # zestaw miałby dwie nazwy dla człowieka.
    check("etykieta wzięta z katalogu",
          zrodla.presety()["licytacje-it"]["etykieta"] == "licytacje IT",
          zrodla.presety()["licytacje-it"]["etykieta"])
    zrodla.usun("licytacje-it")

    print("\n4f3e. Raport mówi, CO się stało, a nie tylko że nic nie ma")
    # Z prawdziwego przebiegu: raport bez ani jednego kandydata, odrzuconego
    # i pominiętego, z komunikatem „opisz temat konkretniej". Trzy zupełnie
    # różne sytuacje wyglądały identycznie, a jedna z nich obwiniała
    # użytkownika za awarię API.
    class Padajaca:
        name = "padajaca"

        def search(self, q, *, max_results=5, include_domains=None, **kw):
            raise RuntimeError("503 Service Unavailable")

    ctx = notebook_context("badacz@firma.pl")
    ctx.llm, ctx.search = UdawanyLLM(), Padajaca()
    try:
        szukaj_zrodel(ctx, {"topic": "cokolwiek", "zapisz": "nie", "jezyki": ["pl"]})
        check("awaria wyszukiwarki to błąd zadania, nie pusty wynik", False, "(przeszło)")
    except RuntimeError as e:
        # Zadanie ma PAŚĆ - wtedy hub zwraca próbę na licznik i pokazuje powód.
        check("awaria wyszukiwarki to błąd zadania, nie pusty wynik",
              "nie odpowiedziała" in str(e), str(e))
        check("komunikat niesie prawdziwy powód", "503" in str(e), str(e))

    # Wyniki są, ale wszystkie odpadają na liście wykluczeń - to trzeci przypadek.
    class SameSmieci:
        name = "smieci"

        def search(self, q, *, max_results=5, include_domains=None, **kw):
            return [SearchHit("t", f"https://facebook.com/g/{i}", "x", 0.9)
                    for i in range(3)]

    ctx.llm, ctx.search = UdawanyLLM(), SameSmieci()
    wynik = szukaj_zrodel(ctx, {"topic": "cokolwiek", "zapisz": "nie", "jezyki": ["pl"]})
    check("odróżnia 'same śmieci' od 'nic nie ma'",
          "na liście wykluczeń" in wynik["content"], wynik["content"][:300])
    check("raport podaje liczby przebiegu", "## Przebieg" in wynik["content"])
    check("widać, ile domen odcięto", wynik["meta"]["przebieg_odcietych"] == 1,
          str(wynik["meta"]))
    check("i że trafienia BYŁY", wynik["meta"]["przebieg_trafien"] == 3, str(wynik["meta"]))

    print("\n4f4. Budżet zapytań ma twarde granice")
    from apps.source_scout.app import (MAKS_PROB_NA_KANDYDATA, MAKS_SZUKAN_NA_JEZYK,
                                       _proba)

    # Model potrafi zwrócić maksimum ze schematu. Bez limitów trzy języki po
    # pięć zapytań to piętnaście wyszukiwań szerokich i sześćdziesiąt prób.
    class Hojny(UdawanyLLM):
        def structured(self, prompt, *, schema, system=None, **kw):
            if schema.__name__ == "PropozycjaPresetu":
                return zbuduj_propozycje({})(
                    zestaw=NowyZestaw(nazwa="budzet", etykieta="budżet", opis="test limitów"),
                    zapytania=[Zapytanie(jezyk=j,
                                         szukanie=[f"{j} szukanie {i}" for i in range(5)],
                                         proba=[f"{j} proba {i}" for i in range(4)])
                               for j in ("pl", "en", "de")])
            return WerdyktZrodla(przydatne=True, pewnosc="high", dowod="tytuł", powod="ok")

    class Licznik:
        name = "licznik"

        def __init__(self):
            self.szerokie, self.proby = [], []

        def search(self, q, *, max_results=5, include_domains=None, **kw):
            if include_domains:
                self.proby.append(q)
                return []          # nic nie znajduje - próba wyczerpie budżet
            self.szerokie.append(q)
            return [SearchHit("w", "https://kandydat.pl/x", "t", 0.9)]

    ctx = notebook_context("badacz@firma.pl")
    ctx.llm, ctx.search = Hojny(), Licznik()
    szukaj_zrodel(ctx, {"topic": "cokolwiek", "nazwa": "budzet", "zapisz": "nie",
                        "jezyki": ["pl", "en", "de"]})
    check("szukanie przycięte do limitu na język",
          len(ctx.search.szerokie) == 3 * MAKS_SZUKAN_NA_JEZYK,
          f"{len(ctx.search.szerokie)} zamiast {3 * MAKS_SZUKAN_NA_JEZYK}")
    # Bez tego limitu jeden beznadziejny kandydat zjadałby dwanaście wywołań.
    check("próby jednego kandydata przycięte",
          len(ctx.search.proby) == MAKS_PROB_NA_KANDYDATA,
          f"{len(ctx.search.proby)} zamiast {MAKS_PROB_NA_KANDYDATA}")

    print("\n4g. Ręczne dodawanie źródeł jest tylko dla administratora")
    obcy2 = TestClient(app)
    obcy2.post("/login", data={"email": "nieadmin@firma.pl"}, follow_redirects=True)
    check("zwykły użytkownik nie dopisze",
          obcy2.post("/admin/zrodla/dodaj",
                     data={"nazwa": "hack", "domeny": "zle.pl"}).status_code == 403)
    check("zwykły użytkownik nie usunie",
          obcy2.post("/admin/zrodla/usun", data={"nazwa": "academic"}).status_code == 403)
    check("katalog nietknięty", "hack" not in zrodla.presety())

    print("\n5. Wynik idzie dalej, do copywritera")
    # produces: "text", a copywriter deklaruje accepts: ["transcript", "text"] -
    # hub ma sam skojarzyć te dwie apki, bez zmiany w żadnej z nich.
    check("hub podpowiada copywritera", "copywriter" in r.text.lower())

    print("\n6. Ślepy zaułek: brak wyników to uczciwa odpowiedź, nie zmyślanie")
    ctx = notebook_context("badacz@firma.pl")

    class PustaWyszukiwarka:
        name = "pusta"

        def search(self, *a, **kw):
            return []

    ctx.search = PustaWyszukiwarka()
    wynik = badaj(ctx, {"topic": "Pogoda w Narnii", "where": "web"})
    check("nie udaje, że coś znalazł", "nie znalazłem" in wynik["content"])
    check("liczba źródeł to zero", wynik["meta"]["zrodel"] == 0)
    check("pewność opisana jako brak", wynik["meta"]["pewnosc"] == "brak")

    print("\n7. Dane z formularza są traktowane jak dane od użytkownika")
    ctx = notebook_context("badacz@firma.pl")
    wynik = badaj(ctx, {"topic": "cokolwiek", "where": "../../etc/passwd"})
    check("nieznane źródło schodzi na auto", wynik["meta"]["gdzie"] == "auto",
          wynik["meta"]["gdzie"])
    wynik = badaj(ctx, {"topic": "cokolwiek", "where": "web", "max_results": "999"})
    check("liczba źródeł przycięta do limitu", wynik["meta"]["zrodel"] <= 5,
          str(wynik["meta"]["zrodel"]))
    wynik = badaj(ctx, {"topic": "cokolwiek", "where": "web", "max_results": "nie-liczba"})
    check("nieliczbowa wartość nie wywala zadania", wynik["meta"]["zrodel"] >= 1)

    try:
        badaj(ctx, {"topic": "   ", "where": "auto"})
        check("pusty temat to czytelny błąd", False, "(nie rzuciło wyjątku)")
    except ValueError as e:
        check("pusty temat to czytelny błąd", "temat" in str(e).lower(), str(e))

    print("\n8. Cytowanie nie może wskazać źródła, którego nie ma")
    # Model podaje numer źródła, a nie adres. Numer spoza zakresu to jedyny
    # sposób, w jaki mógłby wskazać na coś nieistniejącego - i ma wypaść.
    from apps.researcher.app import _raport
    from apps.researcher.schema import (CitedSource, ResearchAnswer, WebSearchTool,
                                        zbuduj_plan)
    from core.providers.search import SearchHit

    hits = [SearchHit(title="Jedyne źródło", url="https://example.com/1",
                      content="treść", score=0.9)]
    odp = ResearchAnswer(
        summary="Coś tam [1] i coś jeszcze [7].",
        key_findings=["fakt [1]"],
        cited=[CitedSource(id=1, relevance="w temacie"),
               CitedSource(id=7, relevance="źródło, którego nie ma")],
        confidence="medium",
        limitations=None,
    )
    Plan = zbuduj_plan(zbuduj_domain_search({"hackernews": {"opis": "opinie"}}))
    plan = Plan(thought_process="test", tool=WebSearchTool(query="test", max_results=1))
    raport = _raport("temat", plan, hits, odp)
    check("prawdziwe cytowanie zostaje", "https://example.com/1" in raport)
    check("cytowanie spoza zakresu wypada", "[7] **" not in raport)

    print("\n" + "-" * 48)
    print(f"Zaliczone: {ok}   Błędy: {fail}\n")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
