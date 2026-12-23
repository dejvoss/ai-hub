"""Testy obsługi długich zadań. Uruchom: python test_jobs.py

Sprawdza to, co Gradio robiło automatycznie, a tutaj musi być napisane:
postęp, strumieniowanie, limit czasu, zachowanie po restarcie.
"""
from __future__ import annotations

import logging
import os
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone

# Uruchamiane jako zwykły skrypt (python tests/test_x.py), więc katalog projektu
# trzeba dołożyć do ścieżki samemu - inaczej "from main import app" nie zadziała.
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

os.environ["HUB_SKIP_ENV_FILE"] = "1"   # suita nie czyta Twojego .env
os.environ.setdefault("HUB_PROFILE", "demo")
os.environ.setdefault("HUB_DATA_DIR", tempfile.mkdtemp(prefix="hub-jobs-"))
os.environ.setdefault("HUB_DEV_LOGIN", "1")
os.environ.setdefault("HUB_DEFAULT_QUOTA", "10")
os.environ.setdefault("HUB_ADMIN_EMAILS", "")

from fastapi.testclient import TestClient  # noqa: E402

from core.auth import get_or_create_user  # noqa: E402
from core.db import session_scope  # noqa: E402
from core.models import Job  # noqa: E402
from core.quota import get_entitlement  # noqa: E402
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


def main() -> int:
    client = TestClient(app)
    client.post("/login", data={"email": "anna@firma.pl"}, follow_redirects=True)

    print("\n1. Postęp i strumieniowanie w trakcie zadania")
    r = client.post(
        "/apps/copywriter/run",
        data={"source_text": "Materiał do przerobienia na post.", "format": "post"},
    )
    import re

    m = re.search(r'hx-get="/jobs/([a-f0-9]+)"', r.text)
    check("zadanie trafiło do kolejki", m is not None)
    if not m:
        return 1
    job_id = m.group(1)

    saw_partial = False
    saw_progress = False
    final = ""
    for _ in range(60):
        rr = client.get(f"/jobs/{job_id}")
        if "atrapa LLM" in rr.text and 'data-job="w-toku"' in rr.text:
            saw_partial = True          # tekst widoczny, zanim zadanie się skończy
        if re.search(r'class="fill" style="width: [1-9]', rr.text):
            saw_progress = True
        if 'data-job="w-toku"' not in rr.text:
            final = rr.text
            break
        time.sleep(0.1)

    check("pasek postępu się pojawił", saw_progress)
    check("częściowy tekst widoczny przed końcem", saw_partial)
    check("zadanie się zakończyło", 'data-job="w-toku"' not in final and final != "")
    check("widać czas wykonania", re.search(r">\d+s<", final) is not None)

    print("\n2. Zadanie przerwane restartem jest sprzątane")
    with session_scope() as db:
        user = get_or_create_user(db, "anna@firma.pl")
        before = get_entitlement(db, user, "copywriter").quota_used
        zombie = Job(
            user_id=user.id,
            app_slug="copywriter",
            status="running",
            created_at=datetime.now(timezone.utc) - timedelta(minutes=5),
        )
        db.add(zombie)
        db.commit()
        zombie_id = zombie.id

    from core.jobs import recover_stale_jobs

    recovered = recover_stale_jobs()
    check("zadanie-zombie wykryte", recovered >= 1, f"({recovered})")

    with session_scope() as db:
        z = db.get(Job, zombie_id)
        check("oznaczone jako nieudane", z.status == "error", f"({z.status})")
        check("komunikat mówi o restarcie", "restart" in (z.error or "").lower())
        user = get_or_create_user(db, "anna@firma.pl")
        after = get_entitlement(db, user, "copywriter").quota_used
        check("próba wróciła na licznik", after == before - 1, f"({before} -> {after})")

    print("\n3. Zadanie po terminie jest zamykane")
    with session_scope() as db:
        user = get_or_create_user(db, "anna@firma.pl")
        # licznik musi być powyżej zera, żeby zwrot był w ogóle widoczny
        ent = get_entitlement(db, user, "copywriter")
        ent.quota_used = 3
        db.commit()
        before = ent.quota_used
        stuck = Job(
            user_id=user.id,
            app_slug="copywriter",
            status="running",
            created_at=datetime.now(timezone.utc) - timedelta(hours=3),
            started_at=datetime.now(timezone.utc) - timedelta(hours=3),
        )
        db.add(stuck)
        db.commit()
        stuck_id = stuck.id

    from core.jobs import timeout_watchdog

    closed = timeout_watchdog()
    check("zadanie po terminie wykryte", closed >= 1, f"({closed})")

    with session_scope() as db:
        s = db.get(Job, stuck_id)
        check("oznaczone jako nieudane", s.status == "error", f"({s.status})")
        check("komunikat mówi o limicie czasu", "limit czasu" in (s.error or "").lower())
        user = get_or_create_user(db, "anna@firma.pl")
        after = get_entitlement(db, user, "copywriter").quota_used
        check("próba wróciła na licznik", after == before - 1, f"({before} -> {after})")

    print("\n4. Limit czasu z manifestu apki")
    from core.registry import get_app

    check("transkryptor ma własny limit", get_app("transcriber").timeout == 1800)
    check("copywriter używa domyślnego", get_app("copywriter").timeout == 0)

    print("\n5. Czytelne komunikaty zamiast surowych wyjątków")
    from core.jobs import _friendly_error

    class ConnectError(Exception):
        pass

    msg = _friendly_error(ConnectError("[Errno 111] Connection refused"))
    check("brak Ollamy tłumaczony po ludzku", "Ollama" in msg, msg)

    # httpx dokłada do wyjątku żądanie, które padło. Bez tego komunikat
    # obwiniał Ollamę także wtedy, gdy nie dowiozła wyszukiwarka albo API
    # obrazów - a na profilu `local` chodzą po sieci wszystkie trzy.
    import httpx

    padlo = httpx.ConnectError("timed out")
    padlo.request = httpx.Request("POST", "https://api.tavily.com/search")
    msg = _friendly_error(padlo)
    check("nie obwinia Ollamy o cudzy błąd", "Ollama" not in msg, msg)
    check("nazywa usługę, która nie odpowiedziała", "api.tavily.com" in msg, msg)

    padlo = httpx.ConnectError("timed out")
    padlo.request = httpx.Request("POST", "http://host.docker.internal:11434/api/chat")
    msg = _friendly_error(padlo)
    check("przy Ollamie podaje adres", "host.docker.internal:11434" in msg, msg)
    # To jest dokładnie ta podpowiedź, której zabrakło przy pierwszym
    # uruchomieniu w kontenerze: Ollama związana z 127.0.0.1 jest dla niego
    # niewidoczna, choć na hoście działa bez zarzutu.
    check("podpowiada, czemu kontener jej nie widzi", "0.0.0.0" in msg, msg)
    # wyjątek rzucony celowo przez apkę: sama treść, bez nazwy klasy
    msg = _friendly_error(ValueError("Podaj transkrypt."))
    check("celowy błąd apki bez nazwy klasy", msg == "Podaj transkrypt.", msg)
    # nieoczekiwany typ: nazwa klasy zostaje, bo to jedyna wskazówka
    msg = _friendly_error(KeyError("brak_pola"))
    check("nieoczekiwany wyjątek zachowuje typ", "KeyError" in msg, msg)

    msg = _friendly_error(Exception("401 invalid_api_key"))
    # Komunikat NIE nazywa konkretnej zmiennej: ten sam tekst dostaje apka
    # licząca przez LLM, przez ASR i przez obrazy, a każda może czytać inny
    # klucz. Zamiast zgadywać, wskazujemy, gdzie sprawdzić który.
    check("zły klucz API tłumaczony po ludzku", "odrzucony" in msg and "api_key_env" in msg, msg)

    print("\n6. ctx.progress działa też w notebooku (bez zadania)")
    from core.context import notebook_context

    ctx = notebook_context("nb@local")
    try:
        ctx.progress(0.5, "połowa")
        ctx.emit("kawałek")
        check("nie wywala się bez zadania", True)
    except Exception as e:
        check("nie wywala się bez zadania", False, str(e))

    print("\n7. Traceback trafia do bufora logów, nie tylko na konsolę")
    # Użytkownik dostaje jedno zdanie po polsku - i tak ma być. Ale ktoś musi
    # móc zobaczyć, CO dokładnie padło, bez wchodzenia na serwer po
    # `docker compose logs`. To jest właśnie ta różnica.
    from core.logs import bufor, zamaz

    b = bufor()
    b.wyczysc()

    r = client.post("/apps/researcher/run", data={"topic": "   ", "where": "auto"})
    m = re.search(r'hx-get="/jobs/([a-f0-9]+)"', r.text)
    if m:
        for _ in range(40):
            rr = client.get(f"/jobs/{m.group(1)}")
            if 'data-job="w-toku"' not in rr.text:
                break
            time.sleep(0.1)
        check("użytkownik widzi zdanie po polsku", "Podaj temat" in rr.text, rr.text[:200])
        check("użytkownik NIE widzi tracebacku", "Traceback" not in rr.text)

    bledy = b.wpisy(poziom="ERROR")
    check("awaria trafiła do bufora", len(bledy) >= 1, str(len(bledy)))
    check("z pełnym tracebackiem",
          any("ValueError" in w["traceback"] for w in bledy),
          str([w["traceback"][:60] for w in bledy]))

    # Filtry: przy diagnozie szuka się po adresie albo po nazwie usługi.
    logging.getLogger("hub").info("HTTP Request: POST http://host.docker.internal:11434/api/chat")
    check("filtr po treści działa", len(b.wpisy(szukaj="11434")) == 1)
    check("filtr po poziomie odcina INFO",
          all(w["poziom"] != "INFO" for w in b.wpisy(poziom="WARNING")))

    # Klucz w adresie to nie nasz wzorzec, ale wystarczy jedna cudza biblioteka.
    # Log ogląda człowiek w przeglądarce - sekret nie ma prawa tam dojechać.
    check("sekret z adresu jest zamazany",
          "tvly-tajne123" not in zamaz("GET https://x/?tavilyApiKey=tvly-tajne123"))
    check("nagłówek Bearer jest zamazany",
          "sk-tajne456" not in zamaz("Authorization: Bearer sk-tajne456"))

    # Bufor jest ograniczony: log nie może rosnąć w nieskończoność w pamięci.
    from core.logs import BuforLogow

    maly = BuforLogow(pojemnosc=3)
    for i in range(10):
        maly.emit(logging.LogRecord("t", logging.INFO, "f", 1, f"wpis {i}", None, None))
    check("bufor nie rośnie bez końca", len(maly.wpisy()) == 3, str(len(maly.wpisy())))
    check("zostają najnowsze", "wpis 9" in maly.wpisy()[0]["tresc"], maly.wpisy()[0]["tresc"])

    import core.jobs as jobs

    print("\n10b. Watchdog jest PODPIĘTY, nie tylko napisany")
    # Przez długi czas funkcja istniała, a `main.py` wołał przy starcie tylko
    # `recover_stale_jobs()`. Zadanie z zawieszonym wątkiem zostawało wtedy
    # w stanie `running` na zawsze i zabierało jednego z workerów.
    import threading as _threading

    watki = [t.name for t in _threading.enumerate()]
    check("wątek utrzymania chodzi", "hub-utrzymanie" in watki, str(watki))
    check("watchdog ma swój odstęp", 0 < jobs.WATCHDOG_S <= 300, str(jobs.WATCHDOG_S))

    # Drugi przebieg nie może oddać próby po raz drugi: po zamknięciu zadanie
    # nie jest już `running`, więc watchdog go nie widzi.
    with session_scope() as db:
        user = get_or_create_user(db, "anna@firma.pl")
        przed = get_entitlement(db, user, "copywriter").quota_used
        spozniony = Job(
            user_id=user.id,
            app_slug="copywriter",
            status="running",
            created_at=datetime.now(timezone.utc) - timedelta(hours=3),
            started_at=datetime.now(timezone.utc) - timedelta(hours=3),
        )
        db.add(spozniony)
        db.commit()

    pierwszy = jobs.timeout_watchdog()
    drugi = jobs.timeout_watchdog()
    check("przeterminowane zadanie zostaje zamknięte", pierwszy >= 1, f"({pierwszy})")
    check("drugi przebieg nie rusza go ponownie", drugi == 0, f"({drugi})")

    print("\n11. Licznik czasu nie cofa się przy starcie z kolejki")
    # Liczony od `started_at`, wracał do zera w chwili, gdy zadanie ruszało
    # z kolejki. Przy dwóch workerach i długiej transkrypcji czekanie trwa
    # minuty, więc z ekranu wyglądało to jak „doszło do 190 sekund i zaczyna
    # od nowa" - a użytkownik czytał to jako zapętlenie i wysyłał plik znowu.
    import re as _re

    with session_scope() as db:
        user = get_or_create_user(db, "anna@firma.pl")
        czekacz = Job(
            user_id=user.id,
            app_slug="copywriter",
            status="running",
            created_at=datetime.now(timezone.utc) - timedelta(seconds=200),
            started_at=datetime.now(timezone.utc) - timedelta(seconds=3),
        )
        db.add(czekacz)
        db.commit()
        czekacz_id = czekacz.id

    widok = client.get(f"/jobs/{czekacz_id}").text
    sekundy = [int(x) for x in _re.findall(r">(\d+)s<", widok)]
    check("licznik mierzy od utworzenia, nie od startu",
          any(x >= 195 for x in sekundy), f"(pokazane: {sekundy})")

    print(f"\n{'-' * 48}\nZaliczone: {ok}   Błędy: {fail}\n")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
