# GB-12 v1.0.1 – generator RMA i planu sprzedaży GadgetBox

Generator tworzy syntetyczne dane zwrotów, reklamacji i korekt płatności (źródło `rma`) oraz plan sprzedaży netto (źródło `plan`). Dane są zgodne z [kontraktem źródeł GB-09](../../docs/data-model/05-kontrakty-zrodel.md) (etap 5, sekcje 7 i 8). Wejściem są dane GB-10: sprawy wskazują prawdziwe pozycje sprzedaży, a numery seryjne te same sztuki, które wysyła GB-11. Dane są fikcyjne (e-maile w domenie `example.test`, telefony `+48 000 …`).

Powiązania: R-04, R-05, INT-05 (FR-OBS-06, FR-OBS-07, NFR-OBS-01), FR-07, FR-08, FR-25. Prowadzi D, przegląd C.

## Wymagania

Python 3.10+ (referencyjnie 3.13), tylko biblioteka standardowa. Na Windows potrzebna jest baza stref czasowych: `pip install -r requirements.txt` (pakiet `tzdata`). Test niezależności planu uruchamia też generator GB-10, więc wymaga jego bibliotek (`GB-10_generator/kod/requirements.txt`).

## Uruchomienie

W folderze `GB-12_generator/kod`:

```text
python generate_rma.py --gb10 ../../GB-10_generator/dane_sample --out out/sample
python verify_gb12.py  --gb10 ../../GB-10_generator/dane_sample --out out/sample
python test_gb12.py
python test_qa_gb12.py
```

Pełny zestaw: wskaż pełny katalog GB-10 v1.3.0 (`python generate_sales.py --preset full --out out/full` w GB-10), np. `--gb10 ../../GB-10_generator/kod/out/full`. Trwa ok. 5 s. Preferowany tryb integracyjny: podaj **ten sam kompletny katalog logistyczny GB-11** w obu poleceniach. Dane GB-11 muszą pochodzić z tego samego zestawu GB-10; odbiór obejmuje wszystkie wysłane sztuki seryjne, a nie pojedynczą dostawę.

```text
python generate_rma.py --gb10 ../../GB-10_generator/dane_sample --gb11 <GB11_OUT> --out out/integrated
python verify_gb12.py --gb10 ../../GB-10_generator/dane_sample --gb11 <GB11_OUT> --out out/integrated
```

Zamiast pełnego katalogu dostaw można wskazać kompletny eksport logistyczny z `erp/shipments.csv` i `erp/item_units.csv`. Jeżeli pliki mają manifest, weryfikowane są ich skróty i liczności. Brak lub niespójność sztuk, duplikat paczki albo numeru seryjnego powodują FAIL. Tryb bez `--gb11` korzysta z reguł zgodności z PR #10 (commit `cb60afd`); nie zastępuje to testu integracji z rzeczywistymi dostawami. Zmiana algorytmu paczek w GB-11 wymaga retestu.

Katalog wynikowy musi być pusty. Ten sam seed (domyślnie 20261201) i to samo wejście GB-10 dają bajt w bajt te same pliki.

## Układ wyniku

```text
dostawy/<RRRR-MM-DD>/manifest.json   synthetic, generator GB-12, wersja, seed, dzień danych, pliki z rows i sha256
dostawy/<RRRR-MM-DD>/rma/            cases.csv, case_lines.csv, case_status_history.csv, reason_codes.csv, control_cases.csv
dostawy/<RRRR-MM-DD>/plan/           sales_plan.csv, control_cases.csv
przeglad/sledzenie_spraw.csv         pozycja sprawy → pozycja sprzedaży, ilość sprzedana, wartość pozycji, oczekiwana korekta
przeglad/przyklady.md                przykłady do odbioru z oczekiwanymi wartościami
kontrola/wykaz_przypadkow_kontrolnych.csv   wszystkie celowe błędy oraz sprawy z danymi osobowymi (NFR-OBS-01)
parametry.json                       seed, wersja, odciski wejścia GB-10, liczności
```

Tabele z karty to w kontrakcie pliki: `rma_case` → `rma/cases.csv`, `rma_line` → `rma/case_lines.csv`, `rma_status_history` → `rma/case_status_history.csv`. Do core trafiają jako `core.rma_case`, `core.rma_line` i `core.rma_status`.

Dni dostaw są takie same jak w GB-10 (2026-10-31, 2026-11-30, 2026-12-01). GB-12 ma osobny katalog dostaw z własnym manifestem (etl-architecture.md, sekcja 3). Dostawa zawiera sprawy zgłoszone w jej oknie i pozycje, których stan się zmienił. Sprawa zgłoszona w październiku i rozstrzygnięta w listopadzie przychodzi więc najpierw bez rozstrzygnięcia, a w dostawie listopadowej jako aktualizacja (staging zachowuje kolejne wersje, a transformacja rozstrzyga aktualność po kluczu naturalnym). Historia statusów jest tylko dopisywana.

## Co generuje (pełny zestaw)

| Rodzaj sprawy | Sprawy | Pozycje | Rozstrzygnięcia pozycji |
| --- | --- | --- | --- |
| odstąpienie od umowy (`withdrawal`) | 4 120 | 6 613 | refund 6 153, rejected 332, w toku 128 |
| reklamacja (`complaint`) | 1 766 | 1 766 | repair 602, replacement 380, refund 352, rejected 392, w toku 40 |
| korekta płatności (`payment_correction`) | 1 194 | 2 545 | refund 2 545 |
| razem | 7 080 | 10 924 | 2 299 pozycji częściowych, 2 856 z numerem seryjnym |

Plan: 129 wierszy w wersjach `budzet-2024` (grudzień 2024), `budzet-2025`, `budzet-2026`, `korekta-2026-Q3` (lipiec–grudzień 2026) i `budzet-2027` (dostawa 2026-11-30), osobno dla SHOP, MARKETPLACE i całej firmy (pusty kanał).

## Decyzje

- **Źródła spraw.** Korekty płatności (anulowanie po opłaceniu) i reklamacje zakończone wymianą powstają 1:1 z plików przekazania GB-10 (`GB-12_sprawy_do_wygenerowania.csv`), z tymi samymi numerami RMA, pozycjami i kwotami. Pozostałe sprawy to losowe odstąpienia (ok. 4% zamówień, zgłoszenie 1–14 dni po doręczeniu) i reklamacje (ok. 1,6%, zgłoszenie do 2 lat po doręczeniu) z doręczonych pozycji sprzedaży.
- **Częściowy zwrot.** Przy pozycji z kilkoma sztukami klient zwraca część albo całość. Wszystkie zwroty pieniędzy jednej pozycji obejmują najwyżej sprzedaną ilość, a każda sztuka z numerem seryjnym dostaje zwrot najwyżej raz.
- **Kwota.** Kontrakt pozwala wpisać `correction_net_pln` tylko przy korekcie płatności. Przy zwrocie sztuk kwotę liczy transformacja z wartości netto pozycji (etap 4: wartość pozycji × ilość zwrotu / ilość, zaokrąglenie narastające). Dlatego pliki RMA nie mają kwoty zwrotu, a oczekiwana kwota każdej pozycji jest w `przeglad/sledzenie_spraw.csv`. Zgodnie z kartą przyjmujemy pełny zwrot kwoty za towar. Przelewów refundacji nie generujemy (FR-OBS-05, Won't).
- **Numery seryjne.** Mają je smartwatche, słuchawki, głośniki i powerbanki (podkategorie SMW-01, SMW-04, SLU-01–04, GLO-01–04, LAD-03, ta sama lista co w GB-11). Kable i drobne akcesoria są bez numeru. Numer pochodzi z rzeczywistych plików GB-11 w trybie `--gb11`. W trybie zgodności reguła to `SN-<paczka>-<pozycja>-<sztuka>` z uwzględnieniem paczek referencyjnych P1–P4 (sprawy 3001 i 3002) oraz kolejności zamówień z pliku `GB-11_zamowienia_do_paczek.csv`. Pozycja z numerem ma zawsze 1 sztukę.
- **Przyczyny (FR-OBS-06).** Każda pozycja ma kod przyczyny zgłoszonej w kodach kanału; po weryfikacji lub rozstrzygnięciu ma również kod przyczyny zweryfikowanej (z wyjątkiem korekt płatności) (np. sklep `WADA`, marketplace `DEFECTIVE`). `reason_codes.csv` mapuje je na wspólny słownik z flagą jakości. Przy odrzuconej reklamacji przyczyna zweryfikowana to „nie stwierdzono wady”.
- **Statusy (FR-OBS-07).** Sprawa przechodzi przez `reported → received → in_verification → decided → closed`. Korekta płatności ma `reported → decided → closed` w dniu anulowania. Status `decided` jest w dniu `decided_on`, a decyzja może wypaść w innym miesiącu niż weryfikacja (FR-08).
- **Horyzont.** Nic nie wychodzi poza ostatnią dostawę GB-10. Sprawy w toku na koniec okresu mają puste rozstrzygnięcie i `fulfilment_method = none`.
- **Plan.** Plan powstaje wyłącznie z `plan_config.json` (cele roczne, profil sezonowy, korekta wersji) i ziarna. Generator nie przekazuje do funkcji planu żadnych danych sprzedaży, więc plan nie jest wyliczony wstecz jako procent wykonania. Test sprawdza to wprost: przy innych danych GB-10 plan jest identyczny. Plan firmy nie jest sumą planów kanałów (K-17).
- **Dane osobowe.** Sprawy mają fikcyjne dane kontaktowe klienta z GB-10. Część opisów zawiera telefon i e-mail. Pięć takich spraw jest w wykazie kontrolnym z kodem NFR-OBS-01: te dane mają zostać tylko w staging.

## Przypadki kontrolne

Błędne rekordy mają numer sprawy z prefiksem `ERR-RMA-` albo wersję planu `ERR-…` i są wypisane w `control_cases.csv`:

| Kod | Przypadek |
| --- | --- |
| B-10 | sprawa do nieistniejącego zamówienia; pozycja 99 nieistniejąca w zamówieniu (błędne powiązanie ze sprzedażą) |
| B-03 | zwrot o 1 szt. większy niż sprzedana ilość |
| B-06 | kod rozstrzygnięcia spoza słownika (`voucher`) |
| B-02 | status sprawy spoza słownika |
| RZ-04 | kod przyczyny bez mapowania |
| RZ-08 | identyczny wiersz statusu powtórzony |
| T-02, T-03, T-04, T-05 | zła data, puste wymagane pole, ten sam klucz z inną treścią, wartość spoza listy |
| B-11, T-02, T-03, T-04 (plan) | miesiąc inny niż pierwszy dzień i nieznany kanał; kwota z przecinkiem; plan bez wersji; powtórzony klucz |

## Przykłady do odbioru

| Przykład | Oczekiwany wynik |
| --- | --- |
| Częściowy zwrot: sprawa 3002, zamówienie SKL-000125 (3 szt. SKU A w dwóch pozycjach), zwrot 1 szt. z pozycji 1 (etap 4) | ilość 1 z 2 szt. pozycji, wartość pozycji 90,00 zł, korekta 45,00 zł z dniem 2026-10-28 |
| Zwrot z kontraktu: sprawa 3001, SKL-000123, pozycja 2 (SKU B) | ilość 1, korekta 90,00 zł z dniem 2026-10-24, powrót do sprzedaży 2026-10-24 |
| Plan: październik 2026, SHOP, wersja `budzet-2026` | 2 503 000,00 zł netto (dla porównania `korekta-2026-Q3`: 2 406 000,00 zł; cała firma `budzet-2026`: 3 751 000,00 zł) |

Każdą sprawę można prześledzić do pierwotnej pozycji: `rma/cases.csv` (kanał, zamówienie) → `rma/case_lines.csv` (`order_line_no`) → `order_lines.csv` w dostawach GB-10. Gotowe zestawienie jest w `przeglad/sledzenie_spraw.csv`.

## Walidacja i testy

`verify_gb12.py` (43 kontrole dla próbki) sprawdza manifesty, kolumny i typy, klucze, reguły B-02, B-03, B-06, B-10, B-11, RZ-04 i RZ-08. Porównuje wykryte błędy z `control_cases.csv`, a poza nimi dane muszą być czyste. Sprawdza też:

- powiązanie z pozycjami i ilościami GB-10 oraz limit zwrotów,
- odtworzenie spraw z przekazania GB-10 1:1 i reklamację dla każdego zamówienia wymiany (B-07),
- numery seryjne, daty, sposób realizacji, kwoty korekt, historię statusów i przyrosty,
- pełną zgodność każdego pola i klucza w pliku śledzenia, w tym kwot korekt,
- każdą dostawę przyrostową przed kolejnym nadpisaniem, dodatnie ilości, przyczyny po weryfikacji, brak osieroconych statusów, integralność wejściowego offers.csv i jednoznaczność manifestów,
- kontrolowane odrzucanie niepoprawnej struktury CSV (kod 1 i raport przy opcji `--raport`),
- plan: zgodność z konfiguracją, dostawą ustaloną dla wersji, kompletność wersji i pokrycie okresu sprzedaży.

`test_gb12.py` sprawdza dane czyste, powtarzalność, niezależność planu przy innych danych GB-10 i krótki okres oraz 16 mutacji. Wśród nich są błędne powiązanie, ilość ponad sprzedaną, nieznane rozstrzygnięcie, cudzy numer seryjny, brak reklamacji dla wymiany, zmieniona kwota planu, ziarno `null` i usunięte dane osobowe. CI uruchamia to przy każdym pull requeście zmieniającym generatory (workflow „GB-12 Generator”). Oddzielny job sprawdza zgodność próbki RMA z rzeczywistymi numerami seryjnymi wygenerowanymi przez GB-11.

`test_qa_gb12.py` odtwarza 13 niezależnych testów regresji (w tym 11 mutacji i integralność GB-10). Jeżeli kod GB-11 jest dostępny, test dodatkowo uruchamia jego rzeczywiste funkcje logistyczne, weryfikuje powiązania i sprawdza tryb `--gb11`. Na oddzielnej gałęzi można podać `--gb11-code <katalog kodu GB-11>`; brak tej gałęzi jest jawnie raportowany jako SKIP dla testu integracji.

Wyniki: `../raporty/raport_walidacji_full.md`, `../raporty/raport_walidacji_sample.md`, `../raporty/wynik_testow.txt` (testy autora) i `../raporty/wynik_testow_qa.txt` (regresja QA).

## Historia zmian

- **1.0.1:** numery seryjne spraw 3001 i 3002 dostosowane do podziału zamówień przykładowych na paczki P1–P4 w GB-11 v1.1.0 (PR #19). Walidator z `--gb11` sprawdza wszystkie numery z pełnego eksportu GB-11, a nie tylko dni obecne w danych. Poprawki QA DEF-GB12-01..08: dodatnie ilości, przyczyny po weryfikacji, brak osieroconych statusów, kontrola wersji planu, pliku śledzenia, manifestów i struktury CSV.
- **1.0.0:** pierwsza wersja.
