# Profil firmy

**Stan: ZBUDOWANE.** Ten dokument opisuje, co jest, i dlaczego akurat tak.

## Po co

Pierwszy etap zarówno komiksów, jak i reklam produktowych. Obie rzeczy
potrzebują tego samego: co firma sprzedaje, czyj problem rozwiązuje i jak
wygląda rozwiązanie. Dlatego to osobna apka, a nie faza którejś z nich —
i dlatego powstała pierwsza: jako jedyna z całej czwórki nie czeka na
warstwę sesji w `core`.

## Osiem pól, nie siedem

„Co dostaje zadowolony klient" i „jak wygląda przykładowe rozwiązanie" to
dwie różne rzeczy: pierwsza jest **pointą odcinka** (zdanie), druga
**ostatnim kadrem** (obrazek). Reżyser bez tej drugiej nie ma czego
narysować na końcu.

| pole | do czego służy dalej |
|---|---|
| `co_sprzedaje` | osadza serię w branży |
| `kto_klient` | to jest bohater |
| `jaki_problem` | oś całej serii |
| `kiedy_sie_pojawia` | pierwsza scena odcinka |
| `co_dostaje_klient` | pointa |
| `jak_wyglada_rozwiazanie` | ostatni kadr |
| `czego_nie_wolno` | to, co czyni serię publikowalną |
| `marka` | plansza końcowa |

## Zadanie, nie sesja

Wypełnianie faktów nie wymaga rozmowy. Rozmowa zaczyna się dopiero tam,
gdzie odpowiedź może być bezużyteczna — czyli w scenarzyście, który dopyta
o pola cienkie albo puste. Tutaj artefakt gra rolę edytowalnej tabelki:
wstawia się go w pole tekstowe następnej apki i tam poprawia. To ten sam
mechanizm, co sceny kolorowanki, i nie potrzebował ani jednej nowej linii
w `core` poza pobieraniem strony.

## Reguła, na której stoi cała apka — i jak o mało co nie została ozdobą

**Cytat jest SPRAWDZANY w materiale, nie przyjmowany na słowo.**

Pierwsza wersja wymagała od modelu `skad` i na tym poprzestawała. Pomiar na
prawdziwej stronie firmowej (15 040 znaków, Bielik 11B): osiem pól na osiem
wypełnionych i **zero z ośmiu cytatów naprawdę występowało w tekście**. Model
pisze prawdopodobnie brzmiące zdania marketingowe i podaje je jako dosłowne
fragmenty. Człowiek widzi cytat i przestaje sprawdzać — czyli dowód działał
dokładnie odwrotnie, niż miał.

`_cytat_w_materiale()` porównuje teraz fragment z materiałem, bez spacji
i wielkości liter (łamanie wierszy w markdownie rozjeżdża dosłowność bez winy
modelu) i z tolerancją na ucięte końce. Stany są cztery, a czwarty nadaje KOD,
nie model — **model raportuje, kod sądzi**:

| stan | znaczy |
|---|---|
| ze strony | cytat odnaleziony w materiale |
| domyślam się | jw., ale model sam mówi, że wywnioskował |
| **SPRAWDŹ** | wartość jest, cytatu w materiale NIE MA |
| POWIEDZ MI | materiał milczy |

Wynik pokazuje **dwie liczby**: wypełnione i potwierdzone cytatem. „8/8
wypełnionych" przy zerze potwierdzonych to wynik, który wygląda na gotowy,
a nie jest.

**Pole bez wartości zostaje puste** — to też gwarancja kodu
(`_uporzadkuj()`), nie prośba w prompcie. Model, który raz wymyśli fakt
o firmie, wymyśli go znowu; a wymyślony fakt przechodzi przez akceptację,
bo wygląda jak własny. Puste pole człowiek uzupełni, wymyślone — zatwierdzi
bez czytania.

Stąd `skad` w schemacie: dosłowny fragment materiału, na którym model oparł
odpowiedź. To ta sama lekcja, za którą zapłaciliśmy w wyszukiwarce źródeł,
gdzie model przyjmował strony, o których sam pisał „potencjalnie", dopóki
nie zaczęliśmy wymagać `dowod`.

Trzy stany widać w wyniku wprost: **ze strony / domyślam się / POWIEDZ MI.**

## Pobieranie strony idzie przez Tavily i to jest decyzja bezpieczeństwa

Hub siedzi w kontenerze, który widzi Ollamę, n8n, Giteę i Nextclouda. Pole
„wklej adres strony", z którego serwer sam robi żądanie, byłoby zaproszeniem
do wpisania adresu usługi wewnętrznej i obejrzenia, co tam jest (SSRF).
`ctx.search.pobierz()` woła endpoint `extract` Tavily — **żądanie wychodzi
z ich infrastruktury, nasz kontener nie dotyka podanego adresu w ogóle**,
więc nie ma czego otworzyć.

Gdyby kiedyś trzeba było pobierać samodzielnie, obowiązkowy jest filtr
adresów prywatnych **po rozwiązaniu DNS** — sama nazwa domeny nic nie mówi,
bo `moja-strona.pl` może wskazywać na 127.0.0.1. To byłaby reguła
bezpieczeństwa, czyli wymagałaby testu próbującego ją obejść.

## Facebooka nie da się pobrać. Sprawdzone, nie założone

`https://www.facebook.com/nasa` → `failed_results: Failed to fetch url`.
To samo dla `/about`. Ściana logowania dotyczy też LinkedIna i Instagrama.

Dlatego pole **notatki** jest równorzędnym źródłem, a nie protezą: skopiowanie
sekcji „Informacje" albo kilku opinii zajmuje dziesięć sekund i działa
zawsze. Opinie klientów są zresztą **lepszym materiałem niż strona** —
zawierają prawdziwy język prawdziwych ludzi opisujących swój problem,
a strona zawiera slogany.

Drogi, którymi Facebook DAŁBY się pobrać, i dlaczego ich tu nie ma:

- **Graph API** — działa tylko dla strony, którą się administruje, i wymaga
  tokenu. To robota dla n8n (ma gotowy węzeł), czyli dla orkiestratora,
  zgodnie z podziałem ról.
- **Zewnętrzne scrapery** — płatne, kruche i na bakier z regulaminem.

## Materiał jest do obejrzenia, nie tylko do przetworzenia

Przy słabym wyniku pierwsze pytanie brzmi: **czy model zmyślał, czy ze strony
naprawdę nic nie wyszło?** Bez wglądu w pobrany tekst to pytanie nie ma
odpowiedzi, więc apka oddaje materiał na dwa sposoby:

- **plik `.md` przy artefakcie** — dokładnie to, co widział model, do pobrania
  z ekranu wyniku i z historii;
- **zwijany podgląd w metadanych** (pierwsze 3000 znaków) — na szybkie
  „czy ta strona w ogóle ma treść".

Kosztowało to jedną linię (`ctx.artifacts.store_bytes(".md", ...)`), bo
artefakt bywający treścią i plikiem naraz to w hubie rzecz normalna.

## Czy winna bywa sama strona? Czasem — ale mierzalnie

`goldenframe.pl`, zmierzone na pobranym markdownie:

| | |
|---|---|
| znaków | 15 040 |
| niepustych linii | 248 |
| linii krótszych niż 30 znaków | 99 (**39%**) |
| linii będących zdaniem (>60 znaków, kropka) | 34 (**13%**) |
| wyrazów sklejonych przez ekstrakcję | 7 (w tym „SkyCash", „LinkedIn" — nie błędy) |

Strona nie jest zepsuta, tylko **fragmentaryczna**: w większości etykiety,
linki i nazwy sekcji, zdania w mniejszości. Typowe dla jednostronicowej
witryny z animowanymi sekcjami — i trudniejsze do cytowania niż zwykły tekst.

Ale 34 zdania to dość na osiem pól i **gpt-4o-mini znalazł siedem**. Czyli:
strona jest trudniejsza, nie niewystarczająca. Wynik 0/8 na Bieliku to wina
modelu, którą ten rodzaj strony tylko uwypukla — na 488 znakach zwykłej prozy
ten sam model cytował wiernie.

## Nieudane pobranie nie zabija zadania

Jeśli są notatki, praca idzie dalej — ale porażka jest **wypisana
w przebiegu**. „Nie znalazłem" znaczące jednocześnie „strona nie odpowiada"
i „strona nic nie mówi" to dokładnie ten komunikat, za który zapłaciliśmy
w wyszukiwarce źródeł.

## Wyszukiwanie w sieci: haczyk, domyślnie wyłączony

Trzy zapytania (nazwa, nazwa+opinie, nazwa+usługi), bo jedno trafia tam, gdzie
trafiłoby jedno — zmierzone przy wyszukiwarce źródeł. Domyślnie wyłączone,
bo każdy przebieg to kredyty, a przy firmie z porządną stroną nie wniesie nic.

**Bramka tożsamości jest w kodzie i jest tu najważniejsza.** Wyszukiwarka przy
nazwie w rodzaju „Auto-Spa Kowalski" zwróci trzy inne firmy z trzech innych
miast. Trafienie liczy się tylko, gdy pochodzi z domeny firmy albo zawiera
WSZYSTKIE znaczące słowa jej nazwy; reszta wypada, zanim model cokolwiek
zobaczy. Wolimy odrzucić za dużo niż zbudować profil cudzej firmy — bo taki
profil miałby cytaty, czyli byłby fałszem w przebraniu dowodu.

Materiał jest podpisany źródłem (`# Z sieci: adres`), a prompt mówi wprost:
opinie osób trzecich są LEPSZE od strony przy problemie klienta i przy tym,
co dostaje zadowolony, ale o tym, co firma sprzedaje i jak się nazywa,
rozstrzyga strona firmy.

Gdy potwierdzonych ustaleń jest mniej niż pięć, wynik **podpowiada**, co
zrobić: zaznaczyć haczyk albo wkleić opinie. Samo „2/8" zostawia człowieka
z pytaniem, czy to wina firmy, strony, czy nasza.

## Sprawdzone na żywo

- **Tavily `/extract`**: `format: "markdown"` → `results[].raw_content`
  z nagłówkami i listami. Po nich model poznaje, gdzie kończy się oferta,
  a zaczyna stopka.
- **Krótki materiał wklejony ręcznie** (488 znaków: opis + dwie opinie),
  Bielik 11B: **8/8 wypełnionych, 8/8 potwierdzonych cytatem.**
  `jaki_problem` wyszedł językiem klienta („fotel brudny od rozlanej kawy"),
  a `czego_nie_wolno` złapało „nie obiecujemy usunięcia każdej plamy".
- **Prawdziwa strona firmowa** (15 040 znaków), ta sama apka i ten sam prompt,
  dwa modele:

  | model | wypełnione | potwierdzone cytatem |
  |---|---|---|
  | Bielik 11B (profil `local`) | 8/8 | **0/8** |
  | gpt-4o-mini (profil `cloud`) | 7/8 | **7/8** |

  gpt-4o-mini zostawił przy okazji `czego_nie_wolno` puste — bo strona o tym
  milczy. To jest zachowanie, o które w tej apce chodzi.
  **Wniosek praktyczny: profil firmy ze strony rób na `cloud`.** Na modelu
  lokalnym używaj wklejonego materiału, gdzie Bielik cytuje wiernie.
- **Długość promptu okazała się ważniejsza od jego treści.** Zasada „puste
  lepsze niż wymyślone" rozpisana akapitem (2922 znaki) dała na Bieliku 3/8
  potwierdzonych w trzech przebiegach; ta sama zasada w dwóch zdaniach
  (1429 znaków) - 7/8, też trzy razy. gpt-4o-mini nie zauważył różnicy.
  Prompt jest więc krótki celowo.
- **Zasada w prompcie nie zastępuje sprawdzenia w kodzie.** Na krótkim
  materiale zaczynającym się od słów „Auto-Spa Kowalski, Radom" Bielik wpisał
  w `marka` wartość **„Auto-Czystość (nazwa własna, nie podana w materiale)"** —
  wymyślił nazwę firmy i sam to w nawiasie przyznał, mając prawdziwą w pierwszej
  linijce. Kod oznaczył to pole jako niepotwierdzone. Tak to ma działać.
- **Czego NIE warto robić** (zmierzone, nie przypuszczane): ponowne pytanie
  modelu z listą pól, w których cytat się nie zgadzał, i z żądaniem
  przepisania znak po znaku. Bielik poprawił 0 z 8. Kosztuje wywołanie,
  nie daje nic — dlatego tego nie ma w kodzie.
- **Profil `demo`**: przechodzi cały przepływ, ale wypełnia jedno pole —
  atrapa odpowiedzi strukturalnych zwraca jeden element listy. To nie usterka,
  tylko atrapa, która nie umie czytać. Tak samo zachowuje się wyszukiwarka
  źródeł na demo.

## Co dalej

Następny etap to warstwa sesji w `core` i scenarzysta, który ten profil
przyjmuje i dopytuje wyłącznie o pola cienkie albo puste — patrz
`apps/comics_script/ARCHITEKTURA.md`. Reklamy (`apps/ad_concepts/`) biorą
ten sam artefakt i nie czekają na sesje.
