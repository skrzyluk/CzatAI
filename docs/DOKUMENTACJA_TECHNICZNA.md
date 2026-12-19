# CzatAI – dokumentacja techniczna

Stan na: 2026-10-22 (commit `41a6722`) · Pozostałe dokumenty: [analiza](ANALIZA.md) · [historia i rozwój](HISTORIA_I_ROZWOJ.md) · kontekst produktu [PRODUCT.md](../PRODUCT.md) · system wyglądu [DESIGN.md](../DESIGN.md)

Ten dokument opisuje, jak aplikacja jest zbudowana i jak z nią pracować: architekturę, moduły, przepływy, API, dane, zabezpieczenia, testy i rozwiązywanie problemów. Numery decyzji (D1–D43, P1–P8) prowadzą do rejestru w [ANALIZA.md](ANALIZA.md#dodatek-a-rejestr-decyzji).

---

## 1. Przegląd

CzatAI to lokalny czat z modelami językowymi o otwartych wagach. Modele są wyszukiwane i pobierane z Hugging Face, a potem działają wyłącznie na komputerze użytkownika. Aplikacja nie filtruje treści, nie wysyła telemetrii, a w czasie rozmowy nie korzysta z sieci. Wyjątkiem jest opcjonalny dostęp modelu do internetu (D42, D43), który użytkownik musi sam włączyć.

| Warstwa | Technologia |
|---|---|
| Serwer | Python 3.12 (venv z `uv`), FastAPI 0.149 + uvicorn, nasłuch tylko na `127.0.0.1:8000` |
| Interfejs | czysty HTML/CSS/JS bez frameworka i bez CDN; lokalne kopie marked 18.0.14, DOMPurify 3.4.16 i highlight.js 11.12.0 |
| Silnik 1: safetensors | PyTorch 2.14.1+cu130, transformers 5.20.2, bitsandbytes 0.50.2 (4-bit NF4, 8-bit), accelerate |
| Silnik 2: GGUF | `llama-server` z llama.cpp b11960 (wariant Vulkan) uruchamiany jako zarządzany podproces |
| Modele | huggingface-hub 2.2.0, struktura pamięci podręcznej HF w folderze `modele/` |
| Dane | SQLite (WAL, FTS5) w `dane/czatai.db` |
| Głos | audio.cpp v0.9.4 (instalowany z aplikacji): rozpoznawanie mowy Parakeet TDT 0.6B v3 Q8 na karcie zintegrowanej albo CPU (D84), synteza z emocjami Chatterbox Q8 na karcie (D55, D56) |
| Testy | pytest 9.1 (markery `gpu`, `siec`), jsdom 24 (testy interfejsu na prawdziwym serwerze) |

Platforma docelowa to Windows 11 z kartą NVIDIA. Aplikacja działa też bez karty, na samym procesorze. Kod zależny od systemu jest zebrany w `platforma.py`, a dla macOS przygotowano miejsce w profilu sprzętu (szkic, D39 i projekt Rady).

## 2. Architektura

```
 Przeglądarka (http://127.0.0.1:8000)
   index.html + app.js / modele.js / ustawienia.js / glos.js / rodzaje.js / podpowiedzi.js
        │  fetch + nagłówek X-CzatAI, strumienie SSE
        ▼
 FastAPI (app.py) ── straż hosta (Host / Origin / X-CzatAI) ── pliki static/ (Cache-Control: no-cache)
   │
   ├─ Silnik (silnik.py) – fasada: stan, blokady, szablon systemowy, przycinanie rozmowy
   │     ├─ backend_transformers.py ── torch / transformers / bitsandbytes (w procesie aplikacji)
   │     └─ backend_llamacpp.py ────── proces llama-server (127.0.0.1, losowy port, klucz API w env, Job Object)
   │                                    ▲ instalacja i weryfikacja: llama_serwer.py + llama_manifest.py, plik_gguf.py
   ├─ internet.py ── pętla narzędzi search / fetch / http, zgody, blokada adresów lokalnych, prywatne.py
   ├─ MenedzerPobierania (pobieranie.py) ── osobny proces: snapshot_download, SHA-256, kontrola nagłówków
   ├─ modele.py ── wyszukiwanie na HF, szczegóły, lista zainstalowanych, odinstalowanie, ikona twórcy
   │     ├─ pamiec.py (szacunki pamięci)   └─ bezpieczenstwo.py (autorzy, analiza kodu, SHA, pickle)
   ├─ glos.py ── katalog modeli audio.cpp (Parakeet, Chatterbox), nagranie do 16 kHz, tekst do czytania
   ├─ SerwerMowy (mowa.py) ── proces audiocpp_server z Chatterboxem (głos z emocjami, karta; D55)
   ├─ rodzaje.py ── rodzaje rozmowy: opis relacji i formy gramatyczne w prompcie systemowym (D53)
   ├─ pliki.py ── folder roboczy rozmowy: odczyt TXT/MD/DOCX/ODT/PDF, dobór fragmentów (BM25), zapis (D73)
   ├─ aktualizacje.py ── aktualizacje zainstalowanych modeli (raz na dobę przy starcie, D75)
   ├─ sprzet.py ── profil sprzętu (nvidia-smi / NVML, RAM, rdzenie P) w dane/sprzet.json
   ├─ platforma.py ── EcoQoS, kończenie drzewa procesów, Job Object
   └─ Baza (baza.py) ── SQLite: rozmowy, wiadomości, FTS5, szablony, ustawienia
```

Zasady architektury:

- **Jeden model i jedno generowanie naraz.** Stan silnika (`brak → laduje → gotowy ↔ generuje`, `* → blad`) zmienia wyłącznie fasada `Silnik`, pod jedną blokadą (D37). Backendy nie mają stanu. Ładują model, liczą tokeny, generują i zwalniają pamięć.
- **Ciężkie albo ryzykowne operacje działają w osobnych procesach.** Pobieranie modelu (`pobieranie.py`) można przerwać, zabijając proces. Proces pilnuje PID aplikacji i kończy się razem z nią. `llama-server` siedzi w Job Object, więc nie zostaje jako sierota, a jego awaria nie zabija serwera FastAPI.
- **Sieć jest potrzebna tylko w wyraźnie oznaczonych miejscach:** wyszukiwanie, instalacja, sprawdzenie tokenu i opcjonalny dostęp modelu do internetu. Ładowanie modelu działa z `local_files_only=True`, a telemetria HF jest wyłączona przez `HF_HUB_DISABLE_TELEMETRY=1` (D7).
- **Polskie nazwy w całym kodzie.** Identyfikatory, komunikaty i komentarze są po polsku. Komentarze odwołują się do decyzji (`D37`, `P3`), a skróty ze znanym ograniczeniem mają komentarz `shortcut:`.

## 3. Moduły serwera

| Plik | Linie | Odpowiedzialność |
|---|---|---|
| [app.py](../app.py) | 878 | Aplikacja FastAPI: straż hosta, wszystkie trasy API, ustawienia domyślne, blokada `_blokada_repo` (odinstalowanie, ładowanie i instalacja się wykluczają), uruchamianie (`main`: argumenty, profil sprzętu, sprzątanie `*.incomplete`, otwarcie przeglądarki) |
| [silnik.py](../silnik.py) | 322 | Fasada silnika: maszyna stanów, `backend_dla(folder)` (wybór backendu po formacie), `z_promptem_systemowym` (D16), `przytnij` (wyszukiwanie binarne, z zachowaniem promptu systemowego), `Generowanie` (kolejka fragmentów, flaga stop), domyślne parametry |
| [pliki.py](../pliki.py) | 549 | Folder roboczy rozmowy (D73, D74, D95 – także XLSX, ODS, CSV z wierszami „Kolumna: wartość”, HTML, RTF, JSON, XML, LOG: `_arkusze`, `_z_html`, `_z_rtf`; narzędzia `plan_narzedzia` i `wykonaj_narzedzie`, `sprawdz_nazwe` z nazwami urządzeń Windows): odczyt plików na strony PDF albo akapity, fragmenty ok. 900 znaków z zakładką 150, pamięć odczytu do zmiany pliku (rozmiar, data), `lista` (stan każdego pliku, także nieobsługiwanych), `fragmenty_do_pytania` (całość albo BM25 w budżecie znaków), `zapisz` (.md/.txt tylko bezpośrednio w folderze, bez nadpisywania bez zgody). Limity: 50 MB na plik i na rozpakowany XML, 300 plików, 3 poziomy podfolderów, bez ukrytych i dowiązań |
| [streszczenie.py](../streszczenie.py) | 110 | Streszczenie zamiast ucinania (D66): `plan` (ile pierwszych wiadomości streścić, z zapasem 40% kontekstu), `streszcz` (kawałkami od najstarszych, gdy zaległość przekracza kontekst), `z_streszczeniem` (streszczenie w prompcie systemowym zamiast tych wiadomości) |
| [backend_transformers.py](../backend_transformers.py) | 265 | Ładowanie safetensors (auto / 4-bit / 8-bit / bez kwantyzacji, D14/D28), test 1 tokenu, dopasowanie kontekstu do wolnej pamięci (min. 1024), ostrzeżenie o przelewie do RAM (D38), strumień `TextStreamer`, sprzątanie po braku pamięci |
| [backend_llamacpp.py](../backend_llamacpp.py) | 220 | Uruchomienie i nadzór `llama-server` (flagi w p. 5.4), szablon czatu w piaskownicy Jinja, `/tokenize`, strumień `/completion`, przerwanie przez zamknięcie połączenia |
| [llama_serwer.py](../llama_serwer.py) | 329 | Instalator programów z przypiętych wydań (`Program`: llama.cpp `LLAMA`, audio.cpp `MOWA`): pobranie archiwum, SHA-256 archiwum i każdego pliku, rozpakowanie tylko plików z listy (także podfoldery, bez zip-slip), ponowna weryfikacja przed każdym startem. `Proces` (D123): wspólna obsługa procesów silników (llama-server czatu i wyszukiwania, sd-server, audiocpp_server mowy, rozpoznawania i muzyki) – wolny port, czyste środowisko z białej listy (`czyste_zmienne`, PATH = folder programu + System32, klucz `LLAMA_API_KEY` tylko w zmiennej), Job Object, czytanie całego wyjścia (`log`, haczyk `przy_linii`), czekanie na gotowość z limitem, opis błędu (`WZORZEC_PAMIECI`, własne komunikaty), `zapytanie`, `zatrzymaj` (wielokrotne) |
| [karta.py](../karta.py) | 202 | Arbiter karty graficznej (D123, D124): kto ma kartę (Studio – obraz, powiększanie, muzyka na karcie; głos z emocjami), co oddać modelowi czatu (jeden rejestr, powrót dokładnie raz), zasada konfliktu (`KartaZajeta` → 409 `karta_zajeta`), karencja 60 s po obrazie i utworze z rozmowy, czekanie na zwolnioną pamięć karty (NVML) przed powrotem czatu, reguła RAM `decyzja()`; bez wątków i FastAPI |
| [audio_manifest.py](../audio_manifest.py) | 28 | Przypięte wydanie audio.cpp v0.9.3 (win-vulkan-x64), sumy SHA-256 archiwum i 12 plików potrzebnych serwerowi z Chatterboxem |
| [mowa.py](../mowa.py) | 283 | `SerwerRozpoznawania` (D84): osobny `audiocpp_server` z Parakeetem na karcie zintegrowanej (`[IGPU]` z `--list-devices`) albo `backend: cpu`, `/v1/audio/transcriptions` (multipart, WAV 16 kHz), konfiguracja w `dane/audiocpp/rozpoznawanie.json`. `SerwerMowy`: uruchomienie `audiocpp_server` na pierwsze żądanie (karta NVIDIA z `--list-devices`, konfiguracja w `dane/audiocpp/serwer.json`, biblioteka głosów `glosy/`), `/v1/audio/speech` z emocjami (`ustawienia_syntezy`), druga próba po pustym wyniku, twarde dowiązanie GGUF z rozszerzeniem, zwalnianie karty |
| [rodzaje.py](../rodzaje.py) | 61 | Domyślne rodzaje rozmowy (przyjacielska, miłosna, profesjonalna: imię, płeć, głos, emocje, opis relacji), `prompt_rodzaju` (formy o sobie i do rozmówcy), `z_rodzajem` (doklejenie do promptu systemowego) |
| [llama_manifest.py](../llama_manifest.py) | 42 | Przypięte wydanie b11960 (win-vulkan-x64), minimum b9059, sumy SHA-256 archiwum i 24 plików |
| [plik_gguf.py](../plik_gguf.py) | 140 | Kontrola nagłówka GGUF w Pythonie, zanim plik trafi do parsera C++: liczniki, długości napisów, szablon ≤ 64 KB, przesunięcia tensorów. Odczyt szablonu czatu, BOS/EOS i kontekstu |
| [grafika.py](../grafika.py) | 347 | Modele graficzne (D86, D87): nazwy i kształty tensorów z nagłówka pliku na HF przez zapytania Range (`tensory_z_hf`: safetensors, GGUF przez `plik_gguf.czytaj_z`), rozpoznanie rodziny według [rodziny_grafiki.json](../rodziny_grafiki.json) (reguły jak `get_sd_version` w sd.cpp: fragmenty nazw, kształty, warianty turbo/base/dev), brakujące składniki z katalogu (pomijane, gdy plik ma je w środku - ComfyUI „wszystko w jednym”, wtedy `-m`), wybór pliku głównego (`kandydaci`, `kolejnosc`: bez VAE/enkoderów/LoRA/części, warianty edit/inpaint/depth na końcu, do 4 nagłówków), `plan` (plik, rodzina, składniki z rozmiarami, ocena: karta / część w RAM / za duży), `Instalacja` (silnik przy pierwszym modelu, potem pliki przez MenedzerPobierania), `zainstalowane`, `odinstaluj` (wspólne składniki zostają) |
| [lora.py](../lora.py) | 184 | LoRA do grafiki (D89): rodzina z tagu base_model (`BAZY`, `rodzina_lory`), wyszukiwanie dla rodziny (`szukaj`: tag „lora” + `GLOWNE` modele bazowe), `plan` (zgodność rodziny, plik, nagłówek z warstwami adaptera, słowo wyzwalające), `zainstalowane`, `odinstaluj` (repozytorium będące też modelem zostaje), `przygotuj_katalog` (dowiązania w --lora-model-dir, pole `lora` zadania) |
| [muzyka.py](../muzyka.py) | 262 | Muzyka (D90, D96): katalog z polecane.json (wymagania: karta_gb, ram_gb, rtf – tylko zmierzone; `sprawdzone`, `oryginaly`, paczki `pliki`), `zapytanie` (opcje według rodziny: ace_step, stable_audio, yue2, minimax_music3, magenta_realtime_2), `dopasuj` (wynik wyszukiwarki → modele z katalogu), `urzadzenie` i `szacowany_czas` z profilu sprzętu, `plik_dla_audiocpp` (twarde dowiązanie z .gguf), `odinstaluj` (jeden plik i blob, nie całe repozytorium), `SerwerMuzyki` (audiocpp_server z jednym modelem na karcie albo procesorze, /v1/tasks/run w wątku, anulowanie = koniec procesu, bezczynność 5 min) |
| [studio.py](../studio.py) | 240 | Studio (D86, D87): `SerwerGrafiki` - sd-server z modelem w pamięci (czyste środowisko, Job Object), natywne API `/sdcpp/v1/img_gen` + `/jobs/{id}` (postęp kroków i podgląd `proj`, anulowanie), bezczynność 5 min; `sprawdz_parametry` (granice, wymiary podzielne przez 64, losowe ziarno zapisywane), `Galeria` (dane/media/obrazy: PNG + opis JSON, id sprawdzane wzorcem); powiększanie ×4 (D120): `katalog_powiekszania`, `--hires-upscalers-dir`, serwer bez modelu (`uruchom(None)`), `powieksz`, `wymiary_png` |
| [media_czat.py](../media_czat.py) | 81 | Obraz i muzyka w rozmowie (D92): `MediaRozmowy` – opisy narzędzi `create_image` i `create_music` dla promptu, `plan` (karta zgody: opis, tekst, długość z `DLUGOSCI`, model, urządzenie, czas) i `wykonaj` (generator zdarzeń `media_postep`, stosuje poprawki z karty, błąd i odmowa jako tekst dla modelu); samo tworzenie wstrzykuje app.py (`_media_rozmowy`, `_tworz_obraz`, `_tworz_muzyke` – te same funkcje co Studio) |
| [sdcpp_manifest.py](../sdcpp_manifest.py) | 52 | Przypięte wydanie sd.cpp master-1052-f5df5f8, wariant win-cuda12-x64: dwa archiwa (program, cudart) z sumami SHA-256 każdego pliku (D86) |
| [zadania.py](../zadania.py) | 187 | Wyszukiwanie według zadania (D85, etap M0): grafika, mowa, muzyka, wideo po tagach HF (`ZADANIA`), `rozmiar_z_plikow` (szacunek wag z `model_info(files_metadata=True)`: katalog = składnik, najmniejsza z dużych wersji, GGUF w preferowanej kwantyzacji, bez LoRA/ControlNet/ONNX, części plików sumowane, ponad 12 składników = zbiór, rozmiar nieznany), pamięć podręczna rozmiarów według daty zmiany repozytorium, `polecane` z [polecane.json](../polecane.json). Wyniki mają plakietkę „jeszcze nieobsługiwane” |
| [modele.py](../modele.py) | 910 | Wyszukiwanie na HF (równoległe zapytania, filtry D8–D10, D18–D22, D39; bez repozytoriów innych zadań – `INNE_ZADANIA` – i pustych modeli testowych poniżej `MIN_PARAMETROW`; bazowy także, gdy w wynikach jest rodzeństwo `…-Instruct`/`-Chat`/`-it` – `KONCOWKI_CZATU`, D115), plakietki (licencja, bez odmów, polski, oficjalny/podszywanie się, GGUF), szczegóły „Więcej” (z HF i offline), lista zainstalowanych, odinstalowanie bez naruszania innych repozytoriów, wybór pliku GGUF (`kandydaci_gguf` bez plików pomocniczych `dflash`/`draft`, `wybierz_plik_gguf` według `PREFERENCJE_GGUF` z wariantami `UD-…_XL`, `ocena_gguf`; D115), brama nazw `sprawdz_repo_id`, ikona twórcy modelu bazowego (`tworca_bazowy`, `zapisz_ikone`) |
| [aktualizacje.py](../aktualizacje.py) | 156 | Aktualizacje modeli (D75): `porownaj` (skróty plików pobieranych przez CzatAI z nazw blobów HF, rodzaj zmiany: wagi, szablon, parametry, konfiguracja, opis), `nowsze_wersje` (heurystyka po numerze wersji w nazwie), `sprawdz_wszystkie` (wynik w `dane/aktualizacje.json`, bez sieci bez zmiany daty), `dla_modelu` (pomija wyniki dla starszej rewizji) |
| [pobieranie.py](../pobieranie.py) | 374 | Instalacja w procesie potomnym (`python -m pobieranie …`, komunikaty JSON w liniach) i `MenedzerPobierania` po stronie aplikacji (stany: przygotowanie, pobiera, weryfikacja, zakończone, błąd, anulowano) |
| [modelscope.py](../modelscope.py) | 270 | ModelScope jako drugie źródło (D64): `ApiModelScope.list_models` (zamiennik `HfApi` dla `modele.szukaj`), adapter danych do kształtu `ModelInfo` (`model_info`), szczegóły z porównaniem z oryginałem na HF (`szczegoly`, `oryginal_na_hf`), pobieranie z wznawianiem i kontrolą nazw plików (`pobierz`, `bezpieczna_sciezka`) |
| [civitai.py](../civitai.py) | 409 | Civitai jako źródło grafiki (D93): `szukaj` (Checkpoint, `nsfw=true`, filtr rodziny przez `BAZY` → `baseModels`, kursor do 4 stron), `szukaj_lory`, `wynik`/`wynik_lory` (miniatura `width=112`, licencja z `allowCommercialUse`), `plan` (wersja i plik, nagłówek przez `Sesja` – urllib z kluczem jako `unredirected header` – i `grafika.rozpoznaj`, składniki z HF), `plan_lory`, `info_wersji` (wersja w kształcie `ModelInfo` dla `pobieranie.zweryfikuj`), `pobierz` (wznawianie `*.incomplete`) |
| [pamiec.py](../pamiec.py) | 146 | Szacunki pamięci bez torch: parametry z nagłówków safetensors, osadzenia, cache KV dla 4096 tokenów, narzut CUDA 0,5 GB, ocena dopasowania dla każdego trybu, wybór kwantyzacji |
| [bezpieczenstwo.py](../bezpieczenstwo.py) | 214 | Lista oficjalnych organizacji i wykrywanie podszywania się (Damerau-Levenshtein + homoglify), analiza statyczna AST plików `.py`, SHA-256, kontrola, że `.bin` nie jest pickle, kontrola nagłówków safetensors |
| [glos.py](../glos.py) | 182 | Katalog modeli audio.cpp (Parakeet, Chatterbox i pięć głosów z `glosy/`), `nagranie_16k` (PyAV: webm/opus i inne do WAV 16 kHz mono), przygotowanie tekstu do czytania i podział na fragmenty |
| [internet.py](../internet.py) | 622 | Narzędzia modelu `search` (DuckDuckGo HTML), `fetch`, `http`. Parser wywołań (`<tool_call>`, goły JSON, polskie nazwy pól), pętla do 6 kroków, zgody (`Zgody`), blokada adresów lokalnych także po przekierowaniu, automatyczne czytanie pierwszego wyniku |
| [prywatne.py](../prywatne.py) | 96 | Wykrywanie danych prywatnych w żądaniach wychodzących: e-mail, telefon, PESEL (suma kontrolna), karta (Luhn), IBAN/NRB, hasła i klucze, token HF, nazwa użytkownika i komputera Windows, ścieżki profilu |
| [sprzet.py](../sprzet.py) | 220 | Profil sprzętu (`typ: cuda / metal / cpu`, VRAM z nvidia-smi, rezerwy, rdzenie P; profil w innym formacie wykrywany od nowa), `pamiec_karty()` przez NVML bez kontekstu CUDA, budżet dla ocen dopasowania |
| [okno.py](../okno.py) | 68 | Okno aplikacji (D83): sprawdzenie WebView2 w rejestrze, serwer uvicorn w wątku, okno pywebview (pobieranie włączone, `private_mode=False` z danymi w `dane/okno`, menu kontekstowe), zamknięcie okna zatrzymuje serwer |
| [platforma.py](../platforma.py) | 88 | Wyłączenie dławienia energetycznego Windows (EcoQoS, D34), kończenie drzewa procesów przez psutil, Job Object, `BEZ_OKNA`, szyfrowanie sekretów DPAPI (`chron`, `odchron`, D98) |
| [baza.py](../baza.py) | 226 | Klasa `Baza`: schemat (wersja w `PRAGMA user_version`), rozmowy, wiadomości, wyszukiwanie FTS5 na tekście znormalizowanym, eksport `.md`, szablony, ustawienia |
| [narzedzia/pomiar.py](../narzedzia/pomiar.py) | 287 | Narzędzie pomiarowe P0 (nie jest testem): transformers z licznikami pamięci współdzielonej oraz warianty `llama-server`. Wyniki w `dane/pomiary/` |

## 4. Interfejs (static/)

| Plik | Linie | Zawartość |
|---|---|---|
| [index.html](../static/index.html) | 526 | Trzy widoki (Czat, Modele, Ustawienia), okna dialogowe `okno-wiecej` i `okno-potwierdz`, skrypt motywu w `<head>` (bez mignięcia przy starcie), logo Rozeta AI |
| [app.js](../static/app.js) | 1323 | Czat: wysyłanie przez `fetch` i czytanie strumienia SSE, Markdown (marked → DOMPurify bez `img`/`style`/`svg`/`math` i atrybutu `background` → highlight.js), Stop/Esc, Ponów, Edytuj (D78: nowa wersja wiadomości, dalszy ciąg w `meta.warianty[].dalej`), Kopiuj, licznik tokenów. Historia (grupy dat, wyszukiwanie, zmiana nazwy, eksport, usuwanie), panel parametrów i szablony, kroki narzędzi i karty zgody, status silnika co 1,5 s, ikona modelu w pierścieniu stanu, banery |
| [modele.js](../static/modele.js) | 1006 | Przełączanie widoków (`pokazWidok`), wyszukiwarka z filtrami i „Pokaż więcej”, tabela wyników z plakietkami, instalacja z paskiem postępu (SSE), potwierdzenia (podszywanie się, własny kod), okno „Więcej”, profil sprzętu |
| [ustawienia.js](../static/ustawienia.js) | 213 | Ekran Ustawień z zapisem każdej zmiany od razu, token HF z maską, wspólna obsługa programów z przypiętych wydań (`sekcjaProgramu`: Silnik GGUF, Silnik mowy) |
| [rodzaje.js](../static/rodzaje.js) | 98 | Ustawienia → Rodzaje rozmowy: forma zwracania się do użytkownika, dla każdego rodzaju imię, płeć, głos z odsłuchem, poziom emocji i opis relacji (z przywróceniem domyślnego). Lista „Rodzaj rozmowy” w nagłówku czatu jest w `app.js` |
| [glos.js](../static/glos.js) | 337 | Dyktowanie (MediaRecorder, Ctrl+M, Esc, wskaźnik poziomu), „Przeczytaj”/„Zatrzymaj” z kolejką fragmentów i pobieraniem następnego w trakcie odtwarzania, czytanie automatyczne, sekcja Głos w Ustawieniach |
| [inicjatywa.js](../static/inicjatywa.js) | 99 | Inicjatywa postaci (D81): powitanie w pustej rozmowie, zagadnięcie co 5 minut ciszy (ukryta wiadomość `meta.ukryta` dla modelu), dźwięk przy karcie w tle |
| [porownanie.js](../static/porownanie.js) | 148 | Porównanie dwóch modeli (D77): menu „Porównaj z…”, `zaladujICzekaj` (ładowanie i odczyt statusu co 0,5 s), druga odpowiedź przez `generujOdpowiedz` jako wariant, dwie kolumny do wyboru, załadowanie modelu wybranej odpowiedzi |
| [cykliczne.py](../cykliczne.py) | 87 | Zadania cykliczne (D114): termin dnia (`nalezne`), kolejka „Uruchom teraz”, wątek `Harmonogram` czekający na gotowy model |
| [openai_api.py](../openai_api.py) | 171 | API zgodne z OpenAI (D116): `GET /v1/models`, `POST /v1/chat/completions` (zwykła odpowiedź i strumień), klucz `Bearer`, czekanie na zajęty model (`generuj`), błędy w formacie OpenAI |
| [fakty.py](../fakty.py) | 70 | Propozycje faktów do „O mnie” z rozmowy (D113): zadanie dla modelu, gramatyka JSON, filtr i oparcie w słowach |
| [kalkulator.py](../kalkulator.py) | 91 | Kalkulator dla modelu (D112): bezpieczne liczenie wyrażeń przez drzewo składni, polski zapis liczb |
| [wektory.py](../wektory.py) | 256 | Wyszukiwanie w plikach po znaczeniu (D109): serwer embeddingów bge-m3, indeks w SQLite, indeksowanie w tle |
| [cykliczne.js](../static/cykliczne.js) | 130 | Ustawienia → Zadania cykliczne (D114): lista z przełącznikiem, stanem i akcjami (Uruchom teraz, Edytuj, Usuń), formularz nazwy, polecenia, godziny i dni |
| [wlasne_glosy.js](../static/wlasne_glosy.js) | 152 | Ustawienia → Głos → Własne głosy (D117): lista z Odsłuchaj i Usuń, formularz z nagraniem (MediaRecorder, do 20 s, tekst do przeczytania) albo plikiem audio (tekst z `/api/glos/rozpoznaj`), obowiązkowa zgoda |
| [zaznaczenie.js](../static/zaznaczenie.js) | 81 | Szybkie akcje na zaznaczonym fragmencie odpowiedzi (D107): pasek Wyjaśnij, Skróć, Popraw, Kopiuj; akcja jako nowa wiadomość z cytatem |
| [obrazy.js](../static/obrazy.js) | 125 | Obrazy w wiadomościach (D76): spinacz, Ctrl+V, przeciąganie, pomniejszanie do 1568 px (canvas, JPEG), miniatury nad polem i w dymku, podgląd w oknie |
| [nagrania.js](../static/nagrania.js) | 240 | Nagrania w wiadomościach (D94): `naWav` (dowolny dźwięk → WAV 16 kHz mono 16 bit przez `OfflineAudioContext`), `dodajNagrania`/`dodajNagranie` (limit 3 nagrań i 5 minut), kafelki nad polem z odsłuchem (`kafelkiNagran`), `pobierzNagrania`, `widokNagran` (odtwarzacz w dymku), wiadomość głosowa z mikrofonu (przycisk `nagraj-wiadomosc`, MediaRecorder, pasek „Nagrywam wiadomość… m:ss / m:ss”, Esc odrzuca) |
| [media.js](../static/media.js) | 125 | Obraz i muzyka w rozmowie (D92): karta zgody `rodzaj: "media"` (`widokZgodyMediow`: opis, tekst piosenki, długość, model i czas), `zdecydujMedia` (`POST /api/czat/zgoda` z `edycja`), `widokMediow` (obraz albo odtwarzacz z „Otwórz w Studio”, pasek postępu z `media_postep`) |
| [pliki.js](../static/pliki.js) | 160 | Panel „Pliki rozmowy” (D73): folder z oknem wyboru systemu, przełącznik, lista plików ze stanem, Odśwież, Otwórz w Eksploratorze; „Źródła:” i „Zapisz w folderze” pod odpowiedzią |
| [podpowiedzi.js](../static/podpowiedzi.js) | 88 | Dymki z wyjaśnieniami (`data-podpowiedz`): pokazują się po najechaniu i po fokusie, znikają po Esc, mają `aria-describedby` (D35, WCAG 1.4.13) |
| [style.css](../static/style.css) | 876 | Świat „Papiery wartościowe” (D41): tokeny dla motywu jasnego i ciemnego, 4 akcenty (szary, zielony, niebieski, czerwony karminowy) z „farbą” panelu, stałe złote ozdobniki (wariant B), container queries, wysuwane menu ≤ 900 px, `prefers-reduced-motion`, `pointer: coarse` |
| `fonts/`, `lib/` | – | Spectral i Libre Franklin (SIL OFL 1.1), biblioteki JS. Wszystko lokalnie, bez CDN |
| `ikona.svg`, `ikona.ico` | – | Ikona aplikacji „Rozeta AI” (karta przeglądarki, skrót do `start.bat`) |

Każde `fetch` wysyła nagłówek `X-CzatAI: 1` (stała `NAGLOWEK_CZATAI`), także surowe żądania z dźwiękiem w `glos.js`. Szczegóły wyglądu (kolory, typografia, komponenty, zasady) opisuje [DESIGN.md](../DESIGN.md), a jego maszynowa wersja jest w `.impeccable/design.json`.

## 5. Kluczowe przepływy

### 5.1. Rozmowa

1. Przeglądarka najpierw woła `POST /api/czat/streszczenie` (D66). Gdy rozmowa przestaje mieścić się w limicie promptu, model streszcza najstarszą część razem z poprzednim streszczeniem, tak żeby rozmowa zajęła najwyżej 60% limitu. Dzięki temu streszczanie zdarza się rzadko (pomiar 2026-11-02: 20 tys. tokenów zaległości przy kontekście 8192 – 106 s, cztery kawałki, fakty z pierwszej wiadomości zachowane). Wynik (`streszczenie`, `streszczono`) zapisuje się z rozmową. Gdy streszczanie się nie uda, zostaje zwykłe ucinanie; Stop przerywa całą odpowiedź.
2. Przeglądarka wysyła `POST /api/czat` z całą rozmową, parametrami (limit 5000 wiadomości) i streszczeniem. Serwer podstawia streszczenie do promptu systemowego zamiast pierwszych `streszczono` wiadomości (`streszczenie.z_streszczeniem`), także w trybie z internetem i w liczniku tokenów. Wcześniej `z_dodatkami` (D67) dokleja do promptu systemowego notatkę „O mnie” i opis rodzaju rozmowy, a do ostatniej wiadomości użytkownika „(Teraz jest poniedziałek, 2 listopada 2026, godz. 15:42.)” – tylko w żądaniu do modelu, nie w bazie.
3. Bez internetu `silnik.generuj()` jeszcze przed otwarciem strumienia zajmuje silnik, dokleja prompt systemowy (zawsze, w razie potrzeby pusty, D16) i przycina najstarsze wiadomości do kontekstu. Dzięki temu błąd typu „model zajęty” (409) wraca jako zwykła odpowiedź HTTP.
4. Z włączonymi plikami rozmowy żądanie ma pole `folder` (D73). Serwer dokłada wtedy do ostatniej wiadomości użytkownika fragmenty plików pasujące do pytania (najwyżej 35% limitu promptu), a strumień wysyła po `start` zdarzenie `zrodla`. Interfejs zapisuje źródła w `meta.zrodla` odpowiedzi.
5. Strumień SSE wysyła zdarzenia `start` (informacje o przycięciu), `token` (fragment tekstu), `koniec` (liczba tokenów, czas, tok/s) i `blad`.
6. `POST /api/czat/stop` albo zamknięcie karty ustawia flagę stop. Przerwanie trwa poniżej 1 s.
7. Interfejs zapisuje rozmowę przez `PUT /api/rozmowy/{id}` razem z modelem, promptem, parametrami, streszczeniem i metadanymi (czas, tok/s, dziennik kroków). Historia na ekranie zostaje cała; linia „Wcześniejsze wiadomości model widzi jako streszczenie · Pokaż” oznacza granicę, a streszczenie można poprawić albo usunąć w panelu parametrów. Edycja wiadomości sprzed granicy usuwa streszczenie. „Ponów” (D68) przekazuje zastępowaną odpowiedź do `generujOdpowiedz`, a `dolaczWarianty` dokłada nową wersję do `meta.warianty` (najwyżej 5, `meta.wybrany` = pokazana); pusta nowa odpowiedź przywraca poprzednią. Przełącznik ‹ n/m › (`wybierzWariant`) jest tylko przy ostatniej odpowiedzi i zapisuje wybór w bazie. „Kontynuuj” (D70) pojawia się przy ostatniej odpowiedzi z `meta.ucieto`; `POST /api/czat` z polem `kontynuacja` (historia bez tej odpowiedzi) renderuje szablon z otwartą odpowiedzią modelu i dokleja jej tekst (`backend.tokeny(..., dopisek=)`), a interfejs dopisuje nowe tokeny do tej samej wiadomości. Kolumny `streszczenie` i `streszczono` dopisuje do starszych baz idempotentna migracja (`KOLUMNY_ROZMOWY`, `PRAGMA table_info`).

### 5.2. Ładowanie modelu

`POST /api/silnik/zaladuj` (202) ładuje model w tle, a interfejs śledzi postęp przez `GET /api/silnik/status`. Fasada wybiera backend po zawartości folderu (`backend_dla`: plik `.gguf` → llama.cpp, w przeciwnym razie transformers).

- **transformers, tryb `auto`** (D14, D28): bf16, gdy model mieści się w wolnej pamięci karty. W przeciwnym razie 4-bit w całości na karcie. Dopiero przy braku pamięci bf16 z częścią w RAM. 4-bit nigdy nie dzieli się z RAM, bo bitsandbytes generuje wtedy błąd „meta tensor”. Po załadowaniu silnik generuje 1 token na próbę, a kontekst dopasowuje do wolnej pamięci (domyślnie maks. 8192, min. 1024). Gdy nie mieści się nawet minimum, pokazuje ostrzeżenie zamiast cichego przelewu (D38).
- **Model z własnym kodem** (`trust_remote_code`) ładuje się tylko po zgodzie wyrażonej przy instalacji. Bez niej serwer zwraca 409, a każde użycie trafia do logu.
- **Rozpoznawanie mowy a model czatu** (D84, zastępuje D33): rozpoznawanie nie zajmuje karty osobnej (karta zintegrowana albo procesor), więc model czatu dostaje całą kartę bez rezerwy.

### 5.3. Instalacja modelu

`POST /api/modele/pobierz` (202) uruchamia proces potomny. Postęp płynie przez `GET /api/modele/postep` (SSE). Kroki procesu:

1. Anonimowe `model_info`. Token HF tylko dla modeli gated (D27).
2. Blokada, gdy skan HF (`securityStatus`) zgłasza problem w pobieranym pliku (D23).
3. Przypięcie rewizji (commit) i `dry_run`, czyli lista plików i rozmiar.
4. Wzorce plików. Dla safetensors: `*.safetensors`, `*.json`, `tokenizer*`, `merges.txt`, `vocab.txt`, `*.model`, `*.tiktoken`, `*.jinja`, `README.md`, `LICENSE*` (P1). Dla GGUF: jeden plik kwantyzacji dobrany do budżetu (zwykle Q4_K_M, bez mmproj, imatrix i plików dzielonych) oraz README i licencja. Inny plik można wybrać w oknie „Więcej” (lista `kwantyzacje` z `kandydaci_gguf` i oceną `ocena_gguf`); trafia do `POST /api/modele/pobierz` jako `plik_gguf` (tylko nazwa `*.gguf`, bez ścieżki), a proces pobierania (`--plik-gguf`) przyjmuje go wyłącznie, gdy jest wśród kandydatów repozytorium (D61). Pliki `*.py` trafiają na dysk tylko po zgodzie na własny kod, poprzedzonej analizą statyczną. Pobierane są wyłącznie pliki z katalogu głównego repozytorium (`ignore_patterns=["*/*"]`, bo wzorce HF pasują też do podfolderów), a format (safetensors / GGUF) rozpoznaje się tylko po nich – wcześniej repozytorium LFM2.5-2.6B-GGUF z wagami safetensors w `qad/` pobrało się jako 10 GB bezużytecznych plików zamiast 1,6 GB GGUF (2026-11-02). Modele głosowe mają własne wzorce z podfolderami. Na koniec proces ustala parametry zalecane przez autora (D71, `pobieranie._zalecane`): `generation_config.json` modelu, a gdy go nie ma albo jest bez zaleceń – modelu bazowego z łańcucha `base_model` (HF anonimowo, przy bramce lustro na ModelScope); zapis w metadanych jako `zalecane`, `zalecane_z`. Lista modeli przekazuje je przeglądarce, a `zastosujZalecane` w `app.js` nakłada je na nową, pustą rozmowę.
5. Pobieranie z postępem (procent, MB/s, pozostały czas).
6. Weryfikacja: SHA-256 plików LFS, nagłówki safetensors, kontrola nagłówka GGUF, kontrola, że `.bin` nie jest pickle (modele głosowe). Model niezgodny jest usuwany.
7. Zapis `refs/main`, metadanych do `dane/modele/<repo>.json` (żeby okno „Więcej” działało offline) i logo twórcy modelu bazowego (p. 5.7).

Anulowanie kończy drzewo procesów. Ukończone pliki zostają, przerwany plik zaczyna się od zera (D17). Osierocone `*.incomplete` są sprzątane przy starcie.

**Aktualizacje (D75).** Przy starcie, gdy od ostatniego sprawdzenia minęła doba, wątek w tle woła `aktualizacje.sprawdz_wszystkie`. `GET /api/modele` dokłada do każdego modelu pole `aktualizacja` (albo `null`) i datę `aktualizacje_sprawdzono`. `POST /api/modele/aktualizuj` uruchamia zwykłą instalację z ustawieniami z metadanych; `menedzer.po_zakonczeniu` usuwa potem inne rewizje tego modelu (chyba że jest załadowany).

### 5.3a. Drugie źródło: ModelScope (D64)

**Dlaczego części modeli nie ma na Hugging Face (albo nie da się ich pobrać bez konta):**

- **Bramka licencji na HF.** Część modeli wymaga konta, akceptacji warunków i tokenu (np. Bielik v2.6 i v3.0 – `gated: auto`, Llama i Gemma – `gated: manual`). Na ModelScope są ich lustra pobierane bez konta. Licencja autora obowiązuje tak samo.
- **Chiny.** Hugging Face jest w Chinach zablokowany od 2023 r., a modele przed publikacją przechodzą tam kontrolę urzędu. Dlatego chińscy autorzy i społeczność (kwantyzacje, wersje na karty Ascend, modele DAMO/`iic`) publikują przede wszystkim na ModelScope. Duże laboratoria (Qwen, GLM, MiniMax) zwykle publikują w obu miejscach, czasem pod inną nazwą organizacji (np. `ZhipuAI` na ModelScope, `zai-org` na HF).
- **Konta na ModelScope to zwykle lustra.** Organizacja `speakleash` na ModelScope jest „lustrem społecznościowym” założonym przez ModelScope, a nie kontem SpeakLeash. Dlatego wyniki z ModelScope nigdy nie mają plakietki „oficjalny”.

**Jak to działa:** przełącznik „Źródło” nad wyszukiwarką. `ApiModelScope.list_models` zastępuje `HfApi` w `modele.szukaj`, więc filtry, plakietki i oceny dopasowania są te same. Wyszukiwanie korzysta z `PUT /api/v1/dolphin/models` – punktu końcowego strony WWW ModelScope, którego nie ma w dokumentacji (może się zmienić). Szczegóły i lista plików z SHA-256 każdego pliku pochodzą z `/api/v1/models/…`.

**Zgodność z oryginałem:** okno „Więcej” porównuje sumy SHA-256 plików wag z repozytorium HF o tym samym id albo o tej samej nazwie (HF podaje sumy także dla modeli z bramką, bez tokenu). Plakietka: „zgodny z oryginałem na HF”, „inny niż oryginał na HF” albo „brak oryginału do porównania”. Instalacja jest dozwolona we wszystkich trzech przypadkach (decyzja użytkownika). Przy modelu z bramką na HF okno dopisuje, że licencja obowiązuje także przy pobraniu z lustra.

**Instalacja:** ten sam proces potomny (`--modelscope`), te same filtry plików i wybór GGUF. Pliki trafiają do zwykłej struktury `models--autor--nazwa/snapshots/<rewizja>/`, więc lista, ładowanie i odinstalowanie działają bez zmian. Rewizja to odcisk SHA-1 listy plików i ich sum. Przerwane pobranie (`*.incomplete`) jest wznawiane zakresem HTTP. Nazwy plików z API są sprawdzane (bez `..`, ścieżek bezwzględnych i `\`). Po pobraniu `zweryfikuj` sprawdza SHA-256 **każdego** pliku (przy HF tylko pliki LFS). Modeli z własnym kodem Pythona z ModelScope nie instalujemy. Metadane mają `zrodlo: "modelscope"`.

### 5.3b. Trzecie źródło: Civitai (D93)

**Gdzie:** segment „Civitai” w „Źródło” (aktywny tylko przy zadaniu Grafika) i przełącznik w oknie „Dodaj LoRA” w Studio. `GET /api/hf/szukaj?zrodlo=civitai&zadanie=grafika` i `GET /api/grafika/lora/szukaj?zrodlo=civitai` zwracają wiersze w tym samym układzie co HF, z polami `zrodlo`, `miniatura`, `strona`.

**Plan:** `POST /api/grafika/plan` i `/api/grafika/lora/plan` rozpoznają repozytorium `civitai.com/<id>` i przyjmują `wersja` (domyślnie najnowsza z plikiem safetensors/GGUF). Plan ma `wersje` (lista wersji z plikami – tylko do okna instalacji, nie trafia do opisu), `sha256`, `nazwa`, `strona`, `miniatura`. Rodzinę i flagę silnika ustala nagłówek pliku (zakresy HTTP), jak przy HF.

**Instalacja:** `grafika.Instalacja` pobiera plik główny przez `MenedzerPobierania` z `civitai_=True` i `rewizja` = id wersji: proces potomny `python -m pobieranie … --civitai` (`proces_civitai`) pobiera jeden plik do `models--civitai.com--<id>/snapshots/<id wersji>/`, sprawdza SHA-256 i nagłówek (`zweryfikuj`) i zapisuje `refs/main`. Klucz API trafia do procesu w zmiennej `CZATAI_CIVITAI_KLUCZ`. Składniki (enkodery, VAE) – z HF jak dotąd.

**Klucz API:** `civitai_klucz` w ustawieniach (`PUT /api/ustawienia`, litery, cyfry, `-` i `_`, 16–200 znaków), w przeglądarce tylko maska; `POST /api/ustawienia/civitai/sprawdz` pyta `/api/v1/me`. Klucz jest też na liście sekretów wykrywanych w żądaniach narzędzi internetowych modelu.

### 5.4. Silnik GGUF (llama.cpp)

**Obrazy (D76).** Gdy w folderze modelu jest plik `*mmproj*.gguf`, serwer startuje z `--mmproj … --image-max-tokens 1024` (z `--no-mmproj-offload` przy pracy na CPU), a backend czyta z `/props` losowy `media_marker`. Wiadomość z polem `obrazy` (data URL) dostaje znacznik przed tekstem; `tokeny()` zwraca wtedy `PromptZObrazami` (lista o długości szacunku, z tekstem i obrazami), a `generuj()` wysyła `{prompt_string, multimodal_data}`. `silnik.bez_starych_obrazow` i `bez_obrazow` zamieniają obrazy na „[obraz]”; zdarzenie `start` ma `pominiete_obrazy`, status silnika – `obrazy`.


- **Instalacja** odbywa się na kliknięcie w Ustawieniach (`POST /api/llama/zainstaluj`), do folderu `dane/llama/b11960-win-vulkan-x64/`. Archiwum ma ok. 37 MB i jest sprawdzane sumami SHA-256 zapisanymi w kodzie. Aktualizacje nie są automatyczne. Przed każdym startem pliki są ponownie weryfikowane.
- **Bez internetu** (D7, D60): pole „Plik zip” przyjmuje pełną ścieżkę do archiwum pobranego ręcznie (`POST /api/llama/zainstaluj` z `{"plik": "…"}`; cudzysłowy z „Kopiuj jako ścieżkę” są zdejmowane). Plik czytany jest przez `file://` tą samą drogą co pobranie: limit rozmiaru, SHA-256 archiwum i każdego pliku. Tak samo działa silnik mowy (audio.cpp). Przypis pod polem podaje nazwę pliku i adres wydania z manifestu.
- **Uruchomienie:** `--host 127.0.0.1`, losowy port, klucz w zmiennej `LLAMA_API_KEY` (nigdy w argumentach), `--no-webui --no-slots --no-agent --no-jinja --chat-template chatml -np 1` (szablon składa aplikacja; bez zastępczego serwer odrzuca nieznane szablony, np. Gemma-4), `--fit on -fitt 384` (margines 384 MiB na karcie; `Silnik.rezerwa_karty` zostało na pamięć innych programów, od D84 rozpoznawanie mowy nie zajmuje karty), `-ctk q8_0 -ctv q8_0 -fa on`, `-t` = rdzenie P, `-tb` = wszystkie wątki, `--cache-reuse 256`, `--timeout 600`, `-lv 4` (dopiero na tym poziomie log zawiera `offloaded N/M layers to GPU`; liczba trafia do statusu jako `warstwy` i do tekstu stanu „25/41 warstw na karcie”). Proces dostaje okrojony PATH i działa w Job Object.
- **Szablon czatu** jest renderowany w Pythonie (`ImmutableSandboxedEnvironment`) i wysyłany jako gotowy tekst do `/completion`, więc D16 działa tak samo w obu silnikach. Tokenizacja odbywa się przez `/tokenize` z `parse_special`.
- **Wybór wariantu:** pomiar P0 dał CUDA tylko 2% przewagi nad Vulkanem (11,7 vs 11,5 tok/s przy 4096 tokenach), więc domyślny jest Vulkan: 30 MiB zamiast 550 MiB i działa także na kartach AMD i Intel. Szczegóły w [ANALIZA.md](ANALIZA.md#2-analiza-ograniczeń-sprzętowych-i-wydajności).

### 5.5. Głos

- **Dyktowanie:** przeglądarka nagrywa webm/opus i wysyła je surowym ciałem do `POST /api/glos/rozpoznaj`. Limit rozmiaru jest liczony w trakcie odbioru (413). PyAV dekoduje nagranie do WAV 16 kHz, a Parakeet TDT v3 w audio.cpp rozpoznaje mowę (D84): na karcie zintegrowanej (Intel UHD) ok. 0,4 s na 5 s mowy bez pamięci karty osobnej, na procesorze ok. 2,7 s. Pierwsze nagranie po starcie trwa ok. 5 s (rozgrzanie).
- **Bez opisów emocji (D79):** `glos.bez_didaskaliow` (i `bezDidaskaliow` w app.js) usuwa wtrącenia typu „(śmieje się)”, „*zastanawia się*” z tekstu do czytania, z widoku i z historii wysyłanej do modelu; prompt postaci ich zakazuje.
- **Czytanie (D56: tylko głos z emocjami):** `POST /api/glos/przygotuj` dzieli tekst na fragmenty, a `POST /api/glos/mow` zwraca WAV z Chatterboxa (po usunięciu Markdownu; 204, gdy nie ma czego czytać). Głos i emocje: rodzaju rozmowy albo `glos_zwykly` / `glos_emocje` dla zwykłej rozmowy. Tempo (`glos_tempo`) to szybkość odtwarzania w przeglądarce, bez zmiany wysokości głosu. Bez karty albo bez zainstalowanego Chatterboxa nie ma czytania - jest komunikat, co zainstalować.
- **Karta dla głosu (D56, D124):** gdy czytanie jest potrzebne (czytanie automatyczne, rozmowa głosowa, „Przeczytaj”, odsłuch), przeglądarka woła `POST /api/glos/miejsce {potrzebne: true}`. Głos bierze kartę przez arbitra (p. 5.8): model czatu z karty idzie na procesor, a gdy nie starczy RAM (czat i głos zostawiłyby mniej niż 2 GB wolnego) – zostaje wyładowany i wraca z następną wiadomością. Przeniesienie (`Silnik.przenies`: ten sam model, llama-server z `-ngl 0`, transformers z `device_map=cpu`) - pomiar: 4 s, Bielik 7B 8,6 tok/s. `{potrzebne: false}` (koniec rozmowy głosowej, wyłączenie czytania automatycznego) zatrzymuje serwer mowy i oddaje kartę modelowi, który był przeniesiony (5 s). Ładowanie modelu przy włączonym czytaniu od razu idzie na procesor (`na_procesorze` w `/silnik/zaladuj`). Modele safetensors, które nie zmieszczą się w RAM, dostają komunikat z prośbą o wersję GGUF.
- **Czytanie w trakcie pisania (`glos_na_biezaco`, domyślnie włączone):** `glos.js` dzieli strumień tokenów na zdania (`Zdania`: koniec zdania tylko przed spacją, pierwsze zdanie już na przecinku po 20 znakach, bloki kodu pominięte) i podaje je kolejce `Lektor` (synteza następnego zdania w trakcie odtwarzania bieżącego). Z dostępem do internetu odpowiedź jest czytana po napisaniu. Pomiar (Bielik 7B na procesorze, Chatterbox na karcie): pierwszy dźwięk po 6,3 s od wysłania pytania, cała odpowiedź po 12,6 s.
- **Rozmowa głosowa (D52, D57):** przycisk obok mikrofonu. `getUserMedia` z tłumieniem echa, próg głośności nad szumem tła (w trakcie czytania 2,5× wyższy), mowa od 200 ms otwiera wypowiedź, cisza `glos_pauza` (domyślnie 1,2 s) ją kończy i wysyła do `POST /api/glos/rozpoznaj` - Parakeet na karcie zintegrowanej obok głosu na karcie osobnej (ok. 0,4 s, D84). Tekst idzie do czatu jak zwykła wiadomość, odpowiedź czytana w trakcie pisania, po niej znowu słuchanie. Mówienie przez 300 ms w trakcie odpowiedzi zatrzymuje głos i pisanie. `glos_ukryj_tekst` ukrywa treść odpowiedzi na czas rozmowy (CSS, zapis bez zmian).
- **Modele głosowe** instalują się tym samym mechanizmem co modele czatu, do `modele/glos/`.
- **Silnik mowy (D55):** `audiocpp_server` (`dane/audiocpp/v0.9.3-win-vulkan-x64/`, instalacja jak llama.cpp) startuje przy pierwszym czytaniu: tylko 127.0.0.1, losowy port, bez WebUI, czyste środowisko, Job Object. Pomiar: około 4,5 s na zdanie po rozgrzaniu (szybciej niż czas mówienia), 2,7–2,8 GB karty; na procesorze około 30× wolniej, więc tylko karta. Pamięć syntezy rośnie z długością tekstu, więc serwer tnie go na kawałki po 60 znaków (`text_chunk_size`, szczyt 2,9 GB; D58). Model z pamięci HF dostaje twarde dowiązanie `dane/audiocpp/modele/*.gguf`, bo audio.cpp rozpoznaje format po rozszerzeniu prawdziwej ścieżki.
- **Własne postacie (D69):** klucze `wlasna-[a-z0-9]{4,12}` obok trzech wbudowanych, do 20; nowa startuje z `rodzaje.NOWA_POSTAC`. `DELETE /api/rodzaje/{klucz}` usuwa postać i czyści `rodzaj` w jej rozmowach (`Baza.wyczysc_rodzaj`); nieistniejąca postać jest pomijana przy składaniu promptu i syntezie głosu (`rodzaje.dostepny`).
- **Rodzaje rozmowy (D53):** przeglądarka wysyła tylko nazwę rodzaju (`POST /czat`, `/tokeny`). Serwer dokleja do promptu systemowego imię, opis relacji i formy gramatyczne (`rodzaje.prompt_rodzaju`), także w trybie z internetem. Rodzaj zapisuje się z rozmową.

### 5.6. Dostęp modelu do internetu

Gdy włączony jest przełącznik `internet` (domyślnie wyłączony), `internet.rozmowa()` dokleja do promptu systemowego instrukcję narzędzi w formacie `<tool_call>{json}</tool_call>` (styl Hermes/Qwen). Taki format działa z każdym modelem instruct. Dalej przebieg wygląda tak:

1. Model generuje odpowiedź. Jeśli zawiera wywołanie narzędzia (także w formie gołego JSON albo z polskimi nazwami pól), strumień się zatrzymuje.
2. `przygotuj()` buduje dokładne żądanie i sprawdza je wykrywaczem z `prywatne.py`, łącznie z zakodowanym adresem i tokenem HF z ustawień.
3. Żądanie wysyłające dane (POST/PUT/PATCH/DELETE albo z treścią) oraz każde żądanie z wykrytymi danymi prywatnymi czeka na zgodę. Interfejs dostaje zdarzenie `zgoda`, pokazuje kartę z adresem, nagłówkami i treścią, a decyzja wraca przez `POST /api/czat/zgoda`. Brak decyzji przez 10 minut, Stop albo zamknięta karta oznaczają odmowę.
4. Adresy tego komputera i sieci lokalnej są zawsze blokowane, także po przekierowaniu. Bez tego model mógłby sterować API samej aplikacji albo urządzeniami w LAN.
5. Wynik wraca do modelu jako `<tool_response>`. Starsze wyniki są skracane. Po wyszukiwaniu aplikacja sama czyta pierwszy działający wynik (do 2 prób), bo małe modele poprzestawały na zajawkach.
6. Narzędzia plików (D74, `pliki.py`): pętla działa także bez internetu, gdy żądanie ma `folder`. `list_files` i `read_file` bez pytania, `write_file` przez zdarzenie `zgoda` z `rodzaj: "zapis"` (`plik`, `tresc`, `istnieje`); decyzja `POST /api/czat/zgoda` może nieść poprawioną `nazwa`. Po odczycie pliku (albo z fragmentami D73) każde żądanie do internetu wymaga zgody (`po_plikach`). Po wyniku odczytu model dostaje przypomnienie z poleceniem użytkownika; kroki plików mają pole `plik`.
7. Obraz i muzyka (D92, `media_czat.py`): pętla działa także bez internetu, gdy zainstalowany jest silnik i model grafiki albo muzyki. `create_image` i `create_music` zawsze przez zdarzenie `zgoda` z `rodzaj: "media"` (`typ`, `opis`, `tekst`, `dlugosc`, `dlugosci`, `model`, `gdzie`, `czas_30s`); decyzja `POST /api/czat/zgoda` niesie `edycja` {opis, tekst, dlugosc}. W trakcie zdarzenia `media_postep`, po udanym wyniku zdarzenie `media` ({rodzaj, id, …}) i koniec odpowiedzi – model nie dostaje drugiej tury, a model czatu wraca na kartę w tle. Znacznik `<tool_response>` tuż przed gołym JSON-em wywołania jest ukrywany w strumieniu.
8. Pętla ma najwyżej 6 kroków. Każdy krok trafia do interfejsu jako zdarzenie `krok`, a dziennik (do 4000 znaków na żądanie i odpowiedź) jest zapisywany z rozmową.

### 5.7. Ikona załadowanego modelu

Przy instalacji `tworca_bazowy()` idzie łańcuchem `base_model` z kart modeli, najwyżej 5 poziomów, aż do pierwotnego twórcy. Na przykład `mradermacher/…-GGUF` → `piotreknow02/…` → `speakleash`. Następnie aplikacja pobiera awatar twórcy z HF, najwyżej 512 KB. Pliki SVG są odrzucane, bo mogą zawierać skrypty. Ikona zapisuje się obok metadanych, a interfejs czyta ją przez `GET /api/modele/ikona`. Jeśli przy instalacji logo się nie pobrało (np. brak internetu), aplikacja dociąga je w tle po pierwszym udanym wyszukiwaniu na HF (`_dociagnij_ikony` w `app.py`), anonimowo i najwyżej raz na uruchomienie dla każdego modelu. Gdy ikony nie ma, nagłówek pokazuje złoty monogram z dwóch liter nazwy. Pierścień wokół ikony pokazuje stan modelu: przerywany oznacza brak modelu, pełny w kolorze akcentu – gotowy, szybki łuk – ładowanie, wolny łuk – generowanie, czerwony – błąd.

### 5.8. Arbiter karty graficznej (D123, D124)

Na karcie mieści się naraz jeden duży silnik. `karta.py` pamięta, kto ją ma (`grafika`, `muzyka`, `glos`) i co oddać modelowi czatu. Ten jeden rejestr zastąpił flagi D49 i D56.

- **Zajęcie** (`zajmij`): generowanie i powiększanie obrazu, muzyka na karcie, głos (`/glos/miejsce` i synteza). Inne silniki trzymające kartę zostają zwolnione, a czat – według `decyzja()`: Studio wyładowuje czat z karty, głos przenosi go na procesor (albo wyładowuje, gdy brakuje RAM). Czat działający na procesorze zostaje (decyzja użytkownika).
- **Konflikt:** karty nie odbiera się pracy w toku (start, generowanie, powiększanie, odpowiedź czatu). Kto ją chce, dostaje 409 `{"kod": "karta_zajeta", "czeka_na"}` bez skutków ubocznych. Przeglądarka ponawia co 1 s, najdłużej 15 min (`czekajNaKarte` w `app.js`), a kliknięty przycisk zmienia się w „Anuluj czekanie”. „Załaduj” nie przerywa obrazu ani utworu. Tło (zadania cykliczne, `/v1`) nigdy nie zabiera karty: `/v1` dostaje 503 `server_busy` z powodem.
- **Oddanie** (`oddaj`): wyjście ze Studio, 5 min bezczynności (pętla co 5 s w `app.py`), koniec czytania. Przy pracy w toku – zaraz po jej końcu. Po obrazie lub utworze z rozmowy (D92) karencja 60 s; wysłanie wiadomości kończy ją od razu (`czat_potrzebny`: wiadomość przy czacie zabranym przez arbitra przywraca go albo dostaje 409 z powodem zamiast „Najpierw załaduj model”).
- **Powrót czatu:** dokładnie raz, z tą samą kwantyzacją i na to samo miejsce. Na kartę dopiero, gdy NVML pokaże wolne `vram_budzet − 384 MiB` (odczyt co 0,25 s, najwyżej 10 s), żeby `--fit` nie zmieścił mniej warstw. Nieudany powrót zostaje w rejestrze i w `GET /silnik/status` → `karta.blad`; ponawia go następna wiadomość.
- **Stan:** `GET /silnik/status` → `karta: {wlasciciel, czat, powod, pracuje, blad, decyzja}` (`decyzja` – liczby RAM ostatniej zmiany miejsca czatu, także w logu).
- Przy wyjściu z aplikacji `zwolnij_wszystko()` kończy procesy silników; Job Object (z wpisem w logu przy porażce) zostaje na wypadek awarii.

## 6. API

Wszystkie trasy są pod `/api`, a interfejs korzysta tylko z nich. Żądania inne niż GET/HEAD/OPTIONS wymagają nagłówka `X-CzatAI: 1`. Wyjątek: API zgodne z OpenAI pod `/v1` (D116) – zamiast nagłówka klucz `Authorization: Bearer`, a każde żądanie z nagłówkiem Origin dostaje 403. Dokumentacja OpenAPI jest wyłączona (`docs_url=None`).

| Obszar | Trasy |
|---|---|
| Modele zainstalowane | `GET /modele` (przy każdym modelu `szybkosc`: `{srednia, mediana, min, max, liczba}` albo `null`, D119), `GET /modele/szczegoly`, `GET /modele/ikona`, `GET /modele/kod` (analiza `.py`), `DELETE /modele/{repo_id}` (409, gdy model jest załadowany), `POST /modele/folder` (Eksplorator) |
| Instalacja | `POST /modele/pobierz` (202), `POST /modele/aktualizuj` (202, D75; 409, gdy model jest załadowany), `POST /modele/obrazy` (202, D76: projektor obrazu do zainstalowanego GGUF; 422, gdy repozytorium go nie ma), `POST /modele/pobierz/anuluj`, `GET /modele/postep` (SSE) |
| Hugging Face | `GET /hf/szukaj` (q, sort, filtry, `zrodlo=hf|modelscope`, `zadanie=czat|grafika|mowa|muzyka|wideo` – inne niż czat tylko z HF, bez filtrów czatu, D85; zwraca `{wyniki, wiecej}`, dla zadań także `polecane`; przy grafice wynik ma rodzinę z nagłówka pliku i rozmiar z kompletem składników, D87), `GET /hf/model`, `GET /hf/rodziny`, `GET /hf/kod` |
| ModelScope | `GET /modelscope/model` (szczegóły z polem `oryginal_hf`); instalacja przez `POST /modele/pobierz` z `zrodlo: "modelscope"` |
| Silnik | `POST /silnik/zaladuj` (202; 409 `karta_zajeta`, gdy Studio pracuje, D123), `POST /silnik/wyladuj`, `GET /silnik/status` (stan, model, silnik, kwantyzacja, kontekst, pamięć, offload, ostrzeżenie; `cykliczne: {trwa, wykonano}`, D114; `karta` – arbiter karty, D123) |
| Zadania cykliczne (D114) | zadania w `PUT /ustawienia` (`cykliczne`: do 20, każde `{id?, nazwa, polecenie, godzina "HH:MM", dni [0–6], wlaczone}`; serwer nadaje `id` i `od`), `GET /cykliczne/stan` (`{stan, czeka, trwa, model_gotowy}`), `POST /cykliczne/{id}/uruchom` (202; 404 przy nieznanym) |
| API zgodne z OpenAI (D116) | `api_wlaczone` w `PUT /ustawienia` (pierwsze włączenie tworzy `api_klucz`), `POST /openai/klucz` (nowy klucz, zwraca ustawienia); poza `/api`: `GET /v1/models` (bieżący model albo pusta lista), `POST /v1/chat/completions` (`messages` z rolami system/developer/user/assistant, `stream`, `temperature`, `top_p`, `max_tokens`/`max_completion_tokens`; 401 zły klucz, 403 wyłączone albo Origin, 400 nie-tekst lub za długo, 503 brak modelu albo zajęty > 2 min) |
| Silnik GGUF | `GET /llama/stan`, `POST /llama/zainstaluj` (202; opcjonalnie `{plik}`), `DELETE /llama` |
| Silnik mowy | `GET /mowa/stan` (także `dziala`), `POST /mowa/zainstaluj` (202; opcjonalnie `{plik}`), `DELETE /mowa` |
| Czat | `POST /tokeny`, `POST /czat` (SSE; zdarzenie `mysl` z tokiem myślenia przy `parametry.myslenie`, D102; wiadomości użytkownika mogą mieć `obrazy` – data URL, D76, i `nagrania` – WAV 16 kHz mono jako data URL, do 3 i razem 5 min, D94; przy nagraniu w ostatniej wiadomości bez narzędzi obrazu i muzyki; oba z opcjonalnymi `rodzaj`, `streszczenie`, `streszczono`), `POST /czat/streszczenie` (D66: `{potrzebne}` albo `{potrzebne, streszczenie, streszczono}`), `POST /czat/stop`, `POST /czat/zgoda` |
| Pliki rozmowy (D73) | `GET /pliki?folder=` (`{folder, pliki: [{plik, stan, opis}], maks}`), `POST /pliki/wybierz` (okno wyboru folderu systemu w osobnym procesie; `{folder}` albo `null`), `POST /pliki/otworz`, `POST /pliki/zapisz` (`{folder, nazwa, tresc, nadpisz}`; 409, gdy plik istnieje, 422 przy złej nazwie) |
| Historia | `GET /rozmowy` (`?szukaj=`), `POST /rozmowy` (201), `GET`/`PUT`/`DELETE /rozmowy/{id}`, `GET /rozmowy/{id}/eksport?format=md|html|json` (D99; domyślnie `md`), `POST /rozmowy/import` (201; plik z eksportu JSON, `{czatai: 1, rozmowy: [...]}`, 422 przy innym pliku) |
| Kopia zapasowa (D97) | `GET /kopia` (plik zip z `czatai.db` bez tokenu HF i klucza Civitai; 403 przy `Sec-Fetch-Site` z obcej strony), `POST /kopia/przywroc` (plik zip jako treść żądania; 409, gdy model pisze odpowiedź, 413 powyżej 4 GB, 422, gdy to nie kopia albo pochodzi z nowszej wersji) |
| Szablony promptu | `GET /szablony`, `POST /szablony` (201), `DELETE /szablony/{id}` |
| Ustawienia | `GET /ustawienia` (token zamaskowany), `PUT /ustawienia` (walidacja kluczy i wartości, token musi zaczynać się od `hf_`; klucz Civitai `civitai_klucz` tylko jako maska, D93), `POST /ustawienia/civitai/sprawdz`, `POST /ustawienia/token/sprawdz` (`whoami`) |
| Sprzęt | `GET /sprzet`, `POST /sprzet/sprawdz` (409, gdy model jest załadowany) |
| Głos | `GET /glos/stan`, `POST /glos/zainstaluj` (202), `DELETE /glos/{rodzaj}/{nazwa}`, `POST /glos/rozpoznaj` (Parakeet, D84), `GET /glos/stan` z polem `rozpoznawanie` (gdzie liczy), `POST /glos/przygotuj`, `POST /glos/mow` (`audio/wav` z Chatterboxa, 204 gdy nie ma czego czytać), `POST /glos/miejsce` (karta dla głosu, model czatu na procesor i z powrotem) |
| Własne głosy (D117) | `POST /wlasne-glosy?nazwa&tekst&zgoda=true` (nagranie jako treść żądania; 422 bez zgody, 400 próbka spoza 5–30 s, nieczytelna albo ponad 10 głosów; zwraca ustawienia z `glosy_wlasne`), `GET /wlasne-glosy/{id}/probka` (WAV), `DELETE /wlasne-glosy/{id}` |
| Muzyka (D90) | `GET /muzyka/modele` (zainstalowany, urządzenie, czas_30s), `POST /muzyka/instaluj`, `GET /muzyka/instalacja`, `DELETE /muzyka/modele/{id}`, `POST /studio/muzyka` (model, opis, tekst, dlugosc, ziarno), `GET /studio/muzyka/postep`, `POST /studio/muzyka/anuluj`, `GET /studio/dzwieki`, `GET|DELETE /studio/dzwiek/{id}` |
| LoRA (D89) | `GET /grafika/lora?model=` (zainstalowane z polem `zgodna`), `GET /grafika/lora/szukaj?model=&q=`, `POST /grafika/lora/plan`, `POST /grafika/lora/instaluj`, `DELETE /grafika/lora/{repo}`; `POST /studio/generuj` z polem `lora` [{repo, sila}] (najwyżej 3, siła 0–1,5) |
| Grafika i Studio (D87) | `GET /studio/galeria` (`obrazy`, `powiekszanie` – czy jest model ESRGAN, D120), `POST /studio/powiekszanie/instaluj` (202; postęp w `GET /grafika/instalacja`), `POST /studio/powieksz` (`{id}` → `{obrazy, nowy}`; 422 – po ×4 ponad 8192 px; 409 – brak modelu, trwa generowanie albo nieznany obraz), `DELETE /studio/powiekszanie` (odinstalowanie modelu ESRGAN; wpis w `GET /modele` → `powiekszanie`), `POST /grafika/plan`, `POST /grafika/instaluj`, `GET /grafika/instalacja`, `POST /grafika/instalacja/anuluj`, `GET /grafika/modele`, `DELETE /grafika/modele/{repo}`, `DELETE /grafika/silnik`, `POST /studio/generuj` (model czatu i głos oddają kartę, D49; 409 `karta_zajeta`, gdy karta jest zajęta pracą, D123), `GET /studio/postep` (po zakończeniu zapis do galerii), `POST /studio/anuluj`, `POST /studio/zwolnij` (wyjście ze Studio - czat wraca, przy pracy w toku zaraz po jej końcu), `GET /studio/galeria`, `GET|DELETE /studio/obraz/{id}` (`?pobierz=1` - zapis pliku) |

Kody błędów: 400 (zły Host), 403 (obcy Origin, brak `X-CzatAI`), 404, 409 (silnik zajęty, model w użyciu, brak zgody na kod), 413 (za duże nagranie), 422 (nieprawidłowe parametry). Komunikaty są po polsku w polu `detail`.

## 7. Dane i pliki

```
CzatAI/
├── modele/                 # pobrane modele (struktura pamięci podręcznej HF: models--autor--nazwa/, blobs/)
│   └── glos/               # Parakeet i Chatterbox (audio-cpp/audio.cpp-gguf)
└── dane/
    ├── czatai.db           # SQLite (WAL): rozmowy, wiadomości, szablony, ustawienia (token HF i klucz Civitai zaszyfrowane, D98)
    ├── sprzet.json         # profil sprzętu v2
    ├── aktualizacje.json   # D75: wynik sprawdzania aktualizacji modeli
    ├── kopie/              # D97: automatyczne kopie „przed przywróceniem” (3 najnowsze)
    ├── modele/             # metadane zainstalowanych modeli (<repo>.json) i ikony twórców
    ├── karty/              # pamięć podręczna kart modeli z HF (okno „Więcej”)
    ├── llama/              # silnik llama.cpp, osobny folder dla każdej wersji
    ├── audiocpp/           # silnik mowy audio.cpp (wersja), serwer.json, modele/ (dowiązanie GGUF)
    └── pomiary/            # wyniki narzędzia narzedzia/pomiar.py
```

Oba foldery są w `.gitignore`, a aplikacja tworzy je sama przy starcie. Folder modeli można zmienić w Ustawieniach. Próbki pięciu głosów Chatterboxa są w repozytorium, w `glosy/` (pochodzenie i licencje: `glosy/README.md`).

**Schemat bazy** (`baza.py`, `WERSJA_SCHEMATU = 6` zapisana w `PRAGMA user_version`; nowe kolumny rozmów dopisywane w istniejących bazach przez `KOLUMNY_ROZMOWY`):

| Tabela | Kolumny |
|---|---|
| `rozmowy` | `id`, `tytul`, `model`, `prompt`, `parametry` (JSON), `utworzono`, `zmieniono`, `rodzaj` (`''` = zwykła), `streszczenie`, `streszczono` (D66), `folder`, `pliki` (D73), `przypieta`, `archiwum`, `grupa` (D101: folder na liście rozmów; nazwa `folder` jest zajęta przez D73), `nowa` (D114: wynik zadania cyklicznego jeszcze nieotwarty; `GET /rozmowy/{id}` zdejmuje oznaczenie) |
| `wiadomosci` | `id`, `rozmowa_id` (ON DELETE CASCADE), `kolejnosc`, `rola` (`user` / `assistant`), `tresc`, `meta` (JSON: czas, tok/s, kroki narzędzi) |
| `szukaj_fts` | FTS5 (`unicode61 remove_diacritics 2`) na tekście znormalizowanym, w tym ł→l, więc wyszukiwanie działa bez polskich znaków |
| `szablony` | `id`, `nazwa` (UNIQUE), `tresc`. Przy pierwszym starcie powstają 4 szablony: Asystent po polsku, Tester QA, Asystent prawny, Pisarz |
| `ustawienia` | `klucz`, `wartosc` (JSON) |

**Zadania cykliczne (D114).** Zadania leżą w ustawieniu `cykliczne`, a wynik ostatniego wykonania w `cykliczne_stan` (`{id: {ostatnio, rozmowa, blad}}`) – pisze go tylko harmonogram, więc zapis listy z przeglądarki się z nim nie ściga. `_zadania_z_terminem` nadaje `id` i `od` (chwila ustawienia terminu: nowe zadanie albo zmiana godziny, dni lub włączenia; sama zmiana nazwy czy polecenia zostawia `od`). `cykliczne.nalezne(z, ostatnio, teraz)`: dziś jest dzień zadania, godzina minęła, a termin jest późniejszy niż ostatnie wykonanie i `od` (porównanie napisów ISO) – dzięki temu przegapiony dziś termin wykonuje się raz po starcie, a zadanie dodane po godzinie dopiero w następnym terminie. `Harmonogram.petla` co 20 s bierze pierwsze czekające (najpierw kolejka „Uruchom teraz”), jeśli `silnik.stan == "gotowy"`; `Zajety` – próba później, inny błąd – zapisany w stanie bez ponawiania do następnego terminu. `_wykonaj_cykliczne` (app.py) składa prompt systemowy z ustawień i polecenie z `z_dodatkami` (data, „O mnie”), przepuszcza je przez `internet.rozmowa` z `zgody=None` (żądania wymagające zgody są odrzucane, D43) i ustawieniami internetu i kalkulatora, a wynik zapisuje jako rozmowę „{nazwa} · dd.mm gg:mm” z `grupa="Zadania"`, `nowa=1` i `meta` jak po odpowiedzi w przeglądarce. Interfejs: `zastosujStatus` pokazuje „wykonuje zadanie „…”…” i po zmianie `wykonano` odświeża listę rozmów; `pozycjaRozmowy` rysuje kropkę `.kropka-nowa` przy `r.nowa`. Przycisk Stop (`POST /czat/stop`) ustawia też `_stop_zadania`, więc przerywa zadanie także między krokami narzędzi; czat odrzucony w trakcie zadania dostaje komunikat z jego nazwą (handler `Zajety`, D121).

**API zgodne z OpenAI (D116).** `openai_api.router(daj_silnik, ustawienia)` dołączany w `app.py` przed montowaniem `static/`; `BladApi` zamienia `odpowiedz_bledu` na `{"error": {message, type, code}}`. Zależność routera `sprawdz_klucz` odrzuca żądania przy wyłączonym API (403) i bez poprawnego klucza (401). `wiadomosci_i_parametry` przepisuje `messages` bez żadnych dodatków aplikacji (`developer` → `system`, części tekstowe łączone), a `silnik.generuj` dokłada tylko pusty prompt systemowy, gdy go brak (P10). `generuj` ponawia przy `Zajety` i w czasie ładowania co 0,5 s do `CZEKAJ_S`. Strumień: pierwszy kawałek z rolą, potem `delta.content`, kawałek z `finish_reason` (`length`, gdy odpowiedź wyczerpała limit) i `data: [DONE]`; rozłączenie klienta zatrzymuje generowanie. Przycisk Stop w czacie przerywa też odpowiedź dla API (wspólny silnik).

**Własne głosy (D117).** `glos.przygotuj_folder_glosow` (w `main`, folder `dane/glosy` albo `--dane`/glosy) kopiuje wbudowane próbki z `glosy/` i dołącza własne z `wlasne.json` do wspólnego słownika `GLOSY_PROBEK` (zmienianego w miejscu – widzą go `MODELE_MOWY` Chatterboxa i Audio8 oraz `_glosy_modelu`). `mowa.SerwerMowy` podaje audio.cpp `voice_dir = glos.FOLDER_GLOSOW`. `dodaj_glos` zamienia nagranie przez `nagranie_wav` (PyAV) na WAV 24 kHz mono i sprawdza długość; `tekst_probki` szuka tekstu najpierw w `glosy/teksty.json`, potem we własnych. Walidacja `Glos` w `RodzajRozmowy` i `glos_zwykly` przyjmuje głosy z `WSZYSTKIE_GLOSY` i bieżące własne.


**Propozycje faktów do „O mnie” (D113).** `POST /rozmowy/{id}/fakty` → `fakty.propozycje(silnik, wypowiedzi, o_mnie, gguf)`: zadanie z `INSTRUKCJA` na wypowiedziach użytkownika, w GGUF z `GRAMATYKA` (obiekt `{"fakty": [...]}`), potem `wybierz` (filtr `FILTR`, oparcie w słowach rozmowy, bez faktów z „O mnie”). Interfejs (`zapamietajZRozmowy` w `app.js`): pozycja „Co zapamiętać z tej rozmowy?” w menu „Więcej” i przycisk w nagłówku czatu; okno z polami wyboru i tekstu; zapis dopisuje zaznaczone fakty do `o_mnie` (limit 4000 znaków).

**Kalkulator (D112).** Ustawienie `kalkulator` (domyślnie włączone) dokłada narzędzie `calculate(expression)` do pętli narzędzi (`internet.rozmowa(…, kalkulator=True)`), także bez internetu i plików. `kalkulator.oblicz` liczy przez `ast` z białą listą węzłów i funkcji; `wykonaj` zwraca krok z polem `rachunek` (interfejs pokazuje go z ikoną kalkulatora, nie w dzienniku internetu). `prosba_o_rachunek` wymusza wywołanie (`POCZATEK_RACHUNKU`, `GRAMATYKA_RACHUNKU`).

**Wyszukiwanie w plikach po znaczeniu (D109).** `wektory.py`: `SerwerWektorow` (llama-server z `--embeddings`, bge-m3 na procesorze, klucz API, czyste środowisko jak przy czacie, koniec po 10 min bezczynności), `Indeks` (SQLite `dane/wektory.db`, wektor float32 na SHA-256 treści fragmentu, otwierany przy pierwszym użyciu) i `Wyszukiwanie` (`stan(folder, teksty)` liczy brakujące fragmenty w tle, `oceny(pytanie, teksty)` zwraca podobieństwa albo `None`, gdy indeks nie jest gotowy). `pliki.fragmenty_do_pytania(…, znaczenie)` łączy podobieństwo z `WAGA_SLOW` × BM25 (`oceny_bm25`) i bierze najwyżej `MAKS_FRAGMENTOW_ZNACZENIE` fragmentów w granicy `ROZRZUT_ZNACZENIA`. API: `GET /pliki` zwraca `znaczenie` (stan indeksu) i `model_znaczenia`, `POST /wektory/zainstaluj`, `DELETE /wektory`.

**Akcje na zaznaczeniu (D107).** `static/zaznaczenie.js`: po `mouseup` (albo `keyup` z Shift) w `#wiadomosci` sprawdza, czy zaznaczenie leży w całości w `.wiad-model .tresc` jednej odpowiedzi, i pokazuje `.pasek-zaznaczenia` (`position: fixed`, nad zaznaczeniem, a przy górnej krawędzi okna pod nim). Akcja dodaje wiadomość użytkownika z poleceniem i cytatem i woła `generujOdpowiedz()` – bez użycia pola wpisywania.

**Gramatyki wywołań (D106).** Parametr generowania `gramatyka` (GBNF) trafia w `backend_llamacpp` do pola `grammar` żądania `/completion`. `internet.rozmowa` używa go tylko przy silniku GGUF: `GRAMATYKA_ZAPYTANIA` przy wymuszonym wyszukiwaniu oraz `gramatyka_wywolania(nazwy)` przy ponownym pisaniu wywołania, którego nie dało się odczytać.

**Linki z wyników (D105).** Krok wyszukiwania zapisuje `wyniki` (tytuł i adres). Przy prośbie o link (`PROSBA_O_LINK`) `koniec.linki` = `linki_dla_prosby(polecenie, wyniki)` – do 5 adresów, najpierw pasujące do słów prośby; interfejs pokazuje je pod odpowiedzią (`widokLinkow`, `meta.linki`). Zapytanie przepisane z przykładu instrukcji (`_kopia_przykladu`) zastępuje `zapytanie_z_rozmowy`. `zadanie()` przy `IncompleteRead` bierze odebraną część, a inne błędy odczytu zgłasza jako `BladNarzedzia`.

**Wymuszone wyszukiwanie i zmyślone linki (D104).** `internet.rozmowa`: gdy `polecenie` (ostatnia wiadomość użytkownika) pasuje do `PROSBA_O_SIEC`, pierwsze generowanie dostaje jako początek odpowiedzi `POCZATEK_SZUKANIA` (`silnik.generuj(…, kontynuacja)`), a `_strumien(…, prefiks)` rozpoznaje z nim cały blok wywołania. Na końcu `zmyslone_linki(odpowiedz, znane)` porównuje adresy z odpowiedzi z wynikami narzędzi i treścią rozmowy; nieznane trafiają do zdarzenia `koniec`, do `meta.zmyslone_linki` i do ostrzeżenia pod odpowiedzią.

**Model czytania odpowiedzi (D103).** Rejestr `glos.MODELE_MOWY`: dla każdego modelu repozytorium i plik GGUF, rodzina i zadanie audio.cpp (`clon` / `tts`), głosy (`GLOSY_PROBEK` – próbki WAV z `glosy/`, albo wbudowane, np. `GLOSY_SUPERTONIC`), domyślne głosy dla płci, czy ma emocje, czy wymaga tekstu próbki (`tekst_probki`, teksty w `glosy/teksty.json`), urządzenie (`karta` / `procesor`), pamięć karty i RTF z pomiaru. Ustawienie `glos_model`; `app._model_czytania` zwraca wybrany, a gdy go odinstalowano – pierwszy zainstalowany. `SerwerMowy.syntezuj(…, model)` uruchamia serwer od nowa przy zmianie modelu; opcje żądania według modelu (`exaggeration` tylko dla Chatterboxa, `reference_text` dla Audio8). `glos.glos_modelu` zamienia głos spoza modelu na domyślny dla płci. Model na procesorze (Supertonic) nie przenosi modelu czatu z karty (`/api/glos/miejsce`). Wyszukiwarka „Mowa” (`glos.dopasuj_wynik`): oryginał albo paczka z rejestru dostaje „Zainstaluj”, po instalacji model jest wybrany do czytania. Dopisanie modelu: wpis w rejestrze po pomiarze.

**Tok myślenia modelu (D102, plan 6.5a.6).** Parametr rozmowy `myslenie` (domyślnie wyłączony; przełącznik „Myślenie przed odpowiedzią” w panelu parametrów i w Ustawieniach → Domyślne dla nowych rozmów). Silnik ustawia przed generowaniem `backend.myslenie`, a szablon rozmowy dostaje `enable_thinking` o tej wartości. `silnik.Generowanie` rozpoznaje myślenie po znacznikach z `ZNACZNIKI_MYSLI` (`<think>…</think>` oraz `<|channel>thought…<channel|>` Gemmy-4) i przy włączonym parametrze wysyła je na bieżąco jako zdarzenia SSE `mysl`; przy wyłączonym wycina jak dotąd. Pętla narzędzi (`internet._strumien`) przepuszcza `mysl` bez zmian. Interfejs pokazuje zwinięty blok nad odpowiedzią („Myśli…”, potem „Tok myślenia · N s”), treść jako zwykły tekst. Zapis w `meta.myslenie` i `meta.mysl_czas` odpowiedzi; `historia()` nie odsyła go modelowi. Myślenie liczy się do limitu długości odpowiedzi: przy małym limicie odpowiedź może się nie zmieścić.

**Porządek w historii (D101, plan 6.5a.5).** `GET /rozmowy` zwraca przy każdej rozmowie `przypieta`, `archiwum` i `grupa`; zmienia je `PUT /rozmowy/{id}` (nazwa folderu do 40 znaków, `''` = bez folderu). Sama zmiana tych pól nie rusza `zmieniono`, więc rozmowa nie przeskakuje na górę listy. Folder to tylko nazwa zapisana przy rozmowie: istnieje, dopóki ma choć jedną rozmowę. Panel boczny (`renderujListeRozmow` w `app.js`): „Przypięte”, potem foldery alfabetycznie jako zwijane grupy z liczbą rozmów, potem rozmowy bez folderu według dat, na końcu zwinięte „Archiwum”. Przypięta rozmowa z folderu jest widoczna tylko w „Przypiętych”. Wyszukiwanie pokazuje płaską listę po dacie, razem z archiwum. Stan zwinięcia grup jest w `localStorage` (`czatai.zwiniete`). Wiersz rozmowy ma pinezkę i menu „Więcej” (zmiana nazwy, folder, archiwum, eksport w trzech formatach, usunięcie); przy dole listy menu otwiera się w górę.

**Eksport i import rozmów (D99, plan 6.5a.3).** Ikona eksportu przy rozmowie otwiera menu: Markdown, strona HTML, JSON. HTML to jeden plik bez zewnętrznych zasobów (`app._rozmowa_html`): Markdown renderuje `markdown-it-py` z `html=False`, więc znaczniki z treści wiadomości wychodzą jako tekst, a z obrazów zostają tylko osadzone `data:image/`. JSON (`Baza.eksport_json`) zawiera tytuł, model, prompt, parametry, rodzaj, streszczenie, daty i wiadomości z `meta` (załączniki, warianty); bez folderu roboczego, bo to ścieżka z tego komputera. Import (Ustawienia → Kopia zapasowa → „Importuj rozmowy…”) dokłada rozmowy jako nowe z zachowaniem dat (`Baza.importuj`); postać, której nie ma na tym komputerze, zamienia się w zwykłą rozmowę.

**Sekrety w bazie (D98, plan 6.5a.2).** Token HF, klucz Civitai i klucz API (D116; `baza.SEKRETY`) są w tabeli `ustawienia` jako `dpapi:<base64>`: szyfruje je `platforma.chron` (Windows DPAPI, klucz konta użytkownika), odczytuje `platforma.odchron`. Zapisu z innego konta albo komputera nie da się odczytać – aplikacja traktuje go jak brak tokenu. Token zapisany dawniej zwykłym tekstem jest szyfrowany przy starcie (`Baza._migruj`), a `VACUUM` z `wal_checkpoint(TRUNCATE)` usuwa jego ślady z pliku. Poza Windows zapis zostaje zwykłym tekstem.

**Kopia zapasowa (D97, plan 6.5a.1).** Ustawienia → Kopia zapasowa. „Utwórz kopię” pobiera `CzatAI-kopia-RRRR-MM-DD-GGMM.zip` z jednym plikiem `czatai.db`: rozmowy z załącznikami, szablony, postacie, „O mnie” i ustawienia. Kopię robi `Baza.kopia` (API kopii SQLite, więc jest spójna także w trakcie zapisu); token HF i klucz Civitai są z niej usuwane, a `VACUUM` czyści po nich wolne strony pliku. Modele, silniki i galeria Studia (`dane/media/`) do kopii nie trafiają. „Przywróć z pliku…” zastępuje całą bazę (`Baza.przywroc`), ale zostawia obecne: token HF, klucz Civitai, folder modeli i datę ostatniej kopii (`baza.TYLKO_TEN_KOMPUTER`). Przedtem obecny stan trafia do `dane/kopie/przed-przywroceniem-*.zip` (zostają 3 najnowsze); ten plik przywraca się tak samo jak każdą kopię. Kopia ze starszej wersji aplikacji jest migrowana, z nowszej – odrzucana. Po przywróceniu interfejs wczytuje się od nowa.

**Ustawienia domyślne** (`app.DOMYSLNE_USTAWIENIA`): `folder_modeli`, `hf_token` (pusty), `kwantyzacja: auto`, `max_kontekst: 8192`, parametry generowania (`temperature 0.7`, `top_p 0.9`, `top_k 40`, `max_new_tokens 1024`, `repetition_penalty 1.1`), `prompt: „Odpowiadaj zawsze w języku polskim.”` (D19), `motyw: ciemny`, `akcent: niebieski`, głos (`large-v3-turbo`, `cuda`, zapas `turbo_cpu`, `pl`, tempo 1.0, czytanie automatyczne wyłączone, czytanie w trakcie pisania włączone, pauza 1,2 s, tekst w rozmowie głosowej widoczny, zwykła rozmowa: głos `baryton`, emocje 0,6), `internet: false`, `rodzaje` (Kuba / Ola / Marek z `rodzaje.DOMYSLNE_RODZAJE`), `rozmowa_forma: n` (neutralnie).

## 8. Bezpieczeństwo

| Zagrożenie | Zabezpieczenie | Gdzie |
|---|---|---|
| Złośliwa strona w tej samej przeglądarce (DNS rebinding, CSRF) | Host spoza `127.0.0.1:PORT`/`localhost:PORT` → 400, obcy Origin → 403, zmiana stanu bez `X-CzatAI` → 403, brak nagłówków CORS. Awaryjne wyłączenie: `CZATAI_BEZ_STRAZY=1` | `app.straz_hosta` (D36) |
| Inny program albo strona przy API `/v1` (D116) | Domyślnie wyłączone; klucz `Bearer` porównywany `secrets.compare_digest`; żądanie z Origin (przeglądarka, także z adresu aplikacji) → 403; kontrola Host jak wyżej; tylko 127.0.0.1; model bez internetu i narzędzi | `openai_api.router`, `app.straz_hosta` |
| Path traversal w nazwie modelu | Jedna brama `sprawdz_repo_id` (regex) i ponowne sprawdzenie ścieżki przed `rmtree`/`unlink` | `modele.py` |
| Złośliwe wagi | Tylko safetensors i GGUF, bez pickle. SHA-256 plików LFS, kontrola nagłówków, przypięta rewizja, skan HF | `pobieranie.py`, `bezpieczenstwo.py`, `plik_gguf.py` (D23) |
| Własny kod modelu | `trust_remote_code=False` domyślnie. Analiza statyczna `.py` (sieć, procesy, pliki, exec/base64, ctypes) przed zgodą, zgoda zapisana w metadanych, wpis w logu | `bezpieczenstwo.analizuj_kod` |
| Podszywanie się pod autora | Porównanie z listą oficjalnych organizacji (Damerau-Levenshtein, homoglify), plakietka „oficjalny” albo ostrzeżenie | `bezpieczenstwo.ocena_autora` |
| Łańcuch dostaw llama.cpp | Przypięte wydanie, SHA-256 w kodzie, bez aktualizacji automatycznych, rozpakowanie bez zip-slip, weryfikacja przed startem, port tylko lokalny z kluczem API, wyłączone webui, sloty i agent | `llama_serwer.py`, `backend_llamacpp.py` (D39) |
| Łańcuch dostaw audio.cpp | Jak llama.cpp: przypięte wydanie, SHA-256 w kodzie, tylko 12 potrzebnych plików, weryfikacja przed startem, 127.0.0.1 na losowym porcie, bez WebUI. Głos tylko z listy (bez dowolnej ścieżki `voice_ref`). audio.cpp nie ma klucza API - ryzyko przyjęte w D55 | `llama_serwer.py`, `audio_manifest.py`, `mowa.py` |
| Szablon czatu z pliku modelu | Renderowanie w piaskownicy Jinja, szablon ≤ 64 KB | `backend_llamacpp.py`, `plik_gguf.py` |
| XSS i wyciek przez odpowiedź modelu | DOMPurify bez `img`, `style`, `svg`, `math` i atrybutu `background` - odpowiedź nie pobierze niczego z sieci z pominięciem zgody (D45); obrazki z zewnątrz w README blokowane | `app.js`, `modele.js` |
| Wyciek danych przez model z internetem | Zgoda na każde wysłanie danych, wykrywacz danych prywatnych, blokada adresów lokalnych, pełny dziennik | `internet.py`, `prywatne.py` (D43) |
| Token HF | Maskowany w interfejsie, nigdy w całości do przeglądarki, dołączany tylko do modeli gated. Zapisany w bazie jako zwykły tekst (D3) | `app.py` |
| Logo twórcy | Limit 512 KB, odrzucane SVG | `modele.py` |

Aplikacja **celowo nie filtruje treści** (D6). To założenie projektu, a nie luka. Do rozmowy dokłada tylko to, co widać w Ustawieniach (rodzaj rozmowy D53, „O mnie” D67), oraz aktualną datę i godzinę (D67, decyzja użytkownika).

## 9. Instalacja i uruchamianie

**Wymagania:** Windows 11, karta NVIDIA ze sterownikiem obsługującym CUDA 13.0 lub nowszą (`nvidia-smi`), [uv](https://docs.astral.sh/uv/), ok. 6 GB miejsca na środowisko oraz miejsce na modele. Node.js jest potrzebny tylko do testów interfejsu.

```powershell
uv venv --python 3.12 .venv
uv pip install --python .venv\Scripts\python.exe --index-strategy unsafe-best-match -r requirements.txt
.venv\Scripts\python.exe -c "import torch; print(torch.cuda.is_available(), torch.cuda.get_device_name(0))"
```

`--index-strategy unsafe-best-match`: część pakietów (np. pywebview, av) jest tylko w PyPI, a uv domyślnie bierze pakiet z pierwszego indeksu, który go zna (pytorch.org ma starsze wersje). Oba indeksy są oficjalne, a wszystkie wersje przypięte.

**Instalator poza projektem (D119):** od 2026-11-19 oba `.bat` i folder `instalacja` są usunięte z projektu; kopia leży w `CzatAI-instalator` (z `CZYTAJ.txt`) do czasu wersji instalacyjnej do testów na innym komputerze – skrypty działają tylko skopiowane z powrotem do folderu z kodem. Poniższy opis dotyczy tej kopii.

**Instalator dla osób nietechnicznych (D65):** `Zainstaluj CzatAI.bat` → `instalacja/instaluj.ps1`:
1. sprawdza 64-bit i kartę (`nvidia-smi`);
2. pobiera uv 0.11.26 z GitHuba i sprawdza SHA-256 zapisane w skrypcie;
3. `uv venv --managed-python --python 3.12` – Python pobrany przez uv do `uv\python` (zmienne `UV_PYTHON_INSTALL_DIR`, `UV_CACHE_DIR` wskazują folder aplikacji; ustawione wcześniej `UV_CACHE_DIR` jest szanowane);
4. biblioteki jak wyżej i test PyTorch;
5. `python -m llama_serwer` instaluje silnik GGUF tą samą drogą co Ustawienia; skrót na pulpicie (`-BezSkrotu` go pomija).

Skrypty `.ps1` są w UTF-8 z BOM (PowerShell 5.1 bez BOM czyta je jako ANSI). `Odinstaluj CzatAI.bat` → `instalacja/odinstaluj.ps1`: odmawia, gdy działa proces z folderu aplikacji; usuwa `.venv`, `uv`, `dane\llama`, `daneudiocpp` i skrót wskazujący na tę instalację; `dane` i modele tylko po drugim potwierdzeniu, a folder modeli spoza folderu aplikacji (ustawienie `folder_modeli`) zostaje nietknięty. `instalacja/zbuduj_paczke.ps1` tworzy `dist\CzatAI-<data>-<commit>.zip` z `git archive` bez `tests`, `.claude` i `narzedzia`. Próba (2026-11-02, kopia w folderze tymczasowym): instalacja 63 s z pamięcią podręczną uv, aplikacja startuje, silnik GGUF sprawdzony; odinstalowanie zostawia tylko kod.

**Uruchomienie:** `start.bat` uruchamia serwer w oknie konsoli i otwiera przeglądarkę. Zamknięcie okna kończy aplikację. To samo bez skryptu: `.venv\Scripts\python.exe app.py`.

| Opcja / zmienna | Znaczenie |
|---|---|
| `--port 8001` | inny port. Straż hosta porównuje Host z faktycznym portem |
| `--bez-przegladarki` | nie otwiera przeglądarki |
| `--dane <folder>` | osobne dane, np. do testów: baza, profil sprzętu, aktualizacje, galerie, indeks plików, próbki głosów oraz (od 2026-11-20) metadane i logo modeli (`modele/`, z opisami grafiki, LoRA, powiększania i muzyki) i karty z „Więcej” (`karty/`); silniki (llama.cpp, audio.cpp, sd.cpp) i profil okna zostają wspólne |
| `CZATAI_BEZ_STRAZY=1` | wyłącza straż hosta (niezalecane) |

Jeśli port jest zajęty przez działającą instancję CzatAI, `app.py` tylko otwiera przeglądarkę i kończy działanie.

**Przypięte wersje** są w [requirements.txt](../requirements.txt). Dwie z nich wymagają uwagi:

- `av==18.1.0`: dekodowanie nagrań z przeglądarki (D84); wersja sprawdzona w tym projekcie.
- `nvidia-cublas-cu12` i `nvidia-cudnn-cu12` (ok. 1,3 GB): CTranslate2 potrzebuje CUDA 12, a PyTorch ma CUDA 13. Foldery z DLL są dodawane do ścieżki przed importem.

## 10. Testy

```powershell
.venv\Scripts\python.exe -m pytest                              # wszystkie
.venv\Scripts\python.exe -m pytest -m "not gpu and not siec"    # szybkie, bez karty i internetu
```

| Plik | Funkcji testowych | Zakres |
|---|---|---|
| `test_api.py` | 31 | trasy z atrapą silnika, straż hosta, `Cache-Control` |
| `test_karta.py` (D123, D124) | 23 | arbiter karty: przejścia stanu, powrót czatu raz (także wyścig z `Barrier`), konflikt bez skutków ubocznych, poprawione błędy 1–7, karencja, wyjście ze Studio w trakcie pracy, czekanie na pamięć karty (NVML), tabela reguły RAM i granica co do bajta |
| `test_procesy.py` (D123) | 9 | `Proces` z fałszywym serwerem (`tests/falszywy_serwer.py`: ok, oom, cisza): start, klucz poza poleceniem i logiem, czyste środowisko bez `HF_TOKEN`, brak pamięci, limit startu bez osieroconego procesu, opis błędu; każdy z pięciu silników na fałszywym serwerze |
| `test_openai_api.py` (D116) | 8 | klucz i wyłączone API, Origin i Host przy `/v1`, lista modeli, goły model (bez dodatków aplikacji), strumień, błędy, czekanie na zajęty model, nowy klucz |
| `test_wlasne_glosy.py` (D117) | 4 | folder z wbudowanymi próbkami, zgoda, format i długość próbki, głos w listach Chatterboxa i Audio8 (nie Supertonica), tekst próbki, odsłuch, usunięcie z głosem zastępczym, limit, odczyt po ponownym starcie |
| `test_internet.py` (D106) | +2 | gramatyka przy wymuszonym wyszukiwaniu tylko w silniku GGUF, ponowne pisanie zepsutego wywołania z gramatyką |
| `test_internet.py` (D105) | +4 | linki z wyników przy prośbie o link (dopasowanie do prośby), bez listy przy innych prośbach, zastępcze zapytanie zamiast przepisanego przykładu, urwana strona nie przerywa odpowiedzi |
| `test_internet.py` (D104) | +4 | rozpoznawanie prośby o internet, wymuszone wyszukiwanie tylko w pierwszym kroku, model sam decyduje bez takiej prośby, zmyślone linki (adres użytkownika jest znany, bez internetu nie ma porównania) |
| `test_glos.py`, `test_api.py` (D103) | +3 | rejestr modeli czytania, głos zastępczy według płci, wynik wyszukiwarki do zainstalowania, konfiguracja serwera dla modelu (karta / procesor), wybór modelu przez API i zastępczy model po odinstalowaniu |
| `test_logika.py` (D102) | +1 | tok myślenia jako osobne zdarzenia: `<think>` i znaczniki Gemmy-4, myślenie otwarte w prompcie, urwane, model bez myślenia |
| `test_api.py` (D101) | +1 | przypięcie, folder i archiwum w liście rozmów, bez zmiany daty rozmowy, limit długości nazwy folderu |
| `test_api.py` (D99) | +2 | eksport HTML bez obcego kodu i bez zasobów z sieci, eksport JSON bez ścieżki folderu, import z zachowaniem dat i treści, odrzucenie obcych plików |
| `test_baza.py` (D98) | +2 | sekrety zaszyfrowane w pliku bazy, nieczytelny zapis = brak tokenu, stary jawny token szyfrowany przy starcie bez śladów w pliku i WAL |
| `test_baza.py` (D119) | +1 | szybkość na model: tylko odpowiedzi asystenta od 20 tokenów, z pomiarem i modelem |
| `test_studio.py`, `test_api.py` (D120) | +4 | wymiary PNG, polecenie z `--hires-upscalers-dir` i bez modelu, `powieksz` (bez restartu, blokada w trakcie generowania, start bez modelu), trasa: nowy obraz w galerii, oryginał zostaje, limit 8192 px, zły identyfikator |
| `test_api.py`, `test_baza.py` (D97) | +4 | kopia zapasowa: brak sekretów w pliku, przywrócenie rozmów, indeksu wyszukiwania i ustawień, zachowanie tokenu i folderu modeli, odrzucenie obcego pliku i kopii z nowszej wersji, 409 w trakcie generowania |
| `test_obrazy.py` | 8 | wybór projektora, instalacja i doinstalowanie, znacznik i szacunek tokenów, najpierw najstarsze obrazy, walidacja obrazów w API, eksport |
| `test_aktualizacje.py` | 9 | porównanie plików, sam opis to nie aktualizacja, skrót z blobu, nowsze wersje, raz na dobę, bez sieci, sprzątanie rewizji, API |
| `test_modele.py` | 36 | wyszukiwanie, plakietki, formaty, GGUF, odinstalowanie, ikona twórcy |
| `test_internet.py` | 19 | parser wywołań, blokada adresów lokalnych, zgody, pętla narzędzi |
| `test_media_czat.py` | 4 | obraz i muzyka w rozmowie (D92): plan narzędzi i instrukcja, zgoda z poprawką kończy odpowiedź, odmowa i błąd wracają do modelu, ukryty znacznik `<tool_response>` |
| `test_civitai.py` | 6 | Civitai (D93): wyniki i filtry (pickle, wideo, rodzina → baseModels), LoRA tylko zgodne, plan modelu i LoRA z wersją, instalacja w trybie Civitai (klucz tylko dla pliku z Civitai), wznawianie pobierania bez klucza po przekierowaniu, wersja innego modelu odrzucona |
| `test_nagrania.py` | 5 | nagrania (D94): znaczniki i kolejność danych (obrazy, potem nagrania), szacunek tokenów z długości WAV, model bez dźwięku dostaje „[nagranie]”, najstarsze nagrania pomijane, API przyjmuje tylko WAV 16 kHz mono do 5 min, eksport, bez narzędzi mediów przy nagraniu |
| `test_muzyka.py` (D96) | +3 | zapytania według rodziny (YuE2 z limitem klatek, MiniMax wymaga tekstu), dopasowanie wyników wyszukiwarki i „Polecane” tylko zmierzone, paczka plików kompletna dopiero w całości i odinstalowana w całości |
| `test_logika.py` | 16 | szablon systemowy, przycinanie, stan silnika |
| `test_glos.py` | 15 | katalog, wybór urządzenia, tekst do czytania |
| `test_mowa.py` | 10 | rodzaje rozmowy i formy gramatyczne, instalator z manifestu (lista plików, zip-slip, podmieniony plik, zła suma), wybór karty, opcje emocji, dowiązanie GGUF |
| `test_pliki.py` | 19 | odczyt TXT/MD/DOCX/ODT/PDF, arkuszy XLSX/ODS/CSV z nazwami kolumn i datami, HTML, RTF, JSON (D95), skan bez tekstu, fragmenty, dobór po słowach, limity, zapis tylko w folderze; narzędzia: odczyt, zapis za zgodą (poprawiona nazwa, odmowa, zastąpienie), internet za zgodą po odczycie |
| `test_bezpieczenstwo.py` | 14 | autorzy, analiza kodu, pickle, safetensors |
| `test_baza.py` | 10 | rozmowy, FTS bez polskich znaków, szablony, ustawienia |
| `test_pamiec.py` | 9 | szacunki pamięci i dopasowanie |
| `test_gpu.py` (`gpu`) | 6 | prawdziwy model na karcie: ładowanie, strumień, Stop, zwalnianie VRAM |
| `test_sprzet.py` | 5 | profil, rezerwy, wykrywanie zmian, uszkodzony plik |
| `test_instalacja.py` (`siec`) | 2 | prawdziwa instalacja, anulowanie, odinstalowanie bez resztek (ok. 1–1,5 GB z HF) |

Testy `gpu` wymagają zainstalowanego modelu, który w 4-bit mieści się na karcie. Bez niego są pomijane.

**Testy interfejsu** (jsdom) uruchamiają stronę na prawdziwym serwerze z czystym folderem danych:

```powershell
.venv\Scripts\python.exe app.py --port 8001 --bez-przegladarki --dane $env:TEMP\czatai-test   # w osobnym oknie
cd tests\ui; npm install; npm test
```

Są trzy zestawy: `test_ui.js` (historia, panel, szablony, ustawienia, motyw, token), `test_ui_glos.js` i `test_podpowiedzi.js`. Za każdym razem potrzebny jest nowy folder `--dane`, bo ponowne użycie starego daje fałszywe błędy. Mikrofonu nie da się sprawdzić automatycznie.

**Pomiar wydajności** to narzędzie, a nie test, i uruchamia się przy zamkniętej aplikacji. `narzedzia\pomiar.py` mierzy obecny silnik, a z `--llama-server <exe> --gguf <plik>` także llama.cpp. Wynik zapisuje się w `dane/pomiary/`.

## 11. Rozwiązywanie problemów

- **Oceny modeli nie pasują do komputera**, np. po przeniesieniu aplikacji. Profil powstaje przy pierwszym uruchomieniu. Odśwież go przez **Modele → Sprawdź ponownie**, najlepiej z wyładowanym modelem i zamkniętymi grami.
- **Przerwana instalacja.** Ukończone pliki zostają, a przerwany zaczyna się od nowa (huggingface-hub 2.x). Niepełny model ma przycisk „Dokończ instalację”.
- **Mikrofon nie działa.** Przeglądarka musi mieć zgodę na mikrofon dla `127.0.0.1:8000`. W Windows: Ustawienia → Prywatność → Mikrofon → zezwól aplikacjom klasycznym.
- **Dyktowanie trwa kilka sekund.** Bez karty zintegrowanej Parakeet liczy na procesorze (ok. 2,7 s na 5 s mowy); pierwsze nagranie po starcie trwa dłużej (rozgrzanie). Ustawienia → Głos → „Gdzie liczy” pokazuje urządzenie.
- **Model 7–8 B na karcie 4 GB.** Wybierz wersję GGUF. W safetensors 4-bit model się nie mieści: Windows (WDDM) po cichu przenosi nadmiar do RAM i tempo spada do ok. 1 tok/s. Aplikacja pokazuje wtedy ostrzeżenie.
- **Status „częściowo w RAM” i wolne odpowiedzi.** Kartę zajmują inne programy, np. gra. Zamknij je i załaduj model ponownie.
- **Silnik GGUF się nie uruchamia.** Ustawienia → Silnik GGUF pokazuje, czy pliki są kompletne i niezmienione. W razie problemu odinstaluj i zainstaluj go ponownie. SmartScreen może pytać o `llama-server.exe` (oficjalny, niepodpisany plik projektu llama.cpp).
- **„Brak połączenia z serwerem” mimo działającej aplikacji.** Przeglądarka połączyła stary `app.js` z nowym `index.html`. Od 2026-10-22 serwer wysyła `Cache-Control: no-cache`, więc wystarczy jednorazowo odświeżyć stronę przez Ctrl+F5. Prawdziwy błąd interfejsu trafia do konsoli (F12).
- **Model z internetem przekręca słowa lub adresy** (np. „ku rs eu ro”). To wada konkretnego pliku GGUF, w którym tokenizer zapisano inaczej niż w oryginale (sprawdzone na `mradermacher/Bielik-Minitron-7B-v3.0-Instruct-heretic-GGUF`). Wybierz GGUF z innego źródła albo wersję safetensors.
- **Pierwsze uruchomienia po instalacji są bardzo wolne.** Windows Defender skanuje świeże pliki w `.venv`. Opcjonalnie dodaj `.venv` do wykluczeń.
- **Aplikacja zwalnia, gdy okno konsoli jest w tle.** Powinno to być wyłączone przy starcie (EcoQoS, D34). Jeśli wraca, sprawdź plan zasilania Windows.
- **Ochrona API blokuje nietypową konfigurację.** Uruchom z `CZATAI_BEZ_STRAZY=1` (niezalecane).
