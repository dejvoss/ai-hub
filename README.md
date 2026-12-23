# AI Hub

Jedna aplikacja, wiele apek AI. Wspólne: logowanie, limity, wyniki, wybór modelu.
Osobne: to, co każda apka faktycznie robi.

---

## Uruchomienie

```bash
cp .env.example .env
docker compose up --build
```

Jeśli `docker compose` zwraca „unknown command", masz samodzielny plik binarny —
wołaj `docker-compose` z myślnikiem. Argumenty są identyczne, w tym `--profile`.

Wejdź na **http://localhost:8010**, zaloguj się dowolnym mailem.

Działa od razu, bez Ollamy i bez klucza API — na atrapach modeli, żebyś mógł
przeklikać cały przepływ. Prawdziwe modele włączasz niżej.

**Bez Dockera** (jeśli Docker sprawia problemy — zacznij właśnie tutaj):

```bash
./start.sh
```

Tworzy `.venv`, instaluje zależności, wczytuje pliki `.env` i startuje na
http://localhost:8010. To samo środowisko zakłada `./scripts/test.sh`, więc testy
i wdrożenie działają na świeżo sklonowanym repo bez żadnych przygotowań.

### Konfiguracja w warstwach

`.env` to profil **domyślny** — ten, który działa, gdy nie podasz żadnego.
Pozostałe profile dostają własny plik i wczytują się tylko wtedy, gdy je wskażesz:

| siła | źródło | kiedy działa |
|---|---|---|
| najwyższa | środowisko procesu | `HUB_PROFILE=cloud ./start.sh`, `environment:` w compose |
| średnia | `.env.<profil>` | tylko przy wskazanym profilu; nadpisuje `.env` |
| podstawowa | `.env` | zawsze |

```bash
./start.sh                    # profil z .env
HUB_PROFILE=cloud ./start.sh  # .env.cloud doczytany PRZED .env
```

Klucze API wpisujesz raz, w `.env`, i obsługują każdy profil. Plik profilu
zawiera tylko to, co dany profil musi zmienić — brak takiego pliku nie jest
błędem, liczy się wtedy sam `.env`.

### Gdy Docker nie wstaje

Najpierw sprawdź, **czy w ogóle działa** — `docker ps`. Jeśli to zwraca błąd,
problem jest z Dockerem, nie z hubem: uruchom Docker Desktop (macOS/Windows)
albo `sudo systemctl start docker` (Linux).

Jeśli `docker ps` działa, a hub nie odpowiada:

```bash
docker compose up            # BEZ -d, wtedy widzisz błędy
docker compose logs hub
```

Najczęstsze przyczyny:

| Objaw | Przyczyna |
|---|---|
| „connection refused", kontener działa | zmienione mapowanie portów — prawa liczba w `ports:` musi równać się `HUB_PORT` |
| „port is already allocated" | 8010 zajęty; ustaw `HUB_HOST_PORT=8020` w `.env` |
| „env file .env not found" | `cp .env.example .env` |
| kontener startuje i od razu gaśnie | zajrzyj w `docker compose logs hub` — błąd jest w ostatnich liniach |
| zmiana w kodzie „nie działa", choć plik jest zapisany | profile `demo` i `local` montują `core/`, `apps/` i `main.py` z dysku — wystarczy `docker compose restart`. Jeśli mimo to nic: sprawdź `docker exec <kontener> ls /app/core/<plik>.py` |

Rozstrzygnięcie „aplikacja czy sieć" jednym poleceniem:

```bash
docker compose ps        # kolumna STATUS: healthy / unhealthy
```

`healthy` → aplikacja działa, problem jest w mapowaniu portów.
`unhealthy` → problem jest w aplikacji, patrz `docker compose logs hub`.

W obrazie nie ma `curl`? Po przebudowie już jest. W starszym obrazie użyj:

```bash
docker compose exec hub python -c "import httpx;print(httpx.get('http://localhost:8000/healthz').text)"
```

### Co po zmianie: restart czy przebudowa?

Profile `demo` i `local` montują kod z dysku, więc przebudowa jest potrzebna
rzadziej, niż się wydaje:

| zmieniasz | co zrobić |
|---|---|
| `core/*.py`, `apps/*.py`, `main.py` | `docker compose restart` |
| szablon `.html` | nic — Jinja przeładowuje sama |
| `config.yaml` | `restart` (ustawienia czytane raz, przy starcie) |
| `.env` | `up -d` — zmienne wchodzą przy TWORZENIU kontenera, restart ich nie odświeży |
| `requirements.txt`, `Dockerfile*` | `up -d --build` — zależności siedzą w obrazie |

Profil **`cloud` zawsze wymaga przebudowy**: tam kod nie jest montowany, żeby
na serwerze działało dokładnie to, co przeszło testy. Robi to `scripts/deploy.sh`.

---

## Jedyna zasada, której musisz pilnować

> **Apki importują `core`. `core` nigdy nie importuje apek. Apki nigdy nie importują się nawzajem.**

To wszystko. Dopóki tego przestrzegasz, struktura nie ma jak się rozjechać,
a każdą apkę da się później wyprowadzić do osobnego kontenera w jeden dzień.

---

## Co gdzie leży

```
core/            wspólny obwód — piszesz to raz
  config.py        profil demo/local/cloud + warstwy .env
  models.py        5 tabel obsługujących wszystkie apki
  auth.py          kto to jest (Cloudflare Access albo login dev)
  quota.py         ile mu wolno — JEDNO miejsce w całym systemie
  artifacts.py     wyniki + przekazywanie ich między apkami
  srt.py           format napisów — składanie i rozkładanie
  pamiec.py        trwała pamięć w pliku, dzielona na przestrzenie nazw
  zrodla.py        katalog zaufanych źródeł (czytają go DWIE apki)
  providers/       Ollama / OpenAI / Whisper / obrazy / wyszukiwarka —
                   apka nie wie, który z nich działa
  context.py       granica systemu: jedyne, co apka dostaje od huba
  registry.py      loader apek (30 linii zamiast systemu pluginów)
  web.py           szablony i dane wspólne każdej strony
  routes/          trasy HTTP — po jednym module na obszar

apps/            po jednym folderze na apkę
  transcriber/     wzorzec: plik albo nagranie z przeglądarki, zadanie w tle
  copywriter/      wzorzec: przyjmuje wynik innej apki, strumieniuje odpowiedź
  yt_seo/          wzorzec: odpowiedź strukturalna (ctx.llm.structured)
  yt_shorts/       Shorty i momenty „aha" z transkryptu
  subtitles/       tłumacz: tekst albo napisy .srt — dzieli materiał na paczki
  color_scenes/    kolorowanka, krok 1: z tekstu robi listę scen
  color_book/      kolorowanka, krok 2: ze scen robi album PDF
  researcher/      wzorzec: decyzja modelu → wywołanie API → synteza z cytowaniami
  source_scout/    wzorzec: apka, która rozszerza pamięć huba
  company_profile/ wzorzec: pobranie strony + wyciąg z dowodem
  anonimizator/    wzorzec: najpierw regex (deterministyczne wzorce), potem model na resztę

main.py          składa aplikację i podpina routery
scripts/         test.sh, deploy.sh (+ deploy.env poza repo)
.gitea/          workflow wdrożeniowy dla Gitea Actions
tests/           sześć suit — zwykłe skrypty, bez pytest
```

**Test, czy coś należy do `core`:** wyobraź sobie, że kopiujesz ten kod do drugiej
apki. Bez zmiany ani jednej linijki? → `core`. Zmieniłbyś cokolwiek? → zostaje w apce.

Nie przenoś niczego do `core` „na zapas". Przenieś przy **drugim** realnym użyciu.

---

## Jak dodać apkę

Utwórz `apps/moja_apka/app.py`:

```python
MANIFEST = {
    "slug": "moja-apka",
    "name": "Moja apka",
    "description": "Co robi.",
    "icon": "★",
    "kind": "task",
    "cost": 1,
    "accepts": ["transcript"],       # co przyjmuje z innych apek
    "produces": "text",              # co produkuje
    "uses": "llm",                   # llm / asr / images — z którego katalogu
                                     # hub ma pokazać wybór modelu
    "inputs": [                      # hub sam wygeneruje z tego formularz
        {"name": "tekst", "type": "textarea", "label": "Tekst", "required": True},
        # typy pól: text, textarea, select, multiselect, file
        # `default` działa w każdym z nich; `fill_from_artifact` wypełnia pole
        # z przekazanego artefaktu — `"content"` albo `"meta.<klucz>"` — i bije
        # wartość domyślną
        # `options` może być FUNKCJĄ — wtedy hub rozwija ją przy renderowaniu
        # formularza, więc lista może się zmieniać bez restartu huba
    ],
}

def run(ctx, inputs: dict) -> dict:
    wynik = ctx.llm.complete(f"Zrób coś z: {inputs['tekst']}")
    return {"type": "text", "title": "Wynik", "content": wynik}
```

Restart huba. Apka jest na dashboardzie, ma formularz, limity, zapis wyników
i przyciski przekazywania do innych apek.

Nie napisałeś: logowania, limitu, uploadu, HTML-a, wątków, obsługi błędów,
wyboru między Ollamą a OpenAI.

---

## Usługi zewnętrzne (n8n, Nextcloud, Immich)

To zwykłe linki — hub ich nie uruchamia, więc nie mają limitów ani artefaktów.
Dodajesz je w `config.yaml`, nie w szablonie:

```yaml
links:
  - name: n8n
    url: https://n8n.example.com
    desc: Self-hosted workflow automation
    tag: n8n
    visible: admin      # albo: all
```

`visible: admin` jest **domyślne i celowe** — n8n czy Nextcloud to Twoja
infrastruktura, a nie coś, co ma zobaczyć biuro księgowe wchodzące na demo.
Ustaw `all`, jeśli dana usługa ma być widoczna dla wszystkich zalogowanych.

Licznik „N services online" w topbarze liczy apki widoczne dla tego użytkownika
plus jego linki — więc dla klienta pokaże jego dwie apki, a dla Ciebie wszystko.

---

## Wdrożenie na serwer

```bash
cp scripts/deploy.env.example scripts/deploy.env   # raz: adres serwera, klucz
./scripts/deploy.sh
```

`scripts/deploy.env` jest w `.gitignore` — repozytorium jest publiczne, więc
adres serwera nie ma w nim czego szukać. W CI te same wartości podajesz jako
sekrety, nie plikiem.

Wysyła projekt przez rsync i restartuje kontenery profilu `cloud`. Pięć rzeczy,
które robi sam, żeby nie trzeba było o nich pamiętać:

1. **Odpala testy** i przerywa, jeśli któraś suita padnie. Chodzą na atrapach,
   więc nie potrzebują ani serwera, ani kluczy.
2. **Sprawdza katalog docelowy** — `rsync` utworzy go tylko wtedy, gdy ma prawo
   zapisu w katalogu nadrzędnym, a w `/opt` zwykle nie ma. Zamiast niejasnego
   błędu rsynca dostajesz gotowe polecenie do wklejenia.
3. **Pokazuje próbę na sucho** — widzisz, co poleci i co zniknie, zanim
   cokolwiek się wydarzy.
4. **Sprawdza konfigurację na serwerze** — czy są `.env` i `.env.cloud` oraz czy
   ten drugi ma wypełnione `HUB_CF_TEAM_DOMAIN`, `HUB_CF_AUD` i `TUNNEL_TOKEN`.
   Bez nich hub **celowo** odmawia startu, a wdrożenie kończyłoby się dopiero po
   90 sekundach komunikatem „kontener się nie zgłosił" — z prawdziwym powodem
   ukrytym w logach.
5. **Czeka na healthcheck** zamiast zakładać, że skoro kontener wstał, to działa.

Wykrywa też, czy na serwerze compose jest wtyczką (`docker compose`), czy osobnym
plikiem binarnym (`docker-compose`) — obie formy działają.

Katalog docelowy zakładasz **raz, ręcznie**, bo `/opt` należy do roota:

```bash
ssh -p <port> <user>@<serwer> 'sudo mkdir -p /opt/ai-hub && sudo chown $USER:$USER /opt/ai-hub'
```

`data/` i `.env*` są wyłączone z synchronizacji — baza i klucze zostają na
serwerze nietknięte. Katalog docelowy jest **celowo inny niż starej aplikacji**:
rsync leci z `--delete`, więc wysłanie w jej katalog skasowałoby ją razem z danymi.

### Automatyczne wdrożenie z Gitea (opcjonalne)

`.gitea/workflows/deploy.yml` wdraża po każdym pushu na `main`. Wymaga jednak
**runnera** — Gitea sama niczego nie wykona. Przy topologii, w której serwer nie
widzi Gitei, runner musi stać na trzeciej maszynie tylko po to, żeby przepchnąć
pliki dalej; wtedy `./scripts/deploy.sh` z palca robi to samo bez dodatkowej
infrastruktury. Workflow zostaje na wypadek, gdyby runner kiedyś się pojawił.

**Gdzie postawić runnera.** Musi widzieć dwie rzeczy naraz: Gitea (żeby pobrać
zadanie) i serwer docelowy (żeby wysłać pliki). Jeśli Gitea stoi w sieci
prywatnej — np. za Tailscale — a serwer jej nie widzi, to **runner nie może stać
na serwerze docelowym**. Wtedy właściwe miejsce to maszyna po stronie Gitei,
najlepiej ta, która i tak chodzi bez przerwy.

```bash
# na maszynie widzącej Gitea i serwer
docker run -d --restart always --name act-runner   -v /var/run/docker.sock:/var/run/docker.sock   -v $PWD/runner-data:/data   -e GITEA_INSTANCE_URL=http://<gitea>:3000   -e GITEA_RUNNER_REGISTRATION_TOKEN=<token z Settings → Actions → Runners>   gitea/act_runner:latest
```

**Sekrety repozytorium** (Settings → Actions → Secrets): `DEPLOY_SSH_KEY`
(klucz prywatny w całości), `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_PORT`,
`DEPLOY_DIR`.

Do CI zrób **osobny klucz SSH**, tylko do wdrożeń — nie wgrywaj tam klucza,
którym logujesz się do wszystkiego. Workflow reaguje wyłącznie na push do `main`
i na ręczne uruchomienie; nie odpala się z pull requestów, więc sekrety nie
trafiają w cudze ręce.

Sam workflow nic nie robi ręcznie — woła `scripts/deploy.sh --yes`, czyli tę samą
drogę co uruchomienie z palca. Testy przechodzą tak samo, a nieudana suita
zatrzymuje wdrożenie.

---

## Przekazywanie danych między apkami

Apki nie wiedzą o sobie nawzajem. Kojarzy je hub — po typach artefaktów:

- transkryptor deklaruje `produces: "transcript"`
- copywriter deklaruje `accepts: ["transcript", "text"]`
- pod każdą transkrypcją pojawia się przycisk **„Wyślij do: Copywriter"**

Nowa apka przyjmująca `transcript` automatycznie dołącza do tego przycisku.
Zero zmian w istniejącym kodzie.

Tą samą drogą idzie wybór modelu: apka deklaruje `uses`, a hub pokazuje katalog
tego providera, którego apka faktycznie używa — transkryptorowi rozmiary
Whispera, apkom tekstowym modele językowe, a kolorowance nic, bo ta tylko
rysuje. Model spoza katalogu jest ignorowany, bo pole formularza to dane od
użytkownika.

Treść nigdy nie jest przesyłana między apkami — przekazywane jest `artifact_id`.
Dzięki temu dostajesz też historię pochodzenia: audio → transkrypt → 3 wersje tekstu.

Łańcuchy, które działają dzisiaj:

```
nagranie → Transkryptor (tekst)   → Copywriter / YouTube SEO / YouTube Shorty
         → Transkryptor (napisy)  → Tłumacz → plik .srt z czasami
tekst    → Tłumacz                → plik .txt → Copywriter
tekst    → Kolorowanka: sceny     → Kolorowanka: album PDF
temat    → Asystent badawczy      → Copywriter / Kolorowanka: sceny
temat    → Źródła: znajdź i sprawdź → katalog → widać w Asystencie badawczym
```

**Transkryptor nie wymaga pliku z dysku** — obok pola upload są przyciski
„Nagraj z mikrofonu" i „Nagraj z kamery". Nagranie ląduje w tym samym polu co
plik wgrany ręcznie, więc serwer o nagrywaniu nic nie wie i nie doszła ani
jedna trasa; apka dostaje ścieżkę tak samo jak zawsze. Wymaga HTTPS albo
localhost — bez tego przeglądarka nie da dostępu do mikrofonu i panel mówi
o tym wprost, zamiast pozwalać klikać przycisk kończący się odmową.

**Tłumacz sam rozpoznaje, co dostał.** Treść, która parsuje się jako SRT,
jest tłumaczona wpis po wpisie z zachowaniem znaczników czasu i wychodzi jako
`.srt`; wszystko inne idzie jako zwykły tekst, dzielony na akapitach, i wychodzi
jako `.txt` z przełącznikiem widoku. Nie ma pola „tryb", bo to jest pytanie
o coś, co widać w treści. Slug apki został `subtitles` mimo zmiany nazwy — po
nim idą uprawnienia w bazie i przypisanie starych wyników.

Zwróć uwagę na drugi wiersz: transkryptor ma przełącznik „tekst / napisy .srt",
a hub sam podpowiada tłumacza, bo wynik jest wtedy artefaktem typu `subtitles`,
nie `transcript`. Ta sama apka, inne wyjście, inny łańcuch — bez żadnego `if`
po stronie huba.

**Bohater jest jeden i podaje się go tak samo w obu krokach.** Pole „Bohater"
ma tę samą wartość domyślną w scenach i w albumie, a przy przekazaniu artefaktu
wypełnia się samo — tym, czego użyto przy układaniu scen. **Zdjęcie referencyjne
jest nieobowiązkowe**: z nim model trzyma się wyglądu z fotografii i ten sam pies
wraca na każdej stronie, bez niego rysuje z opisu, a wynik mówi o tym wprost.
Wcześniej sceny miały bohatera domyślnego, a album wymagał zdjęcia — ta sama
postać, dwa różne wymagania.

Trzeci wiersz jest dwuetapowy celowo. Sceny kosztują grosze, obrazki kosztują
naprawdę — więc listę scen dostajesz do ręki i poprawiasz ją w polu tekstowym,
zanim uruchomisz rysowanie. To jest ta edytowalna tabelka z poprzedniej wersji,
tyle że wynik zostaje w historii i można do niego wrócić.

**Wynik tekstowy dostaje przełącznik „Czytelnie / Tekst źródłowy".** Apki
zwracają markdown, a hub składa go do czytania: nagłówki, listy, pogrubienia
i klikalne źródła. Surowy tekst zostaje pod przyciskiem, bo bywa potrzebny do
skopiowania gdzie indziej. Przełącznik pojawia się tylko przy typie `text` —
napisy `.srt` i lista scen mają się trzymać dokładnego układu linii.

Renderer (`core/markdown.py`) obsługuje tylko to, co apki faktycznie produkują,
i **ucieka wszystkie znaki, zanim dołoży własne znaczniki**. To nie jest
ostrożność na wyrost: tytuły i fragmenty w raporcie badawczym pisze ktoś obcy,
bo pochodzą z przeszukanych stron.

**Wynik, który jest plikiem** (PDF kolorowanki, napisy .srt), dostaje przycisk
„Pobierz plik". Apka zapisuje go przez `ctx.artifacts.store_bytes(".pdf", dane)`
i zwraca `"path"` — hub nie wyda pliku spoza własnego magazynu i nigdy nie pokaże
cudzego.

---

## Asystent badawczy — decyzja modelu, wykonanie kodem

Ta apka jest wzorcem dla wszystkiego, co ma sięgnąć po świat zewnętrzny. Trzy
fazy, ostro rozdzielone:

**1. Discovery — model decyduje, ale w ramach, które mu narzucasz.**
Zamiast wypisywać narzędzia w prompcie i liczyć, że model wybierze dobrze,
dajesz mu do wypełnienia formularz:

```python
tool: Annotated[
    Union[WebSearchTool, NewsSearchTool, DomainSearchTool],
    Field(discriminator="tool_name"),
]
```

Model musi wybrać **dokładnie jedno**. Nie może wymyślić czwartego narzędzia
ani własnego parametru, bo `domain_preset` to `Literal["hackernews",
"academic", "python"]` — logika biznesowa zaszyta w typie, nie w prośbie.

**2. Execution — zwykły `if`, zero magii.**
Kod bierze decyzję i woła `ctx.search`. Wygląda gadatliwie i taki ma być: to
jedyne miejsce, w którym da się dołożyć cache, ponowienia albo limit kosztów,
i jedyne, o którym wiadomo na pewno, co zrobi.

**3. Synthesis — model pisze, ale musi się wylegitymować.**
Znalezione strony dostają numery i wjeżdżają do promptu zamknięte w tagu
`<sources>`. Model cytuje numerem (`[1]`, `[3]`), a nie adresem — tytuł i URL
bierzemy z własnej listy. Zmyślony link jest nie do odróżnienia od prawdziwego;
zmyślony numer wypada przy sprawdzeniu.

Treść ze stron internetowych to tekst od kogoś obcego. Zamknięcie go w tagu
i napisanie modelowi wprost, że to dane, a nie polecenia, **utrudnia** prompt
injection. Nie wyklucza go.

Formularz ma pole „Gdzie szukać". Przy `auto` narzędzie wybiera model —
i to jest właściwy tryb. Przy wskazanym źródle model dostaje jedno zadanie:
zamienić zdanie na hasło do wyszukiwarki. Skoro użytkownik już powiedział,
czego chce, nie ma czego zgadywać.

Zaufane źródła siedzą w `apps/researcher/sources.py` — słownik preset → domeny.
Dopisanie Nature do „academic" to jedna linia i **żadnej zmiany w prompcie**.

Wynikiem jest odpowiedź z cytowaniami, a pod nią **wszystkie** znalezione
źródła, także te, których synteza nie zacytowała: dostajesz wniosek i materiał
do własnej oceny. Raport zapisuje się też jako plik `.md`.

**Sam asystent też szuka wielojęzycznie** — ta sama lista „Języki źródeł".
Agent układa warianty zapytania w wybranych językach, przeszukuje każdy,
a wyniki scala i sortuje po trafności. Poprawia to więc, KTÓRE źródła trafią
do raportu, a nie ich liczbę — koszt syntezy się nie zmienia. Zaznaczenie
jednego języka pomija wywołanie modelu układające warianty.

Wymaga `TAVILY_API_KEY` poza profilem `demo`. Sprawdzenie:
`python tests/test_research.py` (165 testów).

### Katalog źródeł, który agent sam rozszerza

Lista zaufanych domen nie jest już stałą w kodzie — to **pamięć**. Apka
„Źródła: znajdź i sprawdź" przyjmuje opis tego, czego szukasz („aukcje sprzętu
komputerowego z likwidacji firm", „nowe czasopisma o psychologii poznawczej"),
znajduje strony, które takie materiały publikują, i dopisuje sprawdzone do
katalogu. Nowy zestaw pojawia się w polu „Gdzie szukać" asystenta **bez
restartu huba**, a moduł Discovery od razu wie, kiedy po niego sięgnąć.

**Języki wybierasz Ty, nie model.** W formularzu jest lista wielokrotnego
wyboru (domyślnie polski i angielski, maksymalnie cztery — każdy to osobne
wyszukiwanie i osobna próba, więc koszt rośnie wprost). Model układa hasła
w dokładnie tych językach, dobierając terminy realnie używane na tamtejszych
stronach: polskie „aukcje syndyka" to po niemiecku `Insolvenzverwertung`,
a nie kalka polskiej frazy. Przy temacie czysto lokalnym — przepisy, ogłoszenia
z polskiego rynku — zostaw sam polski.

**Próba weryfikacyjna też jest wielojęzyczna** — i to nie jest szczegół.
Niemiecka giełda odpytana polskim zapytaniem zwraca zero wyników i wypadłaby
jako „bezużyteczna". Wielojęzyczne szukanie bez wielojęzycznej próby
wyrzucałoby więc dokładnie te źródła, dla których je włączono.

**Zasady budowy zapytań, czyli gdzie leży cała optymalizacja.** Model
zostawiony sam sobie parafrazuje temat użytkownika: pisze pięć wariantów tego
samego zdania, które trafiają dokładnie tam, gdzie trafiłoby jedno. Prompt
każe mu więc najpierw **rozłożyć temat na wymiary** — przedmiot, zdarzenie,
mechanizm, aktor — a potem ułożyć każde zapytanie z **innej kombinacji**.

Zmierzone na żywym API dla „aukcje sprzętu komputerowego z likwidacji firm":

| zapytanie | trafiło w |
|---|---|
| syndyk sprzedaż ruchomości przetarg ogłoszenia | licytacjesyndyka.pl, syndykaukcje.pl, otoprzetargi.pl |
| giełda sprzętu poleasingowego serwis | aukcje.efl.com.pl, poleasingowe.pl, millennium-leasing.pl |
| licytacje komornicze elektronika portal | licytacje.komornik.pl, currenda.pl |

**20 unikalnych domen z trzech zapytań, dwie wspólne** — trzy rozłączne
segmenty rynku: syndycy, leasing, komornicy. Jedno hasło znalazłoby tylko
pierwszy. Pozostałe zasady: terminologia branżowa i prawna zamiast potocznego
opisu (strony piszą „obwieszczenie o sprzedaży z wolnej ręki", nie „fajne
okazje"), żadnych nazw własnych ani modeli sprzętu, bo te znajdą pojedyncze
ogłoszenie zamiast miejsca, które publikuje ich setki.

**Dwa rodzaje zapytań, których nie wolno mylić.** `szukanie` szuka STRON
i zawiera wyraz o charakterze miejsca („serwis", „portal", „giełda").
`proba` sprawdza TREŚĆ jednej strony i takich wyrazów mieć **nie może** —
wykonujemy ją wewnątrz konkretnej domeny, gdzie pytanie „gdzie to jest"
zawęża wynik do zera. Sprawdzone: ta sama strona na „licytacja komputery
laptopy monitory" zwraca **zero**, a na „sprzedaż majątku upadłego
ruchomości" — **cztery**. Dlatego prób też jest kilka, w różnych
sformułowaniach: jedno nietrafione hasło potrafi odrzucić dobre źródło.

Budżet ma twarde granice, bo mnożenie jest tu bezlitosne: trzy języki po pięć
zapytań to piętnaście wyszukiwań szerokich i sześćdziesiąt prób. Stąd limity
zapytań na język i prób na kandydata, obie w stałych na górze `app.py`.

**Zestaw wybiera się z katalogu, a nie wymyśla za każdym razem.** Nazwa
zestawu była zwykłym polem tekstowym i model przy każdym uruchomieniu układał
ją od nowa: `likwidacje-firm`, `likwidacje-sprzetu-komputerowego`,
`sprzet-komputerowy-licytacje` — trzy zestawy na jedną rzecz, każdy po trzy
domeny. Agent szuka w **jednym** zestawie naraz, więc takie rozbicie znaczy,
że przy każdym pytaniu widzi jego trzecią część.

Teraz to zwrotnica w typie, nie prośba w prompcie: model wybiera między
„dopisz do istniejącego" a „utwórz nowy", a przy pierwszym wariancie nazwa
jest `Literal` zbudowanym z katalogu. Nie może więc wskazać zestawu, którego
nie ma, ani przekręcić nazwy istniejącego — walidacja odrzuci jedno i drugie,
zamiast po cichu założyć czwarty. Etykieta i opis przy dopisywaniu pochodzą
**z katalogu**, nie od modelu, żeby ten sam zestaw nie dostał dwóch nazw.

**Dwie rzeczy pilnuje kod, bo prompt ich nie dopilnował.** Model dokładał
języki, o które nikt nie prosił (poproszony o polski oddał cztery), więc
nadmiar jest odcinany. I gubił PRZEDMIOT w co drugim zapytaniu — „sprzedaż
majątku upadłego ruchomości" znajdzie giełdę maszyn budowlanych i uzna ją za
źródło sprzętu komputerowego. Nie da się tego sprawdzić w kodzie dla dowolnego
języka, ale da się **zagwarantować jedną próbę, w której przedmiot na pewno
jest: własne słowa użytkownika**. Idzie pierwsza.

**Weryfikacja jest empiryczna, nie promptowa.** To jest tu najważniejsze,
bo agent zapisuje bez pytania o zgodę:

0. Model układa **kilka różnych zapytań na język**, w dwóch rodzajach —
   szukające STRON i sprawdzające TREŚĆ. Szczegóły niżej.
1. Kandydaci pochodzą z **adresów faktycznie zwróconych** przez wyszukiwarkę —
   model ich nie wymyśla, bo zmyślonej domeny nie da się odróżnić od prawdziwej.
2. Odpadają wyszukiwarki, serwisy społecznościowe i skracacze adresów.
   Domeny **już obecne w katalogu** też nie idą na próbę — ale raport je
   wymienia osobno („pominięte, są już w katalogu"), bo cicho pominięta
   strona wygląda jak przeoczenie agenta, a nie jak działająca pamięć.
3. Każdy kandydat dostaje **próbne wyszukiwanie ograniczone do swojej domeny**,
   zapytaniem o treść, powtarzane w każdym języku aż do pierwszego trafienia.
   Kto nie ma **nic** w żadnym z nich, odpada **w kodzie** — model nie dostaje
   szansy, żeby go bronić. Kod rozstrzyga tylko przypadek jednoznaczny;
   o tym, czy jedno trafienie wystarcza, decyduje model, który widzi ich liczbę.
4. Dopiero ci, którzy przeszli próbę, idą do oceny modelu — już z dowodami:
   listą tego, co ta domena realnie zwróciła. Model **musi wskazać tytuł
   konkretnego znaleziska**, które potwierdza temat; bez niego źródło nie
   przechodzi, choćby napisał „przydatne". To sito wzięło się z prawdziwego
   przebiegu, w którym przyjmował domeny opisywane własnymi słowami jako
   „potencjalnie oferuje" i „nie specjalizuje się".

Sam prompt zawsze byłby słaby, bo model ocenia wtedy stronę z pamięci sprzed
roku. Punkt 3 jest tym, co odróżnia weryfikację od życzenia.

**Źródła dodajesz też ręcznie — w `/admin`.** Panel wymienia cały katalog
(z podziałem na wbudowane i dopisane, ze śladem kto dopisał), pozwala dodać
własny zestaw i usunąć dopisany. **Tylko administrator**: katalog steruje
każdym wyszukiwaniem w hubie, więc to konfiguracja instancji, nie prywatna
notatka — a wpis z ręki, w odróżnieniu od automatycznego, nie przechodzi
żadnej weryfikacji. Dopisanie do istniejącej nazwy **poszerza** ją o nowe
domeny, nie podmienia.

### Trzy warstwy katalogu, i dlaczego trzy

| warstwa | gdzie | kto zmienia | jedzie na serwer |
|---|---|---|---|
| wbudowana | kod (`core/zrodla.py`) | wydanie huba | tak |
| trwała | `config.yaml`, sekcja `zrodla:` | Ty, ręcznie | **tak** |
| instancji | `data/pamiec/researcher.zrodla.yaml` | agent i panel | **nie** |

Środkowa warstwa istnieje z konkretnego powodu: `data/` jest **wyłączone
z wdrożenia**, bo rsync leci z `--delete` i skasowałby bazę na serwerze.
Bez niej wszystko, czego agent nauczył się na maszynie roboczej, zostawało
na niej, a serwer startował z pustym katalogiem i asystent nie miał gdzie
szukać.

Ścieżka utrwalania jest więc taka: **agent znajduje → Ty przeglądasz w panelu
→ sprawdzone przenosisz do `config.yaml`**. Panel `/admin` wypisuje gotowy
blok YAML do wklejenia, żeby nie przepisywać domen z ekranu. Wpisy z configu
są, jak wbudowane, tylko do odczytu — kasuje się je z pliku, nie z panelu —
ale pamięć instancji może je **poszerzyć** o nowe domeny, zachowując etykietę.

Katalog instancji leży w `data/pamiec/researcher.zrodla.yaml` — poza repozytorium,
przeżywa restart, da się poprawić edytorem. Każdy wpis niesie ślad: kto,
kiedy i po co dopisał. Presety wbudowane (`hackernews`, `academic`, `python`)
są w kodzie i pliku nie dotykają, więc ich poprawka dojeżdża z wersją.

Koszt jednego uruchomienia to szerokie wyszukiwanie plus do sześciu prób —
liczy się to inaczej niż zwykłe pytanie, stąd osobny limit czasu.

### Pamięć: mechanizm w `core`, znaczenie w apce

`core/pamiec.py` daje `Katalog(przestrzeń)` — jedna przestrzeń, jeden plik.
Separacja jest fizyczna, nie umowna:

```python
Katalog("researcher.zrodla")        # katalog źródeł, dzielony przez dwie apki
Katalog("nvc.agent-empatii")        # jeden agent z pięciu w jednej apce
Katalog("nvc.agent-podsumowan")     # drugi — nie widzi pamięci pierwszego
```

Podział jest taki: **mechanizm** (zapis atomowy, blokady, przestrzenie,
walidacja nazw) należy do `core`, bo potrzebuje go każda apka. **Znaczenie**
wpisów zostaje w apce — schemat pamięci trenera rozmów nie mówi nic apce
badawczej. `core/zrodla.py` jest w `core` wyłącznie dlatego, że czytają go
dwie apki; gdyby korzystał z tego sam badacz, zostałby u niego.

To nie zastępuje ani `app_sessions.state` (stan trwającej rozmowy, ginie
z sesją), ani pamięci z wyszukiwaniem po znaczeniu (`memories` + wektory,
patrz koniec tego pliku).

---

## Lokalnie vs w chmurze

```yaml
# config.yaml
profile: demo      # albo: local, cloud
profiles:
  demo:   { llm: echo,   asr: dummy,         images: dummy_images, search: dummy_search, allow_model_choice: true }
  local:  { llm: ollama, asr: whisper_local, images: aiml_images,  search: tavily,       allow_model_choice: true }
  cloud:  { llm: openai, asr: groq_asr,      images: aiml_images,  search: tavily,       allow_model_choice: admin }
```

`allow_model_choice` decyduje, kto widzi wybór modelu, i ma **trzy** wartości —
te same co `visible` przy linkach:

| wartość | kto widzi |
|---|---|
| `true` | wszyscy — profil roboczy, gdzie porównywanie modeli jest sensem pracy |
| `admin` | tylko administrator — profil produkcyjny |
| `false` | nikt |

Na `cloud` jest `admin`, bo obie skrajności są tam złe: klient nie ma powodu
wiedzieć, co to `gpt-4o-mini`, ale ktoś utrzymujący instancję musi móc
sprawdzić, **czy słabszy wynik to wina promptu, czy modelu** — bez przestawiania
profilu dla wszystkich naraz. Reguła obowiązuje też przy uruchomieniu, nie tylko
przy rysowaniu formularza: brak pola w HTML-u nikomu nie przeszkadza dopisać go
do żądania.

Albo przez środowisko: `HUB_PROFILE=cloud`.

Apka woła `ctx.llm.complete(...)` i nie wie, co jest pod spodem. Ten sam kod
działa na Twoim sprzęcie i w chmurze — **bez gałęzi `if`**.

### Trzy profile, trzy polecenia

| profil | polecenie | co dostajesz |
|---|---|---|
| `demo` | `docker compose --profile demo up` | atrapy modeli, nic nie trzeba instalować |
| `local` | `docker compose --profile local up` | obraz CUDA: Whisper na karcie, Ollama z Twojego komputera |
| `cloud` | `docker compose --profile cloud up -d` | obraz CPU + tunel Cloudflare |

Bez flagi wstaje ten profil, który masz w `.env` — świeżo sklonowane repo ma tam
`demo`, więc samo `docker compose up` działa od razu na atrapach.

Każda usługa w `docker-compose.yml` ma profil, więc dwie nigdy nie wstaną naraz
na tym samym porcie. Bez flagi decyduje `COMPOSE_PROFILES` z `.env`, ustawione na
`${HUB_PROFILE}` — czyli ta sama linia wybiera profil huba i zestaw kontenerów,
i nie da się ustawić dwóch różnych w dwóch miejscach.

**Ollama nie jest kontenerem.** Uruchamiasz ją u siebie:

```bash
ollama serve
ollama pull SpeakLeash/bielik-11b-v3.0-instruct:Q5_K_M
```

Kontener sięga do niej przez `host.docker.internal` (compose dokłada wpis
`host-gateway`, bo Linux nie ma tej nazwy domyślnie). Dzięki temu modele
pobierasz raz i korzysta z nich hub, notebooki i wszystko inne.

**Ollama domyślnie słucha tylko na `127.0.0.1` — i wtedy kontener jej nie
widzi.** Z Twojego komputera działa bez zarzutu, więc wygląda to na usterkę
huba, a nie na sieć. Sprawdzenie zajmuje sekundę:

```bash
ss -ltnp | grep 11434        # 127.0.0.1:11434 = kontener nie dosięgnie
curl http://172.17.0.1:11434/api/tags   # z hosta, na adres mostka dockerowego
```

Otwarcie jej na kontenery (systemd):

```bash
sudo systemctl edit ollama.service
# [Service]
# Environment="OLLAMA_HOST=0.0.0.0:11434"
sudo systemctl restart ollama
```

Jeśli po tym z kontenera nadal leci **timeout, a nie „connection refused"**,
odcina zapora — pakiety z mostka dockerowego są porzucane, nie odrzucane:

```bash
sudo ufw allow from 172.16.0.0/12 to any port 11434 proto tcp
```

**Nie `allow in on docker0`** — kontener compose'a siedzi we własnej sieci,
na mostku `br-...`, a nie na `docker0`. Regułę po podsieci obejmie każdy
mostek dockerowy, także ten, który powstanie jutro.

Najprostsza droga, gdy chcesz tylko coś sprawdzić: **odpal huba bez Dockera**
(`./start.sh`). Wtedy `localhost` z `.env` znaczy dokładnie to, co powinien,
i żadna z tych dwóch rzeczy nie ma znaczenia.

`faster-whisper` jest w `requirements.txt` zakomentowany, bo waży ~500 MB, a obraz
CPU i profil `demo` go nie potrzebują. Nie musisz nic robić: obraz GPU instaluje go
sam, a `./start.sh` dokłada go przy profilu `local`, jeśli go brakuje.

Jeśli transkrypcja na profilu `local` nagle przestaje działać na maszynie,
na której przed chwilą działała — **zrestartuj kontener** (`docker restart
ai-hub-local`). `systemctl daemon-reload` na hoście (robi to np. snapd przy
aktualizacji) odbiera działającym kontenerom prawa do `/dev/nvidia*`; karta
jest wtedy sprawna, a hub widzi ją tak samo jak jej brak. Komunikat w interfejsie
mówi to wprost. Żeby nie wracało: `"exec-opts": ["native.cgroupdriver=cgroupfs"]`
w `/etc/docker/daemon.json` i restart Dockera.

Razem z nim instalujemy **`requests`**, choć wygląda to na zbędne: `faster-whisper`
importuje go, ale nie deklaruje — liczył, że przyjdzie z `huggingface_hub`, a ten
w wersji 1.x przesiadł się na `httpx`. Bez tego paczka jest zainstalowana,
a wywala się dopiero przy pierwszej transkrypcji.

**Profil `cloud`** czyta `.env.cloud` (obok wspólnego `.env`):

```bash
# .env.cloud
HUB_PROFILE=cloud
HUB_DEV_LOGIN=0                     # 1 na tym profilu = hub odmawia startu
TUNNEL_TOKEN=eyJ...                 # panel Cloudflare; to JEST sekret
HUB_CF_TEAM_DOMAIN=twojzespol.cloudflareaccess.com
HUB_CF_AUD=...                      # Access → Applications → [apka] → AUD Tag
```

`TUNNEL_TOKEN` nie ma przedrostka `HUB_`, bo czyta go **cloudflared, nie hub**,
i trafia do kontenera przez `env_file`. Nie podstawiaj go przez `${...}`
w `docker-compose.yml`: te podstawienia robi CLI compose'a, które czyta wyłącznie
`.env` — token z `.env.cloud` byłby dla niego pusty, a cloudflared dostałby gołe
`--token`, wypisał pomoc i zakończył się z kodem 0 w pętli restartów.

Usługa `hub-cloud` celowo **nie publikuje żadnego portu** — jedyna droga do niej
prowadzi przez tunel, więc weryfikacji Cloudflare Access nie da się obejść
wejściem prosto na IP serwera.

**W panelu Zero Trust jako origin wpisz `http://hub-cloud:8000`.** To nazwa usługi
z `docker-compose.yml`, rozwiązywana wewnątrz sieci `cloud`. Adres origin jest
konfiguracją tunelu po stronie Cloudflare, nie plikiem w repo — przy przejęciu
istniejącego tunelu po innej aplikacji trzeba go zmienić ręcznie, inaczej tunel
połączy się poprawnie, a każde żądanie skończy się błędem 502.

**Jeden tunel = jeden działający origin, niezależnie od liczby maszyn.**
Konektory tego samego tunelu są równorzędnymi replikami: Cloudflare wysyła każde
żądanie do dowolnej z nich i **nie ma ustawienia „kieruj ruch tylko na tę
maszynę"**. Jeśli ten sam token chodzi na laptopie i na serwerze, a tylko jedna
z maszyn ma kontener wpisany w regułach, część żądań kończy się błędem 502 —
losowo, co wygląda na usterkę aplikacji. Objaw: `cloudflared` nie loguje żadnych
błędów, a hub nie widzi żądań w ogóle.

Rozpoznasz to po licznikach konektora:

```bash
docker run --rm --network ai-hub_cloud busybox \
  wget -qO- http://ai-hub-tunnel:20241/metrics | grep total_requests
```

Zero albo liczba znacznie mniejsza od ruchu, który generujesz, znaczy, że resztę
obsługuje inny konektor. Rozwiązanie: zatrzymaj tunel tam, gdzie aplikacji nie
ma — albo załóż osobny tunel dla środowiska testowego.

**Który klucz czyta hub, decyduje `api_key_env` w `config.yaml`, nie nazwa
providera.** Klasa `OpenAICompatLLM` obsługuje OpenAI, AI/ML API, Groka
i Together — mówią tym samym protokołem. Przełączenie to dwie linie:

```yaml
providers:
  openai:
    base_url: https://api.aimlapi.com/v1   # skasuj obie linie, żeby wrócić
    api_key_env: AIMLAPI_KEY               # na OpenAI i OPENAI_API_KEY
```

Sam klucz w `.env` **nie wystarczy** — dopóki `api_key_env` mówi
`OPENAI_API_KEY`, hub szuka właśnie jej i nie zgadnie, że masz inną. Gdy
klucza brakuje, komunikat nazywa tę zmienną, którą hub faktycznie czyta,
więc widać to od razu zamiast po godzinie.

To repozytorium ma `openai` ustawione na **AI/ML API**. Sprawdzone tam:
przechodzą i zwykłe odpowiedzi, i tryb JSON, którego wymaga
`ctx.llm.structured()`.

Osobno swój klucz mają: obrazy (`AIMLAPI_KEY`), wyszukiwarka
(`TAVILY_API_KEY`) i transkrypcja (`GROQ_API_KEY`).

**Transkrypcja na `cloud` idzie przez Groqa**, nie przez OpenAI. Groq serwuje
Whispera tym samym protokołem, więc obsługuje go ta sama klasa — różnica to
adres, klucz i nazwa modelu. Domyślnie `whisper-large-v3-turbo`: szybki
i wielojęzyczny; dokładniejszy `whisper-large-v3` podmieniasz w `config.yaml`.
Uwaga na rozmiar pliku — Groq przyjmuje wyraźnie mniej niż `HUB_MAX_UPLOAD_MB`
(domyślnie 500 MB), więc długie nagranie idzie lokalnym Whisperem albo w kawałkach.

---

## Długie zadania — czekanie na Ollamę i API

To, co Gradio robiło automatycznie, tutaj jest w `core/jobs.py`. Cztery rzeczy:

**Kolejka.** Najwyżej `HUB_WORKERS` zadań naraz (domyślnie 2). Bez tego pięć osób
klikających jednocześnie uruchamia pięć Whisperów i sprzęt klęka. Kto czeka,
widzi „w kolejce · 3 zadania przed tobą".

**Postęp** — odpowiednik `gr.Progress`:

```python
ctx.progress(0.4, "transkrybuję fragment 3 z 8")
```

**Strumieniowanie** — odpowiednik `yield`, i zarazem sposób na pokazanie,
co apka robi pod spodem:

```python
for piece in ctx.llm.stream(prompt, system=system):
    ctx.emit(piece)
```

Tekst pojawia się na bieżąco w oknie wyniku. Działa na Ollamie i na API zgodnych
z OpenAI. W notebooku obie funkcje po prostu drukują — ten sam kod, bez zmian.

**`ctx.emit()` nie służy tylko do strumieniowania odpowiedzi.** Apka, która
liczy minutami i nie strumieniuje niczego, też ma co pokazać: jaki prompt
składa, o co pyta, co dostała. Kolorowanka wypisuje tak instrukcję dla modelu
i prompt każdej rysowanej strony razem z tym, czy się udała — bo to jest
moment, w którym się ten prompt dopracowuje, a pasek postępu mówi tylko,
że coś trwa.

Okno postępu znika razem z zadaniem, więc **to, do czego wraca się po
godzinach, musi zostać w wyniku**: album wypisuje prompty w treści, a sceny
w metadanych. W metadanych, nie w treści — treść scen jest przekazywana
wprost do pola tekstowego albumu i parsowana linia po linii, więc dopisany
tam prompt zamieniłby się w kilka fikcyjnych stron do narysowania.

**Limit czasu.** Domyślnie 900 s, apka może ustawić własny:

```python
MANIFEST = {"timeout": 1800}   # Whisper na dużym pliku
```

### Dwa błędy, które to naprawiło

Zanim to powstało, były dwa ciche problemy, których nie widać przy jednym
użytkowniku i szybkim modelu:

1. **Restart huba zostawiał zadania na zawsze w stanie „przetwarzam".** Wątek
   ginął razem z procesem, a użytkownik tracił próbę bezpowrotnie. Teraz przy
   starcie `recover_stale_jobs()` zamyka takie zadania i **oddaje próbę**.
2. **Zawieszona Ollama wisiała w nieskończoność.** Teraz `timeout_watchdog()`
   zamyka zadanie po terminie i również oddaje próbę.

Uczciwie o kompromisie: wątku w Pythonie nie da się bezpiecznie zabić, więc
watchdog oznacza zadanie jako nieudane, ale sam wątek dokończy się sam —
klienty HTTP mają własne limity czasu, więc nie utknie na zawsze.

Błędy są tłumaczone na ludzki język: „Nie udało się połączyć z modelem. Sprawdź,
czy Ollama działa" zamiast `httpx.ConnectError: [Errno 111]`. Komunikat podaje
przy tym host i port wzięte wprost z nieudanego żądania — na profilu `local`
po sieci chodzi nie tylko Ollama, ale też wyszukiwarka i API obrazów.

### Gdy jedno zdanie to za mało: `/admin/logs`

Zdanie po polsku jest dla użytkownika. Dla Ciebie jest **podgląd logów, widoczny
wyłącznie dla administratora** — te same rekordy, które lecą do
`docker compose logs`, tylko bez wchodzenia na serwer:

- **pełne tracebacki** nieudanych zadań — jedyne miejsce, gdzie je zobaczysz,
- **każde wyjście na zewnątrz**, bo `httpx` loguje adres i status; po znacznikach
  czasu widać, czy coś wisiało trzy minuty, czy odbiło się od razu,
- filtr po poziomie i wyszukiwanie po treści (`11434`, `tavily`, nazwa apki).

Bufor trzyma ostatnie `HUB_LOG_BUFFER` zdarzeń (domyślnie 500) w pamięci procesu
i znika przy restarcie — to podgląd, nie archiwum. Wartości wyglądające na klucze
są zamazywane, bo tę stronę ogląda człowiek w przeglądarce.

**Czas oczekiwania są dwa** i łatwo je pomylić:

| co | gdzie ustawiasz | domyślnie |
|---|---|---|
| pojedyncze żądanie do providera | `timeout` w `config.yaml`, przy providerze | Ollama 300 s, API 120 s, wyszukiwarka 60 s |
| całe zadanie | `MANIFEST["timeout"]` apki albo `HUB_JOB_TIMEOUT` | 900 s |

Objaw mówi, który z nich Cię dotyczy: „Model nie odpowiedział w wyznaczonym
czasie" to ten pierwszy, „Przekroczono limit czasu (900s)" — ten drugi.

Sprawdzenie: `python tests/test_jobs.py` (34 testy).

Gdy zadania zaczną trwać po kilkanaście minut i przetrwanie restartu stanie się
ważne, podmień `ThreadPoolExecutor` na RQ albo Celery. Kontrakt apki (`run(ctx, inputs)`)
zostaje bez zmian — dlatego ta podmiana będzie tania.

---

## Praca w Jupyterze

Logika mieszka w module, notebook go importuje. Ten sam kod idzie na produkcję.

```python
from core.context import notebook_context
from apps.copywriter.app import run

ctx = notebook_context()
run(ctx, {"source_text": "...", "format": "post"})
```

Łańcuch dwóch apek testujesz bez podnoszenia serwera:

```python
from apps.transcriber.app import run as transkrybuj
from apps.copywriter.app import run as pisz

t = transkrybuj(ctx, {"file": "nagranie.mp3", "language": "pl"})
p = pisz(ctx, {"source_text": t["content"], "format": "newsletter"})
```

To jest konkretna rzecz, którą tracisz przy osobnych kontenerach: tam musiałbyś
podnieść cały stack i strzelać HTTP-em, żeby sprawdzić jedną zmianę w prompcie.

---

## Dostępy i limity

Panel `/admin` (dla maili z `HUB_ADMIN_EMAILS`).

Brak wpisu w tabeli `entitlements` = apka **nie istnieje** dla tego użytkownika —
nie pojawia się na dashboardzie i nie da się jej uruchomić z URL-a.
Biuro księgowe nie zobaczy generatora kolorowanek.

Limit sprawdzany jest **przed** uruchomieniem, więc user widzi „zostało 3 z 5",
a nie błąd z API providera w połowie roboty. Gdy zadanie padnie z winy systemu,
próba wraca na licznik.

### Uwierzytelnianie na produkcji

```bash
HUB_DEV_LOGIN=0
HUB_CF_TEAM_DOMAIN=mojzespol.cloudflareaccess.com
HUB_CF_AUD=<Application Audience (AUD) Tag z panelu Zero Trust>
```

Hub **weryfikuje podpis JWT** wystawionego przez Cloudflare (nagłówek
`Cf-Access-Jwt-Assertion` albo ciasteczko `CF_Authorization`), sprawdzając klucz
publiczny Twojego zespołu, `aud` i `iss`. Bez ważnego tokenu — odmowa.

Dlaczego to ważne: nagłówek `Cf-Access-Authenticated-User-Email` to zwykły tekst,
który każdy może dopisać do żądania. Ufanie mu jest bezpieczne wyłącznie dopóki
do kontenera nie da się dosięgnąć z pominięciem tunelu — czyli opiera się na
założeniu o sieci, nie o kodzie. Takie założenie psuje się po cichu: źle ustawiona
zapora, inny kontener w tej samej sieci dockerowej, wyciekłe IP origin. Wtedy
jeden nagłówek czyni z dowolnej osoby administratora, bo `is_admin` wynika z maila.

Podpisu JWT nie da się podrobić bez klucza prywatnego Cloudflare.

Gdy weryfikacja jest włączona, logowanie deweloperskie i nagłówek z e-mailem
są **całkowicie ignorowane** — nie ma ścieżki obejścia.

Sprawdzenie: `python tests/test_auth.py` (18 testów, każdy próbuje coś obejść)
oraz `python tests/test_cloud.py` (52 testy na sam profil produkcyjny).

Hub **odmawia startu** przy konfiguracji, która cicho by go otwierała: połowicznie
ustawionym Access, braku jakiegokolwiek uwierzytelnienia, a na profilu `cloud`
także przy samym `HUB_DEV_LOGIN=1`. Ta ostatnia to najcichsza pomyłka wdrożeniowa —
zmienna przeniesiona z maszyny deweloperskiej, zanim powstała aplikacja w Access.

### Uwierzytelnianie przez OIDC (Pocket ID albo inny dostawca)

Jako alternatywa dla Cloudflare Access — i docelowa, gdy zdejmujesz CF — hub
umie zalogować użytkownika przez standardowy OIDC. Z Pocket ID chodzi od razu;
Keycloak, Authentik, Dex, Zitadel — tak samo, byle miały discovery pod
`.well-known/openid-configuration`.

```bash
# .env.cloud
HUB_OIDC_ISSUER=https://id.twojadomena.com
HUB_OIDC_CLIENT_ID=ai-hub
HUB_OIDC_CLIENT_SECRET=...                 # z Pocket ID po utworzeniu klienta
HUB_OIDC_REDIRECT_URI=https://ai.twojadomena.com/login/oidc/callback
HUB_SESSION_SECRET=...                     # openssl rand -hex 32
```

**Reguła ta sama co przy CF:** wszystkie pięć zmiennych albo żadna. Hub odmawia
startu przy konfiguracji połowicznej.

**Po stronie Pocket ID:**

1. Utwórz klienta OIDC typu *confidential* (nie *public* — hub ma gdzie
   schować sekret, więc korzystamy z dodatkowej warstwy obrony).
2. **Callback URL**: `https://<twoja-domena>/login/oidc/callback`.
3. **Scopes**: `openid profile email`.
4. **Grupa dostępu**: `ai-hub-users` (albo inna) — przypnij klienta do niej,
   żeby tylko członkowie mogli się zalogować. To jest jedyne miejsce, w którym
   kontrolujesz **„czy ten człowiek w ogóle może dotknąć huba"**. „Co dokładnie
   mu wolno i z jakim limitem" pozostaje w `/admin` huba.

**Oba strażnicy jednocześnie — okres przejściowy.** Gdy OIDC i Cloudflare
Access są ustawione razem, `identify()` sprawdza po kolei: 1) ciasteczko OIDC,
2) JWT z Cloudflare, 3) dev-login (jeśli lokalnie). Daje to drogę przejścia:
włączasz OIDC, sprawdzasz, że działa, dopiero potem zdejmujesz Access —
bez okienka „otwarte".

**Dodawanie użytkownika w dwóch miejscach.** To zamierzone:

- **Pocket ID** — grupa `ai-hub-users` decyduje „czy może się zalogować".
  Zdjęcie z grupy = natychmiastowe wyłączenie dostępu przy następnej próbie.
- **ai-hub `/admin`** — nadaje entitlementy i limity per apka. Konto pre-utworzysz
  po mailu zanim człowiek się zaloguje (`/admin` → formularz „Zaproś konto"),
  `sub` dopnie się przy pierwszym OIDC callbacku. Odbieranie entitlementu
  i resetowanie licznika też tam są (`↺` i `✕` przy każdej kratce).

Sprawdzenie: `python tests/test_oidc.py` (32 testy — pełen flow,
niedopasowany state, niedopasowany nonce, cudzy klucz, wygasły token).

Dodatkowo zamknij origin, żeby dało się do niego dostać tylko przez tunel:

```bash
# .env — publikuj port wyłącznie na pętli lokalnej
HUB_BIND=127.0.0.1
```

Obrona w dwóch warstwach: nawet gdy jedna zawiedzie, druga trzyma.

Osobno warto ustawić **budżet na kluczu API u providera** — ale jako bezpiecznik
na wypadek własnego buga, jeden na środowisko. Nie jako limit per użytkownik.

---

## Gradio obok Jinja

Nie musisz rezygnować z Gradio. Powłoka huba (logowanie, dashboard, limity)
zostaje w Jinja, a pojedyncza apka może mieć własny interfejs Gradio:

```python
# main.py
import gradio as gr
from apps.moja_apka.ui import demo

app = gr.mount_gradio_app(app, demo, path="/apps/moja-apka/ui")
```

Wtedy w manifeście: `"ui": {"type": "custom", "route": "/apps/moja-apka/ui"}`.

Traktuj to jako furtkę dla apek z nietypowym interfejsem, nie jako domyślną
drogę — auto-formularz z manifestu obsłuży większość przypadków bez linijki kodu.

---

## Trener NVC (apki sesyjne) — stan przygotowań

Apki konwersacyjne mają inny kontrakt niż jednorazowe:

```python
def start(ctx, config) -> state
def step(ctx, state, user_input) -> (state, response)
def finish(ctx, state) -> artifact          # raport z sesji
```

**Co już jest:** tabela `app_sessions` (stan agentów w polu `state`, historia
w `transcript`), obsługa `kind: "session"` w loaderze, rozliczanie limitu
per sesja zamiast per uruchomienie.

**Czego jeszcze nie ma:** tras HTTP dla czatu i widoku rozmowy. To następny krok —
dopisz go, gdy będziesz miał działającego trenera w notebooku, nie wcześniej.

Cała złożoność agentów (pamięć, generator promptów, pętla) siedzi wewnątrz
`apps/nvc_trainer/`. Hub widzi trzy funkcje i nie wie, co jest w środku —
dlatego skomplikowana apka nie ma fizycznej możliwości zepsuć reszty systemu.

Jeden warunek: agenci wołają `ctx.llm`, nie `openai` bezpośrednio. Wtedy trener
działa na Ollamie lokalnie i na OpenAI w chmurze bez zmian.

---

## Kiedy wyprowadzić coś do osobnego kontenera

Nie „bo to osobna funkcjonalność". Tylko gdy zachodzi jeden z tych warunków:

| Warunek | Przykład |
|---|---|
| Inny sprzęt / runtime | Whisper, Ollama — już są osobno |
| Realtime (WebSocket, streaming audio) | głosowy trener NVC |
| Inny cykl deployu | apka utrzymywana przez kogoś innego |
| Inny język | coś w Go albo Rust |

Wtedy kontrakt `run()` / `start-step-finish` przenosisz 1:1, a nowa usługa
waliduje token z huba i woła `/api/quota/consume`. Nic nie przepisujesz —
i dlatego warto zacząć właśnie stąd.

---

## Kolejność, w jakiej to rozwijać

1. ~~Przenieś apki z poprzedniej wersji.~~ Zrobione: SEO, Shorty, Napisy,
   kolorowanka (dwuetapowa). Z powtórzeń wyszły do `core` dwie rzeczy —
   `srt.py` i provider obrazów. Wcześniej nie było ich po co pisać.
2. Prawdziwa transkrypcja i copywriter z notebooka — te dwie apki nadal wołają
   `ctx.asr` / `ctx.llm` po najkrótszej linii. (Asystent badawczy przyszedł tą
   samą drogą i jest już przeniesiony.)
3. Uruchomienie profilu `cloud` na prawdziwym tunelu i aplikacji Access.
4. Trener NVC — najpierw w notebooku, potem trasy sesyjne w hubie.
5. Kolejka (RQ) zamiast `ThreadPoolExecutor`, gdy zadania zaczną trwać minuty.
6. Postgres zamiast SQLite, gdy pojawią się realni użytkownicy.

Punktów 5 i 6 nie rób wcześniej — zmiana to jedna linia w konfiguracji,
a przedwczesne wprowadzenie kosztuje Cię czas teraz i nic nie daje.
