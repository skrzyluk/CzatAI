---
name: CzatAI
description: Lokalny czat z modelami o otwartych wagach – papier zabezpieczony, farba zabezpieczająca i ikona twórcy modelu z dowodem weryfikacji.
colors:
  papier: "#EDF1EC"
  papier-arkusz: "#F8FAF7"
  papier-pole: "#FBFCFA"
  papier-podklad: "#E1E7E0"
  papier-linia: "#D8DED6"
  papier-krawedz: "#D2D9D0"
  papier-krawedz-mocna: "#B7C1B5"
  papier-krawedz-pola: "#97A395"
  atrament-tekst: "#18201C"
  atrament-mocny: "#0E1411"
  atrament-tekst-2: "#36423C"
  atrament-tekst-3: "#52605A"
  noc: "#121614"
  noc-arkusz: "#1A1F1C"
  noc-pole: "#1E2420"
  noc-podklad: "#242B27"
  noc-linia: "#262E2A"
  noc-krawedz: "#2B332F"
  noc-krawedz-mocna: "#3A4540"
  noc-krawedz-pola: "#4D5953"
  noc-tekst: "#E6EBE7"
  noc-mocny: "#F4F7F5"
  noc-tekst-2: "#C6CFCA"
  noc-tekst-3: "#9AA6A0"
  akcent-niebieski-jasny: "#1F6FB2"
  akcent-niebieski-ciemny: "#6CB4EE"
  akcent-zielony-jasny: "#1E7A47"
  akcent-zielony-ciemny: "#63CB91"
  akcent-szary-jasny: "#4F5967"
  akcent-szary-ciemny: "#A9B2BC"
  akcent-czerwony-jasny: "#A3214A"
  akcent-czerwony-ciemny: "#F07C95"
  farba-niebieski: "#142A45"
  farba-zielony: "#13332B"
  farba-szary: "#23272B"
  farba-czerwony: "#3A1620"
  zloto-ciemny: "#C9A55A"
  zloto-jasny: "#85631A"
  zloto-farba: "#D4B26A"
  farba-tekst-niebieski: "#E8EEF6"
  farba-aktywna-niebieski: "#24466E"
  stan-ok-jasny: "#1A6838"
  stan-ok-tlo-jasny: "#DDF0E3"
  stan-uwaga-jasny: "#6B4800"
  stan-uwaga-tlo-jasny: "#F7EDD0"
  stan-zle-jasny: "#982227"
  stan-zle-tlo-jasny: "#FAE2E2"
  blad-jasny: "#A3262C"
  blad-ciemny: "#F5A9A6"
  niebezpieczny: "#C4343A"
typography:
  display:
    fontFamily: "Spectral, Georgia, 'Times New Roman', serif"
    fontSize: "38px"
    fontWeight: 600
    lineHeight: 1.15
    letterSpacing: "-0.015em"
  headline:
    fontFamily: "Spectral, Georgia, 'Times New Roman', serif"
    fontSize: "28px"
    fontWeight: 600
    lineHeight: 1.2
    letterSpacing: "-0.01em"
  title:
    fontFamily: "Spectral, Georgia, 'Times New Roman', serif"
    fontSize: "19px"
    fontWeight: 600
    lineHeight: 1.25
    letterSpacing: "-0.005em"
  body-druk:
    fontFamily: "Spectral, Georgia, 'Times New Roman', serif"
    fontSize: "18px"
    fontWeight: 400
    lineHeight: 1.72
  body:
    fontFamily: "'Libre Franklin', 'Segoe UI Variable Text', 'Segoe UI', system-ui, sans-serif"
    fontSize: "15px"
    fontWeight: 400
    lineHeight: 1.55
    fontFeature: "\"kern\""
  label:
    fontFamily: "'Libre Franklin', 'Segoe UI Variable Text', 'Segoe UI', system-ui, sans-serif"
    fontSize: "11px"
    fontWeight: 700
    letterSpacing: "0.12em"
  dane:
    fontFamily: "'Libre Franklin', 'Segoe UI Variable Text', 'Segoe UI', system-ui, sans-serif"
    fontSize: "13px"
    fontWeight: 500
    fontFeature: "\"tnum\""
  kod:
    fontFamily: "'Cascadia Code', Consolas, monospace"
    fontSize: "13.5px"
    lineHeight: 1.6
rounded:
  stempel: "4px"
  promien: "6px"
  wklad: "8px"
  okno: "12px"
  pieczec: "50%"
  pigulka: "999px"
spacing:
  xs: "8px"
  sm: "12px"
  md: "16px"
  lg: "24px"
  xl: "32px"
  kolumna: "1100px"
  panel-boczny: "264px"
  panel-parametrow: "340px"
components:
  button-primary:
    backgroundColor: "{colors.akcent-niebieski-jasny}"
    textColor: "{colors.papier-pole}"
    rounded: "{rounded.promien}"
    padding: "0 14px"
    height: "36px"
  button-default:
    backgroundColor: "{colors.papier-pole}"
    textColor: "{colors.atrament-tekst}"
    rounded: "{rounded.promien}"
    padding: "0 14px"
    height: "36px"
  button-ghost:
    textColor: "{colors.atrament-tekst-2}"
    rounded: "{rounded.promien}"
    padding: "0 14px"
    height: "36px"
  button-send:
    backgroundColor: "{colors.akcent-niebieski-jasny}"
    textColor: "{colors.papier-pole}"
    rounded: "{rounded.pieczec}"
    size: "38px"
  input:
    backgroundColor: "{colors.papier-pole}"
    textColor: "{colors.atrament-tekst}"
    rounded: "{rounded.promien}"
    padding: "0 10px"
    height: "36px"
  composer:
    backgroundColor: "{colors.papier-arkusz}"
    textColor: "{colors.atrament-tekst}"
    rounded: "{rounded.okno}"
    padding: "12px 12px 10px 16px"
  badge-stamp:
    backgroundColor: "{colors.papier-podklad}"
    textColor: "{colors.atrament-tekst-2}"
    rounded: "{rounded.stempel}"
    padding: "0 7px"
    height: "22px"
  badge-ok:
    backgroundColor: "{colors.stan-ok-tlo-jasny}"
    textColor: "{colors.stan-ok-jasny}"
    rounded: "{rounded.stempel}"
    height: "22px"
  badge-uwaga:
    backgroundColor: "{colors.stan-uwaga-tlo-jasny}"
    textColor: "{colors.stan-uwaga-jasny}"
    rounded: "{rounded.stempel}"
    height: "22px"
  badge-zle:
    backgroundColor: "{colors.stan-zle-tlo-jasny}"
    textColor: "{colors.stan-zle-jasny}"
    rounded: "{rounded.stempel}"
    height: "22px"
  nav-item:
    textColor: "{colors.farba-tekst-niebieski}"
    rounded: "{rounded.promien}"
    padding: "0 10px"
    height: "40px"
  nav-item-active:
    backgroundColor: "{colors.farba-aktywna-niebieski}"
    textColor: "{colors.farba-tekst-niebieski}"
    rounded: "{rounded.promien}"
    height: "40px"
  sidebar:
    backgroundColor: "{colors.farba-niebieski}"
    textColor: "{colors.farba-tekst-niebieski}"
    width: "264px"
    padding: "18px 14px 14px"
---

# Design System: CzatAI

## Overview

**Creative North Star: "Papiery wartościowe"**

CzatAI wygląda jak dokument z zabezpieczeniami: paszport, papier wartościowy, druk sprawdzony pod lupą. Prywatność i weryfikacja są widoczne. Model, który rozmawia, jest podpisany jak właściciel dokumentu (nazwa szeryfem), obok stoi ikona twórcy modelu w pierścieniu stanu, a w wierszu stanu jest dowód: format, silnik i „zweryfikowano SHA-256 <data>”. Świat odrzuca domyślny klon czatu z chmury, czyli szary panel, kolumnę na środku i brak informacji o pochodzeniu modelu.

Materiałem jest papier. W motywie jasnym to blady, chłodny papier szałwiowy, celowo nie kremowy. W ciemnym to nocny atrament z zielonkawym odcieniem. Panel boczny jest zawsze ciemny, w „farbie zabezpieczającej”, której odcień wynika z akcentu wybranego przez użytkownika. W rogu panelu leży złota rozeta giloszowa, a złote ozdobniki (jak złocenie na paszporcie) obramowują dokument. Gęstość jest operacyjna. Rozmowa dostaje kolumnę do 1100 px i szeryfowy krój do czytania, a stan modelu, pomiary i parametry mieszczą się zwięźle wokół niej jako dane z etykietą.

Sekcje i listy rozdziela się drukiem, a nie pudełkami. Cienkie linie, podwójna linia drukarska (3px double) nad sekcjami Ustawień i tabelami Modeli oraz plakietki w formie stempli zastępują karty. Akcent jest na działaniach, linkach, fokusie, pierścieniu stanu i postępie. Nigdy nie jest tłem powierzchni.

**Key Characteristics:**
- Chłodny papier szałwiowy (jasny) albo nocny atrament (ciemny); panel boczny zawsze w ciemnej farbie zabezpieczającej, której odcień wynika z akcentu.
- Spectral w nagłówkach, nazwach modeli i odpowiedziach modelu, Libre Franklin w interfejsie; oba kroje są hostowane lokalnie.
- Ikona twórcy modelu w pierścieniu stanu, z tekstowym dowodem weryfikacji.
- Linie zamiast kart: 1px między elementami, podwójna 3px na początku sekcji.
- Cztery akcenty (szary, zielony, niebieski, czerwony karminowy) wybierane przez użytkownika, każdy z osobną wartością dla każdego motywu (WCAG AA).
- Ruch tylko jako informacja o stanie; przy „ogranicz ruch” każdy ruch ma statyczny odpowiednik.

## Colors

Paleta to dwa papiery (dzienny i nocny), jedna farba zabezpieczająca w odcieniu akcentu i jeden akcent na działania. Kolory stanów są stonowane i występują tylko tam, gdzie oznaczają stan.

### Primary
- **Akcent działania** (cztery warianty, wartości we frontmatterze `akcent-*-jasny` / `akcent-*-ciemny`): przycisk główny, okrągły przycisk wysyłania, linki, obrys fokusu (`--akcent-hover`), kursor pisania, pierścień stanu przy ikonie modelu (gotowy, ładuje, generuje), wypełnienie mierników i pasków postępu, lewa linia wypowiedzi użytkownika, podkreślenie aktywnej zakładki. W jasnym motywie akcent jest ciemny i ma biały tekst (`--na-akcencie`), w ciemnym jest jasny i ma tekst w kolorze atramentu. Każdy akcent ma też `--akcent-tlo` (wybrany segment, włączony przełącznik, baner informacyjny, plakietka „polski”) oraz `--akcent-krawedz`. Domyślny jest niebieski.

### Secondary
- **Farba zabezpieczająca** (`farba-niebieski`, `farba-zielony`, `farba-szary`, `farba-czerwony`): tło panelu bocznego w obu motywach. To głęboki odcień akcentu (granat, butelkowa zieleń, grafit, bordo). Ma własną rodzinę tokenów: `--farba-hover`, `--farba-aktywna` (bieżąca rozmowa i bieżący widok), `--farba-tekst`, `--farba-tekst-2` (podpowiedzi w polach), `--farba-linia`, `--farba-pole` (wyszukiwarka rozmów). Na farbie stoją tylko jej tokeny, nigdy tokeny papieru.

### Neutral
- **Papier szałwiowy** (`papier`): tło aplikacji w jasnym motywie. Chłodna szałwia, nie krem.
- **Arkusz** (`papier-arkusz`): powierzchnie leżące na papierze, czyli pole wiadomości, panel parametrów i okna dialogowe.
- **Pole** (`papier-pole`): wnętrze przycisków domyślnych, pól tekstowych i list wyboru.
- **Podkład** (`papier-podklad`): neutralne stemple, kod w tekście, nagłówek bloku kodu, wartość suwaka.
- **Linie** (`papier-linia`, `papier-krawedz`, `papier-krawedz-mocna`, `papier-krawedz-pola`): od najsłabszej do najmocniejszej. Kolejno: separatory nagłówków, obramowania wkładów, obrysy kontrolek i podwójna linia sekcji, obrys pola wyszukiwania.
- **Atrament** (`atrament-mocny`, `atrament-tekst`, `atrament-tekst-2`, `atrament-tekst-3`): nagłówki i nazwy modeli, tekst podstawowy, tekst drugorzędny, etykiety i metadane. `atrament-tekst-3` to najjaśniejszy tekst, który wolno postawić na papierze.
- **Nocny atrament** (`noc`, `noc-arkusz`, `noc-pole`, `noc-podklad`, `noc-linia`, `noc-krawedz*`, `noc-tekst*`): te same role w motywie ciemnym, z tym samym zielonkawym odcieniem.
- **Stany** (`stan-ok-*`, `stan-uwaga-*`, `stan-zle-*`, `blad-*`, `niebezpieczny`): plakietki dopasowania i bezpieczeństwa, banery błędów, przyciski odinstalowania i usuwania. Każdy kolor stanu ma wartość jasną i ciemną w `style.css`.

### Named Rules
**Zasada farby z akcentu.** Odcień panelu bocznego zawsze wynika z wybranego akcentu. Nowy akcent wymaga kompletu `--akcent*` dla obu motywów i kompletu `--farba*`.

**Zasada akcentu na działaniu.** Akcent zaznacza to, co można zrobić, co ma fokus i jaki jest stan. Nie wypełnia powierzchni, nagłówków ani dekoracji.

**Zasada złota.** Złoto (`--zloto`: `#C9A55A` na ciemnym papierze, `#85631A` na jasnym; `--zloto-farba`: `#D4B26A` na farbie) jest stałe dla wszystkich akcentów i służy wyłącznie ozdobnikom: rozeta w rogu panelu, podwójny włos wzdłuż krawędzi panelu, pierścień znaku logo, nagłówki grup dat i linia nad menu, podwójna linia z rombem pod nagłówkiem czatu, zewnętrzny pierścień awatara modelu. Nigdy nie oznacza działania, fokusu ani stanu.

**Zasada kontrastu w każdym akcencie.** Każda para akcentu i tła spełnia WCAG AA w obu motywach, także gdy akcent jest kolorem linku. Dlatego akcenty w jasnym motywie są przyciemnione (np. czerwony `#A3214A`). Czerwony jest karminowo-malinowy (odcień ok. 340°), żeby nie mylił się z kolorem błędu `#A3262C`.

## Typography

**Display Font:** Spectral (z Georgia, Times New Roman)
**Body Font:** Libre Franklin (z Segoe UI Variable Text, Segoe UI, system-ui)
**Label/Mono Font:** Cascadia Code (z Consolas) dla kodu i maski tokenu

**Character:** Spectral to głos dokumentu: tytuły, nazwy modeli i to, co pisze model, składane jak tekst do czytania. Libre Franklin to głos urzędnika w okienku: etykiety, przyciski, dane i formularze. Oba kroje są hostowane lokalnie (`static/fonts/fonty.css`, podzbiory latin i latin-ext).

### Hierarchy
- **Display** (Spectral 600, 38px, 1.15, -0.015em): powitanie w pustej rozmowie. Przy szerokości do 600px ma 30px.
- **Headline** (Spectral 600, 28px, 1.2): tytuły widoków Modele i Ustawienia. Tytuły okien mają 23px, tytuły małych okien 21px.
- **Title** (Spectral 600, 19–20px): nazwa modelu w nagłówku czatu (19px, do dwóch wierszy, 17px przy szerokości do 600px), sekcje Ustawień (20px), nagłówki panelu parametrów (19px), nazwa modelu w tabeli (16px), sekcja okna (17px).
- **Body druk** (Spectral 400, 18px, 1.72, na całą szerokość kolumny rozmowy): odpowiedzi modelu (17px przy szerokości do 600px) i akapit powitania (19px). Nagłówki Markdown w odpowiedzi mają od 25 do 18px przy grubości 600, a cytat jest kursywą.
- **Body** (Libre Franklin 400, 15px, 1.55): interfejs. Pytanie użytkownika ma 16px/1.6, przyciski i pola 14px.
- **Dane** (Libre Franklin 500, 13px, cyfry tabelaryczne): wartości wskaźników (Szybkość, Kontekst, Karta, RAM), liczby w tabelach, metadane odpowiedzi (12px).
- **Label** (Libre Franklin 700 lub 600, 11px, 0.10–0.12em, wersaliki): etykieta nad wartością danych, nagłówki kolumn, grupy dat w historii, „Prompt systemowy”, etykieta „Ty”. To zawsze nazwa pola nad jego zawartością.

### Named Rules
**Zasada dwóch głosów.** Treść pisze Spectral, a obsługę interfejsu Libre Franklin. Szeryf nie trafia na przyciski ani etykiety, a bezszeryfowy nie trafia do odpowiedzi modelu.

**Zasada cyfr w kolumnie.** Wszystkie pomiary, rozmiary i liczniki używają `font-variant-numeric: tabular-nums`.

**Zasada etykiety pola.** Wersaliki ze światłem 0.1em służą wyłącznie do nazwania pola danych, kolumny albo grupy. Nie są ozdobnym nadtytułem nad nagłówkiem.

## Layout

Trzy pasy. Panel boczny ma 264px. Obszar główny ma nagłówek z ikoną modelu i jego danymi, kolumnę rozmowy wyśrodkowaną do 1100px (decyzja użytkownika 2026-11-02, wcześniej 760px) (prompt systemowy, wiadomości i pole wiadomości są w tej samej kolumnie) oraz opcjonalny panel parametrów 340px z lewą linią. Widoki Modele i Ustawienia mają marginesy 32px (16px przy szerokości do 900px). Ustawienia mają szerokość do 920px.

Rytm odstępów: 8 / 12 / 16 / 24 / 32px, a między wiadomościami 30px. Karta własnej postaci (D69) ma nazwę rodzaju jako tytuł karty i przycisk „Usuń” (`btn-odinstaluj`) po prawej stronie tytułu; wbudowane rodzaje go nie mają. Przycisk „Pliki rozmowy” (ikona folderu, D73) stoi w nagłówku czatu przed dziennikiem internetu; gdy model korzysta z plików, ma kropkę w kolorze akcentu. Otwiera panel w miejscu panelu parametrów (panele wykluczają się): ścieżka folderu z „Wybierz…”, przełącznik „Korzystaj z plików w tej rozmowie”, lista plików ze stanem („przeczytany · 3 str.”, nieczytane w kolorze ostrzeżenia), „Odśwież” i „Otwórz w Eksploratorze”. Studio (D87, makieta A): pozycja „Studio” w menu między Modele a Ustawienia. Lewa kolumna 280–340 px: Model, Opis, Opis negatywny, obraz wejściowy z suwakiem „Siła zmiany” (gdy wybrany), siatka 2 kolumn (Rozmiar na całą szerokość, Kroki, CFG, Obrazów, Ziarno), przycisk Generuj i linia stanu karty. Prawa część: „Galeria” – kwadratowe miniatury (minimum 160 px), pierwszy kafelek w trakcie generowania z podglądem, „Krok n z m”, paskiem postępu i Anuluj. Klik miniatury: okno z obrazem, parametrami i przyciskami Usuń | Zapisz, Użyj jako wejście, Powtórz z innym ziarnem. Poniżej 900 px jedna kolumna. LoRA w Studio (D89): pod „Model” sekcja „LoRA” – wiersz na zgodną LoRA: pole wyboru, nazwa, × (odinstaluj); po zaznaczeniu suwak „siła” 0–1,5 z wartością i linia „słowo: …” z przyciskiem „Dodaj do opisu”; najwyżej 3 zaznaczone (reszta pól wyłączona); przycisk „+ Dodaj LoRA” otwiera okno z wyszukiwarką (wiersz: nazwa, autor · pobrania · słowo, licencja, Strona, Zainstaluj). Studio → Dźwięk (D90): w nagłówku Studio segmenty „Obraz | Dźwięk”. Dźwięk: lewa kolumna – Model, Styl i opis, Tekst piosenki (tylko model z wokalem; puste – instrumentalny), Długość (10 s – 2 min), Ziarno, Generuj, linia stanu z urządzeniem (karta / procesor) i szacowanym czasem; prawa – „Utwory”: karta na utwór (opis, linia meta, odtwarzacz, Zapisz, Powtórz z innym ziarnem, Usuń), na górze kafelek w trakcie z czasem „x z ok. y” i paskiem z szacunku, Anuluj. Plakietka dopasowania „Na procesorze – wolniej” (p-uwaga). Więcej modeli muzyki (D96): wynik wyszukiwarki z modelem z katalogu ma plakietkę „niesprawdzone” (p-uwaga) i przycisk „Zainstaluj” zamiast „jeszcze nieobsługiwane”; gdy oryginał ma kilka wariantów, okno instalacji ma listę „Wariant” (nazwa · rozmiar · karta/procesor) i opis wybranego pod spodem. W Studio → Dźwięk model niesprawdzony ma dopisek „(niesprawdzony)” na liście, a linia stanu „model niesprawdzony, czas poznasz po pierwszym utworze”; przy MiniMax dopisek pola tekstu „(wymagany)”. Civitai (D93): w „Źródło” trzeci segment „Civitai” (wyłączony z podpowiedzią poza zadaniem Grafika); pod wierszami źródła przypis `opis-civitai`. Wiersz wyników z Civitai: miniatura 56×56 (`miniatura-modelu`: object-fit cover, promień i ramka `--linia`, tło `--karta`, bez rozmycia) z lewej strony nazwy, plakietka „Civitai” (p-neutralna), ewentualnie „wymaga logowania” (p-uwaga); zamiast „Więcej” link „Strona ↗” (`btn btn-male`). Filtry bez znaczenia dla Civitai wyszarzone jak filtry czatu, podpowiedź „Nie dotyczy Civitai”. Okno instalacji modelu albo LoRA z Civitai: nad tabelą wiersz `wybor-wersji` z listami „Wersja” (najnowsza z dopiskiem „(najnowsza)” i datą) i „Plik” (nazwa i rozmiar); „Do pobrania” pod tabelą, przeliczane po zmianie. Okno „Dodaj LoRA”: nad wyszukiwarką segmenty „Źródło: Hugging Face | Civitai”, wynik z Civitai z miniaturą 56 px przed opisem. Ustawienia: karta „Klucz API Civitai (opcjonalny)” pod tokenem HF, w tym samym układzie (maska, Sprawdź, Usuń, pole „Nowy klucz”, Zapisz, przypis). Obraz i muzyka w rozmowie (D92): karta zgody w stylu kart zgody (D74) – tytuł „Utworzyć obraz?” / „Utworzyć utwór?”, pole „Opis (możesz poprawić)” albo „Styl i opis”, przy modelu z wokalem „Tekst piosenki (puste – instrumentalny)”, lista „Długość”, linia „Model: … · karta graficzna / procesor · ok. x s” (czas przeliczany po zmianie długości), „Odrzuć” i „Utwórz” (główny, z fokusem). Wynik pod treścią odpowiedzi: obraz do szerokości dymka albo odtwarzacz, pod spodem podpis 12px „model · Otwórz w Studio” (link w kolorze akcentu); w trakcie wiersz „Tworzę obraz… krok n z m” / „Tworzę utwór… x z ok. y” z małym paskiem postępu. Ustawienia → Grafika (Studio): stan silnika z „Odinstaluj” (D88). Modele graficzne w Modele → Zainstalowane w tej samej tabeli co modele czatu: plakietki „Grafika” i rodziny, przyciski „Studio” i „Odinstaluj” (D88). Podpowiedzi (D88): dymek tylko po najechaniu na znak „?” i znika od razu; znak podświetla się akcentem tylko pod wskaźnikiem. Filtry wyszukiwarki bez znaczenia dla zadania (kontekst, „ukryj bazowe”, rodzina przy zadaniu bez rodzin): widoczne z przezroczystością 50%, kursor not-allowed, podpowiedź „dotyczy tylko czatu”. Wyszukiwarka modeli (D85): pod „Źródło” wiersz „Zadanie” z segmentami Czat / Grafika / Mowa / Muzyka i dźwięki / Wideo (zaznaczony segment: tło akcentu, pogrubienie). Przy zadaniach innych niż czat filtry czatu są ukryte, ModelScope wyłączony, a nad wynikami może być sekcja „Polecane dla tego komputera”: lista kart z nazwą, opisem pomiaru, plakietką dopasowania i przyciskiem przejścia do ustawień. Głos (D84): sekcja „Dyktowanie” ma wiersz „Model rozpoznawania – Parakeet TDT 0.6B v3 (0,9 GB)” ze stanem i Zainstaluj/Odinstaluj, wiersz „Gdzie liczy” (tekst o karcie zintegrowanej albo procesorze) i „Język”; bez wyboru modelu Whisper i urządzenia. Okno aplikacji (D83): Ustawienia → Wygląd, ostatni wiersz – przełącznik „Otwieraj w przeglądarce zamiast w oknie CzatAI”. Sortowanie tabel (D82): nagłówki „Param.” i „Rozmiar” to przyciski bez ramki w stylu nagłówka; strzałka ↓/↑ za tekstem przy aktywnej kolumnie, blade ↕ po najechaniu. Inicjatywa postaci (D81): ukryta notatka o ciszy to w rozmowie linia „5 minut ciszy” w stylu granicy streszczenia, a odpowiedź postaci ma w linii statystyk dopisek „· sam zagadał”. Porównanie modeli (D77): „Porównaj z…” (`btn-g btn-male`, ikona dwóch strzałek) obok „Ponów” rozwija listę modeli w oknie o tle `--okno` z cieniem; porównanie to dwie kolumny-karty (`--karta`, ramka `--krawedz`) z nazwą modelu (13px, półgruba), treścią, statystykami (12px, `--tekst-3`) i „Wybieram tę” w prawym dolnym rogu; poniżej 760px kolumny jedna pod drugą. Nagrania (D94, makieta zaakceptowana): w pasku pola między spinaczem a mikrofonem przycisk ◉ „Nagraj wiadomość głosową” (`btn-g ib`, okrąg z wypełnionym środkiem), widoczny tylko przy modelu, który słyszy dźwięk; w trakcie nagrywania wciśnięty w kolorze `--niebezpieczny` jak mikrofon, a w pasku nagrywania „Nagrywam wiadomość… 0:12 / 5:00 – kliknij ◉, żeby zakończyć (Esc odrzuca)” ze wskaźnikiem poziomu. Spinacz przy takim modelu: „Dodaj obraz lub nagranie” (albo „Dodaj nagranie”). Kafelek nagrania nad polem obok miniatur obrazów: wysokość 64 px, okrągły przycisk ▶/❚❚ (odsłuch), „♪ nazwa 0:54” (13px, `--tekst-2`), „×” jak przy obrazach; przy przeciąganiu „Upuść plik”. W dymku nad tekstem wiersz „♪ nazwa 0:54” i natywny odtwarzacz (do 320 px). Plakietka „dźwięk” (`p-neutralna`) przy modelu w Modele obok „obrazy”. Obrazy (D76): spinacz (`btn-g ib`) w pasku pola przed mikrofonem, wyłączony z podpowiedzią, gdy model nie widzi obrazów; miniatury 64 px nad tekstem w polu z okrągłym „×”; przeciąganie – przerywana ramka w kolorze akcentu i „Upuść obraz”; w dymku miniatury do 160 px nad tekstem (kursor powiększenia), podgląd w oknie z „×”; plakietka „obrazy” (`p-neutralna`) przy modelu; w „Więcej” pole „Obsługa obrazów – projektor … (+0,9 GB)” pod wyborem kwantyzacji i przycisk „Dodaj obsługę obrazów” dla zainstalowanych. Aktualizacje modeli (D75): w podsumowaniu nad tabelą zainstalowanych „Aktualizacje: sprawdzono dziś 09:12”; w wierszu plakietka „aktualizacja” (`p-uwaga`, strzałka w górę), pod nazwą linie `opis-aktualizacji` (12,5px, `--tekst-2`) z opisem zmian i „Nowsza wersja u autora: … ›” (przycisk-link w kolorze akcentu), w akcjach „Aktualizuj” przed „Więcej”. Karta zgody na zapis (D74) ma styl karty „Model chce wysłać dane”: tytuł „Model chce zapisać plik”, pole nazwy (czcionka kodu), folder, treść w ramce do 12 linii z przewijaniem, „Odrzuć” i „Zapisz”; przy istniejącym pliku czerwona ramka, ostrzeżenie i „Zastąp plik” (`btn-niebezpieczny`), a błąd nazwy pod polem. Kroki plików stoją na liście kroków nad odpowiedzią z ikoną kartki i nie są klikalne. Pod odpowiedzią z fragmentami jest szara linia „Źródła: umowa.pdf s. 2, 5 · notatki.md”, a w rzędzie akcji „Zapisz w folderze”. Pod wiadomością użytkownika są dwa przyciski: „Edytuj” i „Zapamiętaj” (D72, ikona zakładki); „Zapamiętaj” otwiera okno potwierdzenia z polem do skrócenia faktu. Przełącznik wariantów (D68) „‹ 2/3 ›” stoi w wierszu akcji odpowiedzi (D78: każdej z wariantami, nie tylko ostatniej) i – dla wersji po edycji – w wierszu akcji wiadomości użytkownika za „Zapamiętaj”: dwa małe przyciski i licznik 13px `--tekst-3` z cyframi tabelarycznymi. Granica streszczenia (D66) to cienka linia `--linia` po obu stronach tekstu 13px `--tekst-3` z małym przyciskiem „Pokaż”. Nagłówek czatu to siatka z obszarami: ikona, nazwa, kwantyzacja, ładowanie, parametry; w drugim wierszu stan i dane.

Zachowanie responsywne:
- **≤1320px:** nagłówek zostaje w dwóch wierszach: kwantyzacja przechodzi do sekcji „Model” w panelu parametrów, wybór rodzaju rozmowy zwęża się do 150px, stan ucina się po 2 liniach (pełny w dymku), mierniki się chowają, wartości liczbowe zostają.
- **≤1100px:** panel parametrów staje się nakładką przy prawej krawędzi z cieniem `--cien`.
- **≤900px:** panel boczny staje się wysuwanym menu (min(300px, 86vw), tło `--tlo-okna`) otwieranym przyciskiem w nagłówku. Marginesy maleją do 16px.
- **≤600px:** wybór kwantyzacji, „Załaduj” i dane modelu przenoszą się do panelu parametrów. Nagłówek zostawia menu, ikonę modelu (38px), nazwę i stan. Panel parametrów zajmuje pełną szerokość, pytanie użytkownika traci wcięcie.
- **Kontener tabeli** (container query): tabela zainstalowanych modeli poniżej 1150px i tabela wyników poniżej 900px zamieniają się w listę wierszy. Każda wartość dostaje etykietę z `data-etykieta`, akcje są zawsze widoczne i nie ma przewijania w bok.
- **Wskaźnik dotykowy:** cele mają co najmniej 44px (małe przyciski 40px), a akcje rozmów w historii są widoczne bez najeżdżania.

## Elevation & Depth

System jest płaski. Głębię tworzą linie i ton papieru (tło, arkusz, pole, podkład), a nie cienie. Cień pojawia się tylko na warstwach, które unoszą się nad dokumentem: okna dialogowe, dymki podpowiedzi, wysunięte menu, panel parametrów jako nakładka i karta postępu instalacji. Pole wiadomości ma ledwie widoczny cień, który przy fokusie zamienia się w obwódkę 3px w `--akcent-tlo`.

### Shadow Vocabulary
- **Cień warstwy** (`--cien`, jasny: `0 18px 44px rgba(24,40,32,.16), 0 2px 6px rgba(24,40,32,.08)`; ciemny: `0 18px 48px rgba(0,0,0,.45), 0 2px 8px rgba(0,0,0,.3)`): okna, podpowiedzi, wysunięty panel boczny, nakładka parametrów.
- **Oddech pola** (`box-shadow: 0 2px 10px rgba(0,0,0,.06)`): tylko pole wiadomości.
- **Obwódka fokusu pola** (`box-shadow: 0 0 0 3px var(--akcent-tlo)`): pole wiadomości, wyszukiwarka modeli, pola panelu parametrów.
- **Obwódka stempla** (`box-shadow: inset 0 0 0 1px color-mix(in srgb, currentColor 22%, transparent)`): każda plakietka.

### Named Rules
**Zasada płaskiego druku.** W spoczynku powierzchnie leżą na papierze płasko. Cień oznacza warstwę nad dokumentem, a nie ważność.

## Shapes

Kształty są małe i rzeczowe. Kontrolki mają promień 6px (`--promien`), stemple i kod w tekście 4px, wkłady w oknach i bloki kodu 8px, a pole wiadomości i okna 12px. Okrąg jest zarezerwowany dla rodziny pieczęci: rozety, znaku logo (rozeta z bezszeryfowymi literami „AI”, 40px, czyli ikona aplikacji `static/ikona.svg` w kolorach farby), ikony modelu w pierścieniu stanu, awatara modelu w podwójnym pierścieniu, okrągłych przycisków wysyłania i mikrofonu oraz ikony w małych oknach. Wybór akcentu to pigułki (999px) z próbką koloru. Linie mają zwykle 1px. Podwójna 3px otwiera sekcję, a 2px w akcencie oznacza aktywną zakładkę.

## Components

### Buttons
Rzeczowe i ciche. Akcent dostaje tylko jedno działanie główne w danym miejscu.
- **Shape:** promień 6px, wysokość 36px (małe 30px, duże 44px, w oknach 40px), Libre Franklin 500 14px.
- **Primary:** tło i obrys w akcencie, tekst `--na-akcencie`, grubość 600. Hover przechodzi do `--akcent-hover`.
- **Default:** tło pola, obrys `--krawedz-mocna`, hover `--pole-hover`.
- **Ghost:** przezroczysty, tekst `--tekst-25`, hover `--hover`. Tak wyglądają akcje pod odpowiedzią (Ponów, Kopiuj, Przeczytaj) i ikony w nagłówkach.
- **Hover / Focus:** przejścia kolorów 0.15s ease-out. Fokus to obrys 2px `--akcent-hover` z odstępem 2px, a na farbie obrys `--farba-tekst`.
- **Niebezpieczne:** „Odinstaluj” to stonowana czerwień na różowym tle, potwierdzenie usunięcia to pełne `niebezpieczny` z białym tekstem.
- **Na farbie:** „Nowa rozmowa” jest obrysowana kolorem `--farba-tekst` (45%) na przezroczystym tle i ma wysokość 40px.

### Chips
Plakietki są stemplami: prostokątne, 22px, promień 4px, 12px 600, obwódka w kolorze własnego tekstu.
- **Style:** domyślnie neutralne (podkład i `--tekst-2`): „bez odmów”, licencja wolna, „oficjalny”, format.
- **State:** kolor dostają tylko stany dopasowania i bezpieczeństwa (ok / uwaga / źle) oraz „polski”, który dostaje odcień akcentu (`--akcent-tlo`). Licencja z ograniczeniami to sam obrys bez tła.

### Cards / Containers
Treść w widokach nie leży na kartach.
- **Sekcje Ustawień:** podwójna linia 3px `--krawedz-mocna` u góry, odstęp 22px, tytuł szeryfem, bez tła i bez obrysu z boków.
- **Tabele Modeli:** podwójna linia 3px nad tabelą, nagłówki kolumn jako etykiety, wiersze oddzielone `--linia-slaba`, aktywny lub zainstalowany wiersz z tonem `--wiersz-aktywny` lub `--wiersz-zainst`.
- **Wkłady w oknach** (opis modelu, pochodzenie, analiza kodu): obrys `--krawedz`, promień 8px, tło `--wnetrze`. To jedyne zamknięte pudełka i leżą wewnątrz okna.
- **Okna dialogowe:** promień 12px, tło `--okno`, obrys `--krawedz-okna`, `--cien`, sekcje przedzielone liniami 1px.

### Inputs / Fields
- **Style:** tło pola, obrys 1px `--krawedz-mocna` (pole wyszukiwania `--krawedz-pola`), promień 6px, wysokość 36–42px, karetka w akcencie.
- **Focus:** obrys przechodzi w akcent i pojawia się obwódka 3px `--akcent-tlo`.
- **Pole wiadomości:** arkusz o promieniu 12px w kolumnie rozmowy. Tekst ma 16px, pod nim są skróty klawiszowe (12px, chowane przy szerokości do 900px) oraz okrągłe przyciski mikrofonu i wysyłania (38px). Podczas nagrywania mikrofon jest w pełnym `niebezpieczny`.
- **Segmenty i przełączniki:** wybór motywu to segmenty z linią 1px między nimi, a wybrany segment ma `--akcent-tlo` i grubość 600. Filtry to przełączniki, które po zaznaczeniu dostają `--akcent-tlo` i `--akcent-krawedz`.
- **Suwaki:** natywne z `accent-color` w akcencie, wartość w okienku z podkładu i cyframi tabelarycznymi.

### Navigation
- **Panel boczny:** logo, „Nowa rozmowa”, wyszukiwarka na `--farba-pole`, historia z grupami dat (etykiety 11px `--farba-tekst-2`), a na dole Czat / Modele / Ustawienia (40px, ikona 18px, 14px 500) oddzielone linią `--farba-linia`. Hover daje `--farba-hover`, a bieżący element `--farba-aktywna`. Akcje rozmowy (zmień nazwę, eksport, usuń) pojawiają się przy najechaniu lub fokusie.
- **Zakładki** (Modele): 42px, aktywna ma linię 2px w akcencie i grubość 600.
- **Wąskie okno:** panel boczny wysuwa się z lewej (0.25s, cubic-bezier(.2,.8,.2,1)), a pod nim leży przyciemnienie `--tlo-okna`.

### Wypowiedzi
- **Pytanie użytkownika:** wcięte o 46px (do szerokości 600px) i rozciągnięte na całą kolumnę. Lewa linia 1px w akcencie, nad tekstem etykieta „Ty”, tekst Libre Franklin 16px.
- **Odpowiedź modelu:** awatar w podwójnym pierścieniu (30px, obrys `--akcent-krawedz`), tekst Spectral 18px, pod nim akcje-duchy i metadane dowodu („Lokalnie · tokeny · czas · tok/s”). Bloki kodu mają nagłówek z językiem i „Kopiuj”, tło `--kod-tlo` i promień 8px.

### Ikona modelu w pierścieniu stanu
W nagłówku czatu, obok nazwy, stoi ikona załadowanego modelu: 46px (38px przy szerokości do 600px), okrągła, w pierścieniu stanu. Ikona to logo twórcy modelu bazowego z Hugging Face (łańcuch `base_model` do pierwotnego modelu, np. SpeakLeash dla Bielika w GGUF), pobierane raz przy instalacji i zapisywane obok metadanych (`dane/modele/<repo>.ikona.<png|jpg|gif|webp>`); SVG nie są przyjmowane. Bez logo jest monogram: dwie pierwsze litery nazwy modelu w `--zloto` na `--akcent-tlo`. Pierścień pokazuje stan modelu:
- **brak modelu:** pusty krąg, przerywany obrys `--krawedz-pola`;
- **gotowy:** pełny pierścień w akcencie; w wierszu stanu „gotowy · format · silnik · zweryfikowano SHA-256 <data>”;
- **ładuje:** pierścień `--akcent-krawedz`, po nim szybko (1,6s) krąży łuk w akcencie, ikona przygaszona, a pod nagłówkiem przesuwa się pasek 2px;
- **generuje:** jaśniejszy łuk (`--akcent-hover`) krąży wolno (4s);
- **błąd:** pierścień `--blad`, ikona przygaszona.
Przy „ogranicz ruch” łuk stoi. Paski postępu stają się statycznym kreskowanym paskiem, a kursor i kropka nagrywania przestają migać. Rozetę giloszową, jako wzór z gradientów radialnego i stożkowego, widać w prawym dolnym rogu panelu bocznego.

### Dane z etykietą
Wskaźniki Szybkość, Kontekst, Karta i RAM to etykieta 11px w wersalikach nad wartością 13px z cyframi tabelarycznymi. Karta i RAM mają miernik 64×4px w akcencie, a RAM ma miernik w szarym `--szary-miernik`. W oknie „Więcej” ten sam wzór tworzy siatkę `dt`/`dd` w trzech kolumnach (dwóch przy szerokości do 900px).

## Do's and Don'ts

### Do:
- **Do** stawiaj nowe sekcje widoków na podwójnej linii 3px `--krawedz-mocna` z tytułem Spectral 600 20px, a nie w pudełku.
- **Do** pokazuj stan modelu pierścieniem przy ikonie i dowodem w tekście (format, silnik, „zweryfikowano SHA-256 <data>”, tok/s). Każdy ruch pierścienia musi mieć statyczny odpowiednik przy „ogranicz ruch”.
- **Do** składaj tekst modelu krojem Spectral 18px/1.72 na całą szerokość kolumny rozmowy (do 1100px), a interfejs krojem Libre Franklin 14–15px.
- **Do** dodając akcent, definiuj `--akcent`, `--akcent-hover`, `--akcent-tlo`, `--akcent-krawedz` dla obu motywów, `--farba*` dla panelu oraz próbkę w Ustawieniach. Sprawdź kontrast AA.
- **Do** dawaj plakietkom formę stempla (4px, 22px, obwódka `currentColor` 22%) i neutralny kolor, chyba że plakietka oznacza stan albo „polski”.
- **Do** dawaj celom pod wskaźnikiem dotykowym co najmniej 44px.
- **Do** w wąskich kontenerach zamieniaj tabele na wiersze z etykietami zamiast przewijania w bok.

### Don't:
- **Don't** używaj kremowego, ciepłego papieru. Jasny motyw to chłodna szałwia (`#EDF1EC`).
- **Don't** wypełniaj akcentem powierzchni, tła sekcji ani nagłówków. Akcent jest na działaniach, fokusie, stanie i postępie.
- **Don't** dodawaj innych wzorów ani ornamentów poza rozetą giloszową, okrągłą rodziną pieczęci i złoceniem opisanym w zasadzie złota.
- **Don't** stawiaj tokenów papieru na farbie panelu bocznego ani tokenów farby na papierze.
- **Don't** pisz etykiet w wersalikach jako ozdobnych nadtytułów nad nagłówkami. Wersaliki nazywają tylko pola danych, kolumny i grupy.
- **Don't** kładź cienia na elementach leżących w dokumencie. `--cien` jest tylko dla warstw nad nim.
- **Don't** dodawaj do interfejsu ostrzeżeń o treści ani elementów sugerujących filtrowanie (PRODUCT.md, D6).
