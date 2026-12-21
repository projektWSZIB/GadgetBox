# Etap 3: Weryfikacja architektury

| | |
| --- | --- |
| Karta | GB-08 Architektura i lineage (etap 3 z 7 projektu bazy) |
| Autor | C (Michał Piszczek) |
| Recenzent | E (Piotr Wandas) |
| Data | 8.12.2026 |
| Status | zaakceptowany 8.12.2026; zmiany z 12.12.2026 po odpowiedziach zespołu czekają na recenzję B |
| Confluence | [Etap 3: Weryfikacja architektury](https://gadget-box.atlassian.net/wiki/spaces/~7120203c1da530eb5e4b6aba8cb7cb4f7376c2/pages/22839343) |
| Poprzednie etapy | [Etap 1: Wymagania](01-wymagania-dla-bazy.md), [Etap 2: Model koncepcyjny](02-model-koncepcyjny.md) |

Diagramy C4, lineage i decyzje ADR-002–ADR-006 powstały w GB-08, przed wymaganiami dla bazy i modelem koncepcyjnym. Przed projektem logicznym sprawdziłem, czy wszystko się ze sobą zgadza, i poprawiłem miejsca, w których nie.

## Zakres sprawdzenia

| Dokument | Co sprawdzałem |
| --- | --- |
| [C4 kontekst](../architecture/c4-context.md) | czy każda encja modelu ma źródło i czy każdy odbiorca z rozmów INT-01–INT-06 jest na rysunku z ograniczeniami wynikającymi z NFR-04 |
| [C4 kontenery](../architecture/c4-container.md) | czy każde źródło ma generator i drogę do bazy oraz czy przekształcenia dzieją się w strefie zgodnej z ADR-002 i ADR-006 |
| [Lineage](../architecture/lineage-pozycja-zamowienia.md) | czy reguły na każdym kroku zgadzają się z FR-01, FR-02, FR-04, FR-08 i z encjami modelu |
| [ADR-002–ADR-006](../adr/) | czy decyzje architektoniczne obejmują decyzje modelowe K-01–K-18 i nie przeczą rozstrzygnięciom z etapu 1 |

## Diagramy

Diagramy C4 i lineage były wcześniej w Mermaid, którego Confluence projektu nie wyświetla. Teraz rysuje je skrypt [rysuj_architekture.py](../architecture/diagramy/rysuj_architekture.py), tak samo jak model koncepcyjny. Wersją obowiązującą jest skrypt w Git (NFR-06), obrazki generuję z niego.

![C4: kontekst](../architecture/diagramy/c4-kontekst.png)

![C4: kontenery](../architecture/diagramy/c4-kontenery.png)

![Lineage pozycji zamówienia](../architecture/diagramy/lineage-pozycja-zamowienia.png)

## Rozbieżności i poprawki

| Nr | Dokument | Było | Podstawa | Poprawka |
| --- | --- | --- | --- | --- |
| A-01 | C4 kontekst, kontenery | brak źródła kosztów kampanii | FR-16, K-18 | dodane „Platformy reklamowe”, plik CSV w układzie dzień × kampania |
| A-02 | C4 kontekst | produkty pochodziły ze sklepu | FR-05: oferty przypisuję do SKU z ERP | katalog produktów pochodzi z ERP, a sklep i marketplace dostarczają kody ofert (alias SKU) |
| A-03 | C4 kontenery | brak przewoźników (paczek) i kosztów kampanii, brak przypisania do generatora | FR-16, FR-20, FR-21 | dodane oba źródła; generuje je GB-11, który ma już magazyn i kampanie |
| A-04 | C4 kontenery | pseudonimizacja przy przenoszeniu danych z core do mart | ADR-006: w core jest już tylko klucz pseudonimizowany | pseudonimizacja przy przenoszeniu danych ze staging do core |
| A-05 | ADR-002 | brak miejsca na dostarczone pliki, kompletność, kalendarz i uprawnienia RLS | K-09, FR-06, FR-28, R-13 | `load_file` w staging, kalendarz i kompletność w core, przypisanie użytkowników do kategorii w mart |
| A-06 | lineage, ADR-003 | anulowane zamówienia pomijane „według GB-04” | etap 1, rozbieżność 2: obowiązuje katalog (FR-02) | pomijam tylko zamówienia anulowane przed płatnością; zwrot po płatności to korekta (FR-08) |
| A-07 | lineage, ADR-003 | `paid_at` brane „z historii” | K-05: płatność jest osobną encją | `paid_at` to najwcześniejsza potwierdzona płatność z `core.sales_payment` |
| A-08 | lineage, ADR-004, ADR-005 | lineage odrzucał pozycję z nieznanym SKU, a ADR-004 przypisywał jej SKU „nieznany” | NFR-02: suma musi się zgadzać ze źródłem | pozycja jest przyjmowana z SKU „nieznany”, a do `reject_log` trafia wpis typu „rozbieżność” |
| A-09 | ADR-004 | pozycja bez kosztu szła do kwarantanny | FR-04: brak kosztu oznaczam, nie wpisuję 0 | pozycja zostaje w sprzedaży z pustym kosztem i oznaczeniem; marżę liczę tylko z pozycji z kosztem |
| A-10 | ADR-004 | SCD2 tylko dla kosztu i segmentu | NFR-08: koszty i ceny jako SCD2, encja „Wersja ceny SKU” | dodana cena SKU w kanale |
| A-11 | ADR-004 | segmenty: indywidualny, biznesowy, gość | K-13: gość bez identyfikatora nie ma klienta | segment B2C albo B2B; gość czy klient zarejestrowany to cecha zamówienia |
| A-12 | ADR-005 | brak rejestru plików; brak pliku wstrzymywał publikację mart | FR-19, K-09 | `staging.load_file`; brak pliku daje „brak danych” bez wstrzymania mart, brak wiersza w pliku to błąd biznesowy |
| A-13 | ADR-005, lineage | nie było jasne, gdzie dane są walidowane | NFR-03 | dwa miejsca: import (błędy techniczne) i przenoszenie danych ze staging do core (błędy biznesowe), oba piszą do jednego `reject_log` |
| A-14 | ADR-006 | nie było opisu identyfikatora klienta w kanale | K-04, NFR-04 | login i konto trafiają do core tylko jako skrót |
| A-15 | C4 kontekst | odwołania do FR-OBS-09 i FR-OBS-05 | katalog GB-03: FR-30 (Won't) | odwołania zmienione na FR-30, dopisana granica zgód (NFR-05) |
| A-16 | lineage | rabat koszykowy „proporcjonalnie do wartości netto” | FR-01: proporcjonalnie do wartości po rabatach produktowych, przy remisie rosnący numer pozycji | doprecyzowane |
| A-17 | C4 kontekst | granice systemu opisane jako FR-30 (Won't) | katalog po 8.12: FR-30 to wyjaśnienie rozbieżności (Should), a wyłączenia nie mają numeru | granice opisane jako „poza zakresem etapu”; finanse dostają raport rozbieżności (odpowiedź zespołu z 10.12) |

Każdy zmieniony ADR ma w nagłówku wiersz „Aktualizacja: 8.12.2026, etap 3”. Same decyzje zostały takie same, dopisałem do nich szczegóły wynikające z modelu.

## Gdzie w architekturze są decyzje modelowe

| Decyzja | Miejsce w architekturze |
| --- | --- |
| K-04 Aliasy SKU i klientów | C4 kontekst (kody ofert, EAN), ADR-006 (identyfikator w kanale jako skrót) |
| K-05 Płatność osobno, pierwsza wyznacza dzień sprzedaży | ADR-003, lineage krok 3a |
| K-06 Historia statusów | ADR-003 (anulowanie przed płatnością i po niej) |
| K-07 Zamówienie wymiany | ADR-003 (wymiana nie jest sprzedażą) |
| K-09 Migawka należy do pliku | ADR-002 i ADR-005 (`load_file`) |
| K-10 Korekta osobno | lineage (kontrola zwrotu), ADR-003 |
| K-13 Klient opcjonalny, segment jako SCD2 | ADR-004 |
| K-14 Dane osobowe tylko w staging | ADR-006, granice na C4 |
| K-15 Zgoda jako cecha zdarzenia | granice na C4 (NFR-05) |
| K-18 Koszty kampanii osobnym plikiem | C4 kontekst i kontenery |
| K-01, K-02, K-03, K-08, K-11, K-12, K-16, K-17 | dotyczą tylko struktury danych i nie zmieniają architektury; pojawią się na ERD w etapie 4 |

## Gdzie są wymagania niefunkcjonalne

| Wymaganie | Gdzie |
| --- | --- |
| NFR-01 Wydajność | ADR-001 (indeksy i agregaty w mart), szczegóły w etapie 6 |
| NFR-02 Zgodność ze źródłami | ADR-005 (liczności, rozbieżności zamiast odrzuceń), kontrole w lineage |
| NFR-03 Integralność ETL | ADR-005 |
| NFR-04 Prywatność i dostęp | ADR-002 (role dla stref), ADR-006, C4 (ograniczenia odbiorców) |
| NFR-05 Zgody | granice na C4 |
| NFR-06 Git | migracje i skrypty rysujące diagramy |
| NFR-07 Uruchomienie w mniej niż 2 h | ADR-001 |
| NFR-08 Historia kosztów i cen | ADR-004 |
| NFR-09 Precyzja kwot | lineage krok 3b |
| NFR-10 Aktualność | granice na C4, ADR-005 (kompletność) |
| NFR-11 Braki to nie zera | ADR-004, ADR-005 |
| NFR-12 Słownik w bazie | etap 6 (`COMMENT ON`) |

## Pytania do recenzji

Odpowiedzi zespołu z 10.12.2026:

1. GB-11 generuje paczki i koszty kampanii, tak jak na C4 (A-03). Paczki mają dane przewoźnika, powiązanie z pozycjami i wysłaną ilość. Koszty kampanii to osobny plik z kosztem netto za dzień, platformę i kampanię. Do potwierdzenia: autor GB-11 potwierdzi zakres i da po jednej próbce każdego pliku.
2. Pozycja z nieznanym SKU zostaje w sprzedaży z produktem `-1` i wpisem rozbieżności, a nieznany koszt jest pusty i oznaczony w raporcie marży (A-08). Do ustalenia: category manager i właściciel uprawnień zdecydują, kto widzi pozycje bez kategorii przy RLS.

Kolejny etap to projekt logiczny: ERD z kluczami, ziarna faktów, wymiary i SCD2 oraz przejście przykładu SKL-000123 przez wszystkie tabele.
