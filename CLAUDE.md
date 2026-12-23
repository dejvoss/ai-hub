# CLAUDE.md
claude --resume 03956485-1c1b-4f15-a892-7a44881deb61
Instrukcje dla Claude Code pracującego w tym repozytorium.

## Czym to jest

AI Hub — jedna aplikacja FastAPI hostująca wiele narzędzi AI („apek") pod wspólnym
logowaniem, limitami i magazynem wyników.

**Pisz kod prosty i komentowany po polsku**, nie sprytny — ten projekt ma być
czytelny także dla kogoś, kto nie zajmuje się backendem zawodowo.

## Uruchomienie i testy

```bash
cp .env.example .env
./start.sh                    # bez Dockera, http://localhost:8010
docker compose up --build     # albo w kontenerze

./scripts/test.sh             # wszystkie suity naraz
python tests/test_flow.py     # 26 testów — przepływ, limity, izolacja
python tests/test_auth.py     # 18 testów — bezpieczeństwo uwierzytelniania (CF Access)
python tests/test_oidc.py     # 32 testy — OIDC (Pocket ID): flow i próby obejścia
python tests/test_jobs.py     # 34 testy — kolejka, postęp, timeouty, logi
python tests/test_apps.py     # 118 testów — apki, napisy, pliki, warstwy .env
python tests/test_cloud.py    # 52 testy — profil produkcyjny end-to-end
python tests/test_research.py # 165 testów — asystent badawczy, atrapa struktur, wyszukiwarka
```

Jeśli `docker compose` zwraca „unknown command", masz samodzielny plik binarny —
wołaj `docker-compose` z myślnikiem, argumenty są te same.

**Wszystkie siedem musi przechodzić przed każdym commitem** — `scripts/deploy.sh`
sam ich pilnuje i nie wyśle nic na serwer, jeśli któraś padnie. Nie ma pytest — to zwykłe
skrypty, celowo, żeby dało się je odpalić bez konfiguracji. Jeśli dodasz pytest, zachowaj
możliwość uruchomienia `python tests/test_*.py`.

Każda suita ustawia sobie profil sama i wymusza `HUB_SKIP_ENV_FILE=1`, więc żadna
nie zależy od Twojego `.env` ani nie potrzebuje Ollamy, karty, klucza API
ani dostępu do sieci.

## Żelazne zasady

Złamanie którejkolwiek to błąd, nawet jeśli kod działa.

1. **Apki importują `core`. `core` NIGDY nie importuje apek. Apki NIGDY nie importują się
   nawzajem.** To jedyna rzecz, która trzyma strukturę. Jeśli apka potrzebuje czegoś
   z innej apki — przekaż to artefaktem albo przenieś do `core`.

2. **Limity są liczone tylko w `core/quota.py`.** Nigdzie indziej nie inkrementuj
   `quota_used`. Sprawdzenie zawsze PRZED uruchomieniem, żeby użytkownik zobaczył
   sensowny komunikat, a nie błąd providera w połowie roboty.

3. **Tożsamość pochodzi wyłącznie z `core/auth.identify()`.** Nigdy nie czytaj
   `Cf-Access-Authenticated-User-Email` bezpośrednio — nagłówek da się podrobić.
   Patrz sekcja „Decyzje" niżej.

4. **Apka dostaje tylko `AppContext`.** Nie przekazuj jej sesji bazy, requestu ani
   obiektów FastAPI. Dzięki temu apkę da się uruchomić w notebooku.

5. **Artefakty filtruj po `user_id`.** `ArtifactStore` robi to sam — nie omijaj go
   zapytaniami po `db.query(Artifact)`.

## Mapa kodu

```
core/
  config.py      profile local/cloud/demo, zmienne środowiskowe
  models.py      5 tabel: users, entitlements, artifacts, jobs, app_sessions
  db.py          silnik + prosta automigracja (ALTER TABLE ADD COLUMN)
  auth.py        identify() — JWT z Cloudflare Access albo login dev
  security.py    weryfikacja podpisu JWT
  quota.py       check / consume / refund / grant
  artifacts.py   zapis wyników i przekazywanie między apkami
  jobs.py        kolejka, timeouty, odzyskiwanie po restarcie
  context.py     AppContext — granica systemu; ctx.progress(), ctx.emit()
  links.py       linki do usług zewnętrznych z config.yaml
  markdown.py    markdown → HTML, podzbiór; ucieczka PRZED znacznikami
  obrazy.py      tekst na obrazku (tytuły, dymki, plansza) + PDF - czytają TRZY apki
  jezyki.py      języki wyszukiwania — czytają je DWIE apki
  profil_firmy.py osiem pól o firmie — pisze je jedna apka, czytają TRZY
  pamiec.py      trwała pamięć w pliku, przestrzenie nazw (apka/agent)
  zrodla.py      katalog zaufanych źródeł — czytają go DWIE apki
  logs.py        bufor logów w pamięci + zamazywanie sekretów (/admin/logs)
  leaderboard.py odczyt pomiarów modeli (/admin/leaderboard) - sam pomiar robi skrypt
  srt.py         format napisów — używają go transkryptor i tłumacz
  providers/     llm, asr, images, search — po jednym module na rodzaj
                 search ma też `pobierz(url)`: treść strony jako markdown
  registry.py    loader apek z folderu apps/
  web.py         szablony + dane wspólne każdej strony (render, ctx_globals)
  routes/        trasy HTTP, po jednym module na obszar
                 sessions.py - rozmowa apki sesyjnej (start/step/finish)
  templates/     Jinja + HTMX
  static/        CSS + nagrywanie.js (jedyny własny JS w projekcie)

apps/
  transcriber/   wzorzec: upload, długie zadanie, postęp
  copywriter/    wzorzec: przyjmuje artefakt, strumieniuje odpowiedź
  yt_seo/        wzorzec: odpowiedź strukturalna (ctx.llm.structured)
  yt_shorts/     Shorty i momenty „aha"
  subtitles/     tłumacz: tekst albo .srt, dzielone na paczki
  color_scenes/  kolorowanka krok 1: tekst → sceny
  color_book/    kolorowanka krok 2: sceny + zdjęcie → PDF
  researcher/    wzorzec: decyzja modelu → wywołanie API → synteza z cytowaniami
  source_scout/  wzorzec: apka rozszerzająca pamięć huba (weryfikacja empiryczna)
  company_profile/ wzorzec: pobranie strony + wyciąg z dowodem (pole bez cytatu = puste)
  comics_script/   wzorzec: apka SESYJNA - wywiad, pamięć per osoba, kod planuje
  comics_director/ wzorzec: decyzja twórcza jako osobny artefakt (prompty)
  comics_maker/    wzorzec: kadr po kadrze, tekst rysuje Pillow, ZIP z klatkami
  ad_concepts/     wzorzec: brief dla DRUGIEJ maszyny, nie tekst dla człowieka
  product_ads/     wzorzec: zdjęcie wymagane, tło od modelu, napisy od programu
  anonimizator/    wzorzec: najpierw regex (deterministyczne wzorce), potem model na resztę

main.py          składa aplikację: middleware, start, podpięcie routerów
scripts/         test.sh (wszystkie suity), deploy.sh (rsync + restart)
                 deploy.env — adres serwera, POZA repo (jest publiczne)
.gitea/          workflow wdrożeniowy (wymaga runnera, patrz README)
tests/           siedem suit, uruchamianych jako zwykłe skrypty
```

## Jak dodać apkę

Nowy folder `apps/<nazwa>/app.py` z `MANIFEST` i `run(ctx, inputs) -> dict`. Hub sam
zrobi formularz, limit, kolejkę, zapis i przyciski przekazywania. Wzorzec w README.

Nie dodawaj apce: logowania, limitu, obsługi uploadu, wątków, wyboru providera.
To wszystko należy do `core`.

## Decyzje i ich uzasadnienie

Nie zmieniaj tych rzeczy bez wyraźnej prośby autora — każda ma powód.

**Modularny monolit, nie mikroserwisy.** Autor rozważał osobny kontener na apkę.
Odrzucone: limity stałyby się stanem rozproszonym, przekazywanie artefaktów wymagałoby
albo wspólnej bazy (distributed monolith), albo osobnego serwisu; zniknęłaby możliwość
testowania łańcucha apek w notebooku. Osobny kontener uzasadnia tylko: inny sprzęt/runtime,
realtime (WebSocket), inny cykl deployu, inny język.

**Weryfikacja podpisu JWT, nie zaufanie nagłówkowi.** Wcześniejsza wersja ufała
`Cf-Access-Authenticated-User-Email`. To bezpieczne tylko dopóki origin jest nieosiągalny
poza tunelem — czyli opiera się na założeniu o sieci, nie o kodzie. Jeden nagłówek robił
z każdego admina. `HUB_TRUST_EMAIL_HEADER=1` przywraca stare zachowanie, ale domyślnie
jest wyłączone i loguje ostrzeżenie. **Nie zmieniaj tego domyślnego ustawienia.**

**Trzy tryby uwierzytelniania, nie dwa.** Dołożony OIDC (Pocket ID albo inny
dostawca, który mówi standardowym OIDC-iem) chodzi obok Cloudflare Access. Reguły:

| tryb | sygnał | właściwa produkcja | `.env` |
|---|---|---|---|
| OIDC | ciasteczko `hub_sid` po flow `/login/oidc` | tak (docelowy) | `HUB_OIDC_*` + `HUB_SESSION_SECRET` |
| CF Access | nagłówek `Cf-Access-Jwt-Assertion` albo ciasteczko `CF_Authorization` | tak (przejściowo z OIDC) | `HUB_CF_TEAM_DOMAIN` + `HUB_CF_AUD` |
| dev-login | ciasteczko sesji z `/login` + hasła BRAK | nigdy | `HUB_DEV_LOGIN=1` |

Kolejność w `identify()` jest: **OIDC → CF → dev**. Oba strażnicy mogą być
włączeni jednocześnie (okres przejściowy: Cloudflare na brzegu dalej tnie
ruch, hub w środku pyta Pocket ID). Reguła „kompletny albo nic" obowiązuje
osobno dla każdego trybu — brak którejkolwiek z pięciu zmiennych OIDC
(`HUB_OIDC_ISSUER`, `HUB_OIDC_CLIENT_ID`, `HUB_OIDC_CLIENT_SECRET`,
`HUB_OIDC_REDIRECT_URI`, `HUB_SESSION_SECRET`) przy ustawieniu pozostałych
= `ConfigError`, nie ostrzeżenie. **Nie wprowadzaj łagodniejszego wariantu.**

**OIDC: confidential client z PKCE, nie public.** Hub jest serwerem, trzyma
sekret bezpiecznie w `.env.cloud`. Tryb public (sam PKCE, bez `client_secret`)
istnieje w Pocket ID dla SPA i aplikacji mobilnych, gdzie sekret byłby fikcją
- nie dla nas. OAuth 2.1 wymaga PKCE ZAWSZE, ale `client_secret` to osobna
warstwa: PKCE chroni etap wymiany kodu, sekret chroni token endpoint.
Dwie warstwy, nie jedna. `/login/oidc` generuje więc `code_verifier` i wysyła
`code_challenge=S256(verifier)` niezależnie od tego, czy klient jest public czy
confidential.

**Dyskryminator tożsamości to `sub` z OIDC, nie email.** Pocket ID potrafi
zmienić mail, sub zostaje. Kolumna `users.sub` (UNIQUE, NULLABLE) jest
dopisywana przy pierwszym callbacku. Konta pre-utworzone przez admina mają
sub=NULL i dopinają go przy pierwszym logowaniu — stąd `get_or_create_user`
najpierw szuka po sub, a jak nic nie znajdzie, dopasowuje po mailu. Bez tego
pre-utworzony wiersz robiłby się „bratem bliźniakiem" przy pierwszym OIDC
loginie zamiast się dopełnić.

**Strona główna jest publiczną WITRYNĄ, nie formularzem logowania.** Kosztowało
to realnych ludzi: na link z dopiskiem „hasło na request" nie odezwał się nikt,
bo nie było widać, po co ma pytać. Niezalogowany widzi teraz katalog wszystkich
narzędzi (ikona, nazwa, opis), a logowanie pojawia się dopiero po kliknięciu
narzędzia - i po zalogowaniu wraca dokładnie tam.

Co z tego wynika i o czym trzeba pamiętać przy każdej nowej trasie:

* **Autoryzacja przestała być tylko sprawą brzegu.** Na profilu `cloud` Access
  nadal stoi przed wszystkim, ale żeby witryna była widoczna, aplikację Access
  trzeba zawęzić do `/apps/*`, `/artifacts/*` i `/admin/*`. Od tej chwili każda
  nowa trasa musi sama pilnować dostępu - brzeg już tego nie zrobi za nas.
* **Witryna pokazuje WSZYSTKIE apki, pulpit tylko te z uprawnieniem.** To nie
  niekonsekwencja: pulpit jest narzędziem pracy, witryna ofertą. Linków
  z `config.yaml` na witrynie NIE MA - są `visible: admin`.
* **401 dla przeglądarki to przekierowanie, dla API zostaje 401.** Rozstrzyga
  `brak_logowania()` w `main.py`, po tym CZYM ktoś pyta: GET przyjmujący HTML
  i bez nagłówka HTMX to przeglądarka. HTMX i klienty API dostają 401, bo
  strona logowania byłaby dla nich bezużyteczną odpowiedzią 200.
* **`next` po zalogowaniu jest filtrowane** (`bezpieczny_powrot()`): tylko
  ścieżki lokalne, bez `//`, bez schematu, bez znaków sterujących. Bez tego
  `/login?next=https://cudza-strona` wyprowadzałby zalogowanego z naszego
  adresu (open redirect).
* **Sondą testów uwierzytelniania NIE MOŻE być `/`.** Podrobiony token dostaje
  tam 200 jako anonim, więc test przestaje cokolwiek sprawdzać i nie zgłasza
  tego błędem. Trzy suity pytały właśnie o `/` i wszystkie trzy trzeba było
  przestawić na `/artifacts`. Dokładasz test uwierzytelniania - pytaj o trasę,
  która konta wymaga.

**`visible: admin` domyślnie dla linków zewnętrznych.** n8n i Nextcloud to prywatna
infrastruktura instancji, nie część oferty demo. Klient wchodzący na demo nie ma
ich widzieć.

**Kolorowanka to dwie apki, nie jedna.** Wersja gradiowa miała jeden formularz
z czterema krokami i dwiema edytowalnymi tabelkami w środku. W hubie krok tani
(sceny) jest osobną apką od kroku drogiego (obrazki), bo między nimi jest
artefakt — a artefakt wstawia się do pola tekstowego następnej apki i można go
tam poprawić. Przegląd przed wydaniem pieniędzy zostaje, tabelka znika.
Czego nie ma: odznaczania pojedynczych obrazków PO wygenerowaniu. Nieudana
scena wypada z albumu sama i jest wypisana w szczegółach wyniku.

**Wyszukiwarka jest providerem w `core`, mimo jednego użytkownika.** Zwykle
abstrakcja czeka na drugie użycie — tu nie czekała, bo profil `demo` i testy
muszą działać bez klucza i bez sieci. Klient wewnątrz apki zmusiłby ją do
`if ctx.profile == "demo"`, czyli do jedynej gałęzi, której cała warstwa
providerów ma nie dopuścić. Provider obrazów ma zresztą ten sam status:
obsługuje jedną apkę.

**Asystent badawczy: model decyduje, kod wykonuje.** Wybór narzędzia jest unią
Pydantica z dyskryminatorem (`tool_name`), więc model nie ma jak wymyślić
czwartego narzędzia ani własnego parametru. Samo wywołanie API to `if` po
nazwie narzędzia — świadomie sztywne, bo to jedyne miejsce, w którym da się
dołożyć cache, ponowienia i limity. Cytowania idą numerem źródła, nie adresem:
zmyślonego URL-a nie da się odróżnić od prawdziwego, zmyślony numer wypada
przy sprawdzeniu zakresu. **Nie zamieniaj tego na generyczne tool calling.**

**Stronę pobiera Tavily, nie hub — i to jest decyzja bezpieczeństwa.**
`ctx.search.pobierz(url)` woła endpoint `extract`, więc żądanie wychodzi
z infrastruktury Tavily. Nasz kontener widzi Ollamę, n8n, Giteę i Nextclouda,
a pole „wklej adres strony", z którego serwer sam robi żądanie, pozwoliłoby
wpisać adres usługi wewnętrznej i obejrzeć, co tam jest (SSRF). Tak nie ma
czego otworzyć. Gdybyś kiedyś pobierał samodzielnie: filtr adresów prywatnych
obowiązkowo PO rozwiązaniu DNS, bo `moja-strona.pl` może wskazywać na
127.0.0.1 — i wtedy jest to reguła bezpieczeństwa, czyli wymaga testu, który
próbuje ją obejść. **Facebooka, LinkedIna i Instagrama nie da się pobrać
w ogóle** (sprawdzone: `failed_results: Failed to fetch url`) — od tego jest
pole na wklejony tekst, a opinie klientów są zresztą lepszym materiałem niż
strona firmowa.

**Pole bez dosłownego cytatu zostaje PUSTE.** Dotyczy profilu firmy i tak samo
wszystkiego, co model „wyciąga" z cudzego tekstu. Wymyślony fakt przechodzi
przez akceptację człowieka, bo wygląda jak własny; puste pole zostanie
uzupełnione. Reguła jest w kodzie (`_uporzadkuj()`), nie w prompcie — model,
który raz wymyśli, wymyśli znowu. To ta sama lekcja, co `dowod`
w wyszukiwarce źródeł.

**Pamięć: mechanizm w `core`, znaczenie w apce.** `core/pamiec.py` daje
`Katalog(przestrzeń)` - zapis atomowy, blokady per przestrzeń, walidacja nazw.
Tego potrzebuje każda apka i żadna nie ma tego pisać drugi raz. Ale schemat
wpisów zostaje w apce: `SessionState` trenera rozmów nie znaczy nic dla apki
badawczej. Test jest ten sam co zawsze - czy skopiowałbyś tę linijkę do drugiej
apki bez zmiany. `core/zrodla.py` jest w `core` WYŁĄCZNIE dlatego, że czytają
go dwie apki; przy jednej zostałby u niej. Oś „użytkownik" DOSZŁA przy pierwszym realnym
użyciu (seria komiksowa): `Katalog("komiks", uzytkownik=user_id)` kładzie plik
w `pamiec/komiks/<user_id>.yaml`, a bez tego argumentu wszystko zostaje po
staremu - katalog źródeł jest wspólny dla instancji i rozbicie go na osoby
nie miałoby sensu. Identyfikator staje się nazwą pliku, więc przechodzi przez
regexp: bez tego `../..` wyprowadza zapis poza katalog pamięci.

**`allow_model_choice` ma trzy wartości: true / admin / false.** Na `cloud`
jest `admin` - klient nie wybiera modelu, ale utrzymujący instancję musi móc
rozstrzygnąć, czy słabszy wynik to wina promptu, czy modelu. Reguła jest
sprawdzana DWA RAZY: przy rysowaniu formularza i przy uruchomieniu, bo brak
pola w HTML-u nikomu nie przeszkadza dopisać go do żądania.

**Katalog źródeł ma TRZY warstwy, bo `data/` nie jedzie na serwer.** Kod ->
`config.yaml` (sekcja `zrodla:`) -> pamięć instancji w DATA_DIR. Środkowa
istnieje wyłącznie dlatego, że wdrożenie wyklucza `data/` (rsync z `--delete`
skasowałby bazę), więc bez niej serwer startuje z pustym katalogiem i asystent
nie ma gdzie szukać. Ścieżka utrwalania: agent znajduje -> przegląd w panelu ->
przeniesienie do `config.yaml` gotowcem YAML z `/admin`. Warstwy składa
`presety()`, NIE konstruktor `Katalog` - inaczej config byłby policzony przy
imporcie, zanim wczytają się ustawienia.

**Raport wyszukiwarki źródeł musi mówić, CO się stało.** „Nie znalazłem źródeł"
znaczyło jednocześnie: padła wyszukiwarka, wszystko już mam, same portale
społecznościowe. Trzy różne rzeczy do zrobienia, jeden komunikat - i to taki,
który obwiniał użytkownika za awarię API. Sekcja „Przebieg" z liczbami jest
teraz zawsze, a awaria WSZYSTKICH zapytań to wyjątek, nie pusty wynik.
**Nie połykaj wyjątków z `ctx.search` po cichu.**

**Wybór z listy = `Literal` w typie, nie prośba w prompcie.** Dotyczy to
`domain_preset` w badaczu i nazwy zestawu w wyszukiwarce źródeł: obie powstają
przez `create_model` z aktualnego katalogu. Nazwa zestawu jako zwykłe pole
tekstowe dawała trzy zestawy na jedną rzecz („likwidacje-firm",
„likwidacje-sprzetu-komputerowego", „sprzet-komputerowy-licytacje"), po trzy
domeny każdy - a agent szuka w JEDNYM naraz. Etykieta i opis przy dopisywaniu
do istniejącego biorą się Z KATALOGU, nie od modelu.

**Model przyjmował źródła, o których sam pisał „potencjalnie".** Bramka to
teraz trzy warunki, nie jeden: `przydatne`, pewność różna od niskiej ORAZ
niepusty `dowod` - tytuł konkretnego znaleziska. Jeśli nie potrafi go nazwać,
to go nie ma. **Nie luzuj tego z powrotem do samej pewności.**

**Prompt to nie egzekucja - to, co da się sprawdzić, sprawdzaj kodem.**
Sprawdzone na przebiegach: model dokłada języki, o które nikt nie prosił, i gubi
PRZEDMIOT w co drugim zapytaniu. Pierwsze odcinamy filtrem, drugiego nie da się
sprawdzić dla dowolnego języka - więc gwarantujemy jedną próbę z przedmiotem
na pewno: własne słowa użytkownika, wstawiane na początek listy prób.

**Jedno zapytanie na temat to za mało - i to jest mierzalne.** Model
zostawiony sam sobie parafrazuje temat użytkownika, więc pięć zapytań trafia
tam, gdzie trafiłoby jedno. Prompt każe najpierw rozłożyć temat na wymiary
(przedmiot / zdarzenie / mechanizm / aktor), a potem układać zapytania
z RÓŻNYCH kombinacji. Zmierzone: 3 zapytania = 20 domen, z czego 2 wspólne,
w trzech rozłącznych segmentach rynku. Zmieniasz ten prompt - sprawdź, czy
zapytania nadal trafiają rozłącznie, a nie czy "brzmią dobrze".

**Zapytanie SZUKAJĄCE STRON to nie to samo co zapytanie SPRAWDZAJĄCE TREŚĆ.**
Pierwsze jest szerokie („serwis ogłoszeń", „portal"), drugie to samo sedno
tematu. Próba weryfikacyjna, zawężona do jednej domeny, musi używać DRUGIEGO -
odpytana pierwszym mała, wyspecjalizowana strona nie zwraca nic i wypada,
choć ma dokładnie to, czego szukamy. Wyszło to na prawdziwym uruchomieniu,
nie w testach.

**Wielojęzyczne szukanie WYMAGA wielojęzycznej próby.** Jeśli kandydat jest
sprawdzany zapytaniem w jednym języku, a znaleziony był w innym, odpada jako
"bezużyteczny" - czyli mechanizm wyrzuca dokładnie te źródła, dla których go
włączono. `_proba()` przechodzi języki po kolei i przerywa przy pierwszym
trafieniu. Dokładasz język - dokładaj go w OBU miejscach.

**Ręczne dopisanie źródła jest tylko dla admina, automatyczne nie.** To nie
jest niekonsekwencja: `source_scout` sprawdza kandydata próbnym wyszukiwaniem,
wpis z ręki nie przechodzi niczego. Katalog steruje każdym wyszukiwaniem
w hubie, więc niezweryfikowana zmiana zostaje przy administratorze.

**Weryfikacja źródeł jest empiryczna, nie promptowa.** `source_scout` zapisuje
do katalogu bez pytania o zgodę, więc cała jego wartość leży w tym, czego NIE
zapisze. Kandydaci pochodzą z adresów zwróconych przez wyszukiwarkę (model ich
nie wymyśla), a każdy dostaje próbne wyszukiwanie ograniczone do swojej domeny.
Brak wyników = odrzucenie W KODZIE, zanim model cokolwiek powie. Model ocenia
dopiero to, co przeszło próbę, i ocenia DOWODY, nie nazwę strony.
**Nie zamieniaj tego na samą ocenę promptem** - model mówi wtedy o stronach
z pamięci sprzed roku.

**Tłumacz jest osobną apką, nie zakładką YouTube'a.** Tekst tłumaczy się tak
samo dla filmu, wykładu i szkolenia, a bierze się równie często z dysku, co
z innej apki. Rodzaj wejścia rozpoznajemy PO TREŚCI (czy parsuje się jako SRT),
nie po polu w formularzu ani po rozszerzeniu - pytanie "co to jest" byłoby
pytaniem o coś, co widać. **Slug został `subtitles` mimo zmiany nazwy**: po nim
idą wiersze w `entitlements` i przypisanie starych artefaktów, więc zmiana
odebrałaby dostęp wszystkim, którzy go mają.

**Nagrywanie robi przeglądarka, nie serwer.** `"record": True` przy polu typu
`file` dokłada przyciski nagrywania, a nagranie trafia do TEGO SAMEGO pola co
upload - dlatego nie doszła ani jedna trasa ani linia po stronie serwera.
Wymaga bezpiecznego kontekstu (HTTPS albo localhost), inaczej `getUserMedia`
odmawia; panel mówi to od razu, zamiast pozwalać klikać.

**SQLite domyślnie.** Przejście na Postgresa to zmiana `HUB_DATABASE_URL` — nie rób tego
zawczasu. Automigracja w `db.py` dokłada brakujące kolumny, żeby nie trzeba było kasować bazy.

**`ThreadPoolExecutor`, nie Celery/RQ.** Wystarcza do dema. Podmiana będzie tania, bo
kontrakt `run(ctx, inputs)` się nie zmieni. Rób to dopiero, gdy przetrwanie restartu
przez zadania w locie stanie się realnym wymogiem.

**Watchdog nie zabija wątków.** Zadanie po terminie jest oznaczane jako nieudane i próba
wraca na licznik, ale wątek dokończy się sam — w Pythonie nie da się bezpiecznie zabić
wątku. To świadomy kompromis, nie przeoczenie. Nie próbuj tego „naprawiać" przez
`ctypes` ani `_stop()`.

## Pułapki, na które już wpadliśmy

- **`UploadFile` importuj ze `starlette.datastructures`, nie z `fastapi`.**
  `request.form()` zwraca wersję starlette; `isinstance()` z wersją fastapi da `False`
  i pliki znikną po cichu.
- **`TemplateResponse(request, name, ctx)`** — nowa sygnatura Starlette. Używaj helpera
  `render()` z `core/web.py`, nie wołaj `templates.TemplateResponse` bezpośrednio.
- **Trasy nie importują `main.py`.** `main` importuje routery, więc import w drugą
  stronę robi cykl. Wspólne rzeczy (szablony, `ctx_globals`) są w `core/web.py`.
- **Jinja2 >= 3.1.5** — starsza wywala `TypeError: unhashable type: 'dict'`.
- **Profile `demo` i `local` montują `core/`, `apps/`, `main.py` i `config.yaml`
  z dysku — restart kontenera wystarcza zamiast przebudowy obrazu.** Wcześniej
  montowane były same `apps/`, więc zmiana w `core/` NIE trafiała do kontenera,
  a nowa apka trafiała. Efekt: apka się ładuje, widać ją na pulpicie, ale
  wywala się na czymś, czego w obrazie nie ma - i wygląda to na błąd apki.
  Rozstrzyga `docker exec <kontener> ls /app/core/<nowy_plik>.py`.
  **Profil `cloud` tego nie ma i mieć nie może**: tam kod pochodzi z obrazu,
  żeby na serwerze działało dokładnie to, co przeszło testy.
- **Port w kontenerze to 8000**, na hoście `HUB_HOST_PORT` (domyślnie 8010).
  Prawa strona mapowania w `docker-compose.yml` musi równać się `HUB_PORT`.
- **`db.refresh(job)` przed odczytem postępu** — zapisuje go inny wątek.
- **`uses` w MANIFEST decyduje, jakie modele widać w formularzu.** Brak wpisu =
  `llm`. Apka licząca Whisperem musi mieć `uses: "asr"`, inaczej dostanie listę
  modeli językowych, których nigdy nie uruchomi. Apka używająca DWÓCH providerów
  naraz to sygnał, żeby zrobić z tego listę — nie wcześniej.
- **Jeden tunel Cloudflare obsługuje jeden origin, choćby konektorów było więcej.**
  Konektory tego samego tunelu to równorzędne repliki — nie da się skierować ruchu
  „tylko na tę maszynę". Ten sam token na laptopie i na serwerze daje losowe 502
  z tej maszyny, która nie ma wpisanego kontenera, przy czym `cloudflared` nie
  loguje błędu, a hub nie widzi żądań. Licznik `total_requests` z portu 20241
  konektora rozstrzyga, kto obsługuje ruch.
- **Dane huba NIE leżą w katalogu wdrożenia - są w wolumenie `hub_data`.**
  `.rsyncignore` wyłącza `data/`, co wygląda jak „dane zostają na serwerze" -
  i zostają, ale w wolumenie dockerowym (`<projekt>_hub_data`), nie w
  `/opt/ai-hub/data`. Przy przenosinach na inny serwer rsync nie przeniesie
  więc NICZEGO z bazy ani z plików. Trzeba: zatrzymać kontener (SQLite w WAL
  skopiowany na żywo bywa rozdarty), wyeksportować wolumen tarem, przenieść,
  zaimportować - i osobno skopiować `.env`/`.env.<profil>`, które też nigdy
  nie jadą rsynciem.
- **Repozytorium jest publiczne.** Adresy serwerów, klucze i tokeny nie mogą
  trafić do plików śledzonych przez gita. `scripts/deploy.env` i `.env*` są
  w `.gitignore` — sprawdź to przed dodaniem czegokolwiek nowego z konfiguracją.
- **Testy i `start.sh` zawsze używają WŁASNEGO `.venv` projektu.** Zakłada je
  `scripts/_srodowisko.sh` przy pierwszym uruchomieniu. Bez tego `python3` trafia
  na cokolwiek jest na ścieżce — łącznie z venvem innego projektu, który ma część
  zależności, a części nie; komunikat wskazuje wtedy cudzy katalog i prowadzi
  donikąd. Instalacja powtarza się tylko po zmianie `requirements.txt`.
- **Venv jest tworzony pod Pythona 3.13, nie „co znajdziesz pod `python3`".**
  Powód jest konkretny: pydantic-core 2.33 ciągnie PyO3 ≤ 0.24, które nie
  wspiera CPythona 3.14, a dodatkowo `jiter` używa `PyUnicode_1BYTE_KIND` -
  symbolu, który 3.14 skasował. Efekt: `uv pip install` wywala się w połowie
  kompilacji ze źródła i KAŻDA suita testów woła „python: nie znaleziono
  polecenia", bo venv nigdy się nie urodził. `_srodowisko.sh` próbuje
  w kolejności: `uv venv --python 3.13` (uv sam ściągnie Pythona),
  `python3.13 -m venv`, komunikat z instrukcją instalacji. `python3` bez
  numeru nie jest fallbackiem - celowo, bo to on nas wpakował w ten
  problem. **Obrazy Dockera chodzą tym samym Pythonem co host-dev**: CPU
  (`Dockerfile`) bierze `python:3.13-slim`, GPU (`Dockerfile.gpu`) nie ma
  w ogóle apt-owego Pythona - uv instaluje w kontenerze standalone 3.13
  do `/app/.venv` i stamtąd działa `python` w CMD (dzięki `VIRTUAL_ENV`
  i `PATH` w ENV). Deadsnakes PPA byłoby alternatywą, ale to kolejne
  źródło pakietów i kolejny punkt awarii - uv załatwia to bez niego.
- **Atrapa `stub_instance` musi umieć każdy typ, którego używasz w schemacie.**
  Ona buduje wynik dla profilu `demo`, więc typ, którego nie zna, wywraca nie
  tylko przeklikanie apki, ale całą suitę. Umie: `Enum`, `Literal`, `Union[A, B]`
  i `A | B`, listy, zagnieżdżone modele oraz widełki `ge/gt/le/lt`. Dokładasz
  nowy typ pola — sprawdź go w `tests/test_research.py`, sekcja 1.
- **Artefakt bywa treścią i plikiem naraz** (napisy, raport badawczy). Szablon
  `artifact.html` ma przycisk pobrania w osobnym `if`, nie w `elif` po treści —
  inaczej plik da się wziąć wyłącznie z ekranu tuż po uruchomieniu, a z historii
  już nie.
- **Provider zgodny z OpenAI to nie znaczy OpenAI.** Tym samym protokołem
  mówią AI/ML API, Groq i Together, więc jedna klasa obsługuje wszystkie -
  różnica siedzi w `base_url`, `model` i `api_key_env`. Gdy różnic jest tyle
  i mają sensowne wartości domyślne, rób podklasę z trzema polami (wzorzec:
  `GroqASR`), a nie kopię metody. Nazwa `name` musi mówić prawdę: trafia do
  metadanych artefaktu.
- **`faster-whisper 1.1.0` importuje `requests`, ale go NIE deklaruje.** Liczył,
  że przyjdzie razem z `huggingface_hub` - a ten w wersji 1.x przesiadł się na
  `httpx` i zależność zniknęła po cichu. Objaw: paczka jest zainstalowana,
  a `import faster_whisper` wywala `ModuleNotFoundError: requests` dopiero przy
  pierwszej transkrypcji. Instalujemy go więc jawnie, w `Dockerfile.gpu`
  i w `start.sh`. Komunikat o błędzie rozróżnia BRAK BIBLIOTEKI od BRAKU JEJ
  ZALEŻNOŚCI - ta druga rada ("zainstaluj faster-whisper") wysyłała po coś,
  co użytkownik już ma.
- **Schemat odpowiedzi musi trafić do tury UŻYTKOWNIKA, nie tylko systemowej.**
  `structured()` doklejał go wyłącznie do promptu systemowego. Przy krótkich
  zadaniach (SEO, Shorty) działało to bez zarzutu; przy materiale na 20 tysięcy
  znaków model przegrywał ze świeżością i oddawał **własny, poprawny JSON
  o wymyślonych kluczach** (`{"Analiza tekstu": ...}`) — niezależnie od trybu
  JSON i temperatury. Ten sam schemat doklejony na KOŃCU pytania trafiał w cel
  za pierwszym razem. Schemat idzie teraz do obu tur; duplikat kosztuje
  kilkaset tokenów i tyle jest wart.
- **Ollama bez `num_ctx` urywa prompt po cichu.** Domyślne okno to 4096
  tokenów, a strona firmowa to ~4300 plus schemat - czyli model nie widział
  końca materiału, a wynik wyglądał normalnie. Żadnego ostrzeżenia, żadnego
  błędu, żadnego śladu w logu. `OllamaLLM` podaje teraz `num_ctx` jawnie
  (16384, do zmiany w `config.yaml`) i **ostrzega w logu**, gdy prompt na oko
  nie zmieści się w oknie.
  **Czego to NIE naprawia - i sprawdziłem to, zanim wpisałem:** wierności
  cytatów. Po trzy przebiegi na qwen2.5-coder i tej samej stronie: num_ctx 4096
  → mediana 3/8, 8192 → 0/8, 16384 → 2/8; a przy stałym oknie 16384 materiał
  cięty do 4, 6 i 10 tys. znaków dał po 1/8 za każdym razem. Ani „urwany
  materiał", ani „za dużo materiału" nie tłumaczą słabego cytowania - to
  zostaje cechą modelu. **Nie wyciągaj z tego wniosku, że większe okno pomaga.**
- **Dłuższy prompt to nie lepszy prompt — i to się mierzy, nie ocenia.**
  Zasadę „puste pole jest lepsze niż wymyślone" napisałem najpierw akapitem,
  z powtórzeniem na końcu i wyjaśnieniem, dlaczego tak: 2922 znaki. Bielik
  dawał wtedy **3/8 potwierdzonych cytatów w trzech przebiegach z rzędu**.
  Ta sama zasada w dwóch zdaniach, prompt 1429 znaków - **7/8, też trzy razy**.
  Deterministycznie, bez szumu. Mały model gubi się w długim regulaminie:
  miejsce zajęte przez tłumaczenie zasady zabiera je zadaniu. Duży model
  (gpt-4o-mini) był na jedno i drugie obojętny. **Zmieniasz prompt - policz
  wynik, nie czytaj, czy brzmi mądrzej.**
- **Model, którego prosisz o cytat, potrafi go wymyślić — sprawdzaj cytat
  w kodzie.** Zmierzone: Bielik 11B na stronie firmowej (15 tys. znaków)
  wypełnił 8 pól na 8 i **żaden z ośmiu „dosłownych fragmentów" nie występował
  w materiale**. To gorsze niż zły wynik: człowiek widzi cytat i przestaje
  sprawdzać, więc dowód działa odwrotnie, niż miał. `_cytat_w_materiale()`
  w profilu firmy porównuje fragment z materiałem (bez spacji i wielkości
  liter, z tolerancją na ucięte końce), a stan „niepotwierdzone" nadaje KOD,
  nie model. Ten sam materiał na gpt-4o-mini: 7 z 7 cytatów prawdziwych —
  **czyli to różnica między modelami, nie prawo natury.** Ponowne proszenie
  o przepisanie znak po znaku nie pomaga (Bielik poprawił 0 z 8), więc tego
  nie robimy.
- **Pola opcjonalne w schemacie zamieniają głośną awarię w cichą.** Gdy
  wszystkie pola `Profil` miały wartości domyślne, wymyślony przez model
  obiekt przechodził walidację i dawał pusty wynik — awarię wyglądającą jak
  „firma nic o sobie nie mówi". Pola są wymagane, a wartości domyślne siedzą
  w zagnieżdżonym modelu: wtedy pominięcie SZCZEGÓŁU jest wybaczone,
  a pominięcie całego pola nie.
- **Typ pola `checkbox` w MANIFEST wymaga gałęzi w `app_form.html`.** Bez niej
  pole wypada przez `else` jako zwykły input tekstowy — czyli zawsze prawdziwy.
  Przy haczyku, który włącza płatne wyszukiwanie, to nie jest kosmetyka.
  Niezaznaczony checkbox nie wysyła NICZEGO, więc apka pyta `bool(inputs.get(...))`.
- **Kontener raz utworzony wraca po KAŻDYM boocie — profil nie ma tu nic do
  powiedzenia.** `COMPOSE_PROFILES` rządzi tym, co tworzy `docker-compose up`,
  a nie tym, co startuje razem z maszyną. Przy boocie compose w ogóle nie bierze
  udziału: kontenery podnosi demon Dockera z polityki `restart: unless-stopped`,
  nie znając ani profili, ani `depends_on`, ani `.env`. Efekt: `ai-hub-cloud`
  i `ai-hub-tunnel`, zrobione przy jednorazowym sprawdzeniu profilu `cloud`,
  wstawały przy każdym starcie komputera przez dwa tygodnie — a
  `docker-compose config --services` przez cały ten czas pokazywał wyłącznie
  `hub-local`, więc konfiguracja wyglądała na poprawną. Rozstrzyga porównanie
  dwóch dat z `docker inspect`: `.Created` sprzed tygodni przy `.State.StartedAt`
  co do sekundy wspólnym z innymi kontenerami to resztka po teście, nie coś,
  co ktoś przed chwilą uruchomił. Zatrzymanie nie wystarczy — wróci przy
  następnym boocie; potrzebne jest `docker rm -f`.
- **Kontener traci kartę w locie i wygląda to jak brak karty.** Hub wstaje
  z działającym GPU, liczy siedem godzin, a potem KAŻDA transkrypcja pada na
  `RuntimeError: CUDA failed with error no CUDA-capable device is detected`.
  Karta jest sprawna, `nvidia-smi` na hoście odpowiada, świeży kontener z TEGO
  SAMEGO obrazu widzi ją bez problemu. Winny jest `systemctl daemon-reload`
  na hoście — wywołuje go choćby snapd przy aktualizacji — który przepisuje
  działającym kontenerom uprawnienia do urządzeń i wycina z nich `/dev/nvidia*`.
  Rozstrzygnięcie zajmuje dwie linijki: pliki urządzeń SĄ widoczne
  (`docker exec <kontener> ls /dev/nvidia0`), ale `open()` na nich zwraca
  `PermissionError [Errno 1]`. Kuracja to `docker restart <kontener>` i nic
  poza tym; zapobiegawczo — `native.cgroupdriver=cgroupfs` w `/etc/docker/daemon.json`.
  `komunikat_cuda()` w `core/providers/asr.py` rozróżnia trzy przypadki po stanie
  pliku urządzenia, nie po treści wyjątku: brak pliku (kontener bez karty),
  plik zamknięty na klucz (ten przypadek), plik sprawny (coś innego — oryginał
  zostaje, bo nasza rada byłaby zgadywaniem).
- **Kontener nie dosięga Ollamy z dwóch niezależnych powodów.** Z hosta
  odpowiada, więc oba wyglądają na błąd huba. Rozróżnia je treść wyjątku:
  `ConnectError` („connection refused") to pierwszy, `ConnectTimeout`
  („Errno 110, timed out") to drugi.
  1. **Ollama słucha tylko na `127.0.0.1`.** Otwierasz przez `OLLAMA_HOST=0.0.0.0`
     w usłudze systemd. Sprawdzenie: `ss -ltnp | grep 11434` ma pokazać `*:11434`.
  2. **Zapora porzuca pakiety z sieci dockerowej.** Jedyna działająca reguła to
     `sudo ufw allow from 172.16.0.0/12 to any port 11434 proto tcp`. **Nie
     `allow in on docker0`** — kontener compose'a siedzi we WŁASNEJ sieci
     (`ai-hub_default`, mostek `br-...`), więc reguła na `docker0` go nie obejmuje.
     Podsieć obejmuje każdy mostek, także utworzony później.

  Komunikaty o błędzie połączenia podają host i port wzięte z żądania, a limit
  na samo połączenie to 10 s (`HUB_CONNECT_TIMEOUT`) — nie zgaduj po treści
  i nie czekaj pięciu minut.
- **Który klucz czyta provider, mówi `api_key_env` w `config.yaml`.** Sam klucz
  w `.env` nie wystarczy: dopóki `api_key_env` mówi `OPENAI_API_KEY`, hub szuka
  właśnie jej, choćbyś miał `AIMLAPI_KEY`. Komunikaty o braku klucza nazywają
  zmienną Z KONFIGURACJI, nie wpisaną na sztywno - wcześniej wysyłały po klucz
  OpenAI kogoś, kto celowo używał pośrednika. Dokładasz providera z kluczem —
  zapisz `self.api_key_env` i użyj go w komunikacie.
- **Dokładasz rodzaj providera — dopisz go do `opis_providerow()`.** To ta jedna
  linia w logu startowym, od której zaczyna się każda diagnoza („czym to w ogóle
  liczy i czy ma klucz"). Provider pominięty w niej działa, ale przy szukaniu
  usterki wygląda, jakby go nie było.
- **`core/markdown.py` ucieka znaki PRZED dokładaniem znaczników — nie odwracaj
  tej kolejności.** Renderowana treść pochodzi z internetu (tytuły i fragmenty
  stron znalezionych przez badacza), więc renderer przepuszczający surowy HTML
  wykonuje cudzy kod w przeglądarce użytkownika. Po `escape()` w tekście nie ma
  ani jednego `<`. Dokładasz konstrukcję — dokładaj po ucieczce, i dopisz
  próbę obejścia do `tests/test_research.py`.
- **Nagranie ekranu zwykle NIE MA ścieżki dźwiękowej** - rejestrator systemowy,
  także ten w GNOME, domyślnie nagrywa bez audio. faster-whisper wywalał się
  wtedy w środku PyAV na `IndexError: tuple index out of range` (wyjątek
  z pętli po strumieniach kontenera), co użytkownikowi nie mówiło nic.
  `sprawdz_dzwiek()` w `core/providers/asr.py` otwiera plik PyAV-em PRZED
  załadowaniem modelu i nazywa trzy przypadki: sam obraz, pusty kontener,
  plik nie do otwarcia. Ta sama bramka stoi przed wysłaniem pliku do API,
  żeby nie płacić za żądanie zakończone cudzym komunikatem. W obrazie CPU
  nie ma PyAV (przychodzi z faster-whisper), więc sprawdzenie tam milczy -
  i tak ma być.
- **HTMX 1.9 podmienia WYŁĄCZNIE odpowiedzi 2xx — błąd 4xx nie dociera do
  ekranu.** Hub renderował poprawny polski komunikat („Plik jest za duży",
  „Limit wyczerpany", „Brak dostępu", „Brak wymaganego pliku"), odsyłał go
  z kodem 4xx, a przeglądarka wyrzucała go do kosza. Objaw: kliknięcie
  „Uruchom" **nie robi absolutnie nic** — i to po dwóch minutach wysyłania
  pliku z telefonu, bo limit sprawdzał się dopiero po odebraniu całości.
  W `base.html` siedzi teraz `htmx:beforeSwap`, który dla 4xx ustawia
  `shouldSwap = true`. Cztery ścieżki błędów były niewidzialne naraz;
  dokładasz piątą — nie musisz nic robić, ale nie usuwaj tego skryptu.
- **Atrybut `hidden` przegrywa z `display` z arkusza autora.** `button, .btn`
  ma `display: inline-flex`, co nadpisuje `display: none` z przeglądarki -
  więc `<button hidden>` i tak się rysuje. Widać to było na panelu nagrywania:
  „Zatrzymaj" świecił na niebiesko przez cały czas, choć nic się nie nagrywało,
  a przyciski nagrywania były wygaszone (poprawnie: po Tailscale wchodzi się
  po `http://` na adres IP, czyli bez bezpiecznego kontekstu, i `getUserMedia`
  jest niedostępne). W `style.css` jest `[hidden] { display: none !important }`.
- **Czas zadania liczy się od UTWORZENIA, nie od startu.** Liczony od
  `started_at` cofał się do zera w chwili, gdy zadanie ruszało z kolejki -
  a przy dwóch workerach (`HUB_WORKERS`) i transkrypcji na 38 minut nagrania
  czekanie trwa minuty. Z ekranu wyglądało to jak „doszło do 190 sekund
  i zaczyna od nowa", więc użytkownik wysyłał plik jeszcze raz - i jeszcze raz.
- **Watchdog tyka w pętli utrzymania, nie w osobnym wątku.** Przez długi czas
  `timeout_watchdog()` był NAPISANY, ale nikt go nie wołał - `main.py`
  uruchamiał przy starcie tylko `recover_stale_jobs()`. Zadanie z zawieszonym
  wątkiem zostawało wtedy w `running` na zawsze i zabierało workera. Teraz woła
  go `_petla_utrzymania()` co `WATCHDOG_S` (60 s), tam gdzie i tak bije znak
  życia. **Skutek uboczny, o którym trzeba pamiętać:** watchdog ODDAJE próbę,
  więc `_run` musi sprawdzić (`db.refresh`), czy zadanie nie zostało już
  zamknięte - inaczej przy błędzie zwraca ją drugi raz, czyli funduje darmowe
  uruchomienie, i nadpisuje prawdziwy powód swoim komunikatem.
- **Tekst na obrazku rysuje Pillow, NIGDY model obrazowy.** Dotyczy tytułów
  kolorowanki, dymków komiksu i planszy z marką - a niedługo nagłówka reklamy.
  Modele piszą tekst źle, polskie znaki jeszcze gorzej, a dymek z literówką
  psuje panel, za który już zapłacono. Prompt kończy się `no text`, kwestia
  wchodzi na półprzezroczystym pasie (`core/obrazy.py::dymek`). Skutek uboczny
  jest cenny: **poprawka tekstu nic nie kosztuje** - to ponowne złożenie
  warstw, nie ponowne generowanie.
- **Zdjęcie produktu jest WYMAGANE, choć zdjęcie bohatera kolorowanki nie
  jest.** To nie niekonsekwencja: kolorowanka bez zdjęcia rysuje bohatera
  z opisu i wychodzi prawidłowa kolorowanka, a reklama bez zdjęcia rysuje
  CUDZY produkt - przedmiot, którego nikt nie sprzedaje. To nie jest gorszy
  wynik, tylko bezużyteczny.
- **Do paczki z kreacjami wkładamy też tła BEZ napisów.** Zmiana nagłówka jest
  wtedy ponownym złożeniem warstw, a nie ponownym generowaniem obrazu - czyli
  kosztuje zero. To jest cała nagroda za rysowanie tekstu programem.
- **Marka pojawia się TYLKO na planszy końcowej.** W kadrach jej nie ma
  świadomie: odcinek kończący się „i wtedy zadzwonił do nas" jest reklamą,
  a reklam się nie subskrybuje. Widać SKUTEK - czysty fotel i ulgę - a kropki
  łączy dopiero plansza.
- **Pierwszy udany panel zostaje referencją dla następnych.** Bohater komiksowy
  jest rysunkowy, więc zdjęcia zwykle nie ma, a model obrazowy nie pamięta
  poprzedniego wywołania. Nic to nie kosztuje: provider referencję już
  przyjmuje.
- **Proporcje obrazu podaje APKA, nie tylko `config.yaml`.** `ctx.images
  .generate(prompt, aspect_ratio="9:16")` - wartość z konfiguracji jest
  domyślną, nie jedyną. Wcześniej dało się je ustawić raz na profil, a jedna
  apka potrzebuje kilku w jednym przebiegu: panel komiksu jest pionowy jak
  reel, plansza otwierająca bywa pozioma, zestaw reklam ma trzy formaty.
  **Atrapa też je honoruje** - rysująca zawsze 3:4 kłamałaby o układzie
  i demo wyglądałoby inaczej niż produkcja.
- **Poprawka to ŁATKA nakładana kodem, nie prośba o napisanie od nowa.**
  Pierwsza wersja scenarzysty dawała modelowi samą uwagę („poprzednia
  propozycja nie pasowała: …") BEZ poprzedniej wersji - więc nie miał z czego
  zachować reszty. Zgłoszone z prawdziwej rozmowy: prośba o zmianę punktu 1
  dawała cztery nowe punkty, a prośba o poprawę jednego zdania w scenie 4
  przepisywała cały odcinek i przestawiała sceny. Model dostaje teraz OBECNĄ
  wersję i zwraca numery plus nową treść tylko tych pozycji, o które
  poproszono (`PoprawkaSerii`, `PoprawkaOdcinka`); pozostałe kod przepisuje
  bez dotykania. Sprawdzone na qwenie na obu prawdziwych prośbach użytkownika:
  zmienia się jedna pozycja, reszta zostaje bajt w bajt. **Pusta łatka to brak
  zrozumienia, nie zgoda** - milczące pokazanie tej samej wersji wyglądałoby
  jak zignorowanie prośby. Osobne hasło „od nowa" zostaje furtką na całkowicie
  inną propozycję.
- **Zdanie dłuższe niż „ok" to POPRAWKA, nie zgoda.** Lista słów akceptacji
  jest krótka i zamknięta, bo „pasuje mi, tylko zmień drugi" przechodziło
  wcześniej jako zatwierdzenie. Gorzej było na wyborze bohatera: „pasują mi
  bohaterzy" nie miało numeru, więc CAŁE ZDANIE lądowało w stanie jako imię
  i opis bohatera - i cała seria budowała się wokół niego, a model w odcinkach
  wymyślał sobie kogoś innego. Numer szukamy teraz w całej wypowiedzi
  (`wybieram 2`), a krótka wypowiedź bez numeru to pytanie o numer, nie dane.
- **Tura rozmowy liczy się SYNCHRONICZNIE, nie przez kolejkę zadań.** Kolejka
  istnieje po to, żeby długa robota bez nadzoru przeżyła restart i pokazywała
  postęp - tura czatu nie potrzebuje ani jednego, ani drugiego, bo człowiek
  siedzi i czeka. FastAPI odpala funkcje `def` w puli wątków, więc wolna tura
  nie blokuje pętli zdarzeń.
- **Zmiana w miejscu na kolumnie JSON ginie po commicie.** `sesja.transcript
  .append(...)` nie zostanie zauważone przez SQLAlchemy - trzeba podmienić całą
  listę (`_dopisz()` w `sessions.py`). Ta sama pułapka czeka przy `state`.
- **Limit sesji pobieramy PO udanym starcie, nie przed.** Apka, której `start()`
  wywalił się na modelu, nie ma prawa zjeść sesji z licznika - inaczej pierwszy
  nieudany start kosztuje tyle samo, co rozmowa.
- **HTMX zamieniłby przekierowanie w podmianę całej strony.** Start sesji
  odpowiada więc nagłówkiem `HX-Redirect` (przeglądarka przechodzi normalnie),
  a bez HTMX zwykłym 303 - to drugie jest tym, co widzą testy i `curl`.
- **Pomiar leaderboardu musi pisać tam, gdzie panel czyta.** `DATA_DIR`
  w kontenerze to wolumen `/data`, a na hoście `./data` z repozytorium -
  skrypt puszczony na hoście zapisuje więc wyniki, których `/admin/leaderboard`
  nigdy nie zobaczy. Uruchamiaj przez `docker exec ai-hub-local python
  scripts/leaderboard.py`; profile `demo` i `local` montują w tym celu także
  `./scripts`. Przy okazji mierzysz wtedy to środowisko, w którym apka liczy
  naprawdę.
- **Plik z wynikami musi opisywać SAM SIEBIE.** `core/leaderboard.py` rysuje
  tabelę pomiaru apki, o której nie wie nic - bo `core` NIGDY nie importuje
  apek. Dlatego runner zapisuje przy każdym wierszu `nazwa` zadania i `glowna`
  (nazwę metryki, po której się sortuje). Dokładasz pole do wyniku - dopisz je
  do JSON-a, nie licz na import.
- **`.dockerignore` nie obejmował `scripts/deploy.env`.** Reguła `.env` i
  `.env.*` go nie łapie, bo plik nie nazywa się `.env` - i adres serwera
  wdrożeniowego jechał w obrazie razem z kodem (sprawdzone
  `docker exec ... ls /app/scripts`). Dokładasz plik z konfiguracją poza
  wzorcem `.env*` - dopisz go tam jawnie.
- **Koniec zadania poznaje się po zniknięciu `data-job="w-toku"`**, nie po braku
  `hx-get`. Gotowy wynik też ma przyciski HTMX (przełącznik widoku), więc stary
  sposób zaczął pokazywać „wciąż trwa" na skończonym zadaniu.
- **Pole `multiselect` zbiera się przez `form.getlist()`, nie `form.get()`** -
  to drugie zwróciłoby ostatnią wartość i reszta znikłaby po cichu. Trasa
  skleja je przecinkiem, żeby wejście zadania zostało tekstem i zmieściło się
  w JSON-ie kolumny `jobs.inputs`.
- **`options` w MANIFEST może być funkcją, nie listą.** Manifest czyta się raz,
  przy ładowaniu apki, więc lista wpisana wprost zamraża się na całe życie
  procesu. Katalog źródeł zmienia się w trakcie - stąd `AppSpec.pola()`
  rozwija opcje przy renderowaniu formularza.
- **`create_model` buduje `Literal` z presetów Z KATALOGU.** Dwa wywołania dają
  DWIE różne klasy o tej samej nazwie, a instancja jednej nie przechodzi
  walidacji drugiej - buduj narzędzie raz na przebieg i przekazuj dalej.
- **`ctx.emit()` to także podgląd tego, co apka robi**, nie tylko strumień
  odpowiedzi. Apka licząca minutami ma pokazać prompt, o który pyta - tam się
  go dopracowuje. Ale okno postępu ginie razem z zadaniem, więc to, do czego
  wraca się po godzinach, musi zostać w WYNIKU.
- **Nie dopisuj promptów do `content`, który jest chainowany.** Treść scen
  kolorowanki idzie wprost do pola tekstowego albumu i jest parsowana linia
  po linii - prompt zamieniłby się tam w fikcyjne strony do narysowania.
  Takie rzeczy idą do `meta`; szablon artefaktu pokazuje wielolinijkowe
  metadane w zwijanym bloku.
- **`default` na polu tekstowym NIE DZIAŁAŁO** - szablon czytał sam `prefill`,
  więc wartość domyślna żyła wyłącznie w kodzie apki (`inputs.get(x) or "..."`),
  a formularz pokazywał pustkę. Wyglądało to jak niespójność między apkami:
  raz bohatera podawać nie trzeba, raz trzeba. Kolejność jest teraz jawna:
  artefakt bije domyślną, domyślna bije pustkę.
- **`fill_from_artifact` przyjmuje też `meta.<klucz>`**, nie tylko `content`.
  Bohater kolorowanki siedzi w metadanych i bez tego trzeba by go przepisywać
  z ekranu między krokami.
- **Testy sprawdzają teksty z szablonów.** Zmieniasz napis w UI → zaktualizuj asercję.
- **Pliki `.env` wczytuje `core/config.py::load_env`, nie biblioteka.** W kontenerze
  robi to compose; poza kontenerem nie robił tego nikt i plik leżał nieprzeczytany.
  `.env` to profil DOMYŚLNY — działa zawsze. Pozostałe profile mają własny
  `.env.<profil>`, doczytywany PRZED nim i tylko wtedy, gdy profil jest wskazany.
  Trzy warstwy, od najsilniejszej: środowisko procesu → `.env.<profil>` → `.env`.
  Który plik profilu, decyduje `HUB_PROFILE` — ze środowiska, z `.env`, a jak
  nigdzie go nie ma, to `profile:` z `config.yaml`; profil działający i profil
  wczytany zawsze są tym samym. Wyjątkiem jest `COMPOSE_PROFILES`, które musi
  siedzieć w `.env`, bo czyta je CLI compose'a, nieznające warstw.
  Kolejność wczytywania jest odwrotna do siły, bo wygrywa PIERWSZY zapis.
  Testy ustawiają `HUB_SKIP_ENV_FILE=1`, żeby suita nie zależała od Twojej
  konfiguracji.
- **OIDC `identify()` NIE SCHODZI do dev-login, gdy ciasteczko hub_sid jest
  niepoprawne.** Patrz `core/auth.py::identify`: jeśli OIDC jest włączony
  i ciasteczko jest, ale nie przechodzi weryfikacji — koniec, nie schodzimy
  niżej. Inaczej ktoś dopisujący `Cookie: hub_sid=cokolwiek` omijałby
  weryfikację podpisu przez fallback. Zasada ta sama jak przy CF.
- **Stan OIDC siedzi w ciasteczku, nie w pamięci serwera.** `/login/oidc`
  wrzuca state+nonce+PKCE+next jako podpisany JWT w ciasteczku `hub_oidc_state`
  (TTL 10 min). Alternatywa (storage po stronie serwera) wymagałaby trzymania
  stanu krzyżującego się z workerami uvicorna — a tak wszystko mieści się
  w podpisanym blobie, który albo jest, albo go nie ma, i oba warianty są
  bezpieczne. Nie przenoś tego do pamięci procesu.
- **PKCE idzie ZAWSZE, niezależnie od typu klienta w Pocket ID.** OAuth 2.1
  tego wymaga. Dla confidential-client to druga warstwa (pierwsza = sekret),
  dla public-client to jedyna warstwa — ale my i tak jesteśmy confidential.
  `/login/oidc` generuje `code_verifier` (64 bajty, base64url) i wysyła
  `code_challenge=S256(verifier)`. Nie wycinaj tego, nawet jeśli Pocket ID
  pokazuje konfigurację jako „ten client nie wymaga PKCE".
- **Dyskryminacja po `sub`, dopasowanie po mailu, utworzenie dopiero gdy
  żadnego nie ma.** `get_or_create_user(db, Identity)` najpierw szuka po sub,
  potem po mailu, i dopiero wtedy tworzy. Powód: admin zaprasza po mailu
  (bez sub), a pierwszy OIDC login dopełnia sub do istniejącego wiersza.
  Gdyby najpierw szło tworzenie, dostalibyśmy dwa wiersze dla tej samej
  osoby, oba bez entitlementów.
- **httpx w TestClient nie honoruje `Max-Age=0` w cookie jar.** Serwer
  wysyła poprawne `Set-Cookie: hub_sid=""; Max-Age=0`, ale httpx trzyma
  je dalej. W przeglądarce jest w porządku. Test logout-u sprawdza więc
  NAGŁÓWEK odpowiedzi, nie zachowanie następnego żądania. Przy innym
  teście z wylogowaniem — też sprawdzaj nagłówek, nie jar.
- **`verify_session` i `sign_session` używają HS256, ID token Pocket ID
  RS256 — osobne klucze.** `HUB_SESSION_SECRET` to symetryczny klucz NASZEGO
  ciasteczka, nie dzielimy go z nikim. Klucz publiczny Pocket ID bierzemy
  z JWKS po jego `jwks_uri` (discovery). Rotacja `HUB_SESSION_SECRET`
  unieważnia wszystkie bieżące ciasteczka hub_sid, co jest dokładnie tym,
  czego oczekujesz po rotacji.

## Stan projektu (ostatnia aktualizacja: 30.08.2026)

Ta sekcja mówi, co jest **sprawdzone na żywo**, a co tylko napisane. Aktualizuj ją,
gdy coś przejdzie z drugiej kolumny do pierwszej.

**Działa, potwierdzone uruchomieniem na profilu `local`** (Ollama + faster-whisper
na karcie, RTX 5070 Ti):

- Asystent badawczy i wyszukiwarka źródeł: przeklikane na profilu `demo`
  (atrapy), **nie sprawdzone na prawdziwym Tavily ani na modelu lokalnym**.
  Uwaga przy pierwszym uruchomieniu `source_scout`: na atrapie NIC nie zostanie
  przyjęte, bo stub odpowiedzi strukturalnych zwraca dla `bool` wartość False.
  To nie jest usterka - to atrapa, która nie umie oceniać. Do zrobienia przy pierwszym
  uruchomieniu: `TAVILY_API_KEY` w `.env`, potem `auto` i wskazany preset na
  profilu `local`. Uwaga na `ResearchPlan` — zagnieżdżona unia to trudniejszy
  schemat niż `SeoResult`, a `qwen2.5-coder:14b` najlepiej trzyma format JSON.
- Pozostałe 7 apek przeszło pełny przepływ przez HTTP: transkryptor (Whisper lokalnie,
  wybór rozmiaru modelu działa i zmienia wynik), napisy (tłumaczenie z zachowaniem
  znaczników czasu), SEO, Shorty, sceny kolorowanki, album PDF (prawdziwe obrazki
  z AI/ML API, 3 strony A4, bohater spójny między stronami), copywriter.
- `ctx.llm.structured()` na Bieliku, Qwenie i Gemmie — bez ani jednego ponowienia
  walidacji. `phi4-mini-reasoning` **nie nadaje się** (rozpisuje rozumowanie, zjada
  wszystkie trzy próby) i dlatego jest poza katalogiem w `config.yaml`.
- Obraz CPU: zbudowany, kontener wstaje `healthy`.

**Profil `cloud` — sprawdzony wszędzie tam, gdzie da się bez Cloudflare:**

- `tests/test_cloud.py` (32 testy): providery chmurowe, brak wyboru modelu we
  wszystkich formularzach, martwe logowanie deweloperskie, odmowa dostępu bez
  tokenu, nadawanie dostępu przez panel admina, czytelny komunikat przy braku
  klucza API, odmowa startu przy konfiguracji otwierającej huba.
- Kontener `hub-cloud`: zbudowany, wstaje `healthy`, **nie publikuje portu**.
  Sprawdzone z pominięciem tunelu, prosto na adres kontenera: `/admin`
  i `/artifacts` → 401, podrobiony nagłówek z e-mailem → 401. Weryfikacja JWT
  trzyma bez polegania na założeniach o sieci.
- Prawdziwe wywołania LLM przez API zgodne z OpenAI (AI/ML API): zwykłe
  i strukturalne, duży i mały schemat.
- **Trzy najtrudniejsze schematy sprawdzone na żywo na `cloud`** (AI/ML API,
  gpt-4o-mini): `PropozycjaPresetu` (lista modeli zagnieżdżonych),
  `ResearchPlan` (unia z dyskryminatorem BUDOWANA W LOCIE przez `create_model`)
  i `ResearchAnswer` (cytowania po numerze, wszystkie w zakresie). Routing
  unii trafia poprawnie: HN → `hackernews`, publikacje → `academic`,
  "co nowego wczoraj" → `news_search`.
- **Jakość zapytań zmierzona na obu profilach**, tym samym miernikiem
  (ile unikalnych domen i ile wspólnych): gpt-4o-mini 22 domeny z 3 zapytań,
  90% rozłączności; Bielik 22 domeny, 95%. Modele są tu równorzędne, ale
  ZNAJDUJĄ CO INNEGO - Bielik dotarł do segmentu leasingowego i komorniczego,
  którego gpt-4o-mini nie ruszył. Przy zmianie promptu mierz rozłączność,
  nie oceniaj "czy brzmi dobrze".

**Nadal nieuruchomione:**

- **Wdrożenie na serwer.** Profil `cloud` chodzi na prawdziwym tunelu i prawdziwej
  aplikacji Access, ale z laptopa - na serwerze stoi jeszcze stary projekt.
- **`scripts/deploy.sh`** — przeszedł wszystko poza właściwą wysyłką: testy,
  wykrycie brakującego katalogu, próba rsynca na sucho prosto na serwer (90
  plików, nic wrażliwego). Nie był puszczony do końca, bo `/opt/ai-hub` wymaga
  jednorazowego `sudo mkdir` — na tym serwerze nie ma sudo bez hasła.
- **Gitea Actions** — workflow napisany i wysłany, Actions dla repo włączone,
  **runner ISTNIEJE i działa** (`oftionn-runner`, zarejestrowany 23.09.2026,
  60 zadań dziennie dla czterech innych repozytoriów). Stoi na maszynie
  deweloperskiej, która widzi i Giteę, i serwer docelowy przez Tailscale -
  więc stara obawa „runner nie może stać na serwerze" już nie obowiązuje.
  **Ale ai-hub nigdy się nie wdrożył automatycznie:** jego pięć przebiegów
  jest z 30.08 i 16.09, czyli sprzed rejestracji runnera, i wszystkie mają
  status `cancelled` - nie było komu ich wziąć.
  Dziś też by nie przeszedł: workflow oczekuje pięciu sekretów repozytorium
  (`DEPLOY_SSH_KEY`, `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_PORT`,
  `DEPLOY_DIR`), a repo **nie ma ani jednego**. Pozostałe repozytoria używają
  sekretu NA POZIOMIE UŻYTKOWNIKA `VM_WEBAPPS` (klucz SSH) i trzymają
  host/user/port/dir jako jawne `env:` w workflow. **Tego wzorca nie wolno
  skopiować tu żywcem - to repo jest publiczne**, więc adres serwera musi iść
  przez sekret albo zmienną Gitei, nie przez plik w gicie.
- **`groq_asr`** — transkrypcja przez API nietestowana na żywo (lokalny Whisper
  tak). Profil `cloud` używa Groqa, bo ta instancja ma `GROQ_API_KEY`, a nie
  klucz OpenAI. Przy pierwszym uruchomieniu sprawdź OBA wyjścia transkryptora:
  tekst i napisy .srt - segmenty przychodzą tylko przy `response_format:
  verbose_json` i to jest miejsce, w którym najłatwiej o cichy pusty plik.
  `openai_asr` zostaje w rejestrze dla kogoś, kto ma klucz OpenAI.
- **`tavily`** — prawdziwe wyszukiwanie nietestowane; wszystko szło na atrapie.
- **Obraz GPU (`Dockerfile.gpu`)** — nie budowany; testy na karcie szły przez
  `uvicorn` bez Dockera.

Zanim uznasz chmurę za działającą: aplikacja w Zero Trust i `HUB_CF_AUD` → `.env`
na serwerze → `deploy.sh` → czy origin NIE odpowiada z zewnątrz poza tunelem.

**Profil `cloud` bez Cloudflare Access nie wstanie** i tak ma zostać. Kombinacja
`HUB_PROFILE=cloud` + `HUB_DEV_LOGIN=1` + brak `HUB_CF_*` dawała działającego huba
z formularzem „wpisz dowolny e-mail" - za tunelem, razem z panelem admina.
Do lokalnych prób służą profile `demo` i `local`.

**Skąd się wziął ten kształt.** Projekt zastąpił starszy monolit na Gradio
(zarchiwizowany). Stamtąd pochodzą apki: transkryptor, copywriter, SEO, Shorty,
napisy i kolorowanka. Z powtórzeń między nimi wyszły do `core` dokładnie dwie
rzeczy — `srt.py` i provider obrazów — i to jest wzorzec do naśladowania:
najpierw drugie realne użycie, potem abstrakcja.

## Co jest niedokończone

W kolejności, w jakiej ma to być robione:

1. **Uruchomienie profilu `cloud`** — patrz sekcja wyżej.
2. **Uruchomienie asystenta badawczego na prawdziwej wyszukiwarce** — patrz wyżej.
3. **Prawdziwa logika transkryptora i copywritera** — te dwie apki wołają
   `ctx.asr` / `ctx.llm` po najkrótszej linii. Docelowy kod żyje w notebookach
   i zostanie przeniesiony ręcznie.
4. **Trener rozmów NVC — apka sesyjna.** Warstwa sesji w `core` **jest gotowa**
   (`core/routes/sessions.py`, widok `sesja.html`): start z formularza, tury przez
   HTMX, limit per sesja, filtr po `user_id`, sufit `HUB_MAX_TUR`. Została sama
   apka. Kontrakt: `start(ctx, config) -> {state, message}`,
   `step(ctx, state, input) -> {state, message, done}`, `finish(ctx, state) -> dict
   jak z `run()``. Cała złożoność agentów i pamięci siedzi wewnątrz apki — hub widzi
   tylko te trzy funkcje. Agenci muszą wołać `ctx.llm`, nigdy `openai` bezpośrednio.
5. **Pamięć długoterminowa** dla apek sesyjnych (`memories` + pgvector) — dopiero gdy
   trener będzie działał.
6. **Własne UI dla apki** (`"ui": {"type": "custom"}`) — furtka na Gradio przez
   `gr.mount_gradio_app`, opisana w README, ale niezaimplementowana.
7. **Panel admina**: odbieranie dostępu i resetowanie limitów (teraz tylko nadawanie).

## Zasady pracy

- **Każda zmiana w `core/` wymaga testu.** Nowa reguła bezpieczeństwa — test, który
  próbuje ją obejść (wzorzec w `tests/test_auth.py`).
- **Komunikaty dla użytkownika po polsku**, tłumaczone z surowych wyjątków
  (`core/jobs.py::_friendly_error`). Nigdy nie pokazuj traceback w UI - jest do
  obejrzenia pod `/admin/logs`, i to jest jedyne miejsce, gdzie ma być.
- **Logi widzi WYŁĄCZNIE admin.** Zawierają adresy usług wewnętrznych, nazwy
  hostów i tracebacki. Dokładasz cokolwiek do `core/logs.py` - pamiętaj, że tę
  stronę ogląda człowiek w przeglądarce: wartości wyglądające na klucze
  przepuszczaj przez `zamaz()`.
- **README.md aktualizuj razem z kodem** — autor go czyta, to nie jest ozdoba.
- **Jeden plik z zależnościami: `requirements.txt`.** Instaluje je `uv` (w obrazach
  i w `start.sh`, z zejściem na pipa). `uv` jest tu instalatorem, nie drugim systemem
  opisu zależności — pyproject plus lockfile przy tej liczbie paczek dokładałby
  obowiązków, nie pewności.
- **Nie dodawaj zależności bez potrzeby.** Obecne: fastapi, uvicorn, jinja2, sqlalchemy,
  httpx, pyjwt, pyyaml, pillow (składanie kolorowanki w PDF — jedyna rzecz, której
  nie da się zrobić samym httpx). Wszystko inne uzasadnij.
- **Nie wprowadzaj abstrakcji „na zapas".** Zasada autora: przenosisz coś do `core`
  przy DRUGIM realnym użyciu, nie przy pierwszym przeczuciu.
- Komentarze wyjaśniają **dlaczego**, nie co robi linijka.
