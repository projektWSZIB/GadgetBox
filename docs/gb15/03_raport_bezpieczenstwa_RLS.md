# GB-15 — raport bezpieczeństwa BI i RLS

**Data:** 21.12.2026  
**Baza:** `gadgetbox_gb14_test`  
**Rola testowa:** `gb15_rls_test` (tymczasowa, NOLOGIN)

## 1. Konfiguracja sprawdzona przed testem

- `mart.security_user_category` ma kolumny `report_user` (varchar, NOT NULL) oraz `category_id` (bigint, NOT NULL).
- Klucz główny: `(report_user, category_id)`.
- RLS jest aktywne na `mart.security_user_category`, `mart.dim_product` i tabelach faktów wskazanych w katalogu polityk.
- Polityka `kategorie_uzytkownika` opiera filtr produktów na przypisaniu `CURRENT_USER` do kategorii.
- Polityka faktów sprawdza widoczność produktu przez `mart.dim_product`.
- `gb_reader` nie należy do `gb_category_manager`; `gb15_rls_test` otrzymał członkostwo w obu rolach.

Przed testem tabela `security_user_category` była pusta. W teście dodano tymczasowe przypisanie `gb15_rls_test` do kategorii 21.

## 2. Wyniki testu RLS

| Kontrola | Wynik |
|---|---|
| `CURRENT_USER` podczas testu | `gb15_rls_test` |
| `pg_has_role(..., 'gb_category_manager', 'MEMBER')` | `true` |
| Widoczne produkty w `mart.dim_product` | tylko category_id=21; 2 produkty |
| Widoczne wiersze `mart.fact_sales_line` | tylko category_id=21; 2 pozycje |
| Produkty z kategorią inną niż 21 widoczne dla testowej roli | 0 |
| Pozycje sprzedaży z kategorią inną niż 21 widoczne dla testowej roli | 0 |

**Wynik:** PASS dla filtrowania `dim_product` i `fact_sales_line`.

## 3. Separacja BI od staging/core

Uprawnienia sprawdzono dla roli `gb15_rls_test` po wykonaniu `RESET ROLE` i powrocie do roli administracyjnej. Wyniki:

| Schemat | USAGE |
|---|---|
| `core` | false |
| `staging` | false |

Dodatkowo sprawdzono 84 tabele w `core` i `staging`; dla każdej `has_table_privilege(..., 'SELECT')` zwróciło `false`.

Próba sprawdzenia uprawnienia `has_table_privilege` wykonana bezpośrednio przez rolę testową zakończyła się błędem `permission denied for schema staging`. Jest to zgodne z oczekiwaną separacją, a nie błąd testowanego rozwiązania.

**Wynik:** PASS dla braku dostępu roli testowej do staging/core.

## 4. Zakres dowodu i ograniczenia

- Faktyczny test wierszy wykonano dla `mart.dim_product` i `mart.fact_sales_line`.
- Pozostałe polityki mart zostały przejrzane w `pg_policies`, ale nie wykonano oddzielnego scenariusza danych dla każdej tabeli faktów.
- Przekazane wycinki dowodów nie ujawniają danych osobowych. Nie wykonano skanu całego repozytorium i wszystkich eksportów.
- Sama aktywacja RLS nie jest równoznaczna z `FORCE ROW LEVEL SECURITY`; dla `security_user_category` stwierdzono `rls_enabled=true`, `rls_forced=false`. Właściciele tabel i role z uprawnieniami bypass wymagają odrębnej kontroli operacyjnej.

## 5. Sprzątnięcie po teście — PASS

Sprzątnięcie wykonano jako `gadgetbox_admin` w transakcji. Usunięto jeden rekord przypisania do kategorii 21 (`DELETE 1`), usunięto rolę (`DROP ROLE`) i zatwierdzono transakcję (`COMMIT`).

Następnie wykonano kontrole:

```sql
SELECT rolname
FROM pg_roles
WHERE rolname = 'gb15_rls_test';

SELECT *
FROM mart.security_user_category
WHERE report_user = 'gb15_rls_test';
```

Oba zapytania zwróciły po 0 wierszy. Tymczasowa rola i przypisanie nie pozostały w bazie.

## 6. Dodatkowa obserwacja — `security_user_category`

Polityka `odczyt_wlasnych` pozwala użytkownikom spoza `gb_category_manager` odczytywać tabelę przypisań w całości. `gb_reader` ma `SELECT` do tej tabeli. Nie oznacza to ujawnienia PII, ale ujawnia mapowanie użytkownik–kategoria. Zalecany jest osobny przegląd tej polityki i ograniczenie odczytu do niezbędnego zakresu, jeśli lista przypisań jest uznawana za informację poufną.
