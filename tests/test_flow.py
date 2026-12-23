"""Test całego przepływu. Uruchom: python test_flow.py

Sprawdza to, co najłatwiej zepsuć: limity, izolację użytkowników
i przekazanie artefaktu z jednej apki do drugiej.
"""
from __future__ import annotations

import io
import os
import sys
import tempfile
import time

# Uruchamiane jako zwykły skrypt (python tests/test_x.py), więc katalog projektu
# trzeba dołożyć do ścieżki samemu - inaczej "from main import app" nie zadziała.
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

os.environ["HUB_SKIP_ENV_FILE"] = "1"   # suita nie czyta Twojego .env
os.environ.setdefault("HUB_PROFILE", "demo")
os.environ.setdefault("HUB_DATA_DIR", tempfile.mkdtemp(prefix="hub-test-"))
os.environ.setdefault("HUB_DEV_LOGIN", "1")
os.environ.setdefault("HUB_DEFAULT_QUOTA", "2")
os.environ.setdefault("HUB_ADMIN_EMAILS", "")

from fastapi.testclient import TestClient  # noqa: E402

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


def wait_for_job(client: TestClient, html: str, tries: int = 40) -> str:
    """Zadanie leci w tle - odpytujemy tak, jak robi to HTMX w przeglądarce."""
    import re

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


def main() -> int:
    client = TestClient(app)

    print("\n1. Logowanie i dashboard")
    # Anonim NIE jest już odsyłany do logowania ze strony głównej - widzi
    # witrynę z katalogiem narzędzi. Do logowania prowadzi dopiero kliknięcie
    # narzędzia (sprawdzone w tests/test_auth.py, sekcja 13).
    r = client.get("/", follow_redirects=False)
    check("anonim widzi witrynę, nie formularz logowania",
          r.status_code == 200 and "service-card" in r.text, f"({r.status_code})")
    r = client.get("/apps/yt-seo", headers={"accept": "text/html"}, follow_redirects=False)
    check("dopiero narzędzie prowadzi na logowanie",
          r.status_code == 302 and "/login" in r.headers.get("location", ""),
          f"({r.status_code})")

    # Sam formularz logowania też trzeba pobrać: test_auth sprawdza tylko wariant
    # z wyłączonym trybem dev, gdzie trasa kończy się przed wyrenderowaniem
    # szablonu - i przez to nie zauważył zepsutego widoku.
    r = client.get("/login")
    check("formularz logowania się renderuje", r.status_code == 200, f"({r.status_code})")

    client.post("/login", data={"email": "anna@firma.pl"}, follow_redirects=True)
    r = client.get("/")
    check("dashboard się renderuje", r.status_code == 200)
    check("widać transkryptor", "Transkryptor" in r.text)
    check("widać copywriter", "Copywriter" in r.text)
    check("widać stan limitu", "2 z 2 pozostało" in r.text, f"({r.status_code})")

    print("\n2. Uruchomienie transkryptora (upload pliku)")
    audio = io.BytesIO(b"RIFF....fake audio bytes for the test....")
    r = client.post(
        "/apps/transcriber/run",
        files={"file": ("rozmowa.mp3", audio, "audio/mpeg")},
        data={"language": "pl"},
    )
    check("zadanie przyjęte", r.status_code == 200, f"({r.status_code})")
    html = wait_for_job(client, r.text)
    check("zadanie zakończone sukcesem", "Nie udało się" not in html, html[:200])
    check("jest wynik transkrypcji", "atrapa transkrypcji" in html)
    check("pojawił się przycisk przekazania", "Wyślij do: Copywriter" in html)

    import re

    m = re.search(r"/artifacts/([a-f0-9]+)", html)
    check("powstał artefakt", m is not None)
    if not m:
        return 1
    art_id = m.group(1)

    print("\n3. Limit zszedł o jeden")
    r = client.get("/")
    check("licznik to teraz 1 z 2", "1 z 2 pozostało" in r.text)

    print("\n4. Przekazanie artefaktu do copywritera")
    r = client.get(f"/apps/copywriter?from_artifact={art_id}")
    check("formularz się otwiera", r.status_code == 200)
    check("wskazany materiał wejściowy", "z apki" in r.text and "Materiał" not in r.text)
    check(
        "treść transkryptu wstawiona w pole",
        "atrapa transkrypcji" in r.text,
        "prefill nie zadziałał",
    )

    r = client.post(
        "/apps/copywriter/run",
        data={
            "source_text": "Tekst z transkrypcji do przerobienia.",
            "format": "post",
            "tone": "rzeczowy",
            "parent_id": art_id,
        },
    )
    html = wait_for_job(client, r.text)
    check("copywriter zwrócił wynik", "atrapa LLM" in html, html[:200])

    m2 = re.search(r"/artifacts/([a-f0-9]+)", html)
    if m2:
        r = client.get(f"/artifacts/{m2.group(1)}")
        check("widoczna linia pochodzenia (powstało z)", "powstało z" in r.text)

    print("\n5. Wyczerpanie limitu")
    r = client.post(
        "/apps/copywriter/run", data={"source_text": "x", "format": "summary"}
    )
    wait_for_job(client, r.text)
    r = client.post(
        "/apps/copywriter/run", data={"source_text": "x", "format": "summary"}
    )
    check(
        "trzecie uruchomienie zablokowane",
        r.status_code == 403 and "Limit wyczerpany" in r.text,
        f"({r.status_code})",
    )

    print("\n6. Izolacja użytkowników")
    other = TestClient(app)
    other.post("/login", data={"email": "bogdan@inna.pl"}, follow_redirects=True)
    r = other.get(f"/artifacts/{art_id}")
    check("cudzy artefakt niedostępny", r.status_code == 404, f"({r.status_code})")

    print("\n7. Brak uprawnienia = apka nie istnieje")
    from core.auth import get_or_create_user
    from core.db import session_scope
    from core.quota import revoke

    with session_scope() as db:
        u = get_or_create_user(db, "bogdan@inna.pl")
        revoke(db, u, "transcriber")
    r = other.get("/")
    check("apka zniknęła z dashboardu", "Transkryptor" not in r.text)
    r = other.get("/apps/transcriber")
    check("bezpośredni URL zablokowany", "Brak dostępu" in r.text, f"({r.status_code})")

    r = other.post(
        "/apps/transcriber/run",
        files={"file": ("x.mp3", io.BytesIO(b"abc"), "audio/mpeg")},
    )
    check("uruchomienie z URL-a zablokowane", r.status_code == 403, f"({r.status_code})")

    print("\n8. Linki do usług zewnętrznych (visible: admin)")
    r = client.get("/")
    check("zwykły user nie widzi n8n", "n8n.example.com" not in r.text)

    from core.links import ServiceLink, links_for

    class FakeAdmin:
        is_admin = True

    class FakeUser:
        is_admin = False

    check("admin widzi linki", len(links_for(FakeAdmin())) > 0)
    check("zwykły user nie widzi linków", len(links_for(FakeUser())) == 0)
    check(
        "link oznaczony 'all' jest widoczny dla każdego",
        ServiceLink(name="x", url="u", visible="all").visible_to(FakeUser()),
    )

    print("\n9. Apka sesyjna: rozmowa zamiast formularza")
    # Warstwa sesji jest sprawdzana na apce POMOCNICZEJ wstrzykniętej do
    # rejestru, nie na prawdziwej: testujemy trasy i granice, a nie to,
    # co akurat mówi jakiś agent.
    from core.quota import grant
    from core.registry import AppSpec, _apps

    rozmowy: dict[str, int] = {"start": 0, "krok": 0, "koniec": 0}

    def _start(ctx, config):
        rozmowy["start"] += 1
        return {"state": {"branza": config.get("branza", "?")}, "message": "Czym się zajmujesz?"}

    def _step(ctx, state, wejscie):
        rozmowy["krok"] += 1
        if wejscie == "koniec":
            return {"state": state, "message": "Mam komplet.", "done": True}
        if wejscie == "wywal":
            raise RuntimeError("Model odmówił współpracy.")
        return {"state": {**state, "ostatnie": wejscie}, "message": f"Słyszę: {wejscie}"}

    def _finish(ctx, state):
        rozmowy["koniec"] += 1
        return {"type": "text", "title": "Wynik rozmowy", "content": str(state.get("ostatnie", ""))}

    _apps["probna-sesja"] = AppSpec(
        slug="probna-sesja", name="Próbna sesja", description="do testów",
        kind="session", cost=1, icon="💬", tag="llm", timeout=0, inputs=[],
        accepts=[], produces="text", uses="llm", module=None,
        start=_start, step=_step, finish=_finish,
    )
    with session_scope() as db:
        grant(db, get_or_create_user(db, "anna@firma.pl"), "probna-sesja", quota=2)

    r = client.post("/apps/probna-sesja/sesja", data={"branza": "dywany"},
                    follow_redirects=False)
    check("start sesji przekierowuje na rozmowę", r.status_code == 303, f"({r.status_code})")
    sesja_url = r.headers.get("location", "")
    check("agent odezwał się pierwszy", rozmowy["start"] == 1)

    r = client.get(sesja_url)
    check("rozmowa się otwiera", r.status_code == 200 and "Czym się zajmujesz?" in r.text)

    sid = sesja_url.rsplit("/", 1)[-1]
    r = client.post(f"/sesje/{sid}/krok", data={"wejscie": "pranie dywanów"})
    check("tura wraca z odpowiedzią agenta", "Słyszę: pranie dywanów" in r.text, r.text[:80])
    check("wypowiedź użytkownika zostaje w rozmowie", "pranie dywanów" in r.text)

    # Błąd jednej tury nie może zamknąć rozmowy ani skasować tego, co padło.
    r = client.post(f"/sesje/{sid}/krok", data={"wejscie": "wywal"})
    check("błąd tury pokazany po ludzku", "Model odmówił współpracy." in r.text, r.text[:90])
    check("rozmowa nadal otwarta po błędzie", 'data-sesja="active"' in r.text)

    r = client.post(f"/sesje/{sid}/krok", data={"wejscie": "koniec"})
    check("agent może zamknąć rozmowę sam", rozmowy["koniec"] == 1)
    check("zamknięta rozmowa to nie 'active'", 'data-sesja="finished"' in r.text)
    check("wynik jest artefaktem", "Wynik rozmowy" in r.text, r.text[-200:])

    r = client.post(f"/sesje/{sid}/krok", data={"wejscie": "jeszcze coś"})
    check("do zamkniętej rozmowy nie da się dopisać",
          rozmowy["krok"] == 3 and "już zamknięta" in r.text, str(rozmowy))

    # Limit rozliczany PER SESJA: druga rozmowa schodzi z tego samego licznika.
    client.post("/apps/probna-sesja/sesja", data={}, follow_redirects=False)
    r = client.post("/apps/probna-sesja/sesja", data={}, follow_redirects=False)
    check("trzecia sesja odbita limitem", r.status_code == 403, f"({r.status_code})")

    # Cudza rozmowa jest cudza - ta sama zasada co przy artefaktach.
    r = other.get(sesja_url)
    check("obcy nie widzi cudzej rozmowy", r.status_code == 404, f"({r.status_code})")
    r = other.post(f"/sesje/{sid}/krok", data={"wejscie": "podsłuch"})
    check("obcy nie dopisze się do cudzej rozmowy", r.status_code == 404, f"({r.status_code})")

    print(f"\n{'-' * 46}\nZaliczone: {ok}   Błędy: {fail}\n")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
