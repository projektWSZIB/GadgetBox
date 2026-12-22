# GB-15 — otwarte prace przed formalnym zamknięciem

## Działania wymagane po QA 22.12.2026

1. **DEF-GB15-02 / Major — poprawić kwalifikację anulowań.** W SQL wykorzystać `staging.shop_order_status_history`; anulowanie przed lub w chwili pierwszej potwierdzonej płatności musi wykluczyć zamówienie z netto i utworzyć jawny wyjątek. Anulowanie po płatności pozostawia pierwotną sprzedaż. Patch zawiera `status_run_ids=5,8,11`, kontrolę pokrycia historii dla opłaconych zamówień `sale` oraz test `etl/tests/GB15_status_qualification_test.sql` (w tym przypadki bez płatności i bez historii). Pierwsze uruchomienie patcha ujawniło nadmierną kontrolę pokrycia historii: `ERR-RZ01-001` i `ERR-RZ07-001` są nieopłacone i bez historii, więc nie powinny blokować. Korekta ogranicza wymóg historii do opłaconych zamówień `sale`; test regresyjny rozszerzono o pięć przypadków pokrycia. Nie zamykać defektu przed ponownym retestem PostgreSQL.
2. **DEF-GB15-01 / Minor — korekta SHA-256.** Poprawiono manifest z 63 do 64 znaków w raportach i `evidence/provenance_sample.csv`; poprawny hash kończy się `...b246856b3`. Potwierdzić ponownie podczas kontroli odtwarzalności.
3. **DEF-GB15-04 / Minor — dokumentacja RZ-01/RZ-02.** Raport 02 rozdziela już oba przypadki: RZ-01 to nieznana oferta bez płatności; RZ-02 to rozpoznana oferta/SKU z 5 opłaconymi pozycjami, ale bez przyjęć/kosztu. Podczas retestu potwierdzić ich rozróżnienie na źródłowych plikach kontrolnych. Nie wykluczać opłaconych pozycji RZ-02 z netto i nie rozszerzać GB-15 o docelowy wymiar SKU/koszt.
4. **Retest SQL i runnera na PostgreSQL.** Uruchomić test statusów i runner z orders/lines/payments `5,8` oraz history `5,8,11`. Potwierdzić brak pustego, pozornie poprawnego wyniku, brak wyjątków w rzeczywistej populacji i uzgodnienie miesięczne. Zachować pełny log z nowej wersji SQL.
5. **Niezależne wykonanie (TC-14).** Zapewnić recenzentowi dostęp do testowej instancji PostgreSQL, psql, właściwych ról i metadanych GB-14; autor nie może zastępować niezależnego uruchomienia własnym logiem.
6. **RLS i rzeczywiste konta BI (TC-15).** Sprawdzić członkostwo w `gb_category_manager`, konta z przypisaniem i bez, dostęp do `staging`/`core`, pozostałe tabele faktów, role właścicielskie/BYPASSRLS oraz politykę `security_user_category.odczyt_wlasnych`. Zdecydować, czy ujawnianie mapy user–category jest dopuszczalne.
7. **Integracja i DoD (TC-16).** Zintegrować zaakceptowaną wersję z gałęzią docelową/repozytorium projektu; sprawdzić status PR #9 (lub właściwego PR po zmianie zakresu), zapisać Sprint Review, feedback i decyzję PO.
8. **Traceability.** Dodać rzeczywiste linki/ID do R-05 i INC-01 w narzędziu backlogowym oraz potwierdzić status zależności INC-01.
9. **Audyt PII.** Przed publikacją przejrzeć cały katalog dowodów i eksportów. Dotychczasowy przegląd obejmował wskazane wycinki, a nie pełny skan repozytorium.
10. **Przekazanie regresji.** Przekazać scenariusze statusów, rabatów i przypadków RZ do regresji docelowego ETL/warstwy mart w GB-20/23; mapowanie SKU i koszty pozostają w GB-17/18/20/22.

## Działania potwierdzone przed QA

- **Agregat bazowy:** 1 673 zamówienia, 3 632 pozycje, 1 368 171,66 PLN; różnica 0,00 PLN dla badanej populacji.
- **Próbka:** `SKL-101379` = 57,80 PLN, `SKL-101455` = 122,17 PLN; razem 179,97 PLN.
- **Scenariusz REF-02-180:** 2 zamówienia, 3 pozycje, 180,00 PLN — PASS w teście logicznym CTE.
- **Anulowanie rzeczywiste:** `SKL-100023` bez płatności wykluczone; `SKL-100010` anulowane po płatności pozostaje w pierwotnym okresie.
- **RLS autora:** test `gb15_rls_test` dla kategorii 21: 2 produkty i 2 pozycje sprzedaży; brak widocznych innych kategorii.
- **Separacja staging/core autora:** `USAGE=false` i `SELECT=false` dla 84 sprawdzonych tabel.
- **Sprzątnięcie:** tymczasowa rola `gb15_rls_test` i przypisanie kategorii usunięte; kontrole końcowe zwróciły po 0 wierszy.

## Właściwy status

Raport QA 22.12.2026: **DO POPRAWY / pełne E2E BLOCKED** (9 PASS, 3 FAIL, 3 BLOCKED, 1 N/A). Patch naprawczy nie jest jeszcze przetestowany na referencyjnej bazie PostgreSQL. GB-15 nie może otrzymać statusu „zatwierdzony” do czasu zamknięcia istotnych defektów, retestów, niezależnej kontroli BI/RLS, integracji i potwierdzenia Sprint Review/PO.
