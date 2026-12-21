# Etap 2: Model koncepcyjny

| | |
| --- | --- |
| Karta | GB-09 ERD, ziarna i kontrakty danych (etap 2 z 7) |
| Autor | C (Michał Piszczek) |
| Recenzent | E (Piotr Wandas) |
| Data | 8.12.2026 |
| Status | zaakceptowany 8.12.2026 |
| Confluence | [Etap 2: Model koncepcyjny](https://gadget-box.atlassian.net/wiki/spaces/~7120203c1da530eb5e4b6aba8cb7cb4f7376c2/pages/22773772) |
| Poprzedni etap | [Etap 1: Wymagania dla bazy danych](01-wymagania-dla-bazy.md) |

Model koncepcyjny pokazuje, jakie rzeczy biznesowe przechowuje baza i jak się ze sobą łączą. Tabele, klucze i typy dobieram dopiero w etapie 4.

## Jak czytać diagramy

- Na diagramach są tylko encje i relacje z liczebnością. Typów, kluczy, faktów i wymiarów jeszcze nie ma.
- Każda relacja wynika z konkretnego wymagania z etapu 1, uzasadnienia są w tabelach pod diagramami.
- Używam notacji kurzej łapki (crow's foot). Liczebność narysowana przy encji X mówi, ile egzemplarzy X przypada na jeden egzemplarz encji po drugiej stronie linii.
- Model ma 40 encji podzielonych na 6 obszarów. Podział służy tylko czytelności rysunków. Encja z innego obszaru ma przerywaną ramkę.
- Diagramy rysuje skrypt [diagramy/rysuj_model_koncepcyjny.py](diagramy/rysuj_model_koncepcyjny.py) (wymaga `pip install pillow`, uruchomienie: `python docs/data-model/diagramy/rysuj_model_koncepcyjny.py`). Model zmieniam w skrypcie, a obrazki generuję na nowo.

## Przegląd

![Przegląd modelu koncepcyjnego](diagramy/00-przeglad.png)

Główna oś modelu to zamówienie, jego pozycje i SKU. Do pozycji zamówienia podpinają się zwroty i reklamacje, paczki oraz korekty. Do SKU podpinają się stany magazynowe, koszty i ceny zmieniające się w czasie. Zamówienie łączy się dodatkowo z kanałem, klientem i sesją na stronie.

## Obszar A: produkt i asortyment

![Obszar A: produkt i asortyment](diagramy/01-produkt-i-asortyment.png)

| Encja | Jeden egzemplarz to | Źródło | Wymagania |
| --- | --- | --- | --- |
| Kategoria | kategoria albo podkategoria asortymentu, z progiem dni zalegania | ERP | FR-05, FR-09, FR-24 |
| Uprawnienie do kategorii | prawo jednego użytkownika raportu do jednej kategorii | konfiguracja projektu | R-13, NFR-04 |
| Marka | marka produktu | ERP | FR-05 |
| Produkt | model, np. słuchawki X, bez wersji kolorystycznych | ERP | FR-05, FR-10 |
| Wariant (SKU) | konkretna wersja produktu, która jest sprzedawana i magazynowana; zestaw też jest SKU | ERP | FR-04, FR-05, FR-10 |
| Alias SKU | kod, pod którym SKU występuje w innym systemie: EAN albo kod oferty sklepu lub marketplace | sklep, marketplace, ERP | FR-05, R-02 |
| Składnik zestawu | jedno SKU w zestawie razem z ilością | ERP | FR-04 |
| Wersja kosztu SKU | pełny koszt jednostkowy SKU (zakup, transport, cło) w okresie od–do | ERP | FR-04, NFR-08 |
| Wersja ceny SKU | cena katalogowa SKU w kanale w okresie od–do | sklep, marketplace | NFR-08 |

| Relacja | Liczebność | Dlaczego |
| --- | --- | --- |
| Kategoria – podkategoria | kategoria ma 0..N podkategorii, podkategoria ma 0..1 kategorii nadrzędnej | hierarchia z R-03; nowa podkategoria nie wymaga zmian w kodzie (NFR-B07) |
| Kategoria – Produkt | 1 : 0..N | filtrowanie i sumy według kategorii (FR-05) |
| Marka – Produkt | 1 : 0..N | filtr po marce (FR-05) |
| Produkt – Wariant (SKU) | 1 : 1..N | rozróżnienie produktu, wariantu i SKU (R-03) |
| SKU – Alias SKU | 1 : 0..N | przypisanie ofert sklepu i marketplace do SKU z ERP (FR-05) |
| SKU – Składnik zestawu (dwie relacje) | zestaw ma 0..N składników, SKU może być w 0..N zestawach | koszt zestawu z kosztów składników (FR-04) |
| SKU – Wersja kosztu SKU | 1 : 0..N | marża według kosztu z dnia zamówienia (FR-04, ADR-004); bez wersji koszt jest oznaczony jako brak |
| SKU – Wersja ceny SKU, Kanał – Wersja ceny SKU | 1 : 0..N | historia cen (NFR-08) |
| Kategoria – Uprawnienie | 1 : 0..N | category manager widzi tylko swoje kategorie (R-13) |

## Obszar B: sprzedaż

![Obszar B: sprzedaż](diagramy/02-sprzedaz.png)

| Encja | Jeden egzemplarz to | Źródło | Wymagania |
| --- | --- | --- | --- |
| Kanał sprzedaży | sklep albo marketplace; kolejne kanały dodaję jako dane | konfiguracja projektu | FR-05, NFR-B07 |
| Plan sprzedaży | plan netto w PLN na miesiąc dla kanału albo całej firmy, w jednej wersji planu | plan finansowy | FR-07 |
| Zamówienie | zamówienie złożone w kanale, typu sprzedaż albo wymiana | sklep, marketplace | FR-01, FR-02 |
| Płatność | jedno potwierdzenie płatności za zamówienie | sklep, marketplace | FR-01, FR-02 |
| Zmiana statusu zamówienia | przejście zamówienia do statusu (złożone, opłacone, wysłane, doręczone, anulowane) w danej chwili | sklep, marketplace | FR-02 |
| Pozycja zamówienia | jeden wiersz zamówienia: SKU z ilością, ceną, rabatami i prowizją | sklep, marketplace | FR-01, FR-04, FR-29 |
| Promocja | akcja albo kod rabatowy obniżający cenę | sklep | R-12 |
| Korekta sprzedaży | korekta wartości i kosztu pozycji w okresie zatwierdzenia | pozycja sprawy RMA | FR-08 |

| Relacja | Liczebność | Dlaczego |
| --- | --- | --- |
| Kanał – Zamówienie | 1 : 0..N | wyniki według kanału (FR-05) |
| Klient – Zamówienie | 0..1 : 0..N | klienci nowi i powracający (FR-15); gość bez identyfikatora nie ma klienta |
| Zamówienie – Płatność | 1 : 0..N | dzień sprzedaży to pierwsza płatność (FR-01, ADR-003); zamówienie bez płatności nie jest sprzedażą |
| Zamówienie – Zmiana statusu | 1 : 1..N | z historii odróżniam anulowanie przed płatnością od anulowania po niej (FR-02) |
| Zamówienie – Pozycja zamówienia | 1 : 1..N | sprzedaż netto liczę z pozycji (FR-01) |
| SKU – Pozycja zamówienia | 1 : 0..N | sprzedaż i marża według SKU (FR-04, FR-05) |
| Promocja – Pozycja zamówienia | 0..1 : 0..N | wpływ promocji (R-12) |
| Pozycja zamówienia – Korekta sprzedaży | 1 : 0..N | sprzedaż pierwotna się nie zmienia, korekta jest osobno (FR-08) |
| Pozycja wymiany – pozycja pierwotna | pozycja wymiany wskazuje 0..1 pozycji pierwotnej, pozycja może mieć 0..N wymian | reklamacja sztuki z wymiany trafia do pierwotnej sprzedaży (INT-05) |
| Kanał – Plan sprzedaży | 0..1 : 0..N | plan kanału; plan bez kanału to plan całej firmy (FR-07) |

## Obszar C: klienci, ruch na stronie i marketing

![Obszar C: klienci, ruch na stronie i marketing](diagramy/03-klienci-ruch-marketing.png)

| Encja | Jeden egzemplarz to | Źródło | Wymagania |
| --- | --- | --- | --- |
| Klient | klient wspólny dla wszystkich kanałów (osoba albo firma); segment B2C/B2B może się zmieniać w czasie | sklep, marketplace | FR-15, R-03 |
| Identyfikator klienta w kanale | konto w sklepie albo login na marketplace przypisany do klienta | sklep, marketplace | FR-15 |
| Sesja | wizyta na stronie z urządzeniem, źródłem, medium i statusem zgody | analityka WWW | FR-11–FR-14, NFR-05 |
| Zdarzenie na stronie | jedno zdarzenie w sesji (wejście, karta produktu, dodanie do koszyka, checkout, zamówienie) | analityka WWW | FR-11, FR-18 |
| Koszyk | koszyk utworzony w sesji, który kończy się zamówieniem albo zostaje porzucony | analityka WWW | R-09 |
| Kampania | kampania na platformie reklamowej ze źródłem i medium | analityka WWW | FR-13, FR-16 |
| Koszt kampanii | koszt netto kampanii w PLN za jeden dzień | platformy reklamowe | FR-16, FR-17 |

| Relacja | Liczebność | Dlaczego |
| --- | --- | --- |
| Klient – Identyfikator w kanale | 1 : 1..N | ten sam klient w sklepie i na marketplace (FR-15, GB-17) |
| Kampania – Sesja | 0..1 : 0..N | ruch według kampanii (FR-13) |
| Sesja – Zdarzenie | 1 : 1..N | lejek w obrębie jednej sesji (FR-11) |
| SKU – Zdarzenie | 0..1 : 0..N | lejek karty produktu (FR-18) |
| Sesja – Zamówienie | 0..1 : 0..N | atrybucja do jednej sesji (FR-14); zamówienie bez sesji jest nieprzypisane (FR-12) |
| Sesja – Koszyk, Koszyk – Zamówienie | 1 : 0..N oraz 0..1 : 0..1 | porzucone koszyki (R-09) |
| Kampania – Koszt kampanii | 1 : 0..N | CAC i ROAS (FR-16, FR-17); dzień z kosztem 0 zł to inna sytuacja niż dzień bez danych |

## Obszar D: magazyn i logistyka

![Obszar D: magazyn i logistyka](diagramy/04-magazyn-i-logistyka.png)

| Encja | Jeden egzemplarz to | Źródło | Wymagania |
| --- | --- | --- | --- |
| Magazyn | magazyn wysyłkowy | ERP/WMS | FR-19, FR-20 |
| Dostarczony plik stanów | plik stanów jednego magazynu za jeden dzień | ERP/WMS | FR-19, NFR-10 |
| Migawka zapasu | stan SKU w magazynie na koniec dnia (23:59): fizyczny, zarezerwowany, dostępny i uszkodzony | ERP/WMS | FR-19, FR-22, FR-23 |
| Przyjęcie towaru | przyjęcie SKU do magazynu z ilością i pełnym kosztem jednostkowym | ERP/WMS | FR-04, FR-24 |
| Przewoźnik | firma kurierska | przewoźnicy | FR-20 |
| Paczka | przesyłka z datami wysyłki i doręczenia, obiecanym terminem, regionem, kosztem i przyczyną podziału | przewoźnicy, ERP/WMS | FR-20, FR-21, FR-29 |
| Pozycja w paczce | część pozycji zamówienia wysłana w jednej paczce, z ilością | ERP/WMS | FR-20 |

| Relacja | Liczebność | Dlaczego |
| --- | --- | --- |
| Magazyn – Dostarczony plik, Plik – Migawka | 1 : 0..N oraz 1 : 0..N | brak pliku to brak danych, a brak wiersza w pliku to błąd (FR-19) |
| Magazyn – Migawka, SKU – Migawka | 1 : 0..N | stan w układzie dzień × magazyn × SKU (FR-19) |
| Magazyn – Przyjęcie, SKU – Przyjęcie | 1 : 0..N | zaleganie liczone od przyjęcia (FR-24), średnia ważona kosztu (FR-04) |
| Zamówienie – Paczka | 1 : 0..N | zamówienie może przyjść w kilku paczkach (FR-20); przed wysyłką paczek nie ma |
| Magazyn – Paczka, Przewoźnik – Paczka | 1 : 0..N | terminowość według magazynu i przewoźnika (FR-21) |
| Paczka – Pozycja w paczce, Pozycja zamówienia – Pozycja w paczce | 1 : 1..N oraz 1 : 0..N | pozycję można rozdzielić na paczki, a paczki nie mnożą sprzedaży (FR-20); koszt paczki dzielę na pozycje (FR-29) |

## Obszar E: zwroty i reklamacje

![Obszar E: zwroty i reklamacje](diagramy/05-zwroty-i-reklamacje.png)

| Encja | Jeden egzemplarz to | Źródło | Wymagania |
| --- | --- | --- | --- |
| Sprawa RMA | jedno zgłoszenie klienta: odstąpienie, reklamacja albo korekta płatności | system RMA | FR-25 |
| Pozycja sprawy | pozycja zamówienia objęta sprawą, z ilością, rozstrzygnięciem, sposobem realizacji i datami zgłoszenia, weryfikacji i przekazania do sprzedaży | system RMA | FR-25–FR-27 |
| Zmiana statusu sprawy | przejście sprawy do kolejnego etapu obsługi | system RMA | FR-OBS-07 |
| Przyczyna | pozycja wspólnego słownika przyczyn, na który mapuję kody sklepu i marketplace | konfiguracja projektu | FR-25 |
| Sztuka | jeden egzemplarz towaru z numerem seryjnym | ERP/WMS, system RMA | FR-27 |

| Relacja | Liczebność | Dlaczego |
| --- | --- | --- |
| Zamówienie – Sprawa RMA | 1 : 0..N | sprawa dotyczy jednego zamówienia (FR-25) |
| Sprawa RMA – Zamówienie wymiany | 0..1 : 0..N | wymiana za 0 zł nie jest sprzedażą, ale zmniejsza stan (INT-05, FR-02, FR-19) |
| Sprawa – Pozycja sprawy | 1 : 1..N | częściowy zwrot (R-03) |
| Pozycja zamówienia – Pozycja sprawy | 1 : 0..N | okna 45 i 90 dni liczone od pierwszej płatności (FR-26, FR-27) |
| Sprawa – Zmiana statusu | 1 : 1..N | wiek sprawy i czas na etapie (FR-OBS-07) |
| Przyczyna – Pozycja sprawy (dwie relacje) | 0..1 : 0..N | przyczyna zgłoszona i zweryfikowana (FR-25); kod źródłowy zostaje na pozycji sprawy |
| Sztuka – Pozycja sprawy | 0..1 : 0..N | każdą sztukę liczę raz (FR-27); bez numeru seryjnego sprawa nie wskazuje sztuki |
| Pozycja zamówienia – Sztuka, SKU – Sztuka | 0..1 : 0..N oraz 1 : 0..N | pochodzenie sztuki |
| Pozycja sprawy – Korekta sprzedaży | 0..1 : 0..1 | zatwierdzony zwrot daje korektę (FR-08) |

## Obszar F: ładowanie danych i dane wspólne

![Obszar F: ładowanie danych i dane wspólne](diagramy/06-ladowanie-i-dane-wspolne.png)

| Encja | Jeden egzemplarz to | Źródło | Wymagania |
| --- | --- | --- | --- |
| Przebieg ładowania | jedno uruchomienie ładowania jednego źródła, z licznościami | ETL | NFR-02, NFR-03, ADR-005 |
| Odrzucony rekord | rekord ze źródła, który nie przeszedł walidacji, razem z powodem | ETL | R-02, NFR-03, NFR-11 |
| Kompletność źródła | dzień, do którego dane źródła (i kanału) są kompletne | ETL | FR-28, NFR-10 |
| Dzień kalendarza | dzień z cechami: dzień roboczy, święto, tydzień, miesiąc | generowany w bazie | FR-06, FR-21 |

| Relacja | Liczebność | Dlaczego |
| --- | --- | --- |
| Przebieg – Odrzucony rekord | 1 : 0..N | liczba odczytanych rekordów równa się sumie przyjętych i odrzuconych (NFR-03) |
| Przebieg – Dostarczony plik | 1 : 0..N | wiadomo, który przebieg wczytał plik (FR-19, NFR-10) |
| Kanał – Kompletność źródła | 0..1 : 0..N | okres jest „w trakcie obserwacji” do czasu kompletności danych kanału (FR-28) |

Dwóch relacji nie rysuję, bo dotyczą prawie wszystkich encji. Każdy rekord pochodzi z jednego przebiegu ładowania (`run_id`, ADR-005), a każda data w modelu odpowiada jakiemuś dniowi kalendarza.

## Decyzje modelowe

| Nr | Decyzja | Uzasadnienie |
| --- | --- | --- |
| K-01 | Wariant i SKU to jedna encja | w źródłach projektu wariant ma zawsze dokładnie jedno SKU, a produkt grupuje warianty (R-03) |
| K-02 | Zestaw to SKU ze składnikami | zestaw sprzedaje się jak zwykłe SKU, a jego koszt liczę ze składników (FR-04) |
| K-03 | Podkategoria to kategoria z kategorią nadrzędną, próg zalegania jest cechą kategorii | nowy poziom czy nowa kategoria nie wymagają zmian w kodzie (NFR-B07); próg ustalono w INT-04 |
| K-04 | Aliasy SKU i klientów to osobne encje | łączę kanały i nie tracę kodów źródłowych (FR-05, FR-15, GB-17) |
| K-05 | Płatność to osobna encja, a dzień sprzedaży wyznacza pierwsza z nich | dopłaty i kolejne płatności nie przesuwają sprzedaży (FR-01, ADR-003) |
| K-06 | Historie statusów zamówienia i sprawy to osobne encje | rozróżniam anulowanie przed płatnością i po niej (FR-02) oraz mierzę czas na etapie (FR-OBS-07); status bieżący to ostatnia zmiana |
| K-07 | Wymiana to zamówienie typu „wymiana” powiązane ze sprawą, a jego pozycja wskazuje pozycję pierwotną | wymiana nie jest sprzedażą, ale zmniejsza stan, a reklamacja trafia do pierwotnej sprzedaży (INT-05) |
| K-08 | Paczka łączy się z pozycjami przez encję „Pozycja w paczce” z ilością | pozycję można rozdzielić na paczki, a sprzedaż liczę z pozycji (FR-20) |
| K-09 | Migawka należy do dostarczonego pliku | odróżniam brak danych od błędu (FR-19) |
| K-10 | Korekta sprzedaży jest oddzielona od sprzedaży pierwotnej | sprzedaż trafia do okresu płatności, korekta do okresu zatwierdzenia (FR-08) |
| K-11 | Sprawa dotyczy jednego zamówienia, zamówienie może mieć wiele spraw | klient składa zgłoszenie do konkretnego zamówienia (INT-05) |
| K-12 | Sztuka jest opcjonalna dla pozycji sprawy | nie każdy towar ma numer seryjny (FR-27) |
| K-13 | Klient jest opcjonalny dla zamówienia, a segment klienta zmienia się w czasie | gość bez identyfikatora jest nieustalony (FR-15); segment jako SCD2 (ADR-004) |
| K-14 | Dane osobowe klienta zostają w strefie staging | model analityczny potrzebuje tylko identyfikatora i segmentu (NFR-04, ADR-006) |
| K-15 | Zgoda jest cechą sesji i zdarzenia, a nie osobną encją | do lejka i atrybucji biorę tylko dane ze zgodą (NFR-05) |
| K-16 | Region jest cechą paczki, a nie osobną encją | wystarczy do terminowości według regionu (FR-21) |
| K-17 | Plan nie schodzi do SKU, a kanał w planie jest opcjonalny | planu firmy nie dzielę na kanały (FR-07) |
| K-18 | Koszty kampanii przychodzą osobnym plikiem z platform reklamowych, tak jak plan | w 7 źródłach z diagramu C4 nie ma kosztów kampanii, więc dopisuję je do kontraktów w etapie 5 (FR-16, Should) |

## Pokrycie wymagań

| Wymaganie | Encje |
| --- | --- |
| FR-01 Sprzedaż netto i rabaty | Zamówienie, Pozycja zamówienia, Płatność |
| FR-02 Zamówienia i daty | Zamówienie, Płatność, Zmiana statusu zamówienia |
| FR-03 AOV | jak FR-01 i FR-02 |
| FR-04 Marża i koszt SKU | Wersja kosztu SKU, Składnik zestawu, Przyjęcie towaru |
| FR-05 Kanał i asortyment | Kanał, Kategoria, Marka, Produkt, Wariant (SKU), Alias SKU |
| FR-06 Porównania okresów | Dzień kalendarza, Kompletność źródła |
| FR-07 Plan | Plan sprzedaży |
| FR-08 Korekty | Korekta sprzedaży, Pozycja sprawy |
| FR-09 ABC i ranking | jak FR-01 i FR-04 |
| FR-10 Wycofany asortyment | Produkt, Wariant (SKU) z cechą aktywności |
| FR-11 Lejek | Sesja, Zdarzenie na stronie |
| FR-12 Konwersja | Sesja, Zamówienie |
| FR-13 Urządzenia i źródła | Sesja, Kampania |
| FR-14 Atrybucja | relacja Sesja – Zamówienie |
| FR-15 Nowi klienci | Klient, Identyfikator klienta w kanale |
| FR-16, FR-17 Koszty, CAC, ROAS | Kampania, Koszt kampanii |
| FR-18 Lejek karty produktu | relacja Zdarzenie na stronie – SKU |
| FR-19 Migawka | Migawka zapasu, Dostarczony plik stanów, Magazyn |
| FR-20 Paczki | Paczka, Pozycja w paczce, Przewoźnik |
| FR-21 Terminowość | Paczka, Dzień kalendarza |
| FR-22, FR-23 Rotacja i braki | Migawka zapasu, Wersja kosztu SKU |
| FR-24 Zapasy zalegające | Przyjęcie towaru, Kategoria (próg) |
| FR-25 Klasyfikacja spraw | Sprawa RMA, Pozycja sprawy, Przyczyna |
| FR-26, FR-27 Wskaźniki zwrotów i reklamacji | Pozycja sprawy, Sztuka, Pozycja zamówienia |
| FR-28 Kompletność okien | Kompletność źródła |
| FR-29 Rentowność | Pozycja zamówienia (prowizja), Paczka (koszt), Pozycja w paczce |
| FR-OBS-07 Sprawy zalegające | Zmiana statusu sprawy |
| R-09 Porzucone koszyki | Koszyk |
| R-12 Promocje | Promocja |
| R-13 RLS | Uprawnienie do kategorii |
| NFR-02, NFR-03, NFR-11 | Przebieg ładowania, Odrzucony rekord |
| NFR-08 Historia kosztów i cen | Wersja kosztu SKU, Wersja ceny SKU, Klient (segment w czasie) |

Wszystkie 26 encji z etapu 1 są w modelu. Dwie zmieniły postać: parametry kategorii są teraz cechą kategorii (K-03), a region cechą paczki (K-16).

Wymagania wobec modelu z PDF (rozdziały 5–6) domknę w etapie 4. Kandydaci na fakty to pozycja zamówienia, zdarzenie na stronie i migawka zapasu, a obok nich pozycja sprawy, paczka i plan. Kandydaci na wymiary to kalendarz, produkt z SKU, klient, kanał, magazyn, przewoźnik i kampania. SCD2 obejmie koszt i cenę SKU oraz segment klienta.

## Pytania do recenzji

1. Czy liczebności relacji pasują do danych projektu? Najbardziej zależy mi na relacjach sprawa – zamówienie i paczka – pozycja.
2. Czy generatory GB-10, GB-11 i GB-12 dostarczą każdą encję z podanego źródła?
3. Czy raporty nie potrzebują czegoś, czego nie ma w etapie 1?

Kolejny etap to sprawdzenie diagramów C4, lineage oraz ADR-002–ADR-006 względem etapów 1 i 2.
