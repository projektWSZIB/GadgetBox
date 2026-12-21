# Etap 1: Wymagania dla bazy danych

| | |
| --- | --- |
| Karta | GB-09 ERD, ziarna i kontrakty danych (etap 1 z 7) |
| Autor | C (Michał Piszczek) |
| Recenzent | E (Piotr Wandas) |
| Data | 8.12.2026 |
| Status | zaakceptowany 8.12.2026; zmiany z 12.12.2026 po odpowiedziach zespołu czekają na recenzję B |
| Confluence | [Etap 1: Wymagania dla bazy danych](https://gadget-box.atlassian.net/wiki/spaces/~7120203c1da530eb5e4b6aba8cb7cb4f7376c2/pages/22773761) |

Zanim zacznę rysować model, chcę wiedzieć, jakie dane baza musi przechowywać, żeby dało się spełnić każde wymaganie. W tym etapie przechodzę po kolei przez wymagania funkcjonalne i niefunkcjonalne i dla każdego zapisuję potrzebne dane, encje i reguły. Lista encji z punktu 4 jest wejściem do modelu koncepcyjnego w etapie 2.

## Źródła

| Oznaczenie | Skąd |
| --- | --- |
| FR-01–FR-30, NFR-01–NFR-12 | katalog wymagań zespołu (GB-03), stan z 10.12.2026, strony „Wymagania funkcjonalne (FR)” i „Wymagania niefunkcjonalne (NFR)”. To najnowsze źródło i przy różnicach ma pierwszeństwo. Od wieczora 8.12 numer FR-30 oznacza wyjaśnienie rozbieżności względem źródła |
| R-01–R-23, NFR-B01–NFR-B09 | lista wymagań projektu od prowadzącego (PDF, rozdziały 5–8). Wymagania niefunkcjonalne z PDF mają dopisane „B”, bo ich numery nie pokrywają się z katalogiem |
| Model BI, Zasady KPI | strony Confluence z 1–2.12. Tam, gdzie różnią się od katalogu, biorę katalog |
| Decyzje z komentarzy | Trello: zarząd 2.12 (INT-01), INT-04 i INT-02 z 6.12 |
| Odpowiedzi zespołu | strona „Pytania do zespołu: etapy 1–4 projektu bazy” wypełniona 10.12.2026 |

Nazwy encji w tabelach są robocze. Ostateczne nazwy tabel ustalam w etapie 4.

## 1. Wymagania funkcjonalne i potrzebne dane

### Sprzedaż i wyniki finansowe

| Wymaganie | MoSCoW | Potrzebne dane | Encje | Reguła |
| --- | --- | --- | --- | --- |
| FR-01 Sprzedaż netto i rabaty | Must | cena netto pozycji, ilość, rabat produktowy, rabat koszykowy zamówienia i jego przydział na pozycje; VAT i dostawa osobno | zamówienie, pozycja zamówienia | dzień sprzedaży to dzień pierwszej płatności; rabat koszykowy dzielę proporcjonalnie do wartości po rabatach produktowych, grosze metodą największych reszt |
| FR-02 Zamówienia i daty zdarzeń | Must | data złożenia, data pierwszej płatności, historia statusów (złożone, opłacone, wysłane, doręczone, anulowane), typ zamówienia (sprzedaż albo wymiana) | zamówienie, płatność, historia statusów | zamówienie opłacone liczę raz, według pierwszej płatności; złożone według daty złożenia (do konwersji). Anulowane przed płatnością i wymiany za 0 zł nie są opłaconymi zamówieniami. Późniejsza korekta nie usuwa zamówienia |
| FR-03 Średnia wartość zamówienia (AOV) | Must | to samo co FR-01 i FR-02 | – | sprzedaż pierwotna podzielona przez liczbę opłaconych zamówień |
| FR-04 Marża brutto i koszt SKU | Must | pełny koszt jednostkowy SKU (zakup, transport, cło) jako średnia ważona, z historią zmian; informacja, czy koszt przyjęcia jest pełny; koszt zestawu z kosztów składników | historia kosztu SKU, przyjęcie towaru, skład zestawu | koszt biorę z wersji ważnej w dniu zamówienia (ADR-004). Brak kosztu zostaje oznaczony jako brak, nie wpisuję 0. Koszt z przyjęcia bez transportu albo cła jest „niepełny”: sprzedaż zostaje, a marża pozycji jest niedostępna |
| FR-05 Kanał i asortyment | Must | kanał, kategoria, podkategoria, marka, produkt, wariant, SKU; przypisanie ofert sklepu i marketplace do SKU z ERP | produkt, wariant/SKU, kategoria, marka, kanał, alias SKU | zamówienie z kilku kategorii w wyniku firmy liczy się raz |
| FR-06 Porównania okresów | Must | kalendarz na całą historię, informacja, czy dane za okres są kompletne | kalendarz, kompletność źródeł | brak historii to brak danych, nie zero |
| FR-07 Plan i wykonanie | Must | plan netto w PLN: miesiąc × kanał (albo cała firma) × wersja planu | plan sprzedaży | wersja planu jest wymagana. Plan firmy to wiersz bez kanału („Cała firma”); nie dzielę go na kanały ani SKU i nie sumuję z planami kanałów. Raport porównuje wykonanie z jedną wybraną wersją i zakresem. Dla niepełnego miesiąca pokazuje samo wykonanie i komunikat „Plan jest miesięczny”, bez procentu realizacji (TC-FR-07-01) |
| FR-08 Korekty sprzedaży i marży | Must | data zatwierdzenia korekty, wartość zwróconych sztuk, informacja, czy sztuka wróciła do zapasu sprzedażnego | korekta sprzedaży (z pozycji sprawy RMA) | korekta trafia do okresu zatwierdzenia, sprzedaż pierwotna się nie zmienia; koszt odwracam tylko wtedy, gdy wrócił pełnowartościowy towar |
| FR-09 Analiza ABC i ranking | Must | dane z FR-01 i FR-04 | – | progi 80/15/5% to logika raportu |
| FR-10 Historia wycofanego asortymentu | Must | czy SKU jest aktywne i kiedy je wycofano | produkt/SKU | wycofanie nie usuwa historii |

### Ruch na stronie, lejek, klienci i marketing

| Wymaganie | MoSCoW | Potrzebne dane | Encje | Reguła |
| --- | --- | --- | --- | --- |
| FR-11 Lejek zakupowy | Must | zdarzenie: identyfikator, czas, sesja, typ (wejście, karta produktu, dodanie do koszyka, checkout, złożenie zamówienia) i status zgody w chwili zdarzenia | zdarzenie WWW, sesja | do lejka idą tylko zdarzenia ze zgodą (NFR-05); etapy liczę w obrębie jednej sesji |
| FR-12 Konwersja i ograniczenia pomiaru | Must | wszystkie złożone zamówienia sklepu, także nieopłacone i bez sesji; mierzone sesje; powiązanie zamówienia z sesją | zamówienie, sesja | licznik to wszystkie złożone zamówienia według daty złożenia, mianownik to sesje ze zgodą. Zamówienie bez sesji jest nieprzypisane, ale wchodzi do licznika. Ruch łączny (także sesje bez zgody) pokazuję tylko z dozwolonego źródła, inaczej jako niedostępny |
| FR-13 Urządzenia i źródła ruchu | Must | urządzenie, źródło, medium i kampania sesji | sesja, kampania | nieokreślone źródło to nie to samo co wejście bezpośrednie (direct) |
| FR-14 Atrybucja zamówienia | Must | powiązanie zamówienia z najwyżej jedną sesją zakupową | zamówienie, sesja | zamówienie trafia do sesji złożenia, z którą jest jednoznacznie powiązane. Brak powiązania, konflikt identyfikatorów albo brak zgody daje „nieprzypisane”, a sesja ze zgodą bez kampanii „brak kampanii” |
| FR-15 Klienci nowi i powracający | Must | wspólny identyfikator klienta we wszystkich kanałach, data pierwszej płatności klienta | klient, alias klienta | gość bez identyfikatora jest nieustalony; nie łączę klientów po samym imieniu czy adresie (GB-17) |
| FR-16 Koszty kampanii | Should | koszt netto w PLN: dzień × platforma × kampania; kod kampanii unikalny we wszystkich platformach | koszt kampanii, kampania | 0 zł i brak danych to dwie różne sytuacje |
| FR-17 CAC i ROAS | Should | dane z FR-14–FR-16 | – | okres według daty płatności i daty kosztu |
| FR-18 Lejek karty produktu | Should | zdarzenia z SKU (wyświetlenie karty, dodanie do koszyka) i kupione pozycje | zdarzenie WWW z SKU | nie mieszam z lejkiem sesji |
| R-09 Porzucone koszyki | Should | identyfikator koszyka, czas utworzenia, liczba produktów, zamówienie z koszyka | koszyk | porzucony to koszyk z co najmniej 1 produktem bez zamówienia w ciągu 24 h (Zasady KPI) |
| R-12 Wpływ promocji | Should | promocja albo kod rabatowy na zamówieniu lub pozycji, okres promocji | promocja | – |

### Magazyn i logistyka

| Wymaganie | MoSCoW | Potrzebne dane | Encje | Reguła |
| --- | --- | --- | --- | --- |
| FR-19 Dzienna migawka zapasu | Must | stan fizyczny, rezerwacje i stan dostępny na 23:59 w układzie dzień × magazyn × SKU; zapas uszkodzony osobno; informacja, czy plik dotarł | migawka zapasu, magazyn, dostawa pliku | brak pliku oznacza brak danych, a brak wiersza w dostarczonym pliku to błąd. Żadna z tych sytuacji nie jest zerem. Sprawny zwrot po kontroli wraca do zapasu |
| FR-20 Zamówienia, pozycje i paczki | Must | paczka: zamówienie, magazyn, przewoźnik, sposób dostawy, daty, przyczyna podziału; powiązanie pozycji z paczkami | paczka, pozycja w paczce, przewoźnik | paczki nie mogą mnożyć sprzedaży |
| FR-21 Terminowość dostaw | Should | data i godzina zamówienia, wysyłki i doręczenia, obiecany termin, region, dni robocze | paczka, kalendarz (dni robocze i święta), region | granica wysyłki to 14:00 włącznie (płatność o 14:01 przechodzi na następny dzień roboczy); zamówienie oceniam po wszystkich jego paczkach |
| FR-22 Rotacja i dni zapasu | Should | dzienna wartość zapasu (ilość × koszt), dni dostępności SKU | migawka zapasu, historia kosztu | średnia sprzedaż z 30 dni (dla sezonowych z 90), liczona tylko z dni, w których towar był dostępny |
| FR-23 Braki i utracona sprzedaż | Should | aktywne SKU, potwierdzony zerowy stan łączny, sprzedaż netto i sztuki z 30 dni przed brakiem | migawka, produkt/SKU, pozycja zamówienia | brak pomiaru to nie brak towaru. Cena do szacunku to średnia ważona sztukami z 30 dni kalendarzowych przed pierwszym dniem ciągłego braku, tylko z dni z potwierdzoną dostępnością (sprzedaż netto po rabatach / sztuki). Bez sprzedaży w tym oknie raport pokazuje „brak podstawy do wyceny” |
| FR-24 Zapasy zalegające | Should | data ostatniej sprzedaży, data przyjęcia, próg dni dla kategorii | przyjęcie towaru, parametry kategorii | ponad 90 dni bez sprzedaży (albo próg kategorii, np. 45 dni dla szybko taniejącej elektroniki) i przyjęcie co najmniej 30 dni temu |

### Zwroty i reklamacje

| Wymaganie | MoSCoW | Potrzebne dane | Encje | Reguła |
| --- | --- | --- | --- | --- |
| FR-25 Klasyfikacja spraw | Must | sprawa: rodzaj (odstąpienie, reklamacja, korekta płatności) i kody źródłowe; pozycja sprawy: pozycja sprzedaży, ilość, rozstrzygnięcie, sposób realizacji (albo „brak”), przyczyna zgłoszona i zweryfikowana | sprawa RMA, pozycja sprawy, słowniki RMA | kody sklepu i marketplace mapuję na wspólny słownik, ale kod źródłowy zostaje |
| FR-26 Wskaźnik zwrotów | Must | data weryfikacji zwrotu przez dział reklamacji, data przekazania do sprzedaży, ilość, pierwotna wartość netto | pozycja sprawy | do 45. dnia włącznie od pierwszej płatności |
| FR-27 Wskaźnik reklamacji i wskaźnik łączny | Must | data zgłoszenia, numer seryjny sztuki (jeśli jest), rozstrzygnięcie | pozycja sprawy, sztuka | do 90. dnia włącznie; każdą sztukę liczę raz, a bez numeru seryjnego najwyżej tyle sztuk, ile sprzedano w pozycji |
| FR-28 Kompletność okien | Must | dzień, do którego dane źródła i kanału są kompletne | kompletność źródeł | okres jest „w trakcie obserwacji” przez 45 albo 90 dni od końca i do czasu, aż dane będą kompletne |
| FR-OBS-07 Sprawy zalegające (INT-05) | Could | historia statusów sprawy z datami | historia statusów RMA | wiek liczony od pierwszego zgłoszenia, do tego czas na etapie |
| Zamówienie wymiany (INT-05, INT-04) | Must, w ramach FR-02 i FR-19 | typ zamówienia „wymiana”, powiązanie ze sprawą i z pierwotną pozycją sprzedaży | zamówienie, sprawa RMA | wymiana kosztuje 0 zł i nie jest sprzedażą, ale zmniejsza stan; reklamacja sztuki z wymiany wskazuje pierwotną pozycję |

### Rentowność

| Wymaganie | MoSCoW | Potrzebne dane | Encje | Reguła |
| --- | --- | --- | --- | --- |
| FR-29 Rentowność po kosztach dodatkowych | Must dla wyniku po prowizji, Could dla pełnej alokacji | prowizja netto kanału na pozycji albo na zamówieniu, koszt paczki netto, opłata za dostawę od klienta, koszty płatności (Could) | pozycja zamówienia (prowizja), zamówienie (prowizja nieprzypisana), paczka (koszt) | pierwszeństwo ma prowizja z pozycji. Prowizję podaną tylko dla zamówienia dzielę proporcjonalnie do wartości netto po rabatach, grosze metodą największych reszt, przy remisie rosnący numer pozycji. Przy zerowej podstawie kwota zostaje na zamówieniu jako nieprzypisana, a brak prowizji to brak danych. Koszt paczki dzielę proporcjonalnie do wartości netto pozycji; refundacji nie odejmuję drugi raz |

### Uzgodnienie ze źródłem

| Wymaganie | MoSCoW | Potrzebne dane | Encje | Reguła |
| --- | --- | --- | --- | --- |
| FR-30 Wyjaśnienie rozbieżności względem źródła | Should | miesiąc, kanał, rodzaj rekordu (zamówienie albo korekta), identyfikator ze źródła, kwota w źródle i w raporcie, różnica, przyczyna, przebieg ładowania i wiersz pliku | rejestr odrzuceń, rozbieżność kwoty | różnica to źródło minus raport. Zdublowane w źródle zamówienie na 120 zł daje różnicę +120 zł z przyczyną, a sprzedaż raportowana się nie zmienia (TC-FR-30-01) |

### Poza zakresem etapu

W katalogu te wyłączenia nie mają już własnego numeru, wcześniej były zapisane jako FR-30. Baza tylko czyta źródła. Nie ma w niej tabel wypłat ani przelewów refundacji, nie zapisuje niczego do ERP, WMS czy RMA, nie przechowuje zdarzeń bez zgody i nie działa w czasie rzeczywistym. Raport reklamacji obejmuje 90 dni, a nie 2 lata.

## 2. Wymagania niefunkcjonalne i ich wpływ na bazę

| Wymaganie | MoSCoW | Co to oznacza dla bazy |
| --- | --- | --- |
| NFR-01 Wydajność (poniżej 5 s przy co najmniej 1 mln zdarzeń) | Must | indeksy na kluczach i datach, tabele zagregowane w mart (np. sesje dziennie); szczegóły w etapie 6 |
| NFR-02 Zgodność ze źródłami | Must | zachowuję identyfikatory źródłowe i liczności przebiegów; tolerancja 0 dla liczby zamówień i najwyżej 0,1% dla kwot; każdą różnicę kwot da się wyjaśnić do rekordu (FR-30) |
| NFR-03 Integralność i powtarzalność ETL | Must | klucze unikalne faktów, rejestr odrzuceń z `run_id` (ADR-005), ponowne ładowanie bez duplikatów |
| NFR-04 Prywatność i kontrola dostępu | Must | dane osobowe tylko w staging (ADR-006), role dla każdej strefy, przypisanie użytkowników do kategorii na potrzeby RLS (R-13), marketing bez kosztu zakupu i marży netto |
| NFR-05 Zgody na analitykę | Must | status zgody na każdym zdarzeniu; zdarzenia bez zgody nie trafiają do lejka ani atrybucji |
| NFR-06 Wersjonowanie w Git | Must | DDL, migracje i model trzymam jako tekst w repozytorium |
| NFR-07 Uruchomienie od zera w mniej niż 2 h | Must | skrypt inicjalizacji; dane z generatorów odtwarzalne ze stałego ziarna |
| NFR-08 Historia danych i kosztów | Must | co najmniej 24 miesiące z zapasem na 36; koszty i ceny jako SCD2; historyczne koszty się nie zmieniają |
| NFR-09 Precyzja kwot | Must | `numeric(14,2)` dla PLN; wynik rozdziału groszy zapisany na pozycji |
| NFR-10 Aktualność i kompletność źródeł | Should | data wczytania i data kompletności dla każdego źródła i kanału; stan magazynu za dzień D do 7:00 dnia D+1 |
| NFR-11 Braki i błędy danych | Must | NULL i jawne oznaczenia zamiast 0, rejestr rozbieżności |
| NFR-12 Słownik wskaźników | Should | opisy tabel i kolumn w bazie (`COMMENT ON`), zgodne ze słownikiem |
| R-07 Testy jakości (co najmniej 10 reguł) | Must | reguły sprawdzane na danych, np. stan nie jest ujemny, wysyłka nie wcześniej niż zamówienie, suma pozycji równa wartości zamówienia |
| R-08 Ładowanie przyrostowe | Should | znacznik zmiany w źródle (`updated_at`) i znacznik wodny dla każdego źródła |
| NFR-B07 Skalowalność (nowa kategoria, kanał lub magazyn bez zmian w kodzie) | Should | kanały, kategorie, magazyny i przewoźnicy są danymi w tabelach słownikowych, a nie stałymi w kodzie czy w ograniczeniach CHECK |

## 3. Wymagania wobec samego modelu (PDF, rozdziały 5–6, R-03)

| Wymaganie | Jak je spełnię |
| --- | --- |
| co najmniej 3 fakty o różnym ziarnie, w tym migawka | pozycja zamówienia, zdarzenie WWW, dzienna migawka zapasu; dodatkowo pozycja sprawy RMA, paczka i plan |
| co najmniej 5 wymiarów | data, produkt (kategoria, podkategoria, produkt, SKU, marka), klient, kanał, magazyn, przewoźnik |
| co najmniej 1 wymiar SCD2 | koszt i cena SKU, segment klienta (ADR-004) |
| opisane ziarno każdego faktu | opis „jeden wiersz to…” w etapie 4 |
| kluczowe pojęcia | zamówienie, pozycja i paczka; produkt, wariant i SKU; zestaw; statusy zamówienia; częściowy zwrot; koszt zmienny w czasie; migawka; rabat koszykowy na pozycjach; gość i klient zarejestrowany. Każde pojęcie ma encję albo atrybut z listy w punkcie 4 |
| wspólne karty produktów (SKU, EAN) i klienci między kanałami | aliasy SKU i klientów, a konflikty trafiają do kwarantanny (GB-17) |

Szczegóły pokazuję w etapach 2 i 4.

## 4. Encje wynikające z wymagań

| Encja | Do czego | Wymagania | Sprint |
| --- | --- | --- | --- |
| Kanał sprzedaży | sklep i marketplace; kolejne kanały dodaję jako dane | FR-05, NFR-B07 | S1 |
| Kategoria, podkategoria, marka | hierarchia i filtry | FR-05, FR-09 | S1 |
| Produkt, wariant / SKU | rozróżnienie produktu, wariantu i SKU, aktywność | FR-04, FR-05, FR-10 | S1 |
| Alias SKU (sklep, marketplace, ERP, EAN) | wspólne karty produktów | FR-05, R-02 | S2 |
| Skład zestawu | koszt zestawu | FR-04 | S2 |
| Historia kosztu i ceny SKU (SCD2) | marża historyczna | FR-04, NFR-08 | S2–S3 |
| Klient (segment jako SCD2) i alias klienta | B2C/B2B, gość, nowy klient | FR-15, R-03 | S2–S3 |
| Zamówienie | nagłówek, daty, typ, rabat koszykowy, dostawa, prowizja zamówienia | FR-01, FR-02, FR-12, FR-29 | S1 |
| Pozycja zamówienia | ziarno sprzedaży, rabaty, prowizja | FR-01, FR-29 | S1 |
| Płatność i historia statusów zamówienia | pierwsza płatność, anulowania | FR-02 | S1 |
| Promocja | wpływ promocji | R-12 | S4 |
| Sesja i zdarzenie WWW | lejek, konwersja, atrybucja, zgody | FR-11–FR-14, FR-18, NFR-05 | S2 |
| Koszyk | porzucone koszyki | R-09 | S4 |
| Kampania i koszt kampanii | CAC, ROAS | FR-16, FR-17 | S4 |
| Magazyn | migawka, paczki | FR-19, FR-20 | S2 |
| Migawka zapasu (dzień × magazyn × SKU) | stany, braki, rotacja | FR-19, FR-22, FR-23 | S2 |
| Przyjęcie towaru | zapasy zalegające, koszt | FR-24, FR-04 | S2 |
| Parametry kategorii | próg zalegania | FR-24 | S4 |
| Przewoźnik, region | logistyka | FR-20, FR-21 | S4 |
| Paczka i pozycja w paczce | dostawy, koszt paczki | FR-20, FR-21, FR-29 | S4 |
| Sprawa RMA, pozycja sprawy, historia statusów RMA, słowniki RMA | zwroty i reklamacje | FR-25–FR-28 | S3 |
| Korekta sprzedaży | wynik po korektach | FR-08 | S3 |
| Plan sprzedaży | plan i wykonanie | FR-07 | S3 |
| Kalendarz (dni robocze, święta) | porównania okresów, terminowość | FR-06, FR-21 | S2 |
| Przebieg ładowania, rejestr odrzuceń, kompletność źródeł | uzgodnienie ze źródłami, kompletność | NFR-02, NFR-03, NFR-10, FR-28 | S1 |
| Rozbieżność kwoty względem źródła | wyjaśnienie różnic dla finansów | FR-30, NFR-02 | do ustalenia z kartą „Uzgodnienie hurtowni ze źródłem” |
| Przypisanie użytkownika do kategorii | RLS | R-13, NFR-04 | S4 |

Projektuję od razu wszystkie encje, bo generatory potrzebują pełnych kontraktów (etap 5). Są wdrażane w sprincie z ostatniej kolumny. Celem Sprintu 1 jest sprzedaż z pierwszego źródła, więc baza musi wtedy przyjąć zamówienia, pozycje, płatności, statusy i rejestr ładowania.

## 5. Rozbieżności między źródłami

Katalog z 8.12 jest najnowszy i część wcześniej zgłoszonych rozbieżności już rozstrzyga.

| Temat | Starsze źródło | Katalog z 8.12 | Przyjmuję |
| --- | --- | --- | --- |
| Data sprzedaży | Zasady KPI i Model BI: data złożenia | FR-01, FR-02: pierwsza płatność | pierwszą płatność (ADR-003); data złożenia zostaje do konwersji |
| Anulowanie po płatności | Zasady KPI, FR-OBS-04: anulowane są pomijane | FR-02: pomijane są tylko anulowane przed płatnością, korekty osobno (FR-08) | katalog. W INT-05 trzeba poprawić FR-OBS-04 z „Nieopłacone i anulowane pomijamy” na „Nieopłacone i anulowane przed płatnością pomijamy” |
| Grosze przy rabacie | Zasady KPI: różnica na największej pozycji | FR-01 i NFR-09: metoda największych reszt, przy remisie rosnący numer pozycji | katalog |
| Statusy RMA we wskaźniku | Zasady KPI: zaakceptowane lub rozliczone | FR-26, FR-27: zweryfikowane zwroty do 45 dni, wszystkie zgłoszone reklamacje do 90 dni, uznane jako podzbiór | katalog, zgodny z decyzją zarządu z 2.12 |
| Brak danych w migawce | wcześniej: brak rekordu oznacza brak pomiaru | FR-19: brak pliku to brak danych, brak wiersza w pliku to błąd | katalog. Potrzebuję rejestru dostarczonych plików, a brakujący wiersz trafia do rejestru odrzuceń |
| Historia statusów RMA | Model BI: zmiana statusu nadpisuje rekord | FR-25 tego nie przesądza, FR-OBS-07 (Could) wymaga historii | przechowuję historię, a fakt pokazuje stan bieżący |

### Pytania do właścicieli danych

Zespół odpowiedział 10.12.2026. Wszystkie moje propozycje przyjęto, część z doprecyzowaniem, które jest już w tabelach wyżej.

1. Prowizja (FR-29): GB-10 podaje prowizję netto na pozycji. Gdy źródło ma ją tylko dla zamówienia, dzielę ją według wartości netto pozycji. Przy odbiorze GB-10 suma przydzielona i nieprzypisana musi być równa prowizji ze źródła co do grosza. Przykład: 10 zł prowizji przy pozycjach 80 i 20 zł daje 8 i 2 zł.
2. Cena utraconej sprzedaży (FR-23): średnia ważona sztukami z 30 dni przed brakiem, liczona tylko z dni dostępności. Przykład: 6 dni braku × 4 szt. × 50 zł = 1 200 zł.
3. Koszt (FR-04): pełny koszt jednostkowy z przyjęcia w ERP, a z niego średnia ważona. Właściciel integracji sprawdzi skład kosztu, ilość i datę na próbce z ERP.
4. Plan (FR-07): miesiąc × zakres × wersja, wersja jest wymagana. Import odrzuca plan bez wersji, z nieznanym kanałem i z powtórzonym kluczem w pliku.

Strony „Zasady obliczeniowe i wskaźniki KPI” i „Model BI” są starsze niż katalog. Dobrze byłoby je zaktualizować (właściciele: A i E), żeby autorzy generatorów nie pracowali na nieaktualnych regułach.
