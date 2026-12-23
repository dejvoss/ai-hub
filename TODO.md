# TODO

Stan na 16.09.2026. Podzielone na to, co wymaga **Ciebie** (hasło, panel,
decyzja), i na to, co czeka na klawiaturę.

---

## A. Tylko Ty możesz to zrobić

### A1 - A3 - done 

### A4. Wdrożenie na serwer (gdy zdecydujesz, że czas)

Po kolei, bo każdy krok zależy od poprzedniego:

1. Aplikacja w Cloudflare Zero Trust → skopiuj **AUD Tag**.
2. Na serwerze: `sudo mkdir -p /opt/ai-hub && sudo chown $USER /opt/ai-hub`
   (`deploy.sh` przeszedł wszystko poza tym — nie ma tam sudo bez hasła).
3. `.env` na serwerze: `HUB_CF_TEAM_DOMAIN`, `HUB_CF_AUD`, klucze API.
4. `./scripts/deploy.sh`
5. **Sprawdź, czy origin NIE odpowiada z zewnątrz poza tunelem.**

### A5. Gitea Actions — runner

Workflow jest napisany, ale nie ma zarejestrowanego runnera, więc nigdy się
nie wykonał. Runner nie może stać na serwerze docelowym (nie widzi Gitei —
brak Tailscale). Do zrobienia, gdy CI zacznie być potrzebne.

---

## B. Decyzje — podjęte 22.09

- **`timeout_watchdog()` — PODPIĘTY.** Tyka w `_petla_utrzymania()` co 60 s,
  tam gdzie i tak bije znak życia. Przy okazji wyszło, że watchdog i `_run`
  oddawały próbę DWA RAZY przy zadaniu, które przekroczyło limit i dodatkowo
  padło — `_run` sprawdza teraz stan wiersza, zanim cokolwiek zwróci.
- **`HUB_WORKERS`: 2 → 4.** Uwaga, czego to NIE daje: transkrypcje i tak nie
  policzą się równolegle, bo wszystkie wątki dzielą jeden `WhisperModel`
  (provider jest cache'owany), a ctranslate2 szereguje wywołania u siebie przy
  `num_workers=1`. Zysk jest inny i realny: lekkie zadanie (copywriter, SEO,
  profil firmy) mija transkrypcję trwającą kwadrans, zamiast czekać za nią.
  Gdybyś chciał prawdziwej równoległości transkrypcji — `num_workers` w
  `WhisperModel`, ale to kopia wag na karcie za każdy worker.
- **Modele lokalne + leaderboard** — patrz `LEADERBOARD.md` (pierwszy przebieg
  zmierzony na 4 modelach, które już masz na dysku).

---

## C. Plan budowy — C1–C4 ZROBIONE (22.09)

- **C1. Warstwa sesji w `core`** ✅ `core/routes/sessions.py`, widok `sesja.html`:
  start z formularza, tury przez HTMX, limit per sesja pobierany PO udanym
  starcie, filtr po `user_id`, sufit `HUB_MAX_TUR`. Odblokowuje też trenera NVC.
- **C2. Oś użytkownika w pamięci** ✅ `Katalog("komiks", uzytkownik=id)` →
  `pamiec/komiks/<id>.yaml`. Bez argumentu wszystko po staremu.
- **C3. `aspect_ratio` per wywołanie** ✅ w `ctx.images.generate()`, honoruje to
  także atrapa (inaczej demo kłamałoby o układzie).
- **C4. Komiks — trzy apki** ✅ `comics_script` (sesja: wywiad → bohater →
  formuła → odcinki, pamięć per osoba), `comics_director` (prompty jako osobny
  artefakt), `comics_maker` (kadr po kadrze, dymki Pillow, ZIP: PNG-i + PDF).
  Przy okazji rysowanie tekstu przeniosło się do `core/obrazy.py` — drugie
  realne użycie, zgodnie z zasadą.

**Czego nie sprawdzono na żywo:** cały potok chodził na atrapach (profil `demo`).
Przy pierwszym uruchomieniu na `local`/`cloud` zobacz, czy model trzyma się
schematów — `Odcinek` z zagnieżdżonym dialogiem jest trudniejszy niż `SeoResult`.

### C5. Reklamy ✅ ZROBIONE (22.09)

`ad_concepts` (koncepty: nagłówek, tekst, CTA, brief wizualny po angielsku)
→ `product_ads` (tło od modelu ze zdjęcia produktu, napisy od programu,
ZIP z kreacjami **i tłami bez napisów** — poprawka nagłówka kosztuje zero).

Przy okazji osiem pól profilu firmy przeniosło się do `core/profil_firmy.py`:
czytają je teraz trzy apki, więc kopia w każdej byłaby błędem.

### C6. Poza potokiem, gdy będzie czas

- Trener rozmów NVC — warstwa sesji już na niego czeka.
- Prawdziwa logika transkryptora i copywritera (kod żyje w notebookach).
- Pamięć długoterminowa dla apek sesyjnych — dopiero gdy trener zadziała.
- Panel admina: odbieranie dostępu i resetowanie limitów (teraz tylko nadawanie).
- Własne UI dla apki (`"ui": {"type": "custom"}`) — furtka na Gradio.

---

## D. Do sprawdzenia na żywo przy okazji

- **`groq_asr`** — transkrypcja przez API nietestowana. Przy pierwszym
  uruchomieniu sprawdź **oba** wyjścia: tekst i `.srt`. Segmenty przychodzą
  tylko przy `response_format: verbose_json` i tam najłatwiej o cichy pusty plik.
- **Nagrywanie z telefonu** — po A1. Mikrofon i kamera.
- **Wyszukiwanie wzmianek w sieci** w profilu firmy (haczyk domyślnie
  wyłączony) — czy bramka tożsamości nie odrzuca za dużo.
