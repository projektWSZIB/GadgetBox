# GB-14 - Dowód odbioru

Data: 18.12.2026
Prowadzący: B
Recenzent: D
Wersja importera: 0.1.0

## Wyniki testów

- Testy jednostkowe: 16/16 OK.
- Test odbiorowy PostgreSQL: 25/25 OK.
- Zamówienia: 2 = 2 + 0.
- Pozycje: 4 = 3 + 1.
- Run_id próbki: 2.
- Odrzucony rekord: GB14-TEST-001|3.
- Powód odrzucenia: T-02, niezgodny typ quantity.
- Wynik demonstracji: 2 zamówienia, 180 PLN netto.

## Import próbki GB-10

| Odczytane | Przyjęte | Odrzucone |
| ---: | ---: | ---: |
| 30 005 | 29 979 | 26 |

Wszystkie trzy dostawy zakończyły się poprawnie.
Osiem pominiętych identycznych plików nie zawierało rekordów.

## Dowody

- [Raport odbiorowy](acceptance.json)
- [Raport importu GB-10](gb14_import.json)
- [Zapytania kontrolne](../tests/verify_gb14.sql)
- [Zapytanie demonstracyjne GB-15](../tests/demo_gb15.sql)

## Ograniczenia

Import wykorzystuje eksport CSV zgodny z kontraktem GB-09.
Pełna historia generatora nie była importowana w tym teście.
Rozbieżność customer_ref wymaga uzgodnienia z D i C.

Wynik wykonania: PASS.
Niezależny przegląd D: oczekuje.
