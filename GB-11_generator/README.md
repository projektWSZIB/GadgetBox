# GB-11 — generator zdarzeń, magazynu i kosztów

Wersja 1.0.0, sprint S1. Prowadzi B, recenzja D. Powiązania R-01, DATA-01,
GB-09, GB-10 i GB-16. [Kontrakt źródeł](../docs/data-model/05-kontrakty-zrodel.md).
Generator działa niezależnie od GB-14 i PostgreSQL.

## Jak odtworzyć próbkę w PowerShellu

Wykonuj polecenia w głównym folderze GadgetBox. Użyj wirtualnego środowiska
z Pythonem 3.12 lub 3.13. Na Windows potrzeba bazy stref czasowych tzdata.
Jeżeli nie masz środowiska, utwórz je poleceniem `python -m venv .venv`.

```powershell
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install -r GB-11_generator\kod\requirements.txt
& $py -m unittest discover -s GB-11_generator\kod -v
$src = 'GB-10_generator/dane_sample'
$out = 'data/gb11_sample'
& $py GB-11_generator/kod/generate.py --gb10 $src --out $out --events 20000
& $py GB-11_generator/kod/verify.py --gb10 $src --out $out
```

Powtórne generowanie wymaga nowej nazwy katalogu wynikowego. Odczyt i walidację
można powtarzać w tym samym katalogu. Ziarno domyślne wynosi 20261201.
Dwa uruchomienia z identycznym wejściem, środowiskiem i ziarnem mają ten sam
zestaw dostaw. Test porównuje wszystkie pliki próbki bajt po bajcie przez SHA-256.

## Pełna historia i przekazanie do GB-16

Wskaż pełny katalog GB-10 v1.3.0. Potrzebne są dostawy, przekazanie
GB-11_koszty_sku.csv i GB-11_zamowienia_do_paczek.csv oraz trzy pliki modelu
wewnętrznego (manifest.json, products.csv, skus.csv) do ustalenia okresu
i dat aktywności SKU. Dla wejścia od D można użyć ścieżki do jego pełnego
zestawu. Dla załączonego wejścia rozpakuj jego zawartość do data/gb10_full.

Jeśli samodzielnie generujesz pełne wejście GB-10, użyj
[instrukcji GB-10](../GB-10_generator/kod/README.md) i uzgodnij identyczną
wersję danych z GB-16. Wczytywanie danych pochodzących z różnych przebiegów
GB-10 może zerwać powiązania. Porównaj input_hashes w raportach.

```powershell
$py = '.\.venv\Scripts\python.exe'
$src = 'data/gb10_full'
$out = 'data/gb11_full'
& $py GB-11_generator/kod/generate.py --gb10 $src --out $out --events 1000000 --seed 20261201
& $py GB-11_generator/kod/verify.py --gb10 $src --out $out --full
```

Jeżeli korzystasz z gotowych dostaw GB-11, rozpakuj folder gb11_full
do data i pomiń polecenie generate.py. Po walidacji przekaż GB-16 folder
dostawy oraz raport.json, parametry.json i control_cases.csv. Dane GB-11
i GB-10 muszą pozostać w osobnych katalogach, ponieważ daty manifestów
mogą się pokrywać. Nie dodawaj całej historii do Git.

## Wynik testu wykonawcy 20.12.2026

| Dane | Lokalizacja w dostawach dziennych | Liczba wierszy full |
| --- | --- | ---: |
| Sesje | web/sessions.jsonl | 209 715 |
| Zdarzenia | web/events.jsonl | 1 004 576 |
| Koszyki | web/carts.jsonl | 143 540 |
| Stany we wszystkich magazynach | erp/stock_W1.csv, stock_W2.csv, stock_W3.csv | 6 164 861 |
| Przyjęcia i koszt SKU | erp/goods_receipts.csv | 26 889 |
| Koszty kampanii | ads/campaign_costs.csv | 2 191 |
| Paczki | erp/shipments.csv | 106 438 |
| Pozycje paczek | erp/shipment_lines.csv | 233 068 |
| Numery seryjne | erp/item_units.csv | 134 820 |
| Odpowiedzi przewoźników | carrier/shipment_status.jsonl | 211 976 |

Liczby surowe uwzględniają błędy testowe. Pozostaje 1 004 575 poprawnych zdarzeń
i 60 735 zdarzeń zakupu. Horyzont stanów to 01.12.2024–30.11.2026, 730 dni,
3 magazyny, 2 190 plików. Dodatkowa dostawa 01.12.2026 obejmuje końcówkę
logistyki z GB-10. Słowniki kampanii, magazynów i przewoźników są w pierwszej
dostawie. Stany obejmują aktywne SKU od dnia premiery do dnia przed wycofaniem.

- [Pełny raport](raporty/full.json) i [wynik próbki](raporty/sample.json).
- [Przypadki kontrolne full](raporty/control_cases_full.csv).
- [Testy regresji](raporty/testy.txt).
- [Przykład z kosztami kampanii i błędami](raporty/przyklad/2026-08-01/manifest.json)
  oraz [przykład z paczkami](raporty/przyklad/2026-10-15/manifest.json)
  pochodzą z wariantu sample. To wycinek do inspekcji, więc wygeneruj całą
  próbkę do kontroli wszystkich relacji.

Test wykonano na Linuxie z Pythonem 3.12.16. Wejście full zbudowano lokalnie
generatorem GB-10 v1.3.0 z NumPy 2.3.5. Jego walidator kontraktu z pandas 2.2.3
zaliczył 83/83 kontrole. Wersje różnią się od środowiska referencyjnego GB-10
(Python 3.13, NumPy 2.5.3, pandas 3.0.5). Wynik dotyczy wejścia o skrótach
z raportu. Próbkę pobrano bezpośrednio z repozytorium. Przegląd D, potwierdzenie
próbki przez zespół i test importu po stronie GB-16 pozostają do wykonania.

## Jak sprawdzić wynik

Wariant full, dzień 2024-12-01, plik erp/stock_W1.csv. SKU GLO-AUR-00971-GRY
ma jawny wiersz z czterema zerami. Aktywne SKU GLO-CAB-01049-GRN celowo
nie ma wiersza w tym magazynie. Brak pomiaru to B-05 i nie wolno zamienić go na 0.

| Klucz kontrolny w pierwszym dniu pełnej historii | Plik | Oczekiwanie |
| --- | --- | --- |
| 2024-12-01 / W1 / GLO-CAB-01049-GRN | erp/stock_W1.csv | B-05, brak aktywnego SKU |
| 2024-12-01 / SOCIAL-01 | ads/campaign_costs.csv | T-04, odrzucić obie sprzeczne kwoty |
| ERR-E-STATUS | web/events.jsonl | T-05, typ zdarzenia spoza słownika |
| ERR-PZ-FLAG | erp/goods_receipts.csv | T-02, błędny status kompletności kosztu |

Wykazy są także w control_cases.csv dla każdego dotkniętego źródła.
B-05 sprawdza transformacja. Kody T sprawdza import. Walidator GB-11 potwierdza
obecność zaplanowanych przypadków. Test rzeczywistego reject_log należy do ETL.
Wariant sample ma własne klucze w raporty/sample.json. Poniższe polecenia
korzystają z wartości dla bieżącego katalogu wynikowego.

```powershell
$r = Get-Content "$out/raport.json" -Raw -Encoding UTF8 | ConvertFrom-Json
$r | Select-Object result, valid_events, stock_days, stock_files, stock_rows, example
Import-Csv "$out/control_cases.csv" -Encoding UTF8 | Format-Table
$stock = Import-Csv "$out/dostawy/$($r.first)/erp/stock_W1.csv"
$stock | Where-Object sku_code -eq $r.zero[2]
@($stock | Where-Object sku_code -eq $r.absent[2]).Count
```

## Decyzje do przeglądu przez D

- Dane JSON mają format JSON Lines. Sesja bez zgody zawiera tylko session_start
  i puste UTM. Scenariusze obejmują porzucenia na kolejnych etapach i wizyty
  z kilkoma ofertami. Zgoda pozostaje stała w obrębie sesji.
- Purchase wiążemy z czasem złożenia opłaconego, nieanulowanego zamówienia
  sprzedaży SHOP z przekazania. Wymiany i marketplace nie dostają zdarzenia
  zakupu WWW. Przykład SKL-000123 ma oferty OF-A i OF-B dla SKU-A i SKU-B.
- Koszty sprzed początku okresu otwierają historię ostatnią znaną ceną.
  Przy zmianie średniej ważonej uzupełniamy ilość równą stanowi poprzedniemu.
  Koszt nowego przyjęcia wynosi dwa razy cel minus poprzednia średnia.
  Przy zerowym stanie przyjęcie ma koszt docelowy. Wersje kosztu tworzy ETL.
  Dla sześciu SKU bez przyjęć zapas otwarcia wynika z planowanych wydań
  na magazyn plus pięć sztuk bufora. Dla zestawów stan wynika ze składników.
- Model wysyłek przyjmuje jedną paczkę na wysłane zamówienie. Podział zapasu
  otwarcia między magazyny jest symulowany. Sposób tworzenia numerów seryjnych
  i listę kategorii w kod/slowniki.json należy uzgodnić z GB-12.
- Niepoprawny status odwzorowano przez błędny typ zdarzenia i niepoprawną flagę
  kompletności kosztu. Schemat przewoźników GB-09 nie przewiduje pola status.
  Inne scenariusze błędów z całego katalogu GB-09 wykraczają poza tę próbkę.
