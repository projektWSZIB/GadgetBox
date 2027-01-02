# GB-10: wynik walidacji dostaw z kontraktem (etap 5)

Data: 27.12.2026. Commit bazowy PR #16: `04cd78d27e97ee7c7cde8f6f0680144e54560b01`.
Wariant testowany: commit bazowy z lokalnymi poprawkami QA (jeszcze bez nowego SHA commitu).
Środowisko testowe: Python 3.12.16, NumPy 2.3.5, pandas 2.2.3.
Walidator SHA-256: `72f06dfd30e2f43dff5913312d473c7d1b6078e87b2283f45202470749259a8f`.
Testy regresyjne SHA-256: `124a648da00f01a8d13cbeac091606759cba0834148a71002f4da71c3f6ce03e`.

Preset: full, seed 20261201. Zbiór wygenerowano podczas wcześniejszego retestu tego samego commitu; kod generatora oraz dane pozostają bez zmian. Walidację uruchomiono ponownie poprawionym walidatorem.

Polecenie odtwarzalne: `python -I verify_contract.py out/full --full --raport raport.md`.

Katalog: `gb16-full`. Dostawy: 2026-10-31, 2026-11-30, 2026-12-01. Kontrole zaliczone: **91/91**.

Skala: zamówień: 110387 (sprzedaż 110007, wymiany 380), pozycji: 241582, produktów: 2003, SKU: 3410, kategorii głównych: 8, marek: 30, okres: 2024-12-01 … 2026-11-30 (24 mies.).

Przypadki kontrolne: oczekiwane 39, wykryte 39 (w tym błędy poza listą oczekiwanych: patrz kontrola „dane są czyste”).

| Grupa | Kontrola | Wynik | Szczegół |
|---|---|---|---|
| Model wewnętrzny | manifest modelu wewnętrznego: poprawny JSON, parametry, wersja i seed | ✔ | wersja 1.3.0, ziarno 20261201 |
| Dostawa | katalogi dostaw nazwane dniem danych RRRR-MM-DD, rosnąco | ✔ | ['2026-10-31', '2026-11-30', '2026-12-01'] |
| Dostawa | 2026-10-31: manifest z "synthetic": true, generatorem GB-10, wersją i ziarnem (liczba całkowita) zgodnymi z modelem wewnętrznym, dniem danych; liczba wierszy i SHA-256 plików zgodne (T-06/T-07) | ✔ | plików w manifeście: 25, wersja 1.3.0 (model wewnętrzny: 1.3.0), ziarno 20261201 (model: 20261201) |
| Dostawa | 2026-11-30: manifest z "synthetic": true, generatorem GB-10, wersją i ziarnem (liczba całkowita) zgodnymi z modelem wewnętrznym, dniem danych; liczba wierszy i SHA-256 plików zgodne (T-06/T-07) | ✔ | plików w manifeście: 22, wersja 1.3.0 (model wewnętrzny: 1.3.0), ziarno 20261201 (model: 20261201) |
| Dostawa | 2026-12-01: manifest z "synthetic": true, generatorem GB-10, wersją i ziarnem (liczba całkowita) zgodnymi z modelem wewnętrznym, dniem danych; liczba wierszy i SHA-256 plików zgodne (T-06/T-07) | ✔ | plików w manifeście: 22, wersja 1.3.0 (model wewnętrzny: 1.3.0), ziarno 20261201 (model: 20261201) |
| Przypadki kontrolne | shop/control_cases.csv ma kolumny ['source_system', 'file', 'record_key', 'expected_code', 'description'] | ✔ | ['source_system', 'file', 'record_key', 'expected_code', 'description'] |
| Przypadki kontrolne | marketplace/control_cases.csv ma kolumny ['source_system', 'file', 'record_key', 'expected_code', 'description'] | ✔ | ['source_system', 'file', 'record_key', 'expected_code', 'description'] |
| Przypadki kontrolne | erp/control_cases.csv ma kolumny ['source_system', 'file', 'record_key', 'expected_code', 'description'] | ✔ | ['source_system', 'file', 'record_key', 'expected_code', 'description'] |
| Przypadki kontrolne | każdy z 39 oczekiwanych błędów został wykryty z właściwym kodem | ✔ | [] |
| Przypadki kontrolne | poza przypadkami kontrolnymi dane są czyste (brak nieoczekiwanych błędów T/B/RZ) | ✔ | [] |
| Przekazanie | GB-11_koszty_sku.csv: plik i wymagane kolumny | ✔ | wierszy: 10018, nagłówek unikalny |
| Przypadki kontrolne | RZ-02: przypadki istnieją w kanałach shop i marketplace i wskazują pozycje z SKU bez przyjęć (has_receipts=false); faktyczny brak wersji kosztu potwierdza etap 7 po integracji z GB-11 | ✔ | SKU bez kosztu: 6, przypadków RZ-02: 2 |
| Przypadki kontrolne | shop: co najmniej jeden przypadek na kod ['B-01', 'B-02', 'B-07', 'RZ-01', 'RZ-02', 'RZ-07', 'RZ-08', 'T-02', 'T-03', 'T-04', 'T-05'] | ✔ | [] |
| Przypadki kontrolne | marketplace: co najmniej jeden przypadek na kod ['B-01', 'B-02', 'B-07', 'RZ-01', 'RZ-02', 'RZ-07', 'RZ-08', 'RZ-10', 'T-02', 'T-03', 'T-04', 'T-05'] | ✔ | [] |
| Przypadki kontrolne | erp: co najmniej jeden przypadek na kod ['B-12', 'T-02', 'T-03', 'T-04'] | ✔ | [] |
| Przypadki kontrolne | dostawa negatywna T-01_brak_wymaganej_kolumny wywołuje kod ['T-01'] | ✔ | {'T-01'} |
| Przypadki kontrolne | dostawa negatywna T-06_zly_skrot_pliku wywołuje kod ['T-06'] | ✔ | {'T-06'} |
| Przypadki kontrolne | dostawa negatywna T-07_manifest_bez_synthetic wywołuje kod ['T-07'] | ✔ | {'T-07'} |
| Przyrost (R-08) | w dostawie dnia D są tylko wiersze zmienione po poprzedniej dostawie i nie późniejsze niż D | ✔ | [] |
| Klucze | shop: order_number unikalny, kanał dopisuje import | ✔ | 63850 |
| Klucze | shop: każda pozycja ma zamówienie, każda płatność i status też (B-01) | ✔ |  |
| Pozycje | shop: quantity > 0; rabat produktowy między 0 a wartością pozycji; cena ≥ 0 | ✔ |  |
| Pozycje | shop: line_no od 1 bez przerw | ✔ |  |
| Pozycje | shop: każde zamówienie ma co najmniej jedną pozycję | ✔ |  |
| Oferty | shop: kod oferty unikalny, wszystkie oferty wskazują SKU z katalogu (RZ-01) | ✔ | 3410 |
| Oferty | shop: pozycje wskazują tylko oferty ze słownika | ✔ |  |
| Ceny | shop: cena przed rabatem w pozycji = cena z prices.csv obowiązująca w dniu zamówienia (poza kontrolnymi CTL-) | ✔ | niezgodnych: 0 z 141775 |
| Promocje | shop: kody promocji z pozycji istnieją w promotions.csv, kody sklepu nie zaczynają się od MP- | ✔ | [] |
| Płatności | shop: kwota brutto = (netto zamówienia + dostawa) × 1,23, zaokrąglenie do grosza; kwota > 0 | ✔ | płatności: 61417 |
| Płatności | shop: wymiany nie mają płatności; płatność tylko do zamówień sprzedaży | ✔ |  |
| Statusy | shop: najwyżej jedno przejście na status | ✔ | powtórzeń: 0 |
| Statusy | shop: każde zamówienie ma status placed o czasie złożenia | ✔ |  |
| Statusy | shop: status paid = potwierdzenie płatności (czas z payments.csv); płatność ma status paid | ✔ |  |
| Statusy | shop: kolejność czasu (wysyłka po złożeniu, doręczenie po wysyłce, anulowanie bez wysyłki) | ✔ | naruszeń: 0 |
| Statusy | shop: płatność nie wcześniej niż złożenie zamówienia | ✔ |  |
| Klienci | shop: customer_ref z zamówień istnieje w customers.csv | ✔ | [] |
| Klienci | shop: gość (puste customer_ref) ma e-mail w guest_email | ✔ | gości: 16126 |
| Wymiany | shop: 211 wymian, każda z numerem sprawy RMA i pozycją pierwotną istniejącą w danych, ta sama oferta | ✔ |  |
| Klucze | marketplace: order_number unikalny, kanał dopisuje import | ✔ | 46537 |
| Klucze | marketplace: każda pozycja ma zamówienie, każda płatność i status też (B-01) | ✔ |  |
| Pozycje | marketplace: quantity > 0; rabat produktowy między 0 a wartością pozycji; cena ≥ 0 | ✔ |  |
| Pozycje | marketplace: line_no od 1 bez przerw | ✔ |  |
| Pozycje | marketplace: każde zamówienie ma co najmniej jedną pozycję | ✔ |  |
| Oferty | marketplace: kod oferty unikalny, wszystkie oferty wskazują SKU z katalogu (RZ-01) | ✔ | 2771 |
| Oferty | marketplace: pozycje wskazują tylko oferty ze słownika | ✔ |  |
| Ceny | marketplace: cena przed rabatem w pozycji = cena z prices.csv obowiązująca w dniu zamówienia (poza kontrolnymi CTL-) | ✔ | niezgodnych: 0 z 99798 |
| Promocje | marketplace: kody promocji z pozycji istnieją w promotions.csv, kody marketplace zaczynają się od MP- | ✔ | [] |
| Płatności | marketplace: kwota brutto = (netto zamówienia + dostawa) × 1,23, zaokrąglenie do grosza; kwota > 0 | ✔ | płatności: 45507 |
| Płatności | marketplace: wymiany nie mają płatności; płatność tylko do zamówień sprzedaży | ✔ |  |
| Statusy | marketplace: najwyżej jedno przejście na status | ✔ | powtórzeń: 0 |
| Statusy | marketplace: każde zamówienie ma status placed o czasie złożenia | ✔ |  |
| Statusy | marketplace: status paid = potwierdzenie płatności (czas z payments.csv); płatność ma status paid | ✔ |  |
| Statusy | marketplace: kolejność czasu (wysyłka po złożeniu, doręczenie po wysyłce, anulowanie bez wysyłki) | ✔ | naruszeń: 0 |
| Statusy | marketplace: płatność nie wcześniej niż złożenie zamówienia | ✔ |  |
| Klienci | marketplace: customer_ref z zamówień istnieje w customers.csv | ✔ | [] |
| Klienci | marketplace: każde zamówienie ma login kupującego (brak gości) | ✔ |  |
| Klienci | marketplace: część klientów bez e-maila (maskowanie) | ✔ | bez e-maila: 13035 |
| Wymiany | marketplace: 169 wymian, każda z numerem sprawy RMA i pozycją pierwotną istniejącą w danych, ta sama oferta | ✔ |  |
| Prowizja (FR-29) | marketplace: prowizja podana na zamówieniu, na pozycjach, w obu miejscach albo wcale | ✔ | zamówienia z prowizją: 32652, pozycje z prowizją: 48009, zamówienia bez prowizji zamówienia: 13885 |
| SCD2 segmentu | klienci zmieniający segment mają w kolejnych dostawach późniejszą datę segment_since i updated_at | ✔ | klientów ze zmianą segmentu: 302, dostaw: 3 |
| Przekazanie | GB-11_zamowienia_do_paczek.csv: plik i wymagane kolumny | ✔ | wierszy: 233141, nagłówek unikalny |
| Przekazanie | GB-12_sprawy_do_wygenerowania.csv: plik i wymagane kolumny | ✔ | wierszy: 2925, nagłówek unikalny |
| Przekazanie | GB-12_pozycje_bez_korekty.csv: plik i wymagane kolumny | ✔ | wierszy: 13, nagłówek unikalny |
| Przekazanie GB-12 | dopuszczalne typy spraw (DEF-10) | ✔ | [] |
| Przekazanie GB-12 | korekty płatności: rozstrzygnięcie refund, bank_transfer, brak zamówienia wymiany (DEF-10) | ✔ | [] |
| Przekazanie GB-12 | reklamacje z wymianą: replacement, exchange_order, numer wymiany, brak kwoty korekty (DEF-10) | ✔ | [] |
| Przekazanie GB-12 | identyfikator RMA obowiązkowy i w formacie generatora (DEF-12) | ✔ | [] |
| Przekazanie GB-12 | identyfikator RMA jednoznacznie wskazuje sprawę w obu kanałach i typach (DEF-12) | ✔ | [] |
| Przekazanie GB-12 | korekty płatności: kwoty dodatnie w formacie kwoty (DEF-02) | ✔ | korekt: 2545 |
| Przekazanie GB-12 | korekty płatności (kwota po FR-01 dla każdej pozycji, ilość, SKU, data = dzień anulowania; DEF-01, DEF-06, DEF-07): komplet rekordów (brakujące, nadmiarowe, zduplikowane) i zgodność pól ['correction_net_pln', 'quantity', 'sku_code', 'reported_on'] | ✔ | oczekiwanych: 2545, w pliku: 2545, brak: 0 [], nadmiar: 0 [], duplikaty: 0 [], różne pola: 0 [] |
| Przekazanie GB-12 | korekty płatności: jedna sprawa na zamówienie, numery spraw unikalne między zamówieniami | ✔ | zamówień z korektą: 1194 |
| Przekazanie GB-12 | korekty płatności nie wybiegają poza horyzont dostaw (ostatnia dostawa 2026-12-01; DEF-09) | ✔ | [] |
| Przekazanie GB-12 | sprawy reklamacyjne dla wymian (numer RMA, pozycja pierwotna, zamówienie wymiany, SKU, data; DEF-10): komplet rekordów (brakujące, nadmiarowe, zduplikowane) i zgodność pól ['case_number', 'exchange_order_number', 'sku_code', 'quantity', 'reported_on'] | ✔ | oczekiwanych: 380, w pliku: 380, brak: 0 [], nadmiar: 0 [], duplikaty: 0 [], różne pola: 0 [] |
| Przekazanie GB-12 | pozycje bezpłatne pominięte w korektach (DEF-08): komplet rekordów (brakujące, nadmiarowe, zduplikowane) i zgodność pól ['quantity', 'sku_code'] | ✔ | oczekiwanych: 13, w pliku: 13, brak: 0 [], nadmiar: 0 [], duplikaty: 0 [], różne pola: 0 [] |
| Przekazanie GB-11 | pozycje do paczek (nieanulowane zamówienia; dane zamówienia i czasy zdarzeń = dostawy; DEF-07, DEF-11): komplet rekordów (brakujące, nadmiarowe, zduplikowane) i zgodność pól ['quantity', 'sku_code', 'offer_code', 'order_type', 'ordered_at', 'paid_at', 'shipped_at', 'delivered_at'] | ✔ | oczekiwanych: 233141, w pliku: 233141, brak: 0 [], nadmiar: 0 [], duplikaty: 0 [], różne pola: 0 [] |
| Przekazanie GB-11 | daty zdarzeń nie wybiegają poza horyzont dostaw (DEF-11) | ✔ | [] |
| Przekazanie GB-11 | domena sposobu dostawy, zgodność województwa z TERYT i data obiecana (DEF-11) | ✔ | [] |
| Przekazanie GB-11 | dane logistyczne spójne między pozycjami zamówienia (DEF-11) | ✔ | [] |
| Model wewnętrzny | skus.csv: integralność pliku referencyjnego (SHA-256, liczba wierszy, kolumny) | ✔ | wierszy: 3407, SHA-256 zgodny |
| Model wewnętrzny | erp_cost_history.csv: integralność pliku referencyjnego (SHA-256, liczba wierszy, kolumny) | ✔ | wierszy: 10008, SHA-256 zgodny |
| Przekazanie GB-11 | koszty SKU: flaga has_receipts true/false; przy true data RRRR-MM-DD i koszt dodatni w formacie kwoty; przy false puste data i koszt | ✔ | wierszy: 10018 (true 10012, false 6); zła flaga: [], złe true: [], złe false: [] |
| Przekazanie GB-11 | koszty SKU: klucz (SKU, valid_from) unikalny, SKU nie ma jednocześnie kosztu i flagi braku przyjęć, każde SKU istnieje w katalogu ERP | ✔ | duplikaty: [], sprzeczne flagi: [], SKU spoza katalogu: [] |
| Model wewnętrzny | klucze wzorca kosztów: unikalność SKU i (sku_id, valid_from), poprawne referencje, daty i kwoty | ✔ | błędne klucze SKU: False, duplikaty kosztów: 0, nieznane sku_id: [], błędne koszty: [], historia dla MISSING_COST: [] |
| Przekazanie GB-11 | koszty SKU względem historii kosztu modelu wewnętrznego, SKU MISSING_COST i przykładów SKU-A/B/C (DEF-GB10-13): komplet rekordów (brakujące, nadmiarowe, zduplikowane) i zgodność pól ['unit_cost_net_pln', 'has_receipts'] | ✔ | oczekiwanych: 10018, w pliku: 10018, brak: 0 [], nadmiar: 0 [], duplikaty: 0 [], różne pola: 0 [] |
| SCD2 segmentu | klient K-501: B2C do 31.10, B2B od 1.11 (przykład z etapu 4) | ✔ | [('B2C', '2026-01-10'), ('B2B', '2026-11-01')] |
| Katalog | kategorie: nadrzędna występuje wcześniej, próg zalegania slow_moving_days > 0 | ✔ | kategorii głównych: 8, podkategorii: 41 |
| Katalog | każdy produkt ma co najmniej jeden wariant, kody SKU i produktu unikalne | ✔ | produktów: 2003, SKU: 3410 |
| Katalog | EAN: 13 cyfr z poprawną cyfrą kontrolną, każdy wskazuje SKU z katalogu; SKU z wymianą EAN ma dwa aliasy | ✔ | aliasów EAN: 3379 |
| Katalog | zestaw nie jest własnym składnikiem; składniki istnieją | ✔ | składników zestawów: 143 |
| Katalog | wycofane SKU: is_active=false z datą withdrawn_on (FR-10), wiersz nie jest usuwany | ✔ | wycofanych: 338 |
| Skala | podsumowanie skali (kryteria karty GB-10: 24 miesiące, ≥100 000 zamówień, ≥2 000 produktów, 8 kategorii, 30 marek) | ✔ | zamówień: 110387 (sprzedaż 110007, wymiany 380), pozycji: 241582, produktów: 2003, SKU: 3410, kategorii głównych: 8, marek: 30, okres: 2024-12-01 … 2026-11-30 (24 mies.) |
