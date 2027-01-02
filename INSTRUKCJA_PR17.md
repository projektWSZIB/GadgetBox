# GadgetBox – poprawki GB-12 po niezależnym review PR #17

Data retestu: 27.12.2026.

- PR #17: <https://github.com/projektWSZIB/GadgetBox/pull/17>
- Zadanie GB-12: <https://trello.com/c/0g5o8AW0>
- Wersja bazowa PR #17: `6c72a534af376bfbe0ded8a2df39c6646fe25c9a`
- Referencja GB-11 (PR #10): `cb60afdf768847320f6f3f378bf60f012b4f916c`
- Poprawiona wersja generatora GB-12: 1.0.1.

## Instalacja ręczna

1. Przełącz lokalne repo na gałąź źródłową PR #17. Przed podmianą porównaj commit z wersją bazową powyżej i zachowaj ewentualne własne zmiany.
2. Rozpakuj ZIP. Skopiuj foldery `GB-12_generator` i `.github` do katalogu głównego repo GadgetBox. Potwierdź nadpisanie istniejących plików. Nie zastępuj całych katalogów w sposób usuwający inne pliki repo – scal katalogi.
3. Plik `INSTRUKCJA_PR17.md` pozostaw poza repozytorium, chyba że chcesz go dodać jako dokumentację pomocniczą.
4. Uruchom polecenia z sekcji „Retest”, sprawdź różnice (`git diff`, `git status`) oraz wyniki CI po pushu na gałąź PR #17. Nie wykonuj merge przed weryfikacją.

| Ścieżka w repo | Działanie |
| --- | --- |
| `GB-12_generator/kod/generate_rma.py` | Podmień |
| `GB-12_generator/kod/verify_gb12.py` | Podmień |
| `GB-12_generator/kod/README.md` | Podmień |
| `GB-12_generator/kod/test_qa_gb12.py` | Dodaj |
| `GB-12_generator/dane_sample/` | Podmień zawartość (24 pliki, w tym manifesty) |
| `GB-12_generator/raporty/raport_walidacji_sample.md` | Podmień |
| `GB-12_generator/raporty/raport_walidacji_full.md` | Podmień |
| `GB-12_generator/raporty/wynik_testow.txt` | Podmień |
| `GB-12_generator/raporty/wynik_testow_qa.txt` | Dodaj |
| `.github/workflows/gb12-generator.yml` | Podmień |

Nie ma zmian w GB-10, GB-11, plan_config.json, oryginalnym test_gb12.py ani migracjach SQL. Nie dodawaj pełnego zbioru danych do repo.

## Potwierdzenie błędów i retest

| ID | Test | Przed (aktualny PR #17) | Po |
| --- | --- | --- | --- |
| DEF-GB12-01 | Numery seryjne spraw 3001/3002 na rzeczywistym kodzie GB-11 | 28/30 zgodnych | 30/30; zgodność także w trybie --gb11 |
| DEF-GB12-02 | Ilość 0, -1 lub 999 w odrzuconej reklamacji nieseryjnej | 3 razy fałszywe PASS 37/37 | Wszystkie odrzucone przez kontrolę ilości |
| DEF-GB12-03 | Niedozwolone rozstrzygnięcie voucher w starszej dostawie, nadpisane prawidłowym w kolejnej | Fałszywe PASS 37/37 | Odrzucone na poziomie wcześniejszej dostawy |
| DEF-GB12-04 | Status QA-NO-CASE bez sprawy | Fałszywe PASS 37/37 | Odrzucony |
| DEF-GB12-05 | Zmieniony klucz, SKU, ilości i wartość w trace oraz niezależnie zawyżona kwota korekty | 2 razy fałszywe PASS 37/37 | Oba przypadki odrzucone |
| DEF-GB12-06 | Pusta przyczyna zweryfikowana w rozstrzygniętej reklamacji (repair) | Fałszywe PASS 37/37 | Odrzucona |
| DEF-GB12-07 | Niezgodny hash offers.csv wejścia GB-10; kontradyktoryjny duplikat wpisu w manifeście | 2 razy fałszywe PASS 37/37 | Oba odrzucone; uszkodzone offers.csv odrzuca też generator |
| DEF-GB12-08 | Skrócony wiersz CSV, manifest poprawny | TypeError, brak kontrolowanego raportu | Kod 1 i raport FAIL, bez traceback |
| Dodatkowa kontrola | Wiersz planu budzet-2027 przeniesiony do wcześniejszej dostawy | Fałszywe PASS 37/37 | Odrzucony |

Mutacje danych dostaw mają przeliczone manifesty (poza testami sprawdzającymi samą integralność). Dzięki temu błąd nie zostaje wykryty wyłącznie przez zmianę SHA-256. Testy regresji sprawdzają konkretną kontrolę, nie dowolny FAIL.

## Wyniki po poprawkach

- Próbka GB-10: 43/43 kontroli, 140 spraw, 180 pozycji, 129 wierszy planu.
- Pełny zestaw GB-10: 43/43 kontroli, 7 080 spraw, 10 924 pozycje, 129 wierszy planu.
- Oryginalny test_gb12.py: 4/4 grup, 16/16 mutacji.
- Powtarzalność: 24/24 identycznych plików przy tym samym ziarnie.
- Niezależność planu od sprzedaży: PASS, krótki okres 40/40 kontroli.
- Nowy test_qa_gb12.py: 13/13 testów, w tym 11 mutacji wyjścia, integralność wejścia i referencje numerów seryjnych.
- Integracja próbki z kodem GB-11: 30/30 numerów w obu trybach, 44/44 kontroli z rzeczywistym eksportem logistycznym; brak źródła i brak jednej sztuki są odrzucane.
- Nowa próbka repo: diff -r względem niezależnie wygenerowanej próbki bez różnic.
- Środowisko testowe: Python 3.12.16; uruchomiono skrypty lokalnie w izolowanym katalogu.

## Retest lokalny (PowerShell)

W katalogu głównym repo:

```powershell
cd GB-12_generator/kod
python -m pip install -r requirements.txt -r ../../GB-10_generator/kod/requirements.txt
python generate_rma.py --gb10 ../../GB-10_generator/dane_sample --out out/qa_pr17
python verify_gb12.py --gb10 ../../GB-10_generator/dane_sample --out out/qa_pr17 --raport out/qa_pr17_report.md
python test_gb12.py
python test_qa_gb12.py
```

Wybierz nowy/pusty katalog wyjściowy przy ponownych uruchomieniach. Jeśli kod GB-11 znajduje się na innej gałęzi, wyeksportuj go do osobnego katalogu i uruchom np.:

```powershell
python test_qa_gb12.py --gb11-code "C:/sciezka/GB-11_generator/kod"
```

## Decyzje i ograniczenia

- GB-11 PR #10 nie był częścią bazowej gałęzi PR #17. Zachowano deterministyczny tryb domyślny zgodny z aktualną, zweryfikowaną implementacją PR #10, obejmujący paczki P1–P4. Docelowo zalecany jest tryb `--gb11` w generatorze i walidatorze z kompletnym eksportem tego samego GB-10.
- Integracja GB-11 została przeprowadzona na próbce, za pomocą rzeczywistego kodu planowania paczek i funkcji logistycznej PR #10; pełny zestaw sprawdzono walidatorem bez rzeczywistego GB-11. Nie uruchomiono całego procesu magazynowego GB-11 ani ETL do PostgreSQL.
- Workflow zaktualizowano tak, by uruchamiał regresję w GitHub Actions, a integrację, gdy kod GB-11 jest dostępny. Nie uruchomiono zdalnego CI na zmienionej gałęzi, ponieważ pliki mają być wgrane ręcznie.
- Próbka GB-10 była zweryfikowana względem repo: dane odczytywane przez GB-12 i ich manifesty były zgodne; parametry modelu GB-10 także zgodne. Dwa lokalne pomocnicze pliki modelu/raportu GB-10 różniły się od repo, lecz nie wpływały na wynik generowania GB-12.
- Nie wykonano żadnych zmian w GitHub, Trello ani Confluence.
