# CzatAI – historia powstania i kolejne kroki rozwoju

Stan na: 2026-12-02 – projekt zakończony, punkt wejścia: [7. Zamknięcie projektu](#7-zamknięcie-projektu-2026-12-02) · Pozostałe dokumenty: [dokumentacja techniczna](DOKUMENTACJA_TECHNICZNA.md) · [analiza i rejestr decyzji](ANALIZA.md)

Ten dokument opisuje, jak powstawał projekt: sposób pracy, przebieg dzień po dniu, ustalenia z pomiarów i błędów, stan obecny oraz plan dalszego rozwoju. Źródła to zapisy sesji Claude Code dla tego projektu, materiały sesji Rady (`.claude/council/`, `.claude/prd/`; lokalne, poza repozytorium od 2026-12-03), dawny `PLAN.md` (pełny dziennik etapów jest w [dodatku](#dodatek-dziennik-etapów)) i historia git.

---

## 1. W skrócie

| Data | Co powstało |
|---|---|
| 2026-09-23 | Specyfikacja v0.1 (autor: skrzyluk): FastAPI + transformers, czysty JS, SQLite, interfejs po polsku, 4 etapy |
| 2026-10-19 | Analiza specyfikacji, decyzje D1–D16, plan, prototyp graficzny (8 ekranów). **Etap 0** (środowisko) i **etap 1** (czat strumieniowy) |
| 2026-10-20 | **Etap 2** (menedżer modeli), język polski, filtry i zabezpieczenia (D19–D24), profil sprzętu i lista (D25–D27), zasady offloadu (D28), **etap 3** (historia, parametry, ustawienia → wersja 1.0), **etap 4** (głos → 1.1), dymki z wyjaśnieniami (D35). Wieczorem sesja **Rady**: przegląd kodu |
| 2026-10-21 | Etapy Rady 0–2 (bezpieczeństwo, stan silnika, stabilność), **pomiar P0**, etapy 3–6: **drugi silnik llama.cpp / GGUF** (D36–D40). **Redesign** „Papiery wartościowe” (D41). **Dostęp modelu do internetu** z kontrolą danych (D42, D43). Publikacja w prywatnym repozytorium GitHub (`f3925eb`) |
| 2026-10-22 | Nowe kolory (4 akcenty + złote ozdobniki), ikona aplikacji „Rozeta AI”, poprawka przewijania Ustawień, ikona twórcy modelu w pierścieniu stanu, poprawka „Brak połączenia” (commity `1069652`, `41a6722`) |

W 4 dni powstało ok. 12,9 tys. linii kodu i dokumentacji: 16 modułów Pythona, 6 plików interfejsu, 11 plików testów pytest i 3 zestawy testów interfejsu.

## 2. Sposób pracy

- **Wejście:** specyfikację napisał autor projektu, z myślą o pracy z Claude Code w VS Code. Cały kod, pomiary i dokumenty powstały w rozmowach z Claude Code, sterowanych krótkimi poleceniami użytkownika („dalej”, „działa. dalej”, konkretne prośby i zgłoszenia błędów).
- **Najpierw pytaj, potem koduj.** Na starcie użytkownik ustalił regułę: „jeśli coś wymaga wyjaśnienia, zapytaj, nie zgaduj. Potwierdzaj ważne decyzje”. Każde odstępstwo od specyfikacji trafiało do tabeli decyzji jako propozycja i czekało na akceptację. Tak powstał rejestr D1–D43 i P1–P8 ([ANALIZA.md, dodatek A](ANALIZA.md#dodatek-a-rejestr-decyzji)).
- **Etapy z kryterium ukończenia.** Każdy etap miał zakres, kryterium i sekcję „Wynik” z ustaleniami. Testy automatyczne uruchamiał Claude, a test ręczny w przeglądarce należał do użytkownika („po testach, działa”).
- **Pomiar przed decyzją.** Ryzykowne kierunki rozstrzygał pomiar na docelowym laptopie: kwantyzacja (etap 0), offload (D28), głos (krok 0 etapu 4), drugi silnik (P0). Drugi silnik był warunkowy: miał powstać tylko przy ≥ 8 tok/s przy 4096 tokenach.
- **Rada (agentic-council).** Przegląd kodu prowadziło czterech agentów: Architekt, Tuner, Sceptyk i Zwiadowca. Najpierw był wywiad z użytkownikiem, potem 3 rundy obrad, projekt, PRD z kontraktem akceptacji, plan i weryfikacja. Materiały zostały w repozytorium celowo, bo „można na ich podstawie kontynuować rozwój”.
- **Projektowanie wyglądu (impeccable).** Najpierw powstał kontekst produktu (`PRODUCT.md`), potem strona decyzji z kilkoma kierunkami do wyboru, budowa, przegląd końcowy z rundami poprawek i zapis systemu w `DESIGN.md`. Zmiany wizualne użytkownik akceptuje na makiecie (płótno claude.ai) przed wdrożeniem.
- **Zasady utrwalone w pamięci asystenta:**
  - pytaj zamiast zgadywać;
  - celem są modele lokalne i bez blokad;
  - odpowiadaj po polsku;
  - przy poprawce projektu zmieniaj tylko wskazany element i pokaż go przed wdrożeniem.

## 3. Przebieg prac

### 3.1. 2026-10-19 – planowanie, środowisko, pierwszy czat

- **Analiza specyfikacji.** Użytkownik doprecyzował cel: tylko modele lokalne, w pełni kontrolowane i bez blokad treści. Do tego instalacja i odinstalowanie przyciskiem oraz przycisk „Więcej” przy każdym modelu. Powstały decyzje D1–D16 i propozycje P1–P8. `nvidia-smi` rozstrzygnął pytanie o VRAM: 4 GB.
- **Prototyp graficzny** (8 ekranów) i wybór koloru akcentu (D13; pierwotnie szary, zielony, niebieski, pomarańczowy, żółty).
- **Etap 0:** Python 3.12 przez `uv`, torch 2.14.1+cu130, przypięte wersje, lokalne biblioteki JS. Ustalenia:
  - pobieranie z wzorcami wymaga `merges.txt`/`vocab.json` (P1);
  - huggingface-hub 2.x offline uznaje taki snapshot za niekompletny, więc ścieżkę bierzemy z `refs/main`;
  - 4-bit jest wolniejszy od FP16 dla małych modeli (D14).
- **Etap 1:** FastAPI, fasada silnika, SSE, Stop < 1 s, 36 testów. Ustalenia:
  - transformers 5 nie ma `hf_device_map`, więc offload rozpoznajemy po urządzeniach parametrów;
  - wagi leżą we wspólnym magazynie `blobs/`;
  - szablon Qwen bez promptu systemowego dokleja „You are Qwen…”, stąd D16 (zawsze wysyłamy prompt systemowy, w razie potrzeby pusty).

### 3.2. 2026-10-20 – menedżer modeli, wersja 1.0 i głos

- **Etap 2:** wyszukiwarka, instalacja w osobnym procesie, okno „Więcej”, odinstalowanie. Ustalenia:
  - brak wznawiania pliku (D17);
  - przewaga repozytoriów GGUF w wynikach (D18);
  - szablony w `chat_template.jinja` (Qwen3);
  - **błąd znaleziony testem:** `delete_revisions` usuwał commit we wszystkich repozytoriach, więc kopia modelu o tej samej historii zniknęłaby razem z nim.
- **„Ważne jest dla mnie, aby model pisał w języku polskim”**: domyślny prompt po polsku (D19), plakietka i filtr „polski” (D20).
- **Rozbudowa wyszukiwarki i bezpieczeństwa** na prośbę o więcej filtrów, inne repozytoria i wykrywanie złośliwego kodu:
  - sortowanie „Najnowsze” i „Pokaż więcej” (D21);
  - 4 nowe filtry (D22);
  - 4 zabezpieczenia: skan HF, podszywanie się (lista sprawdzona na ok. 1300 autorach), SHA-256, analiza `.py` (D23);
  - ModelScope odłożony, bo nie ma tam modeli bez cenzury (D24).
- **Błąd zgłoszony przez użytkownika:** „Input should be a valid integer” przy pustym filtrze. Naprawiony parserem `_liczba`.
- **Lista zamiast kafelków** (D26) i **profil sprzętu** wykrywany raz przy pierwszym starcie, bo aplikacja ma działać na różnych komputerach (D25). Do tego token HF tylko dla modeli gated (D27).
- **Model Bielik-Minitron 7,5 B** zainstalowany przez użytkownika „ładował się”, ale nie generował. Pomiar wykazał, że 4-bit z offloadem nie działa, a bf16 z offloadem daje 0,1 tok/s. Stąd nowe zasady trybu `auto` (D28) i wniosek: na 4 GB płynnie działają modele do ok. 4 B.
- **Etap 3 → wersja 1.0:** SQLite z FTS5 bez polskich znaków, historia, panel parametrów, szablony, Ustawienia, motyw jasny (kontrast WCAG AA sprawdzony skryptem), testy interfejsu w jsdom.
- **Etap 4 → wersja 1.1 (głos):** pomiar wykonalności, faster-whisper + Piper (D29–D33). Ustalenia:
  - CTranslate2 wymaga CUDA 12;
  - PyAV trzeba przypiąć do 18.1;
  - filtr ciszy (VAD) gubił pierwsze słowa.
- **Odkrycie przy okazji (D34):** Windows dławił serwer działający w tle. Po wyłączeniu EcoQoS synteza przyspieszyła 7–13 razy, a Bielik z 3,5 do 7,4 tok/s.
- **Dymki z wyjaśnieniami przy każdym parametrze** (D35, 42 podpowiedzi), na prośbę o „hover”.
- **Wieczorem sesja Rady.** Polecenie: „sprawdź dotychczasowy kod i działanie, zaproponuj ulepszenia i optymalizację”. Wywiad ustalił:
  - priorytety: wydajność i pamięć, potem bezpieczeństwo i stabilność;
  - bolączki: wolne odpowiedzi i za krótki kontekst; wymóg ≥ 4096 tokenów;
  - przenośność: zaplanować, z myślą o Macu.

  Skład Rady został odchudzony do 4 agentów na średnim poziomie wysiłku, bez nowych testów. Trzecią rundę przerwał limit API, więc dokończono ją po wznowieniu („kontynuuj”).

### 3.3. 2026-10-21 – przegląd Rady, drugi silnik, redesign, internet

- **Projekt Rady** wskazał dwie krytyczne luki: DNS rebinding prowadzący do RCE (S1) i path traversal przy odinstalowaniu (S2). Do tego wyścigi stanu i hipotezę cichego przelewu pamięci. Użytkownik zatwierdził projekt i zdecydował, że istniejące testy są uruchamiane przed i po każdym etapie.
- **Etapy 0–2 Rady:**
  - straż hosta (D36);
  - maszyna stanów silnika (D37);
  - sprzątanie po braku pamięci, proces pobierania kończący się z aplikacją, przycinanie wyszukiwaniem binarnym (identyczne wyniki na 20 000 losowych rozmów), ostrzeżenie o przelewie (D38), Whisper na rdzeniach P.
- **Pomiar P0:** transformers dał 0,9 tok/s przy 4096 tokenach, z pierwszym tokenem po 79 s, co potwierdziło hipotezę przelewu. llama-server dał 11,7 tok/s. Użytkownik wybrał „Kontynuuj etapy 3–6” mimo niespełnionego drugiego kryterium (spadek −36% zamiast < 25%).
- **Etapy 3–6 Rady:**
  - `platforma.py`, profil v2 i NVML bez kontekstu CUDA;
  - fasada z dwoma backendami;
  - instalator llama.cpp z manifestem SHA-256, kontrola nagłówka GGUF, `backend_llamacpp`;
  - GGUF w wyszukiwarce, instalacji i interfejsie (D39, D18 zmienione).

  Wynik: Bielik GGUF 15,6 tok/s w aplikacji. Potem trafniejsza ocena GGUF z plakietką „Płynnie, część w RAM”.
- **Incydent:** filtr `taskkill` po tytule okna zamknął procesy narzędzia windows-mcp. Zgłoszony użytkownikowi. Od tego czasu procesy są kończone tylko po dokładnym PID, po sprawdzeniu linii poleceń.
- **Redesign** na prośbę „UI/UX powinien spełniać współczesne standardy”. Kolejne kroki:
  1. audyt, a potem decyzja o pełnym redesignie;
  2. wywiad: użytkownicy to „ja i inni, też nietechniczni”, zadania to długie rozmowy, dyktowanie i testowanie modeli;
  3. strona decyzji z kierunkami. Użytkownik najpierw wybrał omyłkowo („pomyliłem się w wyborze, pokaż mi je jeszcze raz”), a potem świat **„Papiery wartościowe”** (D41);
  4. trzy rundy przeglądu końcowego;
  5. dokumenty `PRODUCT.md`, `DESIGN.md` i `.impeccable/`.
- **Dostęp modelu do internetu** (D42): przełącznik w Ustawieniach, narzędzia search/fetch/http i blokada adresów lokalnych. Zaraz potem prośba „chcę mieć władzę nad tym, jakie dane wysyła model” dała zgody, wykrywacz danych prywatnych i dziennik żądań (D43).
- **Błąd zgłoszony przez użytkownika:** model odpowiadał surowym `{"name":"fetch",...}` zamiast treścią. Poprawki:
  - parser rozpoznaje też goły JSON;
  - po wyszukiwaniu aplikacja sama czyta pierwszą stronę, bo małe modele zmyślały dane z zajawek.
- **Pytanie o Elasticsearch** jako źródło ulepszeń: tylko informacyjnie, bez zmian.
- **Publikacja w git:**
  - `.gitignore` wyklucza modele (ok. 25 GB) i `dane/` (baza z tokenem HF);
  - sprawdzenie sekretów w indeksie (żadnych nie znaleziono);
  - `.claude/council` i `.claude/prd` zostają w repozytorium jako podstawa dalszego rozwoju;
  - prywatne repozytorium `github.com/skrzyluk/CzatAI`, commit `f3925eb` ze 159 plikami.

### 3.4. 2026-10-22 – kolory, ikony, poprawki

- **Kolory:** zostały szary, zielony i niebieski, doszedł czerwony karminowo-malinowy (celowo odległy od koloru błędów), a pomarańczowy i żółty zniknęły. Złote ozdobniki w stałym kolorze, w wariancie B „gilosz”. Wszystko pokazane najpierw na płótnie z wariantami A, B i C.
- **Błąd przewijania Ustawień:** strona przesuwała się poza panel boczny. Przyczyną były ukryte opisy podpowiedzi, pozycjonowane względem całej strony. Naprawa to jedna linia CSS (`.przewijany { position: relative }`).
- **Ikona aplikacji:** z czterech propozycji użytkownik wybrał „Rozetę” z literami „AI” zamiast ptaszka.
  - Pierwsze wdrożenie samowolnie zmieniło geometrię i wersję małą. Użytkownik ocenił: „poprzednia wersja była lepsza”, i poprosił o projekt przed akceptacją. Stąd zasada „zmieniaj tylko to, o co proszono”.
  - Ostatecznie: pełna rozeta 40 px wszędzie, bezszeryfowe „AI”, `ikona.svg` i `ikona.ico`.
- **Ikona załadowanego modelu:** pieczęć przy nazwie modelu ustąpiła logo twórcy modelu bazowego w pierścieniu stanu (wariant B, np. SpeakLeash dla Bielików). Wcześniej zestawiono na płótnie dwa warianty: A – autor repozytorium, B – twórca modelu bazowego.
- **Błąd „Brak połączenia z serwerem”** przy działającym serwerze. Przeglądarka połączyła stary `app.js` z nowym `index.html`. Poprawki:
  - nagłówek `Cache-Control: no-cache` dla plików interfejsu;
  - baner tylko przy prawdziwym błędzie sieci.

  Użytkownik potwierdził: „działa”.
- Zmiany wysłane do GitHuba jako `1069652` i `41a6722`.

## 4. Najważniejsze lekcje

| Ustalenie | Skutek w projekcie |
|---|---|
| bitsandbytes 4-bit nie umie offloadu, a Windows (WDDM) po cichu przelewa VRAM do RAM | ostrzeżenie o przelewie, pomiar VRAM przez NVML, drugi silnik llama.cpp |
| Dławienie energetyczne Windows spowalnia serwer działający w tle 2–13 razy | `platforma.wylacz_dlawienie()` przy starcie |
| huggingface-hub 2.x: brak wznawiania pliku, wspólny magazyn `blobs/`, `delete_revisions` działa na wszystkich repozytoriach | wznawianie po plikach, deduplikacja rozmiaru, usuwanie tylko jednego repozytorium |
| Szablony czatu doklejają własny prompt systemowy | zawsze wysyłany prompt systemowy (D16), także w GGUF dzięki renderowaniu w Pythonie |
| Małe modele (7B) słabo używają narzędzi | automatyczne czytanie pierwszego wyniku, parser odporny na różne formaty |
| Konwersje GGUF od osób trzecich potrafią psuć tokenizer | wpis w rozwiązywaniu problemów; wybór źródła GGUF ma znaczenie |
| Lokalny serwer w przeglądarce to powierzchnia ataku (precedensy CVE Ollama, Jan) | straż hosta jako pierwszy etap przeglądu |
| Pamięć podręczna przeglądarki po aktualizacji | `Cache-Control: no-cache` dla interfejsu |
| Zmiany wizualne bez makiety prowadzą do poprawek | akceptacja na płótnie przed wdrożeniem, zmiana tylko wskazanego elementu |

## 5. Stan na 2026-10-22

Stan końcowy projektu opisuje [p. 7.2](#72-stan-końcowy).

- **Wersja funkcjonalna:** 1.1 ze specyfikacji (czat, menedżer modeli, historia, ustawienia, głos) oraz drugi silnik GGUF, dostęp do internetu z kontrolą danych, redesign i ikony.
- **Repozytorium:** prywatne, gałąź `main`, 3 commity. Opisy dwóch ostatnich to „git push”, więc szczegóły zmian są tylko w tym dokumencie.
- **Zainstalowane u twórcy:**
  - Bielik-Minitron-7B-v3.0-Instruct-heretic (safetensors i GGUF Q4_K_M);
  - LFM2.5-2.6B-UNCENSORED-ABLITERATED;
  - Whisper large-v3-turbo i głos bass.
- **Dokumentacja:** ten katalog `docs/`, `README.md` (szybki start), `PRODUCT.md` i `DESIGN.md` (czytane przez narzędzie projektowe, dlatego zostają w katalogu głównym) oraz materiały Rady w `.claude/`.

## 6. Kolejne kroki rozwoju

Propozycje uporządkowane według pilności. Pozycje oznaczone „z planu” pochodzą z wcześniejszych dokumentów, pozostałe z analizy obecnego stanu ([ANALIZA.md, p. 6](ANALIZA.md#6-jakość-ograniczenia-i-dług-techniczny)). Punkty 6.2–6.5 są w większości zamknięte; otwarte propozycje zbiera 6.5a (przegląd z 2026-11-13). Każda zmiana wymaga decyzji użytkownika przed realizacją. Otwarte sprawy na koniec projektu zbiera [p. 7.3](#73-otwarte-sprawy).

### 6.1. Najbliższe: domknięcie i weryfikacja

1. ~~**Ręczne testy, których nie wykonano**~~ — wykonane 2026-11-20 na serwerze z danymi i modelami w folderze tymczasowym (SmolLM2-135M/360M):
   - brak pamięci w trakcie generowania: **nie do wywołania na tym komputerze** – przy 3 MB wolnej pamięci karty odpowiedź poszła normalnie (32 tok/s), bo sterownik NVIDIA w Windows przenosi nadmiar do RAM (sysmem fallback); ścieżkę błędu sprawdza `test_czat_blad_w_trakcie`;
   - zamknięcie (zabicie) aplikacji w trakcie pobierania: procesy pobierania kończą się w ciągu ok. 6 s, a niepełny plik (128 MB) znika przy następnym starcie (D17);
   - pierścień stanu przy prawdziwym ładowaniu i błędzie (zrzuty okna WebView2): ładowanie – przygaszona ikona z obracającym się łukiem i paskiem; gotowy – pełny pierścień i dowód SHA-256; błąd (uszkodzony plik wag) – czerwony pierścień i „Błąd ładowania”; poprawione tego dnia: ikona próbowanego modelu zostaje (przygaszona), a obcięty plik safetensors daje komunikat „Plik modelu jest uszkodzony albo niepełny. Odinstaluj model i zainstaluj go ponownie.”;
   - logo przy prawdziwej instalacji: zapisane (`.ikona.webp`, 16 KB) i zwracane przez `/api/modele/ikona`;
   - pełny zestaw testów: uruchamiany po każdej zmianie (ostatnio 474 testy Pythona i wszystkie testy interfejsu).
   Przy okazji: „Aktualizuj” przy lokalnie uszkodzonym pliku wykrywa niezgodną sumę SHA-256 i usuwa model z czytelnym komunikatem; `--dane` nie przekierowywał `dane/modele` (metadane, logo) ani `dane/karty`, więc serwer testowy pisał do prawdziwych danych – poprawione tego dnia (`main`, test `test_opcja_dane_przekierowuje_wszystkie_dane`).
2. **Opisowe komunikaty commitów** zamiast „git push”, żeby historia git znów była źródłem wiedzy.
3. ~~**Dociąganie logo** dla modeli zainstalowanych bez internetu~~ — zrobione 2026-11-02: po udanym wyszukiwaniu na HF, raz na uruchomienie aplikacji (dokumentacja techniczna, p. 5.7).
4. ~~**Nagłówek czatu** przy szerokości 960–1320 px (145–165 px wysokości)~~ — zrobione 2026-11-02 (wariant B z makiety): kwantyzacja w panelu parametrów, nagłówek w 2 wierszach, ok. 105–120 px.
5. ~~Uproszczony wariant ikony tylko na 16 px~~ — rozstrzygnięte 2026-11-02: zostaje pełna Rozeta wszędzie (decyzja użytkownika).

### 6.2. Krótkoterminowe: silnik GGUF i modele (z planu)

1. ~~**Instalacja silnika llama.cpp z lokalnego pliku zip**, bez internetu (D7, warunek Rady)~~ — zrobione 2026-11-02 (D60), także dla audio.cpp.
2. ~~**Wybór kwantyzacji GGUF przez użytkownika**~~ — zrobione 2026-11-02 (D61): tabela kwantyzacji w oknie „Więcej”, wybór automatyczny zostaje domyślny.
3. ~~**Liczba warstw na karcie** w statusie~~ — zrobione 2026-11-02: `-lv 4` i odczyt linii `offloaded N/M layers to GPU`; w stanie np. „25/41 warstw na karcie” (Bielik 7B Q4_K_M, RTX 3050 4 GB).
4. ~~**Wspólny planer pamięci** (`planer.py` z projektu Rady)~~ — zamknięte 2026-11-02 jako zbędne (D62).
5. ~~**Rezerwa na Whispera w `--fit-target`**~~ — zrobione 2026-11-02 po pomiarze P0 część D (D63).

### 6.3. Średnioterminowe: źródła modeli i instalator

1. ~~**ModelScope** (D24)~~ — zrobione 2026-11-02 (D64): przełącznik „Źródło”, lustra modeli z bramką na HF i modele publikowane głównie w Chinach, porównanie z oryginałem na HF (dokumentacja techniczna, p. 5.3a).
2. ~~**Instalator lub paczka dla osób nietechnicznych.**~~ — zrobione 2026-11-02 (D65): paczka zip + `Zainstaluj CzatAI.bat` (uv, Python 3.12, biblioteki, silnik GGUF, skrót), `Odinstaluj CzatAI.bat`, `instalacja/zbuduj_paczke.ps1`.
3. ~~**Aktualizacje zainstalowanych modeli.**~~ — zrobione 2026-11-03 (D75, prośba użytkownika): sprawdzanie raz na dobę przy starcie, opis zmian i „Aktualizuj” (tylko zmienione pliki), podpowiedź nowszej wersji u autora, stara wersja usuwana po udanej aktualizacji.
4. ~~**Civitai** (D-M6)~~ — zrobione 2026-11-07 (D93): modele graficzne i LoRA z Civitai, miniatury, wybór wersji, opcjonalny klucz API; tylko safetensors i GGUF, sumy SHA-256.

### 6.4. Funkcje rozmowy (propozycje z 2026-11-01)

Wybrane przez użytkownika z przeglądu funkcjonalnego. Koszty to szacunki z lektury kodu, nie pomiary.

1. ~~**Streszczenie zamiast ucinania starych wiadomości.**~~ — zrobione 2026-11-02 (D66): streszczanie z zapasem, kawałkami przy długiej zaległości, linia granicy w rozmowie i pole do poprawek w panelu parametrów.
2. ~~**„O mnie”: pamięć między rozmowami.**~~ — wersja podstawowa zrobiona 2026-11-02 (D67): notatka w Ustawieniach → O mnie, data i godzina przy każdej wiadomości.
2a. ~~**„Zapamiętać, że…?”**~~ — zrobione 2026-11-03 (D72) jako przycisk „Zapamiętaj” przy wiadomości użytkownika: pomiar pokazał, że Bielik 7B sam faktów nie proponuje. Ciąg dalszy: 6.5a.12.
3. ~~**Warianty odpowiedzi zamiast nadpisywania.**~~ — zrobione 2026-11-02 (D68): do 5 wersji po „Ponów”, przełącznik ‹ 2/3 › przy ostatniej odpowiedzi, bez zmiany schematu bazy.
4. ~~**Własne postacie.**~~ — zrobione 2026-11-02 (D69): „+ Dodaj własną postać” w Ustawieniach → Rodzaje rozmowy (nazwa, imię, płeć, głos, emocje, opis), do 20 postaci, usunięcie zamienia ich rozmowy w zwykłe.
5. ~~**„Kontynuuj”.**~~ — zrobione 2026-11-02 (D70): przycisk przy ostatniej odpowiedzi, która wyczerpała limit tokenów; model dopisuje ciąg dalszy tej samej wiadomości.
6. ~~**Zalecane parametry modelu.**~~ — zrobione 2026-11-03 (D71): parametry z `generation_config.json` modelu albo jego modelu bazowego, automatycznie w nowych rozmowach.

### 6.5. Długoterminowe: nowe funkcje (ze specyfikacji, sekcja 8)

1. ~~**Rozmowa głosowa ciągła**~~ — zrobione w etapie M2 (D52, D57).
2. **Rozmowa z własnymi plikami (RAG).** ~~Etap 1~~ — zrobiony 2026-11-03 (D73): folder roboczy przy rozmowie (TXT, MD, DOCX, ODT, PDF), fragmenty dobierane po słowach pytania, źródła pod odpowiedzią, zapis odpowiedzi przyciskiem „Zapisz w folderze”. ~~Etap 2~~ — zrobiony 2026-11-03 (D74): narzędzia `list_files`, `read_file`, `write_file`, każdy zapis za zgodą w karcie, po odczycie pliku każde żądanie do internetu też za zgodą. ~~Inne rodzaje plików~~ — zrobione 2026-11-12 (D95): arkusze XLSX, ODS, CSV (wiersze z nazwami kolumn), HTML, RTF, JSON, XML, LOG. Model wektorowy dopiero wtedy, gdy dobór po słowach okaże się za słaby (6.5a.10).
3. ~~**Modele multimodalne:** obraz + tekst~~ — zrobione 2026-11-03 (D76); ~~dźwięk~~ — zrobione 2026-11-07 (D94): nagrania i wiadomości głosowe dla modelu z koderem dźwięku (Gemma-4). Wcześniej (D76): projektor obrazu (mmproj) przy instalacji GGUF i doinstalowanie, obrazy w wiadomościach (spinacz, Ctrl+V, przeciąganie), zapis z rozmową. Dalej: wideo (Gemma-4 i llama-server b11960 już to obsługują), modele safetensors z obrazem.
4. ~~**Porównanie dwóch modeli obok siebie.**~~ — zrobione 2026-11-03 (D77): „Porównaj z…” pod ostatnią odpowiedzią, modele po kolei z przeładowaniem, dwie kolumny, wybrana odpowiedź zostaje, druga jako wariant.
5. ~~**Rozgałęzienia rozmowy**~~ — zrobione 2026-11-03 (D78, zmienia P5): edycja tworzy nową wersję wiadomości, poprzednia zostaje ze swoim dalszym ciągiem; warianty odpowiedzi przełączalne także w środku rozmowy.
6. ~~**Okno natywne** (`pywebview`) zamiast przeglądarki (D2)~~ — zrobione 2026-11-05 (D83): okno CzatAI (WebView2), przeglądarka jako zapas i do wyboru w Ustawieniach.
7. ~~**whisper.cpp** zamiast faster-whisper~~ — zrobione inaczej 2026-11-06 (D84): Parakeet TDT v3 w audio.cpp na karcie zintegrowanej, faster-whisper usunięty.
8. **Grafika, dźwięk i wideo:** ~~wyszukiwanie modeli według zadania~~ (etap M0 zrobiony 2026-11-06, D85), ~~grafika~~ (etap M1: D86, D87; LoRA – D89), ~~muzyka~~ (etap M3, D90), wideo pominięte (D91), ~~obraz i muzyka w rozmowie~~ (etap M5, D92). Plan etapów M0–M5: [PLAN_MULTIMEDIA.md](PLAN_MULTIMEDIA.md).

### 6.5a. Propozycje z przeglądu funkcjonalnego 2026-11-13

Przegląd kodu i dokumentów po zamknięciu punktów 6.2–6.5: funkcje, których w aplikacji nie ma. Żadna nie jest jeszcze zatwierdzona; każda wymaga decyzji użytkownika i numeru w [rejestrze](ANALIZA.md#dodatek-a-rejestr-decyzji) (D97…). Czasy to szacunki z lektury kodu, nie pomiary. Numeracja jest ciągła (1–17), żeby do punktów dało się odwoływać jak do 6.5.2. Kolejność w grupach według pilności; realizacja po kolei od punktu 1 (decyzja użytkownika z 2026-11-13).

**Dane i bezpieczeństwo**

1. ~~**Kopia zapasowa i przywracanie.**~~ — zrobione 2026-11-13 (D97): Ustawienia → Kopia zapasowa; plik zip z bazą (rozmowy, szablony, postacie, ustawienia) bez tokenu i klucza, bez galerii Studia (decyzja użytkownika); przywracanie zastępuje wszystko, obecny stan trafia przedtem do `dane/kopie`.
2. ~~**Token HF i klucz Civitai chronione przez Windows.**~~ — zrobione 2026-11-13 (D98): zaszyfrowane w bazie kluczem konta Windows (DPAPI) zamiast Menedżera poświadczeń (decyzja użytkownika); stary jawny zapis szyfrowany przy starcie. Na macOS odpowiednikiem będzie pęk kluczy (6.6.2).
3. ~~**Import i eksport rozmów.**~~ — zrobione 2026-11-13 (D99) w zakresie wybranym przez użytkownika: eksport do HTML i JSON obok `.md` (menu przy ikonie eksportu), import z własnego JSON w karcie „Kopia zapasowa”. Poza zakresem: import z ChatGPT, Claude i plików `.md`.
4. ~~**Blokada aplikacji hasłem lub PIN-em.**~~ — odrzucone 2026-11-13 decyzją użytkownika: nie ma takiego ryzyka (D100).

**Rozmowa**

5. ~~**Porządek w historii.**~~ — zrobione 2026-11-13 (D101): przypinanie, foldery jako zwijane grupy nad datami, archiwum; w wierszu rozmowy pinezka i menu „Więcej”. Folder jest tylko grupą na liście (decyzja użytkownika), bez wspólnego promptu i plików.
6. ~~**Widoczny tok myślenia modelu.**~~ — zrobione 2026-11-14 (D102): przełącznik „Myślenie przed odpowiedzią” w parametrach rozmowy i w Ustawieniach, zwinięty blok „Tok myślenia” nad odpowiedzią, zapis z rozmową. Sprawdzone na żywo na Gemmie-4 (własne znaczniki myślenia).
7. ~~**Pewniejsze wywołania narzędzi.**~~ — zrobione 2026-11-16 (D106) w zakresie wybranym przez użytkownika: gramatyki llama.cpp dla wymuszonego wyszukiwania i ponownego pisania zepsutego wywołania; bez formatu odpowiedzi na życzenie.
8. ~~**Szybkie akcje na zaznaczonym tekście.**~~ — zrobione 2026-11-16 (D107): pasek nad zaznaczonym fragmentem odpowiedzi z akcjami Wyjaśnij, Skróć, Popraw (nowa wiadomość w rozmowie) i Kopiuj.
9. ~~**Skróty klawiszowe i paleta poleceń (Ctrl+K).**~~ — odłożone 2026-11-17 decyzją użytkownika: nie używa skrótów, woli obsługę myszą.

**Nowe możliwości modelu**

10. ~~**Wyszukiwanie w plikach po znaczeniu.**~~ — zrobione 2026-11-17 (D109) na prośbę użytkownika: bge-m3 na procesorze (parafrazy 19/19 zamiast 11/19 po słowach), indeks w tle z postępem w panelu Pliki, słowa jako premia.
11. ~~**Narzędzie „kalkulator”.**~~ — zrobione 2026-11-17 (D112): przełącznik w Ustawieniach, domyślnie włączony; przy prośbie o rachunek wywołanie kalkulatora wymuszone. „Python w piaskownicy” zostaje otwarty i wymaga osobnej decyzji o izolacji.
12. ~~**Pamięć automatyczna.**~~ — zrobione 2026-11-17 (D113): przycisk „Co zapamiętać z tej rozmowy?” (menu przy rozmowie i nagłówek czatu), model proponuje fakty z całej rozmowy, użytkownik odhacza i poprawia; pomiar na Bieliku 7B: 8/8 faktów zamiast 1/4 z D72.
13. ~~**Zadania cykliczne.**~~ — zrobione 2026-11-18 (D114): karta w Ustawieniach (nazwa, polecenie, godzina, dni), bieżący model – zadanie czeka, aż będzie załadowany i wolny; przegapiony dziś termin wykonuje się raz po starcie; wynik jako nowa rozmowa w folderze „Zadania” z kropką do otwarcia; żądania wymagające zgody odrzucane (D43).
14. ~~**Lokalne API zgodne z OpenAI**~~ — zrobione 2026-11-19 (D116): `/v1/models` i `/v1/chat/completions` (także strumień) na tym samym porcie, domyślnie wyłączone, klucz `Bearer` z karty „API dla innych programów” w Ustawieniach; żądania z nagłówkiem Origin (przeglądarka, część wtyczek Obsidiana) odrzucane; goły bieżący model, zajęty – czekanie do 2 min.

**Głos i wygoda**

15. ~~**Własny głos z interfejsu**~~ — zrobione 2026-11-19 (D117): Ustawienia → Głos → Własne głosy – nagranie z mikrofonu z tekstem do przeczytania albo plik audio, obowiązkowe potwierdzenie zgody, próbki w `dane/glosy`, głos do wyboru w Rodzajach rozmowy (Chatterbox, Audio8). Pierwotny opis: – rozstrzyga D-M5 z [PLAN_MULTIMEDIA.md](PLAN_MULTIMEDIA.md): nagranie 10–20 s albo wskazanie pliku WAV, z ostrzeżeniem o zgodzie. Dziś próbkę trzeba dopisać ręcznie do `GLOSY_CHATTERBOX` w `glos.py` (`glosy/README.md`). Ok. 3 h.
15a. **Wierniejsze klonowanie głosu** – *do decyzji użytkownika* (odłożone 2026-11-19, „muszę zgłębić temat”). Powód: Chatterbox używa tylko pierwszych 10 s próbki (barwa; 6 s – sposób mówienia: `DEC_COND_LEN`/`ENC_COND_LEN` w `chatterbox/tts.py`), więc dłuższa próbka w D117 nic nie daje. Rady o 1–3 min nagrania dotyczą usług w chmurze (ElevenLabs) albo trenowania modelu. Warunek użytkownika: nagranie najwyżej ok. 10 min. Możliwości: (a) RVC – trenowany model barwy nakładany na mowę Chatterboxa/Supertonica, ok. 10 min nagrań, trening szacunkowo ok. 1 h na RTX 3050 4 GB (do sprawdzenia), dodatkowe opóźnienie czytania; (b) bez treningu – z dłuższego nagrania aplikacja wybiera najczystszy i najbardziej podobny fragment 10 s, osobno spokojny i emocjonalny; (c) dostrojenie Chatterboxa albo własny głos Piper – raczej ponad 10 min nagrań i niepewne na 4 GB. Propozycja: najpierw rozpoznanie (1–2 h: RVC na tej karcie, czas treningu, pamięć, opóźnienie, próba na wbudowanej próbce), potem plan. Osobno do decyzji: obcinanie ciszy na początku i końcu próbki przy zapisie (ok. 15 min) – cisza przed pierwszym słowem zjada część 10 s.
16. ~~**Dyktowanie do dowolnej aplikacji.**~~ — wycofane 2026-11-19 (D118): użytkownik po wdrożeniu zdecydował skupić się na samej aplikacji CzatAI, a nie na innych programach; kod usunięty. Wdrożenie było takie: zamiast globalnego skrótu (użytkownik obsługuje aplikację myszą) pływający przycisk mikrofonu włączany w Ustawienia → Głos; klik – nagrywanie, klik – Parakeet rozpoznaje, tekst trafia do aktywnego okna jak z klawiatury. Tylko Windows.
17. ~~**Statystyki i diagnostyka.**~~ — częściowo 2026-11-19 (D119): zrobiona szybkość (tok/s) na model – kolumna „Szybkość” w Zainstalowanych, liczona z zapisanych odpowiedzi; pominięte decyzją użytkownika: czas ładowania i zajętość karty w czasie. Odłożone: przycisk „Zbierz raport błędu” – *wrócić przy wersji instalacyjnej do testów na innym komputerze*; obecny instalator czeka skopiowany w `CzatAI-instalator`. Pierwotny opis: Szybkość (tok/s) na model, czas ładowania, zajętość karty w czasie oraz przycisk „Zbierz raport błędu” dla osób nietechnicznych. Wszystko lokalnie, bez telemetrii. Ok. 4 h.

Sprawdzone 2026-11-19 (D120): Studio nie miało ani domalowywania, ani powiększania, choć silnik obsługuje oba. Zrobione powiększanie ×4 (Real-ESRGAN, przycisk w oknie obrazu); domalowywanie (`mask_image`, pędzel do maski, ok. 3–4 h) i hires fix pominięte decyzją użytkownika.

### 6.6. Na sam koniec (najniższy priorytet)

Przeniesione z 6.3 decyzją użytkownika z 2026-11-02: realizacja dopiero po wszystkich pozostałych punktach, także po zatwierdzonych pozycjach z 6.5a.

1. **Komputery bez karty NVIDIA:** Vulkan już obsługuje AMD i Intel. Do sprawdzenia: ścieżka CPU i oceny dopasowania na takim sprzęcie.
2. **macOS (etap 7 Rady, po zakupie Maca), najniższy priorytet:**
   - wariant Metal w manifeście llama.cpp;
   - profil MPS / pamięć zunifikowana;
   - zastąpienie zależności tylko dla Windows (nvidia-smi, EcoQoS, Job Object, DLL CUDA 12);
   - MLX dopiero po pomiarach.

### 6.7. Jak kontynuować pracę

Aktualna wersja tych wskazówek: [p. 7.4](#74-jak-wznowić-prace).

- Przed zmianą przeczytaj odpowiednie decyzje w [rejestrze](ANALIZA.md#dodatek-a-rejestr-decyzji). Nową decyzję dopisz jako kolejny numer (D44…) z datą i źródłem.
- Większe przebudowy warto zaczynać od sesji Rady. Poprzednia sesja (`.claude/council/sessions/przeglad-kodu-ulepszenia-20261020-2053/`, tylko lokalnie – poza repozytorium) zawiera projekt, PRD, kontrakt akceptacji i weryfikację.
- Zmiany wyglądu pokazuj najpierw na makiecie, a po wdrożeniu zaktualizuj `DESIGN.md`.
- Po każdym etapie: szybkie testy pytest, testy interfejsu na czystym folderze `--dane` i ręczna lista kontrolna (ładuj → generuj → stop → wyładuj → odinstaluj → pobierz/anuluj → dyktowanie → restart bez procesów-sierot).

## 7. Zamknięcie projektu (2026-12-02)

Użytkownik zakończył projekt 2026-12-02. Ta sekcja jest punktem wejścia przy ewentualnym wznowieniu prac. Opisuje, co powstało po 2026-10-22 (sekcje 1–5 kończą się na tej dacie), stan końcowy, otwarte sprawy i to, jak zacząć.

### 7.1. Przebieg prac po 2026-10-22

Szczegóły każdej zmiany są w [rejestrze decyzji](ANALIZA.md#dodatek-a-rejestr-decyzji); tutaj tylko zarys.

| Okres | Co powstało | Decyzje |
|---|---|---|
| 2026-10-24 – 10-29 | Dziennik internetu, odpowiedzi bez pobierania zasobów z sieci, filtr modeli skwantowanych, rozpoznawanie metody kwantyzacji | D44–D47 |
| 2026-10-30 | Plan multimediów (zakładka Studio, zwalnianie karty), rozmowa głosowa ciągła, rodzaje rozmowy, głos z emocjami (audio.cpp + Chatterbox; Piper usunięty) | D48–D58 |
| 2026-11-02 – 11-05 | Wybór kwantyzacji GGUF, ModelScope, instalator, streszczanie długich rozmów, „O mnie” z datą, warianty odpowiedzi, własne postacie, „Kontynuuj”, zalecane parametry, „Zapamiętaj”, folder roboczy z narzędziami plików, aktualizacje modeli, obrazy w rozmowie, porównanie modeli, rozgałęzienia, inicjatywa postaci, sortowanie tabel, własne okno aplikacji (WebView2) | D59–D83 |
| 2026-11-06 – 11-07 | Parakeet zamiast Whispera, wyszukiwanie modeli według zadania, grafika (stable-diffusion.cpp, Studio, LoRA, Civitai), muzyka, obraz i muzyka w rozmowie, nagrania w wiadomościach; wideo pominięte | D84–D94 |
| 2026-11-12 – 11-14 | Więcej rodzajów plików i modeli muzyki, kopia zapasowa, sekrety zaszyfrowane (DPAPI), eksport i import rozmów, przypinanie, foldery i archiwum, widoczny tok myślenia, model czytania do wyboru, prawdziwe linki pod odpowiedzią | D95–D105 |
| 2026-11-16 – 11-18 | Gramatyki llama.cpp dla wywołań narzędzi, akcje na zaznaczonym fragmencie, wyszukiwanie w plikach po znaczeniu, kalkulator, propozycje faktów do „O mnie”, zadania cykliczne | D106–D114 |
| 2026-11-19 – 11-20 | Przegląd wyszukiwarki modeli, API zgodne z OpenAI, własne głosy, szybkość modeli, powiększanie obrazów, zaległe testy ręczne (6.1.1) i poprawki po nich; dyktowanie do innych programów zrobione i wycofane | D115–D121 |

### 7.2. Stan końcowy

**Funkcje:**
- **Rozmowa:**
  - dwa silniki: transformers (safetensors) oraz llama.cpp (GGUF);
  - warianty odpowiedzi, rozgałęzienia, streszczanie, postacie i rodzaje rozmowy, „O mnie” z propozycjami faktów, widoczny tok myślenia;
  - obrazy i nagrania w wiadomościach;
  - folder roboczy z wyszukiwaniem po znaczeniu;
  - narzędzia modelu: internet z kontrolą danych, kalkulator;
  - zadania cykliczne.
- **Modele:** wyszukiwarka (Hugging Face, ModelScope, Civitai) z filtrami i oceną dopasowania do sprzętu, instalacja z weryfikacją SHA-256, aktualizacje, porównanie dwóch modeli, szybkość z zapisanych odpowiedzi.
- **Głos:** dyktowanie (Parakeet), czytanie odpowiedzi (Chatterbox, Supertonic, Audio8), rozmowa głosowa, własne głosy z próbki.
- **Studio:** obrazy (stable-diffusion.cpp, LoRA, obraz wejściowy, powiększanie ×4) i muzyka.
- **Dane i bezpieczeństwo:**
  - baza SQLite, kopia zapasowa, eksport i import, sekrety zaszyfrowane kluczem konta Windows;
  - straż hosta (tylko 127.0.0.1, ochrona przed obcymi stronami);
  - API `/v1` z kluczem, domyślnie wyłączone.

**Liczby (2026-12-02):**
- kod: 38 modułów Pythona (ok. 12,2 tys. linii) i 17 skryptów interfejsu (ok. 6,8 tys. linii);
- testy: 480 testów pytest (6 pominiętych – wymagają sieci albo karty) i 217 sprawdzeń w `tests/ui/test_ui.js`; wszystkie przechodzą;
- rejestr decyzji: D1–D121.

**Repozytorium:**
- prywatne, gałąź `main`, 14 commitów, ostatni z 2026-11-19;
- zmiany z 2026-11-19/20 nie są jeszcze zacommitowane (19 plików). Obejmują D119–D121, poprawki po testach 6.1.1, regułę modeli bazowych w oknie „Więcej” i model powiększania w Zainstalowanych.

**Poza repozytorium:**
- `dane/`: baza, metadane i logo modeli, galerie, silniki llama.cpp, audio.cpp i stable-diffusion.cpp;
- `modele/` (albo folder z Ustawień): pobrane modele;
- `CzatAI-instalator`: kopia instalatora, usuniętego z projektu (D119).

### 7.3. Otwarte sprawy

**Do decyzji użytkownika, od najbardziej przydatnych:**
1. **Wierniejsze klonowanie głosu** (15a): RVC z nagrania do ok. 10 min; najpierw rozpoznanie (1–2 h).
2. **„Zbierz raport błędu”** (6.5a.17): wrócić przy wersji instalacyjnej do testów na innym komputerze.
3. **Obcinanie ciszy w próbkach głosu** (ok. 15 min): cisza na początku zjada część 10 s, z których Chatterbox bierze barwę.
4. **Python w piaskownicy** jako narzędzie modelu (druga część 6.5a.11): wymaga decyzji o bezpieczeństwie.
5. **Domalowywanie w Studio** (`mask_image`, pędzel do maski, ok. 3–4 h); hires fix pominięty (D120).

**Niższy priorytet:**
- komputery bez karty NVIDIA i macOS (6.6);
- pomiar jakości Qwen3-8B;
- braki API `/v1`: `stop`, `tools`, `n`, `usage` w strumieniu, embeddings (D116).

**Porządki:**
- zacommitować zmiany z 2026-11-19/20, najlepiej z opisowymi komunikatami (6.1.2);
- `CzatAI-publiczne` – nieaktualna kopia publicznego repozytorium: odświeżyć albo usunąć;
- pusty katalog `Folder` w głównym folderze projektu (z 2026-11-05) – prawdopodobnie pozostałość.

**Świadome ograniczenia** (opisane w decyzjach):
- tylko Windows;
- silniki z przypiętych wydań – nowe wersje wymagają ręcznej aktualizacji manifestów (`llama_manifest.py`, `audio_manifest.py`, `sdcpp_manifest.py`);
- na tym komputerze brak pamięci karty nie kończy się błędem, bo sterownik przenosi nadmiar do RAM (6.1.1);
- model bazowy rozpoznawany po wersji z końcówką `-Instruct`/`-Chat`/`-it` (D115).

### 7.4. Jak wznowić prace

1. **Przeczytaj:** tę sekcję → ostatnie decyzje w [rejestrze](ANALIZA.md#dodatek-a-rejestr-decyzji) (D115–D121) → [dokumentację techniczną](DOKUMENTACJA_TECHNICZNA.md) (moduły, trasy API, testy).
2. **Uruchom:** `start.bat` albo `.venv\Scripts\python.exe app.py`. Środowisko to `.venv` z Pythonem 3.12 (uv). Bez niego: instalacja ręczna z `README.md` albo instalator z kopii w `CzatAI-instalator`, skopiowany z powrotem do folderu projektu.
3. **Sprawdź testy:**
   - `.venv\Scripts\python -m pytest -q` (ok. 1 min);
   - interfejs: w osobnym oknie `.venv\Scripts\python.exe app.py --port 8001 --bez-przegladarki --dane %TEMP%\czatai-test`, potem `node tests/ui/test_ui.js`. Folder `--dane` musi być za każdym razem świeży – drugie uruchomienie na tych samych danych daje fałszywe błędy.
4. **Zasady pracy** (ustalone z użytkownikiem; warto przekazać je nowej sesji asystenta):
   - pytaj zamiast zgadywać i potwierdzaj ważne decyzje; nową decyzję dopisz jako D122… z datą;
   - odpowiadaj po polsku;
   - zmianę wyglądu pokaż najpierw na makiecie i zmieniaj tylko wskazany element;
   - projektuj pod mysz – użytkownik nie używa skrótów klawiszowych;
   - rozwijaj samą aplikację CzatAI, nie funkcje dla innych programów (wyjątek: API `/v1`);
   - commity robi użytkownik;
   - testy automatyczne zawsze; z modelem jedna krótka próba na funkcję, dłuższe pomiary tylko, gdy wynik zależy od modelu;
   - po próbach usuń pliki pomiarowe i dane tymczasowe; dokumentację z historią zostaw pełną.
5. **Pułapki techniczne:**
   - końce linii: większość plików ma CRLF, część LF (np. `grafika.py`) – zachowaj styl pliku; `sed -i` w Git Bash zamienia CRLF na LF;
   - `--dane` izoluje dane, ale silniki w `dane/llama`, `dane/audiocpp` i `dane/sdcpp` są wspólne z prawdziwą instalacją;
   - przy próbach instalacji ustaw folder modeli serwera testowego na folder tymczasowy (`PUT /api/ustawienia` z `folder_modeli`), żeby nie pisać do prawdziwego `modele/`;
   - serwery testowe zatrzymuj po dokładnym PID z wiersza poleceń, nigdy po tytule okna.

### 7.5. Publiczne repozytorium (2026-12-03)

Przed ponownym udostępnieniem repozytorium publicznie (D122):
- **historia git** zaczęta od nowa jednym commitem z adresem `users.noreply.github.com`, bo wszystkie wcześniejsze commity miały prywatny e-mail autora; hashe wymienione wyżej (np. `f3925eb`) odnoszą się do dawnej historii;
- **`.claude/`** (sesja Rady, PRD) poza repozytorium – pliki zostały lokalnie, odwołania do nich w dokumentacji dotyczą kopii lokalnej;
- **opis sprzętu** ograniczony do danych potrzebnych przy pomiarach (procesor, karta, RAM);
- **filtr „bez cenzury”** przemianowany w interfejsie na **„bez odmów”**; nazwy w kodzie i API bez zmian.

### 7.6. Wspólny proces silników i arbiter karty (2026-12-19)

Sesja Rady (Architect, Tuner, Craftsman, Skeptic, Strategist, Advocate) i wdrożenie w 10 krokach, po każdym pełny pytest:
- **kroki 0–5:** testy utrwalające D49/D56, potem klasa `Proces` w `llama_serwer.py` i przeniesienie na nią po kolei wyszukiwania po znaczeniu, grafiki, mowy z rozpoznawaniem, muzyki i llama.cpp. Pięć kopii obsługi procesów zniknęło (kod silników −339/+256 linii), a różnice wyrównano do najlepszej wersji. Fałszywy serwer (`tests/falszywy_serwer.py`) pozwala testować start, brak pamięci i limit bez prawdziwych modeli;
- **krok 6:** arbiter `karta.py` zastąpił flagi `_czat_do_przywrocenia` i `_czat_przeniesiony` bez zmiany zachowania;
- **krok 7 (D123):** poprawki 7 błędów (każdy najpierw z nieprzechodzącym testem) i zasada konfliktu – 409 `karta_zajeta` zamiast przerywania pracy, karencja 60 s po obrazie z rozmowy, powrót czatu dopiero przy wolnej pamięci karty, `/v1` z 503 `server_busy`;
- **krok 8:** czekanie w przeglądarce – ponawianie co 1 s z przyciskiem „Anuluj czekanie” i powód zamiast „Najpierw załaduj model”;
- **krok 9 (D124):** reguła RAM – głos przenosi czat na procesor tylko wtedy, gdy zostaną 2 GB wolnego RAM.

Testy: 478 → 523 (pytest), testy UI bez błędów. Sprawdzone na żywo 2026-12-19: po jednej krótkiej próbie każdego silnika (czat GGUF, wyszukiwanie po znaczeniu, obraz, czytanie, muzyka) i jedna próba konfliktu (obraz w trakcie czytania) – wszystko działa.

---

## Dodatek: dziennik etapów

Plany i wyniki etapów w brzmieniu z dawnego `PLAN.md` (sekcje 2–6b), pisane na bieżąco w trakcie prac. Sformułowania „czeka na ręczny test” opisują stan z dnia wpisu; użytkownik potwierdzał kolejne etapy przed przejściem dalej.

### 2. Etap 0 - środowisko (ok. pół dnia)

1. `uv venv --python 3.12 .venv`
2. Instalacja PyTorch z CUDA z indeksu pytorch.org (najnowsze koła CUDA 12.x/13.x obsługiwane przez sterownik 610.88). Sprawdzenie: `torch.cuda.is_available()`, nazwa GPU.
3. Instalacja reszty: `transformers accelerate bitsandbytes huggingface_hub fastapi uvicorn psutil pytest`.
4. Test bitsandbytes na Windows: załadowanie małego modelu w 4-bit.
5. `requirements.txt` z przypiętymi wersjami, które zadziałały; instrukcja instalacji w `README.md`.
6. Pobranie do `static/lib/` lokalnych kopii: `marked.js`, `DOMPurify`, `highlight.js` (+ jeden motyw jasny i jeden ciemny).

**Kryterium ukończenia:** z `.venv` model ładuje się na GPU w 4-bit i generuje tekst.

#### Wynik etapu 0 (2026-10-19): ukończony ✅

- Python 3.12.13 (uv), torch 2.14.1+cu130, transformers 5.20.2, huggingface-hub 2.2.0, bitsandbytes 0.50.2: wersje przypięte w `requirements.txt`.
- `static/lib/`: marked 18.0.14 (`marked.umd.js`), DOMPurify 3.4.16, highlight.js 11.12.0 + motywy github / github-dark.
- Test na Qwen2.5-0.5B-Instruct: pobranie z filtrem P1 daje 9 plików, w tym `merges.txt` i `vocab.json`, więc P1 jest potrzebne.
- **Pomiar (0,5 B, po rozgrzaniu):** 4-bit 24,6 tok/s przy 0,46 GB VRAM; FP16 37,6 tok/s przy 0,93 GB. Po wyładowaniu zostaje 0,008 GB VRAM, czyli zwalnianie działa.
- **Ustalenia ważne dla kolejnych etapów:**
  1. huggingface-hub 2.x w trybie offline uznaje snapshot pobrany z `allow_patterns` za niekompletny i zgłasza `IncompleteSnapshotError`. **Przy ładowaniu nie używamy `snapshot_download`.** Ścieżkę bierzemy z `refs/main` → `snapshots/<hash>` albo ze `scan_cache_dir`.
  2. transformers 5 przy ładowaniu raportuje postęp wag („Loading weights x/290”), co da się wykorzystać do prawdziwego paska ładowania (ryzyko z sekcji 7 maleje).
  3. Dla małych modeli 4-bit jest ok. 35% wolniejszy od FP16 (narzut dekwantyzacji); patrz decyzja P9.
  4. Pierwsze uruchomienia po instalacji były 3-4× wolniejsze (CPU zajęte, najpewniej przez skanowanie `.venv` w Defenderze); opisane w README.

### 3. Etap 1 - szkielet + czat strumieniowy

#### Backend
- **`app.py`**: FastAPI, `StaticFiles` dla `static/`, nasłuch tylko na `127.0.0.1`, po starcie `webbrowser.open`. Zmienne środowiskowe z D7 ustawiane przed importem `transformers`/`huggingface_hub`. Trasy: `/api/silnik/*`, `/api/czat`, `/api/czat/stop`.
- **`silnik.py`** (klasa `Silnik`, jedna instancja):
  - `zaladuj(sciezka, kwantyzacja, device_map="auto")`, gdzie kwantyzacja to `BitsAndBytesConfig` (NF4 / 8-bit / brak); `trust_remote_code=False`
  - `wyladuj()`: `del model, tokenizer`, `gc.collect()`, `torch.cuda.empty_cache()`
  - `status()`: nazwa modelu, stan (`brak` / `laduje` / `gotowy` / `generuje` / `blad`), VRAM (`torch.cuda.mem_get_info`), RAM (`psutil`)
  - `generuj(wiadomosci, parametry)`: `apply_chat_template` → `model.generate` w osobnym wątku z `TextIteratorStreamer`; generator zwracający kolejne fragmenty
  - `StoppingCriteria` z flagą `threading.Event`, ustawianą przez `/api/czat/stop`
  - liczenie tokenów i obcinanie najstarszych wiadomości przy przepełnieniu (prompt systemowy zostaje)
  - blokady: jeden model, jedno generowanie (`threading.Lock`); drugie żądanie dostaje 409
  - obsługa `torch.cuda.OutOfMemoryError`: zwolnienie pamięci i czytelny komunikat z sugestią 4-bit lub mniejszego modelu
  - brak CUDA: praca na CPU (bez bitsandbytes) i komunikat w UI
- **SSE**: `StreamingResponse` z `text/event-stream`; zdarzenia `token`, `koniec` (z liczbą tokenów), `blad`.

#### Frontend
- `index.html` + `style.css`: układ z sekcji 4.1 (panel boczny, górny pasek, obszar wiadomości, pole wpisywania), ciemny motyw, Segoe UI, jeden kolor akcentu.
- `app.js`:
  - wysyłanie przez `fetch` + czytanie strumienia (`EventSource` nie obsługuje POST)
  - renderowanie Markdown: `marked` → `DOMPurify.sanitize` → `highlight.js`; przycisk Kopiuj przy blokach kodu
  - Stop / Esc, Enter wysyła, Shift+Enter nowa linia
  - Ponów (ostatnia odpowiedź), Edytuj (P5)
  - licznik tokenów `1 240 / 8 192` z ostrzeżeniem
  - stany: model się ładuje (blokada pola), brak modelu, brak CUDA, OOM
- Rozmowa w etapie 1 żyje tylko w pamięci przeglądarki; zapis dochodzi w etapie 3.
- Na razie tymczasowa lista modeli = foldery w `modele/`.

**Kryterium ukończenia:** z poziomu przeglądarki ładuję model P6 w 4-bit, rozmawiam ze strumieniowaniem, Stop przerywa w czasie poniżej 1 s, Wyładuj zwalnia VRAM (widać we wskaźniku).

#### Wynik etapu 1 (2026-10-19): kod gotowy, czeka na ręczny test w przeglądarce

- Pliki: `app.py`, `silnik.py`, `modele.py` (lista lokalnych), `static/index.html`, `static/app.js`, `static/style.css`, `start.bat`, `tests/` (36 testów: logika, lista modeli, API z atrapą silnika, integracja na GPU), `pytest.ini`.
- Sprawdzone automatycznie: ładowanie (auto/4-bit), strumień SSE przez HTTP, Stop < 1 s (`przerwano: true`), 409 przy drugim żądaniu i przy wyładowaniu w trakcie generowania, przycinanie kontekstu, zwalnianie VRAM, rozmiar modelu na dysku.
- Nie sprawdzone: wygląd i obsługa w przeglądarce (renderowanie Markdown, Kopiuj, Edytuj, Ponów, Esc, licznik). To ręczny test użytkownika.
- **Ustalenia:**
  1. transformers 5 nie ma `hf_device_map`. Offload do RAM wykrywamy po urządzeniach parametrów (`czesc_na_cpu`), a UI pokazuje „częściowo w RAM” z wyjaśnieniem. Przypadek z życia: gra (Cities: Skylines II) zajmowała 3,3 GB VRAM, tryb auto wybrał 4-bit, a drugi model trafił do RAM.
  2. huggingface-hub 2.x trzyma wagi we **wspólnym magazynie** `modele/blobs/`, a `models--*/blobs/*` to dowiązania do niego. Rozmiar liczymy, idąc za dowiązaniami, z deduplikacją po inode. **Etap 2:** łączne zajęte miejsce i odinstalowanie muszą to uwzględniać (sprawdzić, czy `delete_revisions` usuwa też plik ze wspólnego magazynu).
  3. Szablon Qwen2.5 bez promptu systemowego dokleja „You are Qwen, created by Alibaba Cloud…”. Rozwiązane decyzją D16 i pokryte testem.
  4. curl w Git Bash psuje polskie znaki w `-d`; przy testach ręcznych treść żądania trzeba wysyłać z pliku (`--data-binary @plik`).

### 4. Etap 2 - menedżer modeli

- **`modele.py`**:
  - `szukaj(q, sort, limit_rozmiaru)`: `HfApi.list_models(search=q, pipeline_tag="text-generation", sort=..., expand=[safetensors, downloads, likes, lastModified, gated, cardData/licencja])`. Liczba parametrów pochodzi z metadanych safetensors w wyniku listy; `get_safetensors_metadata` tylko jako uzupełnienie dla pojedynczego modelu.
  - **ocena dopasowania**: szacunek pamięci 4-bit ≈ `parametry × 0,55 B` + ok. 0,8 GB na kontekst i narzut CUDA:
    - 🟢 wynik ≤ wolny VRAM
    - 🟡 wynik ≤ VRAM + dostępny RAM (minus zapas na system)
    - 🔴 więcej
    - progi w jednym miejscu w kodzie, do kalibracji na prawdziwych modelach
  - flagi: gated, brak safetensors (P2), wymaga `trust_remote_code` (⚠, np. `auto_map` w `config.json` lub tag `custom_code`), licencja wolna / z ograniczeniami (D8), bez cenzury 🔓 (D9)
  - filtry: tylko bez cenzury (D9), tylko wolne licencje (D8), pokaż gated (domyślnie wyłączony, D10). Dla filtra „bez cenzury” wysyłamy dodatkowe zapytania z frazami `uncensored`/`abliterated` i łączymy wyniki, bo HF nie ma takiego tagu.
  - `pobierz(repo_id)`: osobny proces (P3), `snapshot_download(cache_dir=folder_modeli, allow_patterns=P1, token=...)`, postęp przez własną klasę `tqdm_class` → kolejka → SSE `/api/modele/postep` (procent, MB/s, pozostały czas). Jedno pobieranie naraz.
  - `lista()`: `scan_cache_dir(folder_modeli)` + liczba parametrów z `config.json`/safetensors + data pobrania; łączne zajęte i wolne miejsce na dysku (`psutil.disk_usage`)
  - `usun(repo_id)` (Odinstaluj, D11): `delete_revisions(...).execute()` + usunięcie zapisanych metadanych; nie wolno usunąć załadowanego modelu
  - przy instalacji zapisujemy metadane z HF (`model_info` z `cardData`, `safetensors`, `siblings`, tagi, model bazowy) do `metadane.json` obok modelu, żeby szczegóły działały offline
  - `szczegoly(repo_id)` (D12), wspólny format dla HF i modeli zainstalowanych:
    - **dane techniczne**: parametry, architektura i `model_type` z `config.json`, maks. kontekst, licencja (z linkiem), autor, data utworzenia i aktualizacji, pobrania i polubienia, tagi, języki
    - **pamięć i dopasowanie**: szacunek VRAM/RAM dla 4-bit, 8-bit i bez kwantyzacji, z oceną 🟢🟡🔴 dla każdej opcji
    - **opis**: README (karta modelu) bez nagłówka YAML; z HF online, dla zainstalowanych z dysku
    - **pliki i pochodzenie**: lista plików z rozmiarami, przy czym pliki pomijane przez P1 są wyszarzone; model bazowy (`base_model` z karty) i rodzaj pochodnej (fine-tune, abliterated, quantized, merge), z linkiem do modelu bazowego
    - dla wyników z HF `config.json` i README pobieramy na żądanie (`hf_hub_download` do pamięci podręcznej aplikacji, nie do folderu modeli)
- Trasy: `/api/modele`, `/api/hf/szukaj`, `GET /api/hf/model/{repo_id}` (szczegóły z HF), `GET /api/modele/{id}/szczegoly` (szczegóły zainstalowanego), `/api/modele/pobierz`, `/api/modele/postep`, `DELETE /api/modele/{id}`, „Pokaż folder” (`os.startfile`).
- **UI** (ekran „Modele” z sekcji 4.2): zakładki Zainstalowane / Szukaj na HF, tabela, siatka kart z plakietkami, pasek instalacji z ✕, dialog zgody na `trust_remote_code`.
  - **przyciski w wierszu / na karcie**: Zainstaluj (wynik HF; po instalacji zmienia się w „Zainstalowany ✓”), Odinstaluj + Załaduj/Wyładuj (zainstalowane), Więcej (oba miejsca)
  - **okno „Więcej”**: modal `<dialog>` z `aria-modal`, focus w oknie, zamykanie ✕, Esc lub kliknięciem w tło; cztery sekcje D12 jako nagłówki z przewijaną treścią; na dole ten sam przycisk akcji co w wierszu (Zainstaluj / Załaduj / Odinstaluj); README renderowany przez `marked` + DOMPurify, obrazki z zewnątrz blokowane offline
  - **potwierdzenie odinstalowania**: „Odinstalować *nazwa*? Zostanie zwolnione X GB.” → [Anuluj] [Odinstaluj]
- Pobieranie w trybie online (wyjątek od `HF_HUB_OFFLINE` w D7, ustawiany tylko w procesie pobierania).
- Stany: brak internetu (wyszukiwarka nieaktywna, czat działa), model gated bez tokenu (instrukcja: zaakceptuj licencję na stronie modelu i dodaj token w Ustawieniach), pusty ekran z przyciskiem „Znajdź pierwszy model”.
- Lista modeli w górnym pasku czatu (▼) korzysta już z `/api/modele`.

#### Wynik etapu 2 (2026-10-20): kod gotowy, czeka na ręczny test w przeglądarce

- Nowe pliki: `pamiec.py` (szacunki pamięci bez torch), `pobieranie.py` (instalacja w osobnym procesie), `static/modele.js`; przebudowane `modele.py`, `app.py`, `index.html`, `style.css`.
- Testy: 70 (w tym 2 sieciowe `-m siec`: prawdziwa instalacja, odinstalowanie bez resztek, anulowanie ze sprzątaniem `.incomplete`).
- **Ustalenia i zmiany:**
  1. huggingface-hub 2.x **nie wznawia przerwanego pliku**: decyzja D17 (wznawianie po plikach).
  2. Wśród wyników dominują repo GGUF: decyzja D18 (filtr `safetensors`). Repo MLX/ONNX też oznaczane jako nieobsługiwane; NVFP4/AWQ/FP8 jako „wstępnie skwantowany”.
  3. **P1 rozszerzone o `*.jinja`**: nowsze modele (Qwen3) trzymają szablon czatu w `chat_template.jinja`; bez niego model by się nie uruchomił.
  4. **Błąd znaleziony testem:** `delete_revisions` usuwa commit we wszystkich repo, więc kopia modelu z tą samą historią zniknęłaby razem z nim. Strategia usuwania liczona teraz tylko dla jednego repo.
  5. **D7 inaczej technicznie:** globalne `HF_HUB_OFFLINE=1` blokowało też wyszukiwanie. Zamiast tego silnik ładuje z `local_files_only=True` (żadnej sieci przy ładowaniu i czacie), a pobieranie działa w osobnym procesie. Cel D7 bez zmian.
  6. Szacunki pamięci: wagi z uwzględnieniem niekwantyzowanych osadzeń (zgodne z pomiarem z etapu 0: 0,46 GB dla 0,5 B w 4-bit), cache KV dla rozmowy 4 096 tokenów, narzut 0,5 GB. Model 4 B w 4-bit: 3,7 GB, czyli „mieści się” (zgodnie ze specyfikacją). **Do kalibracji** na prawdziwym modelu 3-4 B.
  7. Model z własnym kodem: zgoda przy instalacji (dopiero wtedy pobierane są pliki `*.py`), zapisana w metadanych; bez niej ładowanie zwraca 409.
  8. Token HF jeszcze nieobsługiwany (etap 3): modele gated mają przycisk „Wymaga tokenu”.
- **Uzupełnienia 2026-10-20** (D19-D24): język polski (domyślny prompt, plakietka i filtr), sortowanie „Najnowsze” i „Pokaż więcej”, 4 nowe filtry, 4 zabezpieczenia, nowy moduł `bezpieczenstwo.py`. Testy: 94 (w tym 2 sieciowe). Przy okazji: okno „Więcej” dla modeli gated już nie zgłasza błędu.

**Kryterium ukończenia:** wyszukuję, instaluję przyciskiem z paskiem postępu, przerywam i wznawiam, ładuję z listy, odinstalowuję przyciskiem (miejsce na dysku faktycznie się zwalnia); okno „Więcej” pokazuje cztery sekcje dla modelu z HF i dla zainstalowanego, także offline; plakietki zgadzają się z rzeczywistym zachowaniem dla 3 modeli testowych (mały, ok. 3 B, ok. 7 B).

### 5. Etap 3 - historia, parametry, ustawienia → wersja 1.0

- **`baza.py`** (`sqlite3`, plik `dane/czatai.db`, tryb WAL). Tabele:
  - `rozmowy(id, tytul, model, parametry_json, utworzono, zmieniono)`
  - `wiadomosci(id, rozmowa_id, rola, tresc, tokeny, utworzono)`
  - `szablony_promptu(id, nazwa, tresc)`
  - `ustawienia(klucz, wartosc)`
  - wyszukiwanie po treści przez FTS5 (dostępne w `sqlite3` w Pythonie 3.12 na Windows); zwykłe `LIKE` jako wyjście awaryjne
  - prosty mechanizm migracji schematu (`PRAGMA user_version`)
- Czat zapisuje wiadomości na bieżąco; tytuł z pierwszej wiadomości (obcięty do ok. 50 znaków); przy rozmowie zapisane model i parametry.
- **Panel boczny**: grupowanie Dziś / Wczoraj / Ostatnie 7 dni / Starsze, wyszukiwanie, zmiana nazwy, usuwanie z potwierdzeniem, eksport `.md`.
- **Panel parametrów** (⚙, wysuwany z prawej): prompt systemowy + szablony (zapisz / wybierz / usuń), temperatura, top_p, top_k, max_new_tokens, repetition_penalty, „Przywróć domyślne”.
- **Ekran Ustawienia**: folder modeli (z ostrzeżeniem, że modele ze starego folderu przestaną być widoczne), token HF (maskowany, przyciski Zmień / Usuń / Sprawdź przez `whoami`), domyślna kwantyzacja, domyślne parametry, maks. długość kontekstu (P4), motyw jasny / ciemny / systemowy, kolor akcentu (D13) z podglądem na żywo. Kontrast każdego koloru akcentu sprawdzony w obu motywach (WCAG AA).
- **Dostępność (WCAG 2.1 AA)**: kontrast w obu motywach, pełna obsługa klawiaturą, `aria-live` dla strumienia i komunikatów, etykiety ARIA, widoczny focus.
- `README.md`: instalacja, uruchamianie, rozwiązywanie problemów (CUDA, OOM, gated).

**Kryterium ukończenia:** wszystkie punkty z sekcji 3 specyfikacji odhaczone, testy `pytest` zielone, ręczny przegląd stanów z sekcji 4.3.

#### Wynik etapu 3 (2026-10-20): kod gotowy, czeka na ręczny test w przeglądarce

- Nowe: `baza.py` (SQLite, FTS5 na tekście znormalizowanym - wyszukiwanie bez polskich znaków, także ł→l), `static/ustawienia.js`; trasy `/api/rozmowy…` (lista, wyszukiwanie, zapis, zmiana nazwy, usunięcie, eksport `.md`), `/api/szablony`, `/api/ustawienia` (+ sprawdzenie tokenu); opcja `--dane` (osobny folder danych do testów).
- Interfejs: historia w panelu bocznym (Dziś / Wczoraj / 7 dni / 30 dni / Starsze, wyszukiwanie z zaznaczeniem trafienia, zmiana nazwy w miejscu, eksport, usuwanie z potwierdzeniem); panel parametrów rozmowy (szablony, prompt, 5 suwaków z opisami, przywróć domyślne) - prompt i parametry zapisywane przy rozmowie; ekran Ustawień (folder modeli, token HF z maską, kwantyzacja, maks. kontekst, domyślny prompt i parametry, sprzęt, prywatność, motyw, akcent z podglądem); motyw jasny (wszystkie kolory jako zmienne CSS; kontrast WCAG AA sprawdzony skryptem dla obu motywów i 5 akcentów).
- Prompt z przeglądarki (D19, przed etapem 3 w localStorage) przenoszony jednorazowo do bazy.
- Testy: 117 (+2 sieciowe); dodatkowo test interfejsu w jsdom na prawdziwym serwerze (26 sprawdzeń: historia, wyszukiwanie, panel, szablony, ustawienia, motyw, token, usuwanie).
- **Znaleziony i naprawiony błąd z etapu 2** (D28): model, który w 4-bit nie mieścił się w VRAM, „ładował się”, ale nie generował (Bielik-Minitron-7B zainstalowany przez użytkownika).

### 6. Etap 4 - głos (wersja 1.1)

#### Decyzje (2026-10-20)

D29–D33 (zakres, rozpoznawanie mowy, urządzenie, głos, zachowanie przy zajętej karcie) – zob. [rejestr decyzji](ANALIZA.md#dodatek-a-rejestr-decyzji).

#### Wynik kroku 0 (pomiar 2026-10-20, RTX 3050 4 GB, i7-13620H)

- Biblioteki: faster-whisper 1.2.1, ctranslate2 4.8.3, piper-tts 1.8.0, onnxruntime 1.31.0. **PyAV przypięty do 18.1.0** - w 19.x usunięto parametr używany przez faster-whisper (`metadata_errors`).
- Whisper na karcie wymaga bibliotek **CUDA 12** (`nvidia-cublas-cu12`, `nvidia-cudnn-cu12`, ok. 1,3 GB) - CTranslate2 nie korzysta z CUDA 13 dołączonego do PyTorch; foldery z DLL dodawane do ścieżki przed importem.
- Rozpoznanie 6,6 s polskiej mowy: **turbo na karcie `int8_float16` - 0,7 s, 1,17 GB VRAM** (`float16`: 2,2 GB, nie szybciej); turbo na procesorze - 19-25 s; small na procesorze - 1,5-6 s z błędami; medium na procesorze - 16 s.
- **Filtr ciszy (VAD) gubił pierwsze słowa** („Dzień dobry”) - domyślnie wyłączony; nagranie i tak trwa tylko tyle, ile użytkownik mówi.
- Piper bass-high: **8× szybciej niż czas rzeczywisty** (6,6 s mowy w 0,76 s); darkman-medium ok. 2,4×.
- Model Whisper w formacie CTranslate2 to plik `model.bin` - to NIE jest pickle; przy instalacji modeli głosowych dopuszczony, ze sprawdzeniem nagłówka (pickle zaczyna się od 0x80, zip od „PK”).

#### Kroki

0. **Sprawdzenie wykonalności (pomiar na tym laptopie)**: instalacja `faster-whisper`, `piper-tts`; czy CTranslate2 widzi kartę (wymaga cuBLAS 12 + cuDNN 9 - pakiety `nvidia-cublas-cu12`, `nvidia-cudnn-cu12`, ok. 1-1,5 GB); czas rozpoznania 5-10 s polskiej wypowiedzi (turbo: karta vs procesor) i zużycie VRAM; czas syntezy zdania głosem bass. Wyniki zdecydują o progach i domyślnych ustawieniach.
1. **`glos.py`**: menedżer modeli głosowych - pobieranie (ten sam mechanizm co modele czatu: osobny proces, postęp, SHA-256) do `modele/glos/`; `rozpoznaj(audio) -> tekst` (faster-whisper, VAD z biblioteki, język pl); `syntezuj(tekst, glos, tempo) -> WAV` (Piper); przygotowanie tekstu do czytania (bez bloków kodu, Markdown → zwykły tekst, skróty i liczby zostawiamy Piperowi).
2. **API**: `POST /api/glos/rozpoznaj` (plik audio z przeglądarki, webm/opus - dekodowanie przez PyAV z faster-whisper), `POST /api/glos/mow` (tekst → WAV), `GET /api/glos/stan` (zainstalowane modele, urządzenie, czy załadowany), instalacja/odinstalowanie modeli głosowych.
3. **Interfejs**: przycisk mikrofonu przy polu wiadomości (kliknij - mów - kliknij; skrót Ctrl+M; wskaźnik nagrywania i poziomu dźwięku; Esc anuluje), przycisk „Przeczytaj”/„Zatrzymaj” przy odpowiedzi, przełącznik „Czytaj odpowiedzi automatycznie”; Ustawienia → sekcja **Głos**: model Whisper, urządzenie, język, głos z odsłuchem, tempo, instalacja brakujących modeli.
4. **Stany**: brak mikrofonu / brak zgody przeglądarki na mikrofon (instrukcja), modele głosowe niezainstalowane (przycisk instalacji), model czatu zajmuje kartę (Whisper na procesorze), błąd rozpoznania.
5. **Testy**: rozpoznanie nagranego polskiego zdania (plik testowy wygenerowany Piperem → Whisper → porównanie tekstu), oczyszczanie tekstu do czytania, API z atrapami, test interfejsu w jsdom (przyciski, stany).

**Kryterium ukończenia:** dyktuję po polsku i tekst trafia do pola w kilka sekund; odpowiedź czyta się głosem bass; przy załadowanym dużym modelu czatu Whisper sam przechodzi na procesor; wszystko działa bez internetu po zainstalowaniu modeli głosowych.

#### Wynik etapu 4 (2026-10-20): kod gotowy, czeka na ręczny test (mikrofon)

- Nowe: `glos.py` (katalog modeli głosowych, wybór urządzenia D31/D33, rozpoznawanie, synteza, tekst do czytania i podział na fragmenty), `static/glos.js` (mikrofon z poziomem dźwięku, Ctrl+M / Esc, „Przeczytaj”/„Zatrzymaj”, czytanie fragmentami z pobieraniem następnego w trakcie odtwarzania, automatyczne czytanie, sekcja Głos w Ustawieniach z instalacją i odsłuchem); trasy `/api/glos/…`; instalacja modeli głosowych tym samym procesem co modele czatu (wzorce plików, SHA-256, kontrola, że `.bin` nie jest pickle).
- Zainstalowane w `modele/glos/`: Whisper large-v3-turbo i głos bass (przez API aplikacji, z weryfikacją).
- Sprawdzone na prawdziwym serwerze: rozpoznanie na karcie 0,9 s; przy Bieliku-7B zajmującym kartę automatycznie procesor z komunikatem; synteza ok. 0,9 s na zdanie; tekst do czytania bez kodu i linków.
- Testy: 128 (+3 sieciowe, w tym prawdziwa instalacja głosu i Whispera z drogą mowa → tekst); testy interfejsu w jsdom przeniesione do `tests/ui/` (41 sprawdzeń, etap 3 i 4). Mikrofonu nie da się sprawdzić automatycznie.
- **Znalezione i naprawione przy okazji:**
  1. **D34 - dławienie energetyczne Windows**: serwer działający w tle (okno konsoli nieaktywne) był przenoszony na wolne rdzenie. Wyłączone przy starcie (`SetProcessInformation`, ProcessPowerThrottling). Efekt: synteza 6,5-11,7 s → 0,9 s; Bielik-7B 3,5 → 7,4 tok/s; Whisper turbo na procesorze 22-34 s → 5-8 s. Prawdopodobnie ta sama przyczyna co wolne pierwsze pomiary w etapie 0.
  2. Komunikaty o błędach znikały po 1,5 s (nadpisywał je cykliczny status silnika) - teraz komunikat po akcji ma pierwszeństwo przez 10 s.
  3. Suwak tempa w Ustawieniach cofał się do starej wartości (odpowiedź na wcześniejszy zapis nadpisywała go w trakcie przesuwania).

### 6b. Przegląd Rady (2026-10-20/21): etapy 0-2 i pomiar P0

Sesja `/council` (Architekt, Tuner, Sceptyk, Zwiadowca): `.claude/council/sessions/przeglad-kodu-ulepszenia-20261020-2053/` (design.md, prd.md, plan.md). Wdrożone etapy 0-2 i pomiar; etapy 3-6 czekają na decyzję.

- **Etap 0 - bezpieczeństwo (D36):**
  - straż hosta w `app.py`: Host, Origin i nagłówek `X-CzatAI`; nagłówek dodany do wszystkich `fetch` w `static/`;
  - `modele.sprawdz_repo_id` + ponowne sprawdzenie ścieżek przed `rmtree`/`unlink`;
  - limit nagrania liczony w trakcie odbioru (413);
  - ostrzeżenie w konsoli przy `trust_remote_code`.
  - Sprawdzone ręcznie: obcy Host → 400, obcy Origin → 403, POST bez nagłówka → 403, `DELETE /api/modele/x%5C..%5C..%5Cstatic` → 404 (folder nietknięty).
- **Etap 1 - stan silnika (D37):**
  - blokada przejść stanu w `silnik.py`;
  - osobna kopia tokenizera dla `/api/tokeny`;
  - `_blokada_repo` w `app.py` (odinstaluj / ładuj / instaluj).
  - Sprawdzone na prawdziwym serwerze z Bielikiem: drugie ładowanie, odinstalowanie w trakcie ładowania, wyładowanie, ładowanie i drugi czat w trakcie generowania → 409; 80 × `/api/tokeny` w trakcie generowania bez błędu; po wyładowaniu karta pusta.
- **Etap 2 - stabilność i szybkie zyski:**
  - sprzątanie pamięci karty poza `except` (ponowna próba w trybie auto i po braku pamięci przy generowaniu);
  - proces pobierania kończy się razem z aplikacją (pilnuje PID aplikacji);
  - przycinanie rozmowy z wyszukiwaniem binarnym, dające identyczne wyniki jak dotąd (sprawdzone na 20 000 losowych rozmów);
  - limit 5000 wiadomości w żądaniu;
  - ostrzeżenie o przelewie (D38);
  - Whisper liczy na rdzeniach P (`sprzet.rdzenie_wydajne`, i7-13620H: 6 z 10).
  - **Pominięte świadomie:** jawne `attn_implementation="sdpa"` (zysk ≈ 0, ryzyko dla modeli z własnym kodem).
- **Pomiar P0** (`narzedzia/pomiar.py`, wynik `dane/pomiary/pomiar-20261021-0037.json`; Bielik-Minitron 7,5 B, auto → 4-bit):

  | kontekst | 1. token | tok/s | pamięć współdzielona (RAM) |
  |---|---|---|---|
  | 256 | 5,6 s | 5,5 | 884 MiB |
  | 1024 | 24 s | 2,5 | 1148 MiB |
  | 2048 | 44 s | 1,5 | 1326 MiB |
  | 4096 | 79 s | 0,9 | 1854 MiB |

  Hipoteza potwierdzona: model w 4-bit nie mieści się w 4 GB nawet przy krótkiej rozmowie (szczyt torch 4,5-5,4 GB), sterownik WDDM po cichu przelewa nadmiar do RAM. Dlatego transformers + bitsandbytes nie da ≥ 4096 kontekstu dla 7-8 B na tej karcie.
- **Pomiar P0, część B** (llama-server b11669, `Bielik-Minitron-7B-v3.0-Instruct-GGUF` Q4_K_M; binarki i model zweryfikowane SHA-256; `narzedzia/llama/`, wyniki `dane/pomiary/pomiar-20261021-1136.json` i `-1144.json`):

  | konfiguracja (kontekst 4096) | 1. token | tok/s | karta | tok/s przy 512 |
  |---|---|---|---|---|
  | transformers 4-bit (obecnie) | 79 s | 0,9 | 3956 MiB + 1854 MiB w RAM | 5,5 (256) |
  | CUDA `--fit` (margines domyślny 1 GB), KV q8_0, fa | 6,0 s | 8,4 | 2401 MiB | 14,6 |
  | CUDA `--fit -fitt 384`, KV q8_0, fa | **5,4 s** | **11,7** | 3051 MiB | **18,3** |
  | Vulkan `--fit -fitt 384`, KV q8_0, fa | 5,9 s | 11,5 | 3074 MiB | 17,7 |
  | CUDA KV f16 / bez flash-attn | 6,0 s / 8,6 s | 7,7 / 9,5 | | |

  - Kryterium 1 (≥ 8 tok/s przy 4096) spełnione: 11,7 tok/s.
  - Kryterium 2 (spadek 512→4096 < 25%) niespełnione: −36%; dla porównania transformers −84% przy 256→4096.
  - CUDA jest szybsza od Vulkana tylko o ~2%, więc według kryterium Rady (≥ 15%) domyślny wariant to **Vulkan**: 30 MiB zamiast 550 MiB, działa też na kartach AMD i Intel.
  - Skwantowany cache V wymaga flash-attn (bez fa serwer odmawia startu).
  - Margines `--fit-target` 384 MiB daje +40% tempa względem domyślnego.
- Testy: 131 zaliczonych, 6 pominiętych (GPU) - przed etapem 0, po etapie 0 i po etapach 1-2.

#### Etapy 3-6 (2026-10-21, decyzja użytkownika „Kontynuuj etapy 3-6”)

- **Etap 3 - platforma i profil v2:**
  - `platforma.py` przejmuje kod zależny od Windows: dławienie EcoQoS, kończenie drzewa procesów przez psutil zamiast `taskkill`, Job Object;
  - profil sprzętu v2 dodaje `typ` (cuda | metal | cpu) i `rdzenie_wydajne`; profil v1 migruje bez ponownego pomiaru pamięci, a uszkodzony plik nie blokuje startu;
  - `sprzet.pamiec_karty()` odczytuje pamięć karty przez NVML ze sterownika, bez kontekstu CUDA w procesie aplikacji, który zabrałby 0,3-0,5 GB llama-serverowi.
  - **Pominięte:** zmiana nazwy ustawienia `glos_urzadzenie: cuda` na `auto/gpu`, bo nic nie zmienia na Windows; dostawca Metal to szkic oznaczony `shortcut`.
- **Etap 4 - fasada i backendy:**
  - `silnik.py` to fasada: stan, blokady, przycinanie i szablon systemowy; generowanie w wątku fasady przez kolejkę;
  - `backend_transformers.py` dostał kod transformers bez zmiany zachowania;
  - kontrakt backendu jest opisany w nagłówku `silnik.py`.
  - **Uproszczone względem projektu:** nie powstał osobny `planer.py`. Wybór pliku GGUF i ocena dopasowania GGUF są w `modele.py` (`wybierz_plik_gguf`, `ocena_gguf`), a ścieżka transformers liczy jak dotąd (`pamiec.py`).
- **Etap 5 - silnik llama.cpp (D39):**
  - `llama_manifest.py`: wydanie b11669, wariant Windows Vulkan; SHA-256 archiwum zgodne z `digest` GitHuba oraz SHA-256 każdego z 24 potrzebnych plików; bez innych narzędzi i backendu RPC.
  - `llama_serwer.py`: instalacja na kliknięcie do `dane/llama/b11669-win-vulkan-x64/`; rozpakowanie tylko plików z listy (bez zip-slip); ponowna weryfikacja przed każdym startem.
  - `plik_gguf.py`: kontrola nagłówka w Pythonie przed parserem C++ (liczniki, długości napisów, szablon ≤ 64 KB, przesunięcia tensorów) i odczyt szablonu, BOS/EOS, kontekstu. Plik 4,3 GB czyta w 0,04 s; 5 spreparowanych nagłówków odrzuconych.
  - `backend_llamacpp.py` uruchamia proces z flagami:
    - `127.0.0.1`, losowy port, klucz w `LLAMA_API_KEY`;
    - `--no-webui --no-slots --no-agent --no-jinja`;
    - `--fit on -fitt 384 -ctk/-ctv q8_0 -fa on`, `-t` = rdzenie P, `--cache-reuse 256`;
    - czyste PATH, Job Object.
  - Szablon czatu renderowany w piaskownicy Jinja (`ImmutableSandboxedEnvironment`); tokenizacja przez `/tokenize` z `parse_special`; strumień `/completion`; przerwanie zamyka połączenie.
  - `modele.py` i `pobieranie.py`:
    - wyszukiwanie GGUF przez osobne zapytania z filtrem `gguf`, bez znacznika text-generation, którego wiele repozytoriów GGUF nie ma;
    - wybór jednego pliku kwantyzacji (Q4_K_M, jeśli mieści się w budżecie karta + RAM; bez mmproj, imatrix i plików dzielonych);
    - SHA-256 i kontrola nagłówka po pobraniu;
    - lista zainstalowanych i okno „Więcej” obsługują format GGUF.
- **Etap 6 - API i interfejs:**
  - `/api/llama/stan|zainstaluj` i `DELETE /api/llama`;
  - `status` ma pole `silnik`;
  - Ustawienia mają sekcję „Silnik GGUF (llama.cpp)”;
  - wyszukiwarka ma filtr „Pokaż modele GGUF” (domyślnie włączony) i plakietkę „GGUF Q4_K_M”.
  - **Pominięte:** odczyt liczby warstw na karcie, bo llama-server nie wypisuje jej przy domyślnym poziomie logów.
- **Sprawdzone na prawdziwym serwerze:**
  - wyszukiwanie znajduje GGUF (np. `mradermacher/Bielik-Minitron-7B-v3.0-Instruct-heretic-GGUF`);
  - instalacja przez aplikację pobrała tylko `Q4_K_M.gguf` i README, weryfikacja SHA-256 i nagłówka przeszła;
  - model ładuje się w 10 s, odpowiada po polsku z prędkością **15,6 tok/s** (kontekst 8192);
  - przerwanie i wyładowanie działają, karta wraca do 134 MiB.
- Testy: 131 zaliczonych, 6 pominiętych; testy interfejsu jsdom: wszystkie trzy zestawy OK. Zmienione testy: 4 testy wyszukiwania i formatów w `tests/test_modele.py` (D18 → D39).
- **Do zrobienia później:**
  - ~~plakietka „offload” dla GGUF zbyt ostrożna~~ - zrobione: ocena „Płynnie, część w RAM” (`modele.ocena_gguf`, do 50% modelu w RAM), filtr „Tylko działające płynnie”;
  - instalacja silnika z lokalnego pliku zip (bez internetu);
  - wariant macOS (Metal) w manifeście;
  - wybór kwantyzacji GGUF przez użytkownika. Jedyna zmiana w testach: klient testowy wysyła Host `127.0.0.1` i nagłówek `X-CzatAI`.
