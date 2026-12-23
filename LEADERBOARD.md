# Leaderboard modeli

Po co: modele różnią się na tym samym zadaniu **dziesięciokrotnie**, a po
wyniku nie widać, który zawiódł — bo model, który zmyśla, oddaje tekst równie
gładki jak ten, który cytuje. Jedyny sposób to zmierzyć.

## Zasada: mierzymy KODEM, sądzimy modelem tylko wtedy, gdy się nie da

W `nb/life_coach_system` leaderboard jest zbudowany na **LLM-as-judge**:
kryteria siedzą w markdownie (`leaderboard_card_coach.md`), parser zamienia je
na obiekty, `create_model` buduje z nich schemat oceny w locie, a sędzia
stawia 0/1 przy każdym kryterium. To jest dobra architektura **dla tamtego
zadania**, bo „czy coach parafrazował" nie da się policzyć.

U nas jest inaczej i to jest ważniejsze niż wybór narzędzia: **mamy metrykę
obliczalną w kodzie.** `_cytat_w_materiale()` sprawdza, czy podany cytat
naprawdę stoi w materiale — bez pytania kogokolwiek o zdanie. Sędzia byłby tu
mniej wiarygodny niż `in`.

Stąd reguła, ta sama co w całym projekcie: **to, co da się sprawdzić,
sprawdzaj kodem.** Sędziego dokładamy dopiero dla apek, które nie mają metryki
obliczalnej — i wtedy kopiujemy wzorzec z life_coacha: kryteria w markdownie,
schemat budowany przez `create_model`, MUST/SHOULD i procent.

## Zasada druga: jeden przebieg to anegdota

Zmierzone 22.09 na `qwen2.5-coder:14b`, ta sama strona, ten sam prompt:

```
potwierdzone cytaty w trzech przebiegach: [6, 3, 3]
```

Pierwszy przebieg dał 6/8 i wyglądał na wynik. Mediana to 3/8. **Leaderboard
bez powtórzeń wprowadza w błąd** — n ≥ 3, podawaj medianę i rozrzut, nie
pojedynczą liczbę.

## Zadanie: profil firmy (`company_profile`)

**Metryka:** ile z ośmiu pól ma cytat, który NAPRAWDĘ występuje w materiale.
Sprawdzane bez spacji i wielkości liter, z tolerancją na ucięte końce.

**Materiał A** — prawdziwa strona firmowa, 15 040 znaków, fragmentaryczna
(39% linii krótszych niż 30 znaków, 13% to pełne zdania).
**Materiał B** — 488 znaków wklejonej prozy: opis usługi + dwie opinie klientów.

### Gdzie oglądać

**`/admin/leaderboard`** — tabela z ostatnich pomiarów, najlepszy model na
górze. Tylko dla admina: mówi, jakie modele stoją w tej instancji i jak sobie
radzą, a klientowi jest do niczego.

### Jak uruchomić

**W kontenerze**, nie na hoście — bo panel czyta `DATA_DIR`, a to jest wolumen
kontenera (`/data`), nie `./data` z repozytorium. Pomiar puszczony na hoście
zapisze się tam, gdzie panel nie zagląda. Przy okazji mierzy wtedy dokładnie
to środowisko, w którym apka liczy na produkcji.

```bash
docker exec ai-hub-local python scripts/leaderboard.py
docker exec ai-hub-local python scripts/leaderboard.py --modele qwen2.5-coder:14b --razy 5
docker exec ai-hub-local python scripts/leaderboard.py --material krotki-proza

# własny materiał (duży, prawdziwy - poza repo):
docker cp moja-strona.md ai-hub-local:/data/leaderboard/materialy/
```

Bez Dockera, na profilu z `./data`:

```bash
HUB_PROFILE=local python scripts/leaderboard.py

python scripts/leaderboard.py company-profile --modele qwen2.5-coder:14b
python scripts/leaderboard.py --material krotki-proza --razy 5
HUB_PROFILE=cloud python scripts/leaderboard.py   # porównanie z chmurą
```

Wyniki dopisują się do `DATA_DIR/leaderboard/<zadanie>.json` (pełna historia,
z datą i modelem), a tabela ląduje na ekranie. Katalog `data/` jest poza
gitem, więc pomiary zostają u Ciebie.

### Jak dołożyć własną apkę

Jeden plik: `apps/<apka>/benchmark.py` z czterema rzeczami.

```python
NAZWA   = "co mierzymy, jednym zdaniem"
GLOWNA  = "nazwa_metryki"          # po niej sortujemy, więcej = lepiej
MATERIALY = {"nazwa": "tekst"}     # materiał w repo: krótki i syntetyczny

def przebieg(llm, material: str) -> dict[str, float]:
    """Jedno uruchomienie. Same liczby - bez druku, bez zapisu."""
```

Runner znajdzie go sam, tak jak rejestr znajduje `app.py`. Apka bez tego
pliku to normalna apka, nie błąd.

Dwie zasady, które warto skopiować razem z plikiem:

- **Metryki bierz z kodu apki, nie licz ich drugi raz.** `company_profile`
  woła własne `_uporzadkuj()`, w którym siedzi `_cytat_w_materiale()`. Gdyby
  leaderboard liczył po swojemu, mierzyłby coś innego, niż dostaje użytkownik.
- **Duży, prawdziwy materiał trzymaj POZA repo.** Wszystko, co wrzucisz jako
  `.md` do `DATA_DIR/leaderboard/materialy/`, dokleja się do listy samo.
  Pierwsza linia `# firma: Nazwa` nazywa firmę i nie idzie do materiału -
  bez niej pomiar podawałby modelowi nazwę zastępczą i przestałby być
  porównywalny z produkcją.

### Wyniki, 22.09.2026

Ollama, RTX 5070 Ti, po 3 przebiegi. Liczba to **mediana**, w nawiasie rozrzut.

**Materiał krótki** — 488 znaków wklejonej prozy: opis usługi + opinia klienta.

| model | potwierdzone | błędy schematu | czas |
|---|---|---|---|
| **qwen2.5-coder:14b** | **4 (4–5)** | — | 16s |
| Bielik 11B Q5_K_M | 0 (0–4) | — | 21s |
| Bielik 11B Q8_0 | 0 (0–0) | — | 35s |
| gemma4:e4b | — | **3/3** | 40s |

**Materiał długi** — prawdziwa strona firmowa, 15 tys. znaków, fragmentaryczna
(39% linii krótszych niż 30 znaków, 13% to pełne zdania).

| model | potwierdzone | błędy schematu | czas |
|---|---|---|---|
| **qwen2.5-coder:14b** | **3 (3–6)** | — | 22s |
| Bielik 11B Q5_K_M | 0 (0–0) | — | 19s |
| Bielik 11B Q8_0 | 0 (0–0) | — | 26s |
| gemma4:e4b | — | **3/3** | 6s |

Dla porównania **gpt-4o-mini** (AI/ML API) na materiale długim: **7/8**,
z ósmym polem uczciwie pustym. Pomiar ręczny, przed zbudowaniem runnera.

### Co z tego wynika

1. **Lokalnie wybieraj `qwen2.5-coder:14b`** — jedyny model z tej czwórki,
   który cytuje cokolwiek na obu materiałach. Mimo że Bielik pisze lepszą
   polszczyzną: to zadanie polega na przepisywaniu, nie na pisaniu.
2. **Profil ze strony rób na `cloud`.** 7/8 kontra mediana 3/8 to nie
   kosmetyka.
3. **Bielik Q8 zachowuje się jak Q5** — kwantyzacja nie ma z tym nic
   wspólnego, więc nie pobieraj większej „może pomoże".
4. **`gemma4:e4b` nie utrzymuje schematu.** W jednym wcześniejszym przebiegu
   dał 7/8 na krótkim materiale, czyli **kiedy odpowie, odpowiada dobrze** -
   tylko zwykle nie odpowiada wcale. Do katalogu w `config.yaml` wpuszczaj
   modele, które kończą trzy przebiegi z trzech.
5. **Rozrzut bywa większy niż różnica między modelami** (Bielik Q5: 0–4 na
   krótkim materiale). Dlatego mediana i nawias, nigdy jedna liczba.

### Czego NIE tłumaczy konfiguracja (zmierzone 13.10)

Podejrzenie było mocne: Ollama bez `num_ctx` bierze 4096 tokenów i urywa
prompt, a strona to ~4300 tokenów plus schemat - więc model mógł nie widzieć
materiału, o który go pytamy. Pomiar, po trzy przebiegi na qwen2.5-coder:

| ustawienie | potwierdzone cytaty |
|---|---|
| num_ctx 4096 (urywa) | 3 *(6, 3, 3)* |
| num_ctx 8192 | **0** *(0, 0, 0)* |
| num_ctx 16384 | 2 *(2, 2, 2)* |
| num_ctx 16384, materiał 4 tys. znaków | 1 |
| num_ctx 16384, materiał 6 tys. znaków | 1 |
| num_ctx 16384, materiał 10 tys. znaków | 1 |

Wniosek jest nudny i trzeba go zapisać właśnie dlatego: **ani okno, ani
długość materiału nie tłumaczą słabego cytowania.** Okno zostało podane jawnie,
bo ciche urywanie promptu jest usterką samą w sobie - ale wierność cytatów
zostaje cechą modelu, a nie konfiguracji.

### Warto spróbować (jeszcze nie mierzone)

Skoro metryka jest gotowa, sprawdzenie kolejnego modelu kosztuje minutę:

```bash
ollama pull qwen2.5:14b-instruct     # wariant nie-coder, inne strojenie
ollama pull gemma3:12b               # inna rodzina, długi kontekst
ollama pull mistral-small3.2:24b     # największy, jaki zmieści się obok Ollamy
python scripts/leaderboard.py --modele qwen2.5:14b-instruct,gemma3:12b
```

Karta ma 16 GB i dzieli je z Whisperem — 24B w Q4 to już ciasno.
