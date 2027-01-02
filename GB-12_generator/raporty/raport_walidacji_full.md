# GB-12: wynik walidacji dostaw RMA i planu

> Dowód historyczny z wcześniejszego przebiegu PR #14. Wyniki nie są nowym pomiarem po synchronizacji z main; pełną walidację z rzeczywistym GB-11 należy ponowić w ETL Volume.

Dostawy: 2026-10-31, 2026-11-30, 2026-12-01. Kontrole zaliczone: **43/43**.

Sprawy: 7080 (complaint 1766, payment_correction 1194, withdrawal 4120), pozycje: 10924, częściowe: 2299, z numerem seryjnym: 2856; plan: 129 wierszy. Przypadki kontrolne: oczekiwane 18, wykryte 18.

| Grupa | Kontrola | Wynik | Szczegół |
| --- | --- | --- | --- |
| Wejście | parametry: generator GB-12, ziarno całkowite, źródło numerów seryjnych | ✔ | Dane utworzone z --gb11 należy walidować również z --gb11 |
| Wejście | parametry.json: odciski plików GB-10 zgodne z wejściem użytym do walidacji (te same dostawy i przekazanie) | ✔ | GB-10 1.3.0, plików: 6 |
| Dostawa | dni dostaw GB-12 = dni dostaw GB-10 (ten sam horyzont i okna przyrostów) | ✔ | ['2026-10-31', '2026-11-30', '2026-12-01'] |
| Dostawa | 2026-10-31: manifest z "synthetic": true, generatorem GB-12, wersją i ziarnem (liczba całkowita) zgodnymi z parametry.json, dniem danych; wiersze i SHA-256 plików zgodne (T-06/T-07) | ✔ | plików: 7, niezgodne: [] |
| Dostawa | 2026-11-30: manifest z "synthetic": true, generatorem GB-12, wersją i ziarnem (liczba całkowita) zgodnymi z parametry.json, dniem danych; wiersze i SHA-256 plików zgodne (T-06/T-07) | ✔ | plików: 5, niezgodne: [] |
| Dostawa | 2026-12-01: manifest z "synthetic": true, generatorem GB-12, wersją i ziarnem (liczba całkowita) zgodnymi z parametry.json, dniem danych; wiersze i SHA-256 plików zgodne (T-06/T-07) | ✔ | plików: 5, niezgodne: [] |
| Przyrost (R-08) | sprawy i statusy są w dostawie okna, w którym powstały; pozycje nie zawierają dat późniejszych niż dzień dostawy | ✔ | [] |
| Przyrost (R-08) | pozycja sprawy pojawia się w kolejnej dostawie tylko wtedy, gdy zmienił się jej stan (np. rozstrzygnięcie) | ✔ | pozycji zaktualizowanych w późniejszych dostawach: 145 |
| Przyrost (R-08) | DEF-GB12-02: każda ilość dodatnia, nie większa od ilości pozycji; limit refundacji w każdej dostawie | ✔ | [] |
| Przyrost (R-08) | DEF-GB12-03: każda wersja pozycji ma spójne daty, rozstrzygnięcie, metodę, kwotę i numer seryjny | ✔ | [] |
| Przyrost (R-08) | DEF-GB12-04: pozycje i historia statusów posiadają sprawę w momencie dostawy | ✔ | [] |
| Przyczyny (FR-OBS-06) | DEF-GB12-06: po weryfikacji lub rozstrzygnięciu przyczyna zweryfikowana jest wypełniona (bez obowiązku dla korekty płatności) | ✔ | [] |
| Przypadki kontrolne | rma/control_cases.csv ma kolumny ['source_system', 'file', 'record_key', 'expected_code', 'description'] | ✔ | ['source_system', 'file', 'record_key', 'expected_code', 'description'] |
| Przypadki kontrolne | plan/control_cases.csv ma kolumny ['source_system', 'file', 'record_key', 'expected_code', 'description'] | ✔ | ['source_system', 'file', 'record_key', 'expected_code', 'description'] |
| Przypadki kontrolne | każdy z 18 oczekiwanych błędów wykryty z właściwym kodem | ✔ | [] |
| Przypadki kontrolne | poza przypadkami kontrolnymi dane są czyste (brak nieoczekiwanych błędów) | ✔ | [] |
| Przypadki kontrolne | rma: co najmniej jeden przypadek na kod ['B-02', 'B-03', 'B-06', 'B-10', 'RZ-04', 'RZ-08', 'T-02', 'T-03', 'T-04', 'T-05'] (INT-05: błędne powiązanie, ilość ponad sprzedaną, nieznany kod rozstrzygnięcia) | ✔ | [] |
| Przypadki kontrolne | plan: co najmniej jeden przypadek na kod ['B-11', 'T-02', 'T-03', 'T-04'] (INT-05: błędne powiązanie, ilość ponad sprzedaną, nieznany kod rozstrzygnięcia) | ✔ | [] |
| Przypadki kontrolne | wykaz celowych błędów zawiera wszystkie przypadki z control_cases oraz sprawy z danymi osobowymi w polach i w opisie (NFR-OBS-01) | ✔ | przypadków z danymi osobowymi: 5 |
| Sprawy | każda sprawa ma co najmniej jedną pozycję, każda pozycja ma sprawę; line_no od 1 bez przerw | ✔ | spraw: 7080, pozycji: 10924 |
| Sprawy | RMA odróżnia zwrot (withdrawal) i reklamację (complaint); są też korekty płatności z GB-10 | ✔ | {'payment_correction': 1194, 'complaint': 1766, 'withdrawal': 4120} |
| Sprawy | kod źródłowy rodzaju sprawy zgodny z kanałem i rodzajem (np. SHOP/ODSTAPIENIE, MARKETPLACE/RETURN) | ✔ |  |
| Pozycje | daty: reported_on = dzień zgłoszenia sprawy; decided_on tylko z rozstrzygnięciem i nie wcześniej niż zgłoszenie i weryfikacja; nic po horyzoncie dostaw | ✔ | [] |
| Pozycje | sposób realizacji zgodny z rozstrzygnięciem (refund→bank_transfer, replacement→exchange_order, repair→repair, odrzucona lub w toku→none) | ✔ | [] |
| Pozycje | correction_net_pln tylko przy korekcie płatności, dodatnia, z refund i decided_on; zwroty sztuk bez kwoty (liczy transformacja) | ✔ | [] |
| Pozycje | returned_to_sale_on tylko przy zwrocie pieniędzy, nie przy korekcie płatności, nie wcześniej niż zgłoszenie | ✔ | [] |
| Powiązanie ze sprzedażą | każda pozycja sprawy wskazuje istniejącą pozycję zamówienia GB-10; zwroty pieniędzy ze wszystkich spraw nie przekraczają sprzedanej ilości | ✔ | błędne powiązania: [], przekroczenia: [] |
| Powiązanie ze sprzedażą | zwrot i reklamacja zgłoszone po doręczeniu; odstąpienie najpóźniej 14 dni po doręczeniu | ✔ | przed doręczeniem: [], po 14 dniach: [] |
| Powiązanie ze sprzedażą | częściowe zwroty i reklamacje (ilość w sprawie mniejsza niż sprzedana) występują | ✔ | pozycji częściowych: 2299 |
| Numery seryjne | numer seryjny tylko dla smartwatchy, słuchawek, głośników i powerbanków (kategorie z GB-11), po 1 szt. na pozycję, zgodny z regułą GB-11 dla tej pozycji zamówienia; kable i akcesoria bez numeru; zwrot pieniędzy za sztukę najwyżej raz | ✔ | pozycji z numerem: 2856, błędne: [], podwójny zwrot: [] |
| Przekazanie z GB-10 | sprawy z GB-12_sprawy_do_wygenerowania.csv odtworzone 1:1 (korekty płatności z kwotą, reklamacje z wymianą: pozycja, ilość, rozstrzygnięcie, data) | ✔ | spraw w przekazaniu: 1574, niezgodne: [] |
| Przekazanie z GB-10 | każde zamówienie wymiany z GB-10 ma reklamację o numerze rma_case_number, rozstrzygniętą nie później niż złożenie wymiany (B-07) | ✔ | niezgodne: [] |
| Statusy (FR-OBS-07) | historia statusów: zaczyna się od reported w chwili zgłoszenia, kolejność reported → received → in_verification → decided → closed, decided tylko gdy wszystkie pozycje mają rozstrzygnięcie i w dniu decyzji | ✔ | spraw: 7080, niezgodne: [] |
| Przyczyny (FR-OBS-06) | pozycje mają przyczynę zgłoszoną i zweryfikowaną (kody źródłowe z mapowaniem w reason_codes.csv); część różni się po weryfikacji | ✔ | pozycji z inną przyczyną zweryfikowaną: 726 |
| Przyczyny (FR-OBS-06) | reason_codes.csv: klucz unikalny, oba kanały, flaga is_quality, przyczyny jakościowe i niejakościowe | ✔ | kodów: 16 |
| Śledzenie (recenzja) | DEF-GB12-05: przeglad/sledzenie_spraw.csv ma dokładnie jeden rekord na pozycję RMA i wszystkie pola zgodne z GB-10/RMA, w tym kwoty korekt płatności i refundacji | ✔ | wierszy: 10924, niezgodne klucze/pola: [] |
| Przykłady | sprawa 3001: SKL-000123 pozycja 2, zwrot 1 szt., korekta 90.00 zł (przykład z etapów 4–5) | ✔ | wyliczono: 90.00 |
| Przykłady | sprawa 3002: SKL-000125 pozycja 1, zwrot 1 szt., korekta 45.00 zł (przykład z etapów 4–5) | ✔ | wyliczono: 45.00 |
| Plan (FR-07/R-08) | plan: wersja znajduje się w wyznaczonej dostawie, bez powtórzeń | ✔ | [] |
| Plan (FR-07) | plan = wynik konfiguracji planu i ziarna (te same klucze i kwoty); generator nie czyta sprzedaży, więc plan nie jest wyliczony wstecz z wykonania | ✔ | wierszy: 129, różnice: [] |
| Plan (FR-07) | plan miesięczny według kanału i dla całej firmy (pusty kanał), każda wersja kompletna dla swoich miesięcy, kwoty ≥ 0 | ✔ | wersje: ['budzet-2024', 'budzet-2025', 'budzet-2026', 'budzet-2027', 'korekta-2026-Q3'], okres: 2024-12…2027-12, braki: [] |
| Plan (FR-07) | każdy miesiąc sprzedaży GB-10 ma plan budżetowy (porównanie wykonania z planem jest możliwe w całym okresie) | ✔ | miesiące bez planu: [] |
| Przykłady | plan SHOP, październik 2026, wersja budzet-2026 odczytany z dostawy (przykład do odbioru) | ✔ | 2503000.00 zł |
