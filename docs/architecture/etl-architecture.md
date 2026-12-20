# Wspólny kontrakt implementacji ETL — GadgetBox

Status: propozycja do niezależnego review zespołu (GB-14/16).
Dokument doprecyzowuje wykonanie zadań, nie zmienia kontraktów źródeł ani schematu.
Po wykryciu sprzeczności z zatwierdzonymi ADR, GB-09 lub migracjami należy zgłosić
ją w PR i uzgodnić rozwiązanie; nie zmieniać ich jednostronnie.

## 1. Źródła prawdy

- [C4 kontenery](c4-container.md) — granice odpowiedzialności.
- [Kontrakty źródeł GB-09](../data-model/05-kontrakty-zrodel.md) — format, klucze, T/B/RZ.
- [Projekt fizyczny](../data-model/06-projekt-fizyczny.md) i
  [migracje](../../db/migrations/) — rzeczywisty DDL i role.
- [ADR-004](../adr/ADR-004-scd2-koszt-produktu-i-segment-klienta.md) — historia.
- [ADR-005](../adr/ADR-005-run-id-i-rejestr-odrzucen.md) — audyt.
- [ADR-006](../adr/ADR-006-pseudonimizacja-dane-osobowe-w-staging.md) — dostęp.
- [Uruchomienie bazy](../../db/README.md) — PostgreSQL 17 na Windows.
- [GB-10, PR #5](https://github.com/projektWSZIB/GadgetBox/pull/5) — generator;
  odbiór po akceptacji jego wersji. GB-11/12: walidować dostawy po ich udostępnieniu.

## 2. Jeden potok, jeden publiczny interfejs

Implementujemy ETL w Pythonie, korzystając z PostgreSQL 17 i zgodnej biblioteki
libpq (proponowany psycopg 3). Autor GB-14 ustanawia wspólny pakiet i konfigurację;
GB-16 rozszerza adaptery, a dalsze karty dodają transformacje w tym samym pakiecie.
Nie tworzymy odrębnych skryptów o różnej semantyce logów i kluczy.
Nazwy modułów wewnątrz katalogów mogą się zmienić w PR po uzgodnieniu.

```text
etl/
  __init__.py
  __main__.py
  README.md
  config/
  extract/
  validation/
  staging/
  core/
  mart/
  tests/
```

Wspólny interfejs CLI do zaimplementowania (nie są to istniejące komendy):

```powershell
python -m etl import --root 'C:\GadgetBox\dostawy' --from 2026-10-15 --to 2026-10-17
python -m etl transform --run-id 123
python -m etl publish --from 2026-10-15 --to 2026-10-17
```

Opcjonalny filtr `--source` przy wyborze dostaw musi uwzględniać kompletność
manifestu: nie wolno oznaczać całej dostawy jako zaimportowanej po wczytaniu
tylko części jej plików. W pierwszej wersji importujemy cały manifest.
Przyjmujemy zakres dat włącznie; `--root` wskazuje katalog dostaw generatora,
a identyfikatory źródeł są zgodne z GB-09. Wersje narzędzi, zależności i
instalację opisuje GB-14; kolejne zadania zachowują zgodność CLI.
Wywołanie transformacji dla `run_id` może wymagać wcześniejszych runów
referencyjnych; kolejność i brak zależności muszą być jawnie raportowane.
GB-25 dodaje orkiestrację przyrostową całego potoku, nie zastępuje importera.

Konfiguracja libpq zgodna z `db/.env.example`: PGHOST, PGPORT, PGDATABASE,
PGUSER, PGCLIENTENCODING, PGPASSFILE/bezpieczne poświadczenia poza repozytorium.
Przykład konfiguracji bez sekretów; używamy osobnej bazy testowej.
Role: import `gb_loader`, transformacja i publikacja `gb_transform`, BI
`gb_reader` / odpowiednia rola biznesowa. Nie uruchamiamy kodu ETL jako
administrator omijający uprawnienia. Rola jest ustawiana dla połączenia
(np. PGOPTIONS), nie w treści importowanych danych.

## 3. Kontrakt wejścia i pochodzenie

Każdy generator ma osobny katalog dostaw. Dzień danych, wersja, seed,
generator, synthetic i lista file(path, rows, sha256) z manifestu są
wiążące. Porównujemy katalog z data_day, zakres ścieżek, hash surowych
bajtów i faktyczne liczności (CSV bez nagłówka; JSONL jeden obiekt na wiersz).
Nie czytamy ścieżek poza katalogiem dostawy, nie modyfikujemy wejścia.
GB-10 i GB-11 mogą dostarczyć różne pliki ERP dla tej samej daty.

CSV jest UTF-8 bez BOM, po nagłówkach, przecinki i cytowanie wg GB-09;
JSONL zachowuje precyzję kwot (tekst dziesiętny) i null. Bez float do
rozliczeń. Brak wartości nie jest zerem. Staging zachowuje tekstową
postać danych zgodnie z DDL i metadane `run_id`, `load_file_id`, `row_no`.
Mapowania są jawne i konfigurowalne, bez tworzenia tabel z nazw z plików.

GB-14: shop, marketplace i katalog ERP (22 pliki typów danych).
GB-16: Web JSONL, ERP magazyn/paczki CSV, Ads CSV, Carrier CSV/JSONL,
RMA CSV i Plan CSV. Pełne mapowanie w GB-09, kartach GB-14/16 i migracji
003. Stock ma wiele plików, z kodem magazynu w scope_code i dniem w data_date.
`control_cases.csv` trafia do staging.control_case (file → file_name);
nie filtruje danych. model_wewnetrzny, przekazanie i testy_negatywne
nie są zwykłymi danymi wejściowymi hurtowni. Testy negatywne osobno.

## 4. Import i transakcje

Jedna dostawa (manifest) może zawierać wiele źródeł. Tworzymy i zatwierdzamy
`load_run` dla każdego przetwarzanego źródła przed transakcją danych.
Rejestrujemy jeden `delivery` dla manifestu; jego run_id wskazuje jeden
z rzeczywistych przebiegów źródeł dostawy (deterministycznie pierwszy według
kodu źródła). Każdy load_file wskazuje delivery i swój właściwy run_id.

Walidacja krytyczna wszystkich plików przed zapisem danych. Podczas
transakcji ponownie zapewnić zgodność wejścia z odczytanym hashem.
Dla skutecznej dostawy zatwierdzamy atomowo rejestr delivery, load_file,
wiersze staging, techniczne odrzucenia pojedynczych rekordów, liczności
i statusy succeeded. T-01/T-06/T-07 albo awaria: nie publikujemy żadnej
niepełnej dostawy ani mart. Wycofujemy niezatwierdzone dane całego manifestu
(konserwatywna polityka atomowości, do potwierdzenia na review).
W osobnej transakcji zachowujemy diagnostykę w reject_log tam, gdzie jest
kod kontraktu i zamykamy zapisane runy jako failed z finished_at.
Dla pliku bez zatwierdzonego wpisu load_file_id pozostaje NULL.
T-07 nie może tworzyć fikcyjnej dostawy z is_synthetic=true.
Nie dodajemy własnego kodu T dla awarii infrastruktury; raport techniczny
przechowuje błąd bez sekretów. Statusy DDL: running, succeeded, failed.

Staging jest append-only. Idempotencja na manifest_hash i (source_system,
file_hash) zgodnie z migracją 002. Podczas współbieżności serializujemy
ładowanie (np. blokada doradcza w transakcji) i weryfikujemy istniejący wpis
oraz status run, nie maskujemy błędów unikalności. Zatwierdzony manifest
jest no-op. Identyczny plik jest pomijany; raport podaje powód, hash,
dzień i poprzednie powiązanie. Dla tej samej treści w innym logicznym
pliku/dniu (np. pusty CSV z nagłówkiem) istniejące UNIQUE nie zapewnia
oddzielnego wiersza load_file. Raport ma wykazać oba wystąpienia i brak
nowego zapisu; nie utożsamiamy automatycznie nowego dnia z brakiem danych
ani z poprzednim dniem. Jeżeli nie da się ustalić kompletności zgodnie
z kontraktem, potrzebna jest uzgodniona zmiana modelu przez migrację.
Nie modyfikować hash ani DDL dla obejścia unikalności.

`load_count`: jedna pozycja per run, step, table; sumujemy wszystkie
przetworzone pliki tej tabeli. Odnotowujemy `odczytane = przyjęte + odrzucone`; rozbieżności liczą się
jako przyjęte na etapie transformacji.
Pominięcia raportujemy osobno (jeżeli brak przetworzonych wierszy: 0/0/0).
W przypadku rollback nie raportujemy wierszy jako przyjęte.
Raport pokazuje nieprzetworzone/odrzucone pliki oddzielnie od liczności
rekordów; nie zastępuje się nimi liczb z manifestu. Bez cichego pomijania.

## 5. Granice walidacji i transformacji

| Rodzaj | Etap | Skutek |
| --- | --- | --- |
| T-01, T-06, T-07 | import | odrzucenie pliku/dostawy, brak publikacji |
| T-02, T-03, T-05 | import | odrzucenie rekordu |
| T-04 | import | wszystkie konfliktujące wiersze danego klucza |
| B-01–B-16 | transform | rekord zostaje w staging, nie trafia do core |
| RZ-01–RZ-10 | transform | przyjęcie do core z oznaczeniem |

Identyczne powtórzenie przyjmujemy do staging, a w core deduplikujemy
i zapisujemy RZ-08. T-01 dotyczy nagłówka CSV; przy JSONL brak wymaganego
pola w pojedynczym obiekcie to T-03, błędna składnia/typ to T-02
(proponowana interpretacja kontraktu do review).
Wykaz 33 istniejących reguł w GB-09 jest wiążący. Logujemy z właściwym
step, kind, source_system, table_name, record_key, reason_code,
reason_text, run_id i load_file_id (gdy dostępny).
Klucze zapisywać deterministycznie wg przykładu DDL; uzgodnić zgodność
z kluczami control_cases dla każdej domeny. Nie ujawniać PII w raportach.

GB-17: aliasy po source_system, alias_type i kodzie; EAN według funkcji
core.ean13_is_valid i kontraktu; klient po regułach GB-09/ADR-006,
skrót z solą poza repo. Konto kanału także pseudonimizowane.
Nieznana oferta/SKU: RZ-01, sku_id=-1, kod źródłowy zachowany.
Brak kosztu: RZ-02, NULL; niepełny koszt: RZ-09 z oznaczeniem.
Brak zgody ogranicza analizę, nie jest błędem technicznym importu.

GB-18: wspólny moduł walidacji B/RZ, współużywany przez transformacje
domenowe. Dla importowanych wierszy zachować ich oryginalny run_id i
load_file_id w logu; per run/krok/tabela zapisać końcowe rozliczenie
raz, w tej samej transakcji co transformowane dane. Jedno zadanie jest
właścicielem danego mapowania, wspólny koordynator nie dubluje logów.
Wznowienie niezakończonego kroku po rollback nie powoduje duplikatów;
udany krok nie jest drugi raz wykonywany dla tego samego wejścia.
Korekty z nowej dostawy używają kluczy naturalnych, nie nadpisują staging.

## 6. Kolejność budowy i zależności obszarów

1. GB-13: migracje 001–009, role, kalendarz i funkcje SQL.
2. GB-14: rozszerzalny import CSV na rzeczywistym GB-10.
3. GB-15: prototyp na danych zaimportowanych w GB-14; jeżeli przed
   docelowymi transformacjami, jawnie oznaczony SQL demonstracyjny na
   staging wykonywany rolą gb_transform, nie udostępniany przez gb_reader
   i nie zastępujący produkcyjnego mart. Wynik zgodny z pierwszą płatnością
   oraz kwotami netto, bez PII.
4. GB-16: adaptery reszty generatorów, kompletność wszystkich źródeł.
5. GB-17/18: katalog, aliasy/klienci, reguły B/RZ. Kolejne transformacje
   core zasilają katalog i słowniki przed zależnymi rekordami. Sprzedaż,
   płatności, statusy i pozycje, Web, magazyn/przyjęcia i paczki,
   przewoźnicy, RMA i plan zgodnie z FK i kontraktami.
   Zachować szczególne zależności (np. wymiana/RMA) zgodnie z DDL,
   koszt i zgody nie mogą być zastępowane uproszczeniami.
6. GB-19: wspólne wymiary mart z core, klucze zastępcze, rekordy
   specjalne i kalendarz; zasila także referencję core.warehouse z ERP
   przed dim_warehouse. Fakty/miary korzystają z tych samych wymiarów.
7. GB-22: zasilenie przyjęć i migawek w core/mart oraz wersji kosztu
   SKU według ADR-004, przed odbiorem sprzedaży; nie nadpisuje historii.
8. GB-20: transformacja zamówień, płatności, pozycji, statusów, promocji
   i cen do core; mart.fact_order i fact_sales_line. Data kosztu to
   dzień złożenia zamówienia, data sprzedaży to pierwsza płatność.
9. GB-21: kampanie, sesje, zdarzenia i koszyki do core, atrybucja do
   zamówień GB-20, istniejące fakty sesji, lejka i koszyka w mart;
   nie tworzy nowej tabeli faktów zdarzeń. Odświeża powiązania wspólnie
   z GB-20. Dane bez zgody wyklucza zgodnie z GB-09.
10. GB-23/24: miary i model semantyczny na istniejącym mart, zgodnie
    z ziarnami, regułami KPI, uzgodnieniem finansowym i uprawnieniami.
11. GB-25: przyrost po updated_at i naturalnych kluczach, dopisywanie
   historii, późne dane, watermark zatwierdzany po sukcesie;
   ponowienie po awarii i porównanie do pełnego przebiegu.

GB-26 pozostaje właścicielem pełnego SCD2, ale wcześniejsze zadania nie
mogą nadpisywać historii i muszą używać aktualnych reguł ADR-004.
GB-38 nie powiela generatora GB-11; uzupełnia tylko udokumentowane
braki/scenariusze wymagane przez raporty logistyki i marketingu.
Brak całego pliku stanów nie jest stanem zero; kompletność źródła
zapisuje transformacja w core.source_completeness, widoczna w mart.
Deklarowany, lecz brakujący plik to błąd walidacji dostawy.

## 7. Bramka odbioru i publikacji

- Jednostkowe: czytniki, reguły T, typy, mapowania, daty i precyzja.
- Integracyjne na osobnej bazie PostgreSQL 17 po migracjach: import
  sample i full, kontrola rekordów/kodów T/B/RZ i integralności.
- Ponowienie: identyczna dostawa, plik, kontrolowana awaria w transakcji,
  ponowny import po rollback; GB-25 dodatkowo porównuje przyrost i full.
- Uprawnienia: loader nie zapisuje core/mart; reader nie czyta staging;
  raporty i eksport nie zawierają PII, sekrety tylko poza repo.
- Kontrole wolumenów wg GB-09/NFR: pełne 24 miesiące, co najmniej
  100 000 zamówień, 1 000 000 zdarzeń i odpowiednia liczba wierszy stanów.
  Raportować czasy i rozliczenia, test odtworzenia poniżej 2 h wg NFR-07.
- Publikacja docelowego mart tylko po poprawnym zakończeniu wymaganych
  etapów i braku błędów krytycznych. Pojedyncze odrzucenia B/T nie
  blokują całej publikacji, jeśli kontrakt dopuszcza ich pominięcie;
  rozbieżności i braki pokazujemy jawnie. Zachować poprzedni poprawny
  wynik w razie awarii (transakcja publikacji).
- Dowód odbioru: commit generatora/ETL, wersja migracji, seed, daty,
  run_id, liczności, log błędów bez PII, SQL z oczekiwanym wynikiem,
  wynik testów automatycznych i niezależny review.

Nie ma obowiązku ręcznego przepisywania plików na INSERT-y, tworzenia
nowego środowiska bazodanowego ani odrębnego schematu bez uzgodnienia.
Dokument i kontrakty należy aktualizować razem z każdą zmianą interfejsu.
