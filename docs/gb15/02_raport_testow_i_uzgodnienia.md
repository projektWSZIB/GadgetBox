# GB-15 — raport testów i uzgodnienia

**Dane referencyjne:** `gadgetbox_gb14_test`
**Źródła shop:** `run_id=5` i `run_id=8`
**Historia statusów:** `run_id=5`, `8`, `11`
**Aktualizacja po niezależnym QA:** 22.12.2026

> Rozdzielono wyniki bazowego uruchomienia autora z 21.12.2026 od wyniku niezależnego QA z 22.12.2026. Wynik agregatu pozostał zgodny, ale QA wykryło błąd logiczny w sprzecznej sekwencji anulowanie → późniejsza płatność. Poprawka SQL jest przygotowana w patchu, lecz wymaga retestu na PostgreSQL.

## 1. Uzgodnienie agregatu — wynik bazowy

| Miara | Wynik |
|---|---:|
| Opłacone zamówienia sprzedażowe | 1 673 |
| Pozycje sprzedaży | 3 632 |
| Okres | 2026-08-01 – 2026-11-30 |
| Suma netto ze źródła | 1 368 171,66 PLN |
| Suma netto z obliczenia | 1 368 171,66 PLN |
| Różnica | 0,00 PLN |
| Zamówienia z różnicą | 0 |

Niezależne przeliczenie QA potwierdziło te wartości dla badanej populacji rzeczywistych zamówień. Nie wykazano błędnej wartości netto w tym zbiorze. DEF-GB15-02 dotyczy dodatkowego przypadku kontrolnego ze sprzeczną kolejnością zdarzeń, którego nie znaleziono w badanych dostawach.

Wartość netto pozycji uwzględnia rabat produktowy oraz proporcjonalną alokację rabatu koszykowego. Kwoty pozycji są zaokrąglane do groszy metodą największych reszt.

## 2. Wyniki miesięczne — wynik bazowy

| Miesiąc | Zamówienia | Sprzedaż netto | AOV |
|---|---:|---:|---:|
| 2026-08 | 382 | 262 971,96 PLN | 688,41 PLN |
| 2026-09 | 387 | 300 147,80 PLN | 775,58 PLN |
| 2026-10 | 376 | 366 086,51 PLN | 973,63 PLN |
| 2026-11 | 528 | 438 965,39 PLN | 831,37 PLN |
| **Razem** | **1 673** | **1 368 171,66 PLN** | **818,18 PLN** |

## 3. Scenariusze kontrolne i wynik QA

| ID / przypadek | Oczekiwany wynik | Wynik zaobserwowany w raporcie QA | Status QA |
|---|---|---|---|
| TC-01 — metadane dostaw | Dostawy zakończone `succeeded`, `run_id` i hashe zgodne | Dostawy 31.10 i 30.11 zgodne; `run_id=5,8`; `run_id=11` tylko aktualizacje statusów | PASS |
| TC-02 — odtwarzalność próbki | 8/8 wierszy CSV i manifest zgodne z hashami | 8/8 wierszy i CSV zgodne; manifest w dokumentacji/provenance ma 63 znaki, brakuje końcowej cyfry `3` | FAIL — DEF-GB15-01 / Minor |
| TC-03 — walidacja wejścia GB-14 | Hashe/liczności zgodne, odrzucenia nie wchodzą do obliczenia | 10/10 plików zgodnych; 5 odrzuconych rekordów orders z dostawy 31.10 | PASS |
| TC-04 — uzgodnienie miesięczne i całkowite | Wszystkie miesiące i suma zgodne, różnica na zamówieniu 0 | 1 673 zamówienia; 3 632 pozycje; 1 368 171,66 PLN; 0 zamówień z różnicą; niezależne `Decimal` | PASS |
| TC-05 — próbka rzeczywista | Zgodność z CSV i nagłówkami | 57,80 + 122,17 = 179,97 PLN; alokacje 3,58/2,84 oraz 6,02/7,56 PLN | PASS |
| TC-06 — referencyjne 2/180 | 2 zamówienia, 3 pozycje, 180 PLN, jeden dzień | Test logiki CTE na kontrolowanych danych: 2 zamówienia, 3 pozycje, 180,00 PLN | PASS |
| TC-07 — anulowanie rzeczywiste | Bez płatności i anulowanie przed płatnością wyklucza; anulowanie po płatności zachowuje sprzedaż | `SKL-100023` bez płatności wykluczone; `SKL-100010` pozostaje z 2 806,00 PLN i datą 01.08 | PASS |
| TC-08 — strefa czasu, wielokrotna płatność, exchange | Data z pierwszej płatności w `Europe/Warsaw`; exchange wyłączone | CTE: data 01.11, późniejsza płatność nie zmienia daty, exchange wyłączone | PASS |
| TC-09 — rabat i wiele pozycji | Poprawny podział rabatu; deterministyczny remis reszt | `SKL-000123` = 2 × 90,00 PLN; test remisu: 0,01/0/0 PLN, netto 2,99 PLN | PASS |
| TC-10 — anulowanie przed późniejszą płatnością | Brak sprzedaży lub jawny wyjątek do wyjaśnienia | Stary SQL ignorował historię statusu i liczył 1 zamówienie / 80 PLN mimo wcześniejszego anulowania | FAIL — DEF-GB15-02 / Major |
| TC-11 — duplikat nagłówka / brak pozycji | Kontrola deduplikacji i wyjątków | Brak opłaconego duplikatu lub opłaconego nagłówka bez pozycji w populacji; zakres docelowego ETL | N/A — OBS-GB15-03 przekazane do GB-18/20 |
| TC-12 — RZ-01 / RZ-02 | Osobne udokumentowanie nieznanego SKU/oferty i znanego SKU bez kosztu | Wartości netto są poprawne; pakiet nie rozdzielał i nie dokumentował osobno obu przypadków | FAIL — DEF-GB15-04 / Minor (dokumentacja) |
| TC-13 — PII, ograniczenia i zapis trwały | Brak PII/sekretów; SQL nie zapisuje do trwałych tabel | Przegląd kodu i wskazanych dowodów: brak PII w publikowanych polach, wyłącznie tabela tymczasowa | PASS w zakresie przeglądu; brak pełnego skanu repozytorium |
| TC-14 — niezależne uruchomienie PostgreSQL | Niezależny exit code 0 i pełny wynik | Tester nie miał dostępu do `gadgetbox_gb14_test` i klienta PostgreSQL; log autora nie zastępuje testu niezależnego | BLOCKED |
| TC-15 — separacja BI i RLS | Sprawdzenie staging/core oraz RLS na rzeczywistych kontach raportowych | Przegląd migracji i dowodów autora; brak niezależnego testu rzeczywistych kont BI | BLOCKED |
| TC-16 — integracja, Sprint Review i DoD | Wersja zintegrowana, przegląd, dowód Sprint Review i akceptacja PO | QA wskazało, że commit `ff8d4d0` był na gałęzi autora, nie w `main`; PR #9 otwarty; brak protokołu Sprint Review/PO | BLOCKED |

Podsumowanie: **9 PASS, 3 FAIL, 3 BLOCKED, 1 N/A**. Tester wskazał, że to wynik „DO POPRAWY / pełne E2E BLOCKED”.

## 4. Szczegóły rzeczywistej pary zamówień

### `SKL-101379` — 57,80 PLN

| Pozycja | Oferta | Wartość przed rabatem koszykowym po rabacie produktowym | Alokacja koszykowa | Netto pozycji |
|---|---|---:|---:|---:|
| 1 | GB000061 | 35,77 PLN | 3,58 PLN | 32,19 PLN |
| 2 | GB000327 | 28,45 PLN | 2,84 PLN | 25,61 PLN |
| **Suma** |  | **64,22 PLN** | **6,42 PLN** | **57,80 PLN** |

### `SKL-101455` — 122,17 PLN

| Pozycja | Oferta | Wartość przed rabatem koszykowym po rabacie produktowym | Alokacja koszykowa | Netto pozycji |
|---|---|---:|---:|---:|
| 1 | GB000300 | 60,15 PLN | 6,02 PLN | 54,13 PLN |
| 2 | GB000285 | 75,60 PLN | 7,56 PLN | 68,04 PLN |
| **Suma** |  | **135,75 PLN** | **13,58 PLN** | **122,17 PLN** |

Oba zamówienia mają datę pierwszej potwierdzonej płatności 2026-11-17 i są wielopozycyjne. Wartości alokacji odpowiadają wynikowi metody największych reszt.

## 5. Pochodzenie danych i run_id

| Data dostawy | delivery_id | shop run_id | Zakres użycia |
|---|---:|---:|---|
| 2026-10-31 | 3 | 5 | Zamówienia, pozycje i płatności w agregacie prototypu oraz historia statusów |
| 2026-11-30 | 4 | 8 | Zamówienia, pozycje, płatności i historia statusów; próbka rzeczywista |
| 2026-12-01 | 5 | 11 | Wyłącznie aktualizacje historii statusów; brak nowych zamówień/pozycji/płatności |

Dla dostawy 2026-12-01 metadane importu wskazały `completeness_requires_review=true` w związku z plikami o powtarzających się hashach. `run_id=11` nie jest źródłem nowych zamówień, pozycji ani płatności, ale jest potrzebny do pobrania przyrostowych aktualizacji historii statusów. `run_id=1` nie był wykorzystywany.

## 6. Pochodzenie plików wybranej pary

`evidence/provenance_sample.csv` zawiera identyfikatory wierszy CSV i SHA-256:

- `shop/orders.csv`: wiersze 179 i 255;
- `shop/order_lines.csv`: wiersze 371, 372, 539 i 540;
- `shop/payments.csv`: wiersze 199 i 269.

Poprawny SHA-256 manifestu dostawy 2026-11-30 (64 znaki):

`2f5e455f5e7bf93cca4048c579e70a512a06fcac06edf8f85cb55efb246856b3`

SHA-256 plików:

- `orders.csv`: `70922b0928fb81bd6a7ca94f35bfee8bf3bfb28911c50e314e3c7db43b12e19d`;
- `order_lines.csv`: `a14c14cb5586d78f567057d95f824426d743f6710593a0f8e67f8f569302b2f7`;
- `payments.csv`: `db9b608981ac8be46e53aa3716f3a0dd65c68b642d59268cebd5b0ef01dac6b8`.

## 7. Kontrole RZ-01 i RZ-02 — rozdzielenie zakresu

QA wskazało brak osobnego uzgodnienia dwóch różnych kontroli:

- **RZ-01 — nieznana oferta:** `ERR-RZ01-001`, pozycja z `offer_code=OFERTA-NIEZNANA-1`, bez potwierdzonej płatności. Nie wchodzi do sprzedaży, ponieważ nie ma kwalifikującej płatności. To przypadek kontroli jakości/rozpoznania oferty.
- **RZ-02 — znana oferta/SKU bez przyjęć i kosztu:** `SKL-100082/1`, `offer_code=GB000233`, SKU `GLO-GAD-00124-STD`. QA wskazało 5 opłaconych pozycji tego SKU, mimo że generator przewiduje brak przyjęć/kosztu. Opłacone pozycje pozostają w sprzedaży netto. Brak kosztu dotyczy marży/warstwy kosztowej, nie kwalifikacji sprzedaży netto.

Wniosek: nie wykluczać opłaconych pozycji RZ-02 z netto i nie rozszerzać GB-15 o implementację wymiaru SKU/kosztów. Mapowanie SKU i koszt pozostają w zakresach późniejszych etapów ETL.

## 8. DEF-GB15-02 — reguła anulowania przed płatnością

Wersja SQL sprawdzona przez QA 22.12.2026 pobierała pierwszą potwierdzoną płatność, ale nie odczytywała `staging.shop_order_status_history`. Dlatego zamówienie `sale` anulowane przed późniejszą płatnością mogło wejść do wyniku.

Przyjęte zachowanie po poprawce:

- brak potwierdzonej płatności — wykluczenie z netto;
- pierwsze zdarzenie `status_code='cancelled'` przed pierwszą potwierdzoną płatnością — wykluczenie z netto i jawny wyjątek;
- anulowanie i płatność z identycznym timestampem — wykluczenie i jawny wyjątek, ponieważ kolejności nie da się ustalić;
- anulowanie po pierwszej potwierdzonej płatności — sprzedaż pozostaje w pierwotnym okresie.

Poprawka w `etl/tests/GB15_sales_mart_prototype.sql` korzysta z osobnego parametru `status_run_ids`, domyślnie `5,8,11` w bazie referencyjnej. `run_id=11` zawiera aktualizacje statusów. SQL zapisuje sprzeczne sekwencje do tymczasowej tabeli `gb15_status_exception_result` i nie zalicza ich do sprzedaży.

**Status poprawki:** przygotowana w paczce QA, nieuruchomiona jeszcze na referencyjnej bazie PostgreSQL. Do czasu retestu nie oznaczać DEF-GB15-02 jako zamkniętego.

## 9. Wykonanie wersjonowanego SQL — rozróżnienie dowodów

Oryginalny skrypt został uruchomiony przez autora na `gadgetbox_gb14_test` jako `gb_transform` z `run_ids=5,8`. Zwrócił 1 673 zamówienia, 3 632 pozycje i różnicę 0,00 PLN. To historyczny dowód bazowej wersji SQL sprzed poprawki QA dotyczącej historii statusów.

Uruchomienie przez runnera po poprawce powinno obejmować dwa zestawy identyfikatorów:

```powershell
.\etl\tests\run_gb15_demo.ps1 `
    -Database gadgetbox_gb14_test `
    -RunIds "5,8" `
    -StatusRunIds "5,8,11" `
    -PsqlCommand "C:\Program Files\PostgreSQL\17\bin\psql.exe"
```

Dla poprawki trzeba zachować nowy log wykonania. Dotychczasowy log z 21.12.2026 nie potwierdza jeszcze działania nowego warunku statusowego.

## 10. Ograniczenia interpretacyjne

- Test referencyjny 180,00 PLN jest osobnym zestawem wartości kontrolnych, nie ręcznie wstawionymi rekordami staging/core/mart.
- Rzeczywista para zamówień daje 179,97 PLN; różnicy 0,03 PLN nie wolno „korygować” do testu referencyjnego.
- Agregaty pochodzą z zapytania prototypowego na `staging`; nie dowodzą publikacji finalnego faktu sprzedaży w `mart`.
- `demo_gb15.sql` dotyczy fixture 2026-10-15 na staging i nie zastępuje pełnego zapytania prototypu na dostawach GB-10.
- Testy logiki CTE na izolowanych danych w SQLite, z dostosowaniem składni PostgreSQL, nie są uruchomieniem oryginalnego SQL na PostgreSQL.
- Niezależne wykonanie PostgreSQL, RLS na rzeczywistych kontach BI, Sprint Review i akceptacja PO pozostają otwarte.
