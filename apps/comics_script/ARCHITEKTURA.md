# Komiks, krok 1: scenarzysta

**Stan: ZBUDOWANE (22.09).** Pierwsza apka sesyjna w hubie.

To jest zarazem dokument wejściowy całego potoku komiksowego — opis granicy
z n8n i podziału ról jest na dole.

## Po co to istnieje

Nie po to, żeby powstał komiks. Po to, żeby **firma bez ciekawego tematu
dostała ciekawy temat**. Nikt nie wejdzie na fejsbuka firmy od prania
dywanów; fani Ryśka taksówkarza, któremu co odcinek ktoś brudzi fotel,
znajdą się. Odcinki idą na YouTube Shorts i Facebook Reels, a marka jest
w nagłówku, stopce i na końcowej planszy.

Z tego wynikają wszystkie decyzje niżej — zwłaszcza dwie: **bohater musi być
ten sam między odcinkami** i **jeden odcinek to 4-6 scen**, bo tyle mieści
reel.

## Dlaczego to NIE jest rozbudowany `color_scenes`

`color_scenes` to `kind: "task"`: jeden formularz, jedno wywołanie modelu,
zero pamięci. Ma 97 linii i robi dokładnie jedną rzecz. Scenarzysta to
`kind: "session"`: **zadaje pytania**, pamięta bohatera, buduje serię
odcinek po odcinku. Dorobienie tego do apki od kolorowanek kazałoby
kolorowance płacić za maszynerię, której nigdy nie użyje — a to jest ta sama
pomyłka, którą hub już raz odrzucił, kiedy kolorowanka była JEDNYM długim
formularzem z czterema krokami w środku.

**Wspólny jest nie kod, tylko TYP ARTEFAKTU.** Jeśli scenariusz odcinka
wychodzi stąd w formacie zgodnym ze scenami kolorowanki, to `color_book`
narysuje odcinek jako album bez jednej nowej linijki, a `comics_maker`
przyjmie jedno i drugie. Łańcuch po typach to jest właśnie mechanizm, który
hub ma — i tańszego sposobu na dzielenie się między apkami nie ma.

## Dlaczego `kind: "session"`, a nie formularz z pytaniami

Bo pytania zależą od odpowiedzi. Badacz sprowadził „konwersację" do jednego
pola w formularzu i było to słuszne — tam pytanie było ZAWSZE jedno i to samo
(nauka czy nowinki). Tutaj drugie pytanie zależy od pierwszej odpowiedzi:
inaczej się szuka bohatera dla firmy od dywanów, inaczej dla warsztatu.
Formularz, który miałby to objąć, miałby dwadzieścia pól, z czego
osiemnaście pustych.

To jest **pierwsza realna potrzeba** kategorii, którą hub ma przygotowaną
i niewykorzystaną: `AppSpec` niesie już `start/step/finish` i liczy limit
per sesja (`quota_unit`), tabela `app_sessions` ma `state`, `transcript`,
`turns` i `user_id`. Brakuje wyłącznie tras HTTP i widoku rozmowy
(CLAUDE.md, „Co jest niedokończone", punkt 4).

## Kontrakt sesji

```python
def start(ctx, config) -> dict        # stan początkowy + pierwsza wypowiedź
def step(ctx, state, input) -> dict   # kolejne pytanie albo gotowy odcinek
def finish(ctx, state) -> dict        # artefakt + zapis do pamięci
```

Cała złożoność agenta siedzi w apce. Hub widzi trzy funkcje i nic więcej —
tak samo, jak przy zadaniach widzi tylko `run(ctx, inputs)`.

Dwie fazy rozmowy, rozróżniane w `state`, nie w hubie:

1. **Wywiad.** Agent pyta o branżę, o to, co w tej robocie jest śmieszne albo
   uciążliwe, o ton i o markę. Trzy do pięciu pytań, nie dwadzieścia —
   i pyta o JEDNĄ rzecz naraz.
2. **Seria.** Agent proponuje bohatera i świat, a potem układa odcinki:
   4-6 scen każdy. Użytkownik akceptuje, odrzuca albo poprawia treść.

## Wywiad nie zaczyna się od pustki

Poprzedza go `apps/company_profile/` — **zbudowana apka**, która ze strony
firmy i z notatek (wizytówka Google, opinie, tekst skopiowany z Facebooka)
wyciąga osiem pól i podaje przy każdym cytat, na którym je oparła.

Sesja dostaje ten artefakt jako `config` w `start(ctx, config)` i pyta
**wyłącznie o pola cienkie albo puste**. To jest różnica między „odpowiedz
na osiem pytań" a „popraw osiem zdań" — a to druga rzecz człowiek robi od
ręki, pierwszą odkłada na później.

Osiem pól, w tej kolejności: `co_sprzedaje`, `kto_klient`, `jaki_problem`,
`kiedy_sie_pojawia`, `co_dostaje_klient`, `jak_wyglada_rozwiazanie`,
`czego_nie_wolno`, `marka`. Ze strony wychodzą zwykle 1-3 i 5; `czego_nie_wolno`
nie wychodzi nigdy — i to są dokładnie te, o które agent dopyta.

Rola wypełniającego ma być pierwszym pytaniem, bo przestawia cały język
rozmowy i źródło materiału: **właściciel, pracownik czy ktoś od promocji?**
Właściciel ma anegdoty w głowie. Osoba od promocji ich nie ma i nie ma jak
mieć — za to ma dostęp do opinii z Google, które są lepszym materiałem niż
strona, bo zawierają prawdziwy język ludzi opisujących swój problem.

## Kształt tury: model ocenia, kod planuje

```python
class Ocena(BaseModel):
    pole: POLE                  # Literal z ośmiu - nie dict, nie string
    wartosc: str
    wystarczajace: bool         # konkret czy slogan
    czego_brakuje: str = ""     # POWÓD, nie pytanie


class TuraWywiadu(BaseModel):
    oceny: list[Ocena]          # jedna wypowiedź wypełnia zwykle kilka pól
    pytanie: str                # sformułowanie pytania o pole WSKAZANE przez kod
```

Trzy rzeczy, które ten kształt rozstrzyga:

1. **Lista, nie słownik.** „Pierzemy tapicerkę taksówkarzom, bo im pasażerowie
   rozlewają kawę" wypełnia trzy pola naraz, przy czym dwa konkretnie,
   a jedno nie. Płaski model z jednym `wystarczajace` nie ma jak tego
   powiedzieć. `dict[str, str]` byłby workiem, do którego model dopisze
   `misja_firmy` — stąd `Literal` na nazwie pola.
2. **Powód osobno od pytania.** Trzymane razem, skleiłyby się w jedno zdanie
   („brakuje konkretu, więc powiedz mi, co się stało"), a wtedy nie da się
   ani pokazać powodu przy właściwym polu, ani liczyć dopytań.
3. **Wybór następnego pola należy do kodu.** Kod widzi wszystkie osiem, wie,
   które puste, które cienkie i ile razy już o nie pytał. Model zostawiony
   z tym wyborem zapyta drugi raz o to samo albo zgubi pole — ten sam dryf,
   przez który w wyszukiwarce źródeł wymusiliśmy `dowod` i filtr języków.

**Bramka wyjścia z wywiadu jest w kodzie**: osiem pól wypełnionych
i oznaczonych jako wystarczające. Model, który sam ogłasza „mam komplet",
ogłasza to po drugim pytaniu.

**Bezpiecznik w drugą stronę: najwyżej dwa dopytania o jedno pole.** Potem
idziemy dalej z tym, co jest, a pole zostaje oznaczone jako cienkie. Bez
tego ktoś, kto po prostu nie zna odpowiedzi, utknie w przesłuchaniu —
„pytaj, aż będzie komplet" to przepis na dokładnie taką pętlę.

Ekran robi się z tego sam: osiem wierszy, każdy w jednym z trzech stanów —
**ze strony / cienkie / pytam o to teraz**.

## Pamięć: to jest ta chwila, w której dokładamy oś użytkownika

CLAUDE.md mówi wprost: osi „użytkownik" w przestrzeniach pamięci NIE MA
i ma zostać dołożona **przy pierwszym realnym użyciu**. To jest to użycie.
Bohater, świat i zaakceptowane odcinki są własnością konkretnej osoby, a nie
instancji — inaczej dwie firmy korzystające z tego samego huba dostają
nawzajem swoich bohaterów.

Najmniejsza zmiana, która to załatwia, bez ruszania tego, co działa:

```python
Katalog("komiks")                    # jak dziś: wspólny dla instancji
Katalog("komiks", uzytkownik=user_id)  # nowość: plik per osoba
```

Plik ląduje wtedy w `pamiec/<przestrzeń>/<user_id>.yaml` zamiast
`pamiec/<przestrzeń>.yaml`. Zapis atomowy, blokady per przestrzeń i walidacja
nazw zostają bez zmian. `core/zrodla.py` używa wariantu bez użytkownika
i nic o tym nie wie.

Co trzymamy w pamięci (schemat wpisu należy do APKI, nie do `core` — ta sama
zasada, co przy katalogu źródeł):

```yaml
seria-rysiek:
  bohater: "Rysiek, taksówkarz, 55 lat, wiecznie zmęczony, złote serce"
  swiat: "nocne kursy w średnim mieście, ci sami pasażerowie wracają"
  ton: "ciepły, bez szyderstwa z klienta"
  marka: {nazwa: ..., kolory: ..., haslo: ..., www: ...}
  odcinki:
    - {numer: 1, tytul: ..., sceny: [...], zaakceptowany: 2026-09-16}
```

**Do pamięci trafia tylko odcinek ZAAKCEPTOWANY.** Odrzucony nie zostawia
śladu poza transkryptem sesji. Powód jest ten sam, co przy wyszukiwarce
źródeł: pamięć, do której wpada wszystko, przestaje być pamięcią.

## Marka

Zbierana raz, w wywiadzie, i zapamiętana przy serii. Potem wchodzi
w nagłówek i stopkę PDF-u, w końcową planszę reela i w prompt reżysera
(kolory, ton). Ten sam zestaw danych przyda się reklamom — patrz
`apps/ad_concepts/ARCHITEKTURA.md`, sekcja o mechanizmach wspólnych.

## Bohater, formuła, harmonogram

Trzy rzeczy, w tej kolejności, i każda wymaga akceptacji:

1. **Trzech kandydatów na bohatera, nie jeden.** Wybieranie jest łatwiejsze
   niż ocenianie, a trzy propozycje od razu pokazują, czy agent zrozumiał
   branżę. Bohaterem jest **klient firmy**, nie firma i nie jej pracownik:
   bohater ma problem, nie rozwiązanie. I jest dobry w swoim fachu — śmieszy
   sytuacja, nie jego nieudolność, bo firma nie może publicznie śmiać się
   ze swoich klientów.
2. **Formuła**, czyli powtarzalny silnik serii: „każdy odcinek ktoś brudzi
   fotel w nowy sposób, a Rysiek radzi sobie inaczej niż ostatnio". Sam
   bohater nie wystarcza — przy trzecim odcinku agent zacznie się powtarzać.
3. **Harmonogram na miesiąc**: 4-8 tytułów od razu, po 1-2 tygodniowo, żeby
   było widać, czy formuła ma paliwo na cztery tygodnie. Treść pisze się
   po jednym odcinku, z akceptacją pośrodku.

**Pokazujemy SKUTEK, nie dostawcę.** W odcinku widać czysty fotel i ulgę —
nie widać firmy, furgonetki ani telefonu. Kropki łączy plansza końcowa.
Odcinek kończący się „i wtedy zadzwonił do nas" jest reklamą, a reklam się
nie subskrybuje.

## Format artefaktu odcinka

Jedna scena na linię, jak wszędzie w hubie, plus dialog po kresce:

```
1. Rysiek zagląda do bagażnika po pranie | RYSIEK: No tylko nie dzisiaj.
2. Zbliżenie na fotel w plamach |
3. Pasażer wsiada z kubkiem kawy | PASAŻER: Można?; RYSIEK: Można, ale ostrożnie.
```

Zasady i powody — te same, co przy kolorowance, więc nie wymyślamy ich
drugi raz: **linia bez kreski to sama scena bez dialogu**, parser nie może
się wywrócić na tekście poprawionym ręcznie, a treść ma być czytelna dla
człowieka, bo to ON ją akceptuje.

Opis sceny po polsku — **inaczej niż w kolorowance**. Tam opis szedł wprost
do modelu obrazowego i dlatego był po angielsku. Tutaj między scenariuszem
a obrazkiem stoi reżyser, który i tak przepisze to na prompt; scenariusz
czyta człowiek i ma go poprawiać bez tłumaczenia w głowie.

## Czego świadomie NIE robimy

- **Scenarzysta nie pisze promptów obrazowych.** To robota reżysera
  (`apps/comics_director/`). Rozdzielenie ma ten sam sens, co wszędzie:
  scenariusz poprawia się słowami, prompt poprawia się inaczej.
- **Nie generujemy całej serii naraz.** Odcinek po odcinku, z akceptacją
  pośrodku — pierwszy odcinek zwykle przestawia całą serię.
- **Nie zgadujemy marki.** Jeśli użytkownik jej nie poda, plansza końcowa
  jest pusta, a nie wymyślona.

## Cały potok i granica z n8n

```
 [hub]  comics_script      sesja, llm + pamięć   ──► "comic-episode"
          ↓  (człowiek poprawia i akceptuje)
 [hub]  comics_director    zadanie, llm          ──► "comic-prompts"
          ↓
 [hub]  comics_maker       zadanie, obrazy       ──► panele PNG + PDF
          ↓
 [n8n]  muzyka (Suno), głosy (TTS), montaż MP4, publikacja
```

**Hub jest playgroundem etapów, n8n orkiestratorem** — tak, jak ustalone.
Konsekwencja, którą trzeba nazwać wprost: **muzyki, głosów i montażu MP4
w hubie nie robimy.** Montaż wymaga ffmpeg (binarki, której hub nie ma
i której nie ma po co dokładać do obrazu), a muzyka i głos to dwie nowe
rodziny providerów obsługujące po jednej apce. Zasada „drugie realne użycie,
nie pierwsze przeczucie" mówi tu: nie teraz.

Czego to wymaga od huba **dzisiaj**: niczego. n8n bierze pliki z artefaktów,
a człowiek prowadzi etapy w przeglądarce. Dzień, w którym n8n ma URUCHAMIAĆ
apki huba, jest dniem, w którym trzeba dołożyć punkt wejścia JSON
z tokenem — i to jest osobna decyzja, świadomie odłożona.

## Kolejność budowy

1. **Warstwa sesji w `core`**: trasy HTTP, widok rozmowy, limit per sesja,
   filtrowanie po `user_id`, testy prób obejścia (wzorzec `test_auth.py`).
   To odblokowuje też trenera NVC, czyli punkt 4 z listy niedokończonych —
   trzeci użytkownik tej samej maszynerii.
2. **Oś użytkownika w `core/pamiec.py`** + test.
3. Ta apka.
4. `comics_director`, potem `comics_maker`.

`__init__.py` dokładamy razem z `app.py`, nie wcześniej.
