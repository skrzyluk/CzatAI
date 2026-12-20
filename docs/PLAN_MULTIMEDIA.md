# CzatAI – plan: grafika, dźwięk i wideo

Plan z 2026-10-30, przed rozpoczęciem prac. Każdy etap zaczyna się pomiarem na tym laptopie (krok 0). Wynik pomiaru i decyzje z sekcji „Do decyzji” trafiają do [rejestru](ANALIZA.md#dodatek-a-rejestr-decyzji) przed pisaniem kodu.

**Sprzęt docelowy:** laptop z kartą NVIDIA 4 GB, procesorem 10-rdzeniowym i 16 GB RAM. Sam FLUX w Q4 z enkoderami zajmuje na dysku około 12 GB, a SDXL około 7 GB. Przy braku miejsca użytkownik sam je zwolni (D50).

## 1. Cel

Aplikacja ma znajdować modele do danego zadania, oceniać, czy zadziałają na tym komputerze, a potem je uruchamiać. Obowiązują te same zasady co przy czacie: działanie lokalne, brak filtrów treści po stronie aplikacji, tylko pliki `safetensors` i `gguf` (nigdy pickle), osobne procesy dla ciężkich zadań.

## 2. Co realnie zadziała na tym sprzęcie

Szacunki przed pomiarem. Krok 0 każdego etapu je potwierdzi albo poprawi.

| Zadanie | Przykładowe modele | Szacunek | Ocena |
|---|---|---|---|
| Grafika | Stable Diffusion 1.5, SDXL-Turbo, FLUX.1-schnell (GGUF) | SD 1.5: kilka do kilkunastu sekund na obraz 512 px; FLUX: około minuty | dobrze |
| Mowa | Piper (już jest), XTTS-v2, Chatterbox Multilingual | do zmierzenia; obsługa polskiego do sprawdzenia przy każdym modelu | dobrze |
| Muzyka i dźwięki | MusicGen small/medium, Stable Audio Open | kilkadziesiąt sekund na kilka do kilkunastu sekund dźwięku | średnio |
| Animacja i wideo | Wan 2.1/2.2 (1,3 B / 5 B), LTX-Video, AnimateDiff | kilkanaście do kilkudziesięciu minut na parę sekund w niskiej rozdzielczości | słabo |

**Licencje:** wiele modeli multimedialnych zabrania użytku komercyjnego (np. wagi MusicGen: CC-BY-NC, XTTS-v2: CPML) albo jest „gated” (Stable Audio Open). Istniejąca plakietka licencji pokazuje to już w wynikach.

## 3. Elementy wspólne (budowane w etapie M0 i M1, używane przez wszystkie)

1. **Zarządca karty.** Na 4 GB mieści się jeden duży model naraz. Przed generowaniem obrazu, dźwięku czy wideo model czatu musi zwolnić kartę. Whisper już dziś przechodzi wtedy na procesor (D33). Model czatu jest wyładowywany automatycznie, z komunikatem, a po zakończeniu wraca (D49).
2. **Zadania w tle.** Generowanie trwa od sekund do kilkudziesięciu minut. Każde zadanie działa w osobnym procesie, tak jak pobieranie (`pobieranie.py`), z postępem, przyciskiem Anuluj i sprzątaniem po zamknięciu aplikacji (Job Object, `pilnuj_rodzica`). Kolejka ma jedno zadanie na kartę naraz.
3. **Wyniki.** Pliki w `dane/media/` razem z opisem (prompt, model, parametry, ziarno), żeby dało się powtórzyć wynik. Galeria z podglądem, odtwarzaniem i usuwaniem.
4. **Typ zadania w menedżerze modeli.** Zainstalowane modele mają w metadanych pole `zadanie` (czat / grafika / mowa / muzyka / wideo). Lista modeli i wybór w czacie pokazują tylko modele właściwego typu.
5. **Bez filtrów treści.** Potoki z wbudowanym filtrem (np. `safety_checker` w Stable Diffusion w diffusers) są uruchamiane bez niego. Warto to zapisać jako decyzję, analogicznie do celu projektu.

## 4. Etapy

### Etap M0 – wyszukiwanie według zadania (zrobione 2026-11-06, D85)

Bez nowych zależności. Tylko wyszukiwarka i oceny. Modele bez silnika są widoczne z plakietką „jeszcze nieobsługiwane” i bez przycisku Zainstaluj.

0. **Sprawdzenie danych z HF:** czy dla repozytoriów diffusers (`model_index.json`, kilka komponentów) i modeli audio HF podaje liczbę parametrów (`safetensors`) i rozmiar plików. Od tego zależy ocena dopasowania. Jak często spotyka się pojedyncze pliki checkpoint i GGUF (FLUX, Wan).

   **Wynik (2026-10-30, po 8 najpopularniejszych w każdym zadaniu):** liczbę parametrów HF podaje tylko dla około 1/3 modeli: repozytoriów diffusers (SD 1.5: 0,86 B, SDXL: 2,57 B, Wan 2.1 1,3 B: 1,42 B, LTX-Video: 1,92 B) i części modeli transformers. Bez niej są repozytoria GGUF (Qwen-Image, Z-Image, Wan 2.2), pojedyncze pliki ComfyUI (`diffusion-single-file`: FLUX, Wan 2.2, LTX-2.5) i większość TTS. Dla nich ocena musi korzystać z rozmiarów plików (`model_info(files_metadata=True)`, jedno zapytanie na model, z pamięcią podręczną, tak jak kontekst w czacie). Pole `library_name` dobrze wskazuje silnik: `diffusers`, `diffusion-single-file`, `gguf`/`ggml`, `transformers`, `audio.cpp` oraz biblioteki pojedynczych modeli (`coqui`, `chatterbox`, `stable-audio-3`…). Warto obejrzeć audio.cpp (GGUF dla mowy i muzyki, droga podobna do llama.cpp) przy etapach M2 i M3.
1. **Wybór „Zadanie”** w wyszukiwarce: Czat (domyślnie), Grafika (`text-to-image`, `image-to-image`), Mowa (`text-to-speech`), Muzyka i dźwięki (`text-to-audio`), Wideo (`text-to-video`, `image-to-video`).
2. **Filtry zależne od zadania** (zmienione w D88: te same filtry dla wszystkich zadań, dopasowane do zadania). Filtry tylko dla czatu (bez odmów według nazwy, ukryj bazowe, rodzina, kontekst, GGUF) są ukryte przy innych zadaniach. Wspólne zostają: rozmiar, licencja, gated, dopasowanie, sortowanie.
3. **Ocena dopasowania** dla każdego typu: rozmiar wag plus narzut (enkodery tekstu, VAE, bufory). Współczynniki są wstępne i poprawiane po kroku 0 kolejnych etapów.
4. **„Polecane dla tego komputera”**, czyli odpowiedź na pytanie o *najlepsze* modele. HF nie ma oceny jakości, a sama popularność nie mówi, czy model zadziała na 4 GB. Dlatego krótka lista modeli sprawdzonych pomiarem w krokach 0 jest zapisana w aplikacji (plik JSON, jak manifest llama.cpp) i pokazywana nad wynikami. Lista rośnie z każdym etapem.
5. **Testy:** zapytania do HF z atrapą (tagi zadań), oceny dopasowania, ukrywanie filtrów w interfejsie.

**Kryterium ukończenia:** po wybraniu „Grafika” widzę modele graficzne posortowane według popularności, z oceną dopasowania i plakietką licencji. Filtry czatu znikają.

### Etap M1 – grafika (zrobione 2026-11-06, D86, D87; LoRA – krok M1b, D89)

0. **Pomiar i wybór silnika (D-M1):** SD 1.5, SDXL-Turbo i FLUX.1-schnell Q4 w dwóch silnikach:
   - **stable-diffusion.cpp:** binarka z oficjalnego wydania sprawdzana SHA-256, jak llama.cpp. GGUF, Vulkan, część modelu w RAM. Obsługuje też LoRA i wideo Wan.
   - **diffusers:** Python, korzysta z zainstalowanego PyTorch. Szersza obsługa modeli (także audio i wideo), ale na 4 GB wymaga przenoszenia części modelu do RAM przez PCIe, a to przy czacie było bardzo wolne (D28).

   Mierzone: czas na obraz 512 i 1024 px, szczyt VRAM i RAM, jakość przy kwantyzacji Q4/Q8.

   **Wynik (2026-11-06, karta 4 GB, RAM 16 GB, sd.cpp master-1052-f5df5f8):** z modelem trzymanym w pamięci (`sd-server`) kolejne obrazy: sd.cpp CUDA 12 – SD 1.5 512 px (20 kroków) 6,6 s, SDXL-Turbo 3,8 s (512) / 11,1 s (1024), FLUX.1-schnell Q4_0 6,1 s / 24,6 s; pierwszy obraz po starcie 9–44 s (wczytanie wag na kartę). sd.cpp Vulkan 1,2–3× wolniej (SDXL-Turbo 10,4 s, FLUX 9,1 s przy 512 px); FLUX na Vulkanie działa tylko z T5 na procesorze, a auto-fit potrafi położyć wagi na Intel UHD („device lost”). diffusers: SD 1.5 4,7 s (wczytanie 11 s), SDXL-Turbo 18 s / 72 s (PyTorch przelewa pamięć karty do RAM), FLUX ok. 6 min na obraz i segfault. Pamięć sd.cpp: 2,1–3,1 GB karty, 3,3–7,3 GB RAM. Kwantyzacja przy wczytaniu (`--type q4_0`) wydłuża czas 2×, więc modele trzeba pobierać jako gotowe GGUF; jakość q4/q8 bez widocznej różnicy. Decyzja: D86.
1. **Silnik grafiki** w osobnym procesie, korzystający z elementów wspólnych (p. 3): kolejka, postęp, Anuluj, zwolnienie karty.
2. **Instalacja modeli graficznych:** wzorce plików dla diffusers, pojedynczego checkpointu i GGUF. Brakujące komponenty (VAE, enkodery tekstu FLUX) dobierane automatycznie, z informacją o łącznym rozmiarze przed pobraniem.
3. **Interfejs w zakładce „Studio” (D48):** pole opisu, opis negatywny, rozmiar, liczba kroków, ziarno, liczba obrazów. Wynik w galerii z przyciskami Zapisz, Powtórz z innym ziarnem i Użyj jako wejście (image-to-image).
4. **LoRA dla grafiki** (krok M1b, osobna decyzja). W grafice to podstawowy sposób na styl i postać. Dziś adaptery LoRA są oznaczane jako nieobsługiwane, bo dotyczyło to czatu.
5. **Testy:** proces generowania z atrapą silnika, kolejka i anulowanie, zapis metadanych, interfejs w jsdom.

**Kryterium ukończenia:** wpisuję opis i dostaję obraz SD 1.5 w czasie zmierzonym w kroku 0. Załadowany model czatu zwalnia kartę zgodnie z D-M3 i wraca po zakończeniu. Wszystko działa bez internetu po instalacji modelu.

### Etap M2 – rozmowa głosowa z rodzajami rozmowy (realizowany teraz, D51–D54)

**Cel:** rozmowa głosowa z czatem bez klikania (D52), w jednym z trzech rodzajów rozmowy (D53), głosem oddającym emocje (D54).

**Silnik mowy: audio.cpp** (zamiast bibliotek Pythona). Jeden program (`audiocpp_server`) z gotowymi wersjami dla Windows (Vulkan, CUDA), modele GGUF i serwer HTTP, czyli ta sama droga co llama.cpp (D39): oficjalne wydanie, sumy SHA-256 zapisane w aplikacji, osobny proces. Pakiet `chatterbox-tts` z PyPI odpada, bo wymaga torch 2.6 i transformers 5.2 (konflikt z czatem). Kandydaci z polskim i kontrolą głosu: **Chatterbox** (MIT, 0,5 B, Q8 2,1 GB, parametr `exaggeration`, głos z próbki WAV), **VoxCPM2** (2 B, opis głosu i sterowanie), **OmniVoice** (CC-BY-NC). Piper zostaje jako szybki głos zapasowy.

0. **Pomiar (2026-10-30):** Chatterbox Q8 w audio.cpp v0.9.3 (sumy SHA-256 zgodne z wydaniem), głos z próbki Pipera „bass”.
   - **Karta (Vulkan):** po wczytaniu modelu około 3,2–3,9 s na zdanie, RTF 0,82–0,87, czyli szybciej niż czas mówienia. Pierwsze uruchomienie z przygotowaniem modelu: 27 s. Szczyt VRAM **2,7–2,8 GB** (`mem_saver` nie pomaga). Trzeba wskazać kartę NVIDIA (`--device 1`), bo urządzenie 0 to zintegrowany Intel i wtedy brakuje pamięci.
   - **Procesor:** zwykła wersja CPU kończy się błędem „Illegal instruction” (instrukcje, których procesor testowy nie ma). Wersja `cpu-portable` działa, ale **RTF 30** (około 105 s na zdanie), więc odpada. Głos musi działać na karcie.
   - **Zrozumiałość (Whisper turbo):** wszystkie próbki odczytane poprawnie, z jednym błędem przy `exaggeration=0.8` („no błagam” → „nabłagam”).
   - **Czat na procesorze** (Bielik 7B Q4_K_M, `-ngl 0`, wariant `cpu` w `narzedzia/pomiar.py`): **8,6 tok/s** przy 512 tokenach, **6,5 tok/s** przy 4096, około 0,3 GB karty. Mowa potrzebuje około 4 tok/s, więc czat nadąża.
   - **Wniosek dla 4 GB:** głos (2,8 GB) + Whisper turbo (1,2 GB) się nie mieszczą. Do zmierzenia: Whisper small/medium na karcie obok głosu, a czat w trybie rozmowy głosowej na procesorze.
   - Próbki do odsłuchu (profesjonalna 0,3 / miłosna 0,6 / przyjacielska 0,8) w folderze tymczasowym sesji; ocena brzmienia należy do użytkownika.
**Stan (2026-10-30): część 1 gotowa** - rodzaje rozmowy (kroki 1 i 2) oraz czytanie głosem z emocjami; sprawdzone na prawdziwym Chatterboxie i Bieliku 7B. **Część 2 gotowa (D56, D57):** rozmowa ciągła, czytanie w trakcie pisania, ukrywanie tekstu; Piper usunięty - wszędzie głos z emocjami; czat na procesorze, gdy czytanie jest potrzebne. Etap M2 zakończony.

1. **Rodzaje rozmowy (D53):** wybór w nagłówku czatu, zapamiętywany dla rozmowy. Każdy rodzaj to opis relacji i słownictwa (edytowalny w Ustawieniach), dołączany do promptu systemowego obok szablonu, oraz ustawienia głosu (próbka głosu, `exaggeration`, tempo). W Ustawieniach: jak model zwraca się do użytkownika (męska / żeńska / neutralna) i płeć oraz imię rozmówcy dla każdego rodzaju.
   - *Przyjacielska:* swobodnie, szczerze, może krytykować, obśmiewać i trochę przeklinać.
   - *Miłosna:* czule, z naciskiem na więź emocjonalną, pamięta o uczuciach rozmówcy.
   - *Profesjonalna:* jak kolega z pracy, rzeczowo, bez emocji.
2. **Silnik mowy audio.cpp:** instalacja jak llama.cpp (Ustawienia → Głos), modele głosowe w `modele/glos/`, synteza zdanie po zdaniu w trakcie generowania odpowiedzi.
3. **Rozmowa ciągła (D52):** przycisk „Rozmowa głosowa”; wykrywanie końca wypowiedzi po pauzie, wysyłka, czytanie odpowiedzi zdanie po zdaniu, ponowne słuchanie; mówienie w trakcie odpowiedzi ją przerywa (z tłumieniem echa przeglądarki).
4. **Testy:** prompty rodzajów rozmowy (formy gramatyczne), dzielenie na zdania w strumieniu, kolejka syntezy i przerywanie, API z atrapą serwera audio.cpp, interfejs w jsdom.

**Kryterium ukończenia:** włączam rozmowę głosową, mówię po polsku i bez klikania słyszę odpowiedź w wybranym rodzaju rozmowy. W przyjacielskiej rozmówca żartuje i przeklina, w miłosnej mówi czule, w profesjonalnej rzeczowo, a głos brzmi wyraźnie inaczej w każdej z nich.

### Etap M3 – muzyka i dźwięki (zrobione 2026-11-07, D90: ACE-Step i Stable Audio Music w audio.cpp)

0. **Pomiar:** MusicGen small/medium (jest w zainstalowanym `transformers`, więc bez nowych zależności) i Stable Audio Open (diffusers, gated). Czas na 10 s dźwięku, VRAM, jakość.
1. **Silnik audio** w osobnym procesie (elementy wspólne).
2. **Interfejs:** opis, długość, ziarno; odtwarzacz i zapis w galerii.

**Kryterium ukończenia:** z opisu powstaje kilkunastosekundowy fragment muzyki albo efekt dźwiękowy.

### Etap M4 – animacja i wideo (pominięte 2026-11-07, D91)

0. **Pomiar wykonalności (decyduje, czy etap ma sens):** Wan 2.1/2.2 1,3 B i LTX-Video, w silniku wybranym w M1, jeśli je obsługuje. Czas i szczyt pamięci dla 2–5 s klipu w 480p. Jeśli wynik to kilkadziesiąt minut na klip, etap kończy się na ewentualnej krótkiej animacji z AnimateDiff na SD 1.5.
1. **Zadania długotrwałe:** szacowany czas przed startem, możliwość zostawienia pracy w tle, wznowienie widoku po odświeżeniu strony.
2. **Interfejs:** tekst albo obraz na wejściu, długość, rozdzielczość; odtwarzacz w galerii.

**Kryterium ukończenia:** z opisu albo obrazu powstaje krótki klip, a czas zgadza się z szacunkiem pokazanym przed startem.

### Etap M5 – multimedia w rozmowie (zrobione 2026-11-07, D92: obraz i muzyka)

Model czatu wywołuje narzędzia `obraz`, `dźwięk` i `wideo` tak jak dziś narzędzia internetu (D43): sam pisze opis, a wynik pojawia się w rozmowie. Na 4 GB odbywa się to po kolei: model czatu pisze opis, zwalnia kartę, powstaje wynik, model czatu wraca. Każde wywołanie może wymagać potwierdzenia (D-M4), bo trwa i zajmuje kartę.

**Kryterium ukończenia:** proszę w czacie „narysuj…” i obraz pojawia się w odpowiedzi.

**Wykonanie (D92):** narzędzia `create_image` i `create_music` (wideo pominięte, D91). Przed każdym wywołaniem karta zgody z opisem do poprawienia, modelem i szacowanym czasem; wynik w odpowiedzi, model czatu wraca w tle; tworzy model ostatnio użyty w Studio. Próba z Bielikiem 7B i Stable Audio Music: utwór 10 s w odpowiedzi po 10,3 s.

## 5. Kolejność i zależności

M0 → M1 → M2 → M3 → M4 → M5. M1 buduje elementy wspólne (p. 3), z których korzystają M2–M5. M2 i M3 można zamienić miejscami. M5 ma sens po M1, nie trzeba czekać na M4.

## 6. Do decyzji

| Nr | Pytanie | Kiedy | Wstępna rekomendacja |
|---|---|---|---|
| D-M1 | Silnik grafiki: stable-diffusion.cpp czy diffusers | **zdecydowane (D86)** | stable-diffusion.cpp do grafiki i wideo (GGUF, ta sama droga co llama.cpp), `transformers`/diffusers do audio. Do potwierdzenia pomiarem. |
| D-M2 | Gdzie generować: osobna zakładka „Studio” czy tylko w czacie | **zdecydowane (D48)** | osobna zakładka „Studio”; w czacie od M5 |
| D-M3 | Zwalnianie karty: automatycznie wyładować model czatu czy pytać | **zdecydowane (D49)** | automatycznie, z komunikatem; model czatu wraca po zakończeniu |
| D-M4 | Czy wywołania narzędzi multimedialnych w czacie wymagają potwierdzenia | **zdecydowane (D92)** | tak – karta zgody z opisem do poprawienia dla obrazu i utworu |
| D-M5 | Czy klonowanie głosu wchodzi w zakres | **zdecydowane (D117)**: tak, z obowiązkowym potwierdzeniem zgody; wcześniej: propozycja w [HISTORIA_I_ROZWOJ.md, 6.5a.15](HISTORIA_I_ROZWOJ.md#65a-propozycje-z-przeglądu-funkcjonalnego-2026-11-13) | tak, tylko z ostrzeżeniem o zgodzie |
| D-M6 | Źródła: tylko Hugging Face czy także Civitai (dużo modeli i LoRA do grafiki) | **zdecydowane (D93)**: także Civitai – modele bazowe i LoRA, tylko safetensors i GGUF | najpierw tylko HF; Civitai osobno (inne API, pliki często tylko jako pickle) |
| D-M7 | Gdzie trzymać duże modele, skoro na dyskach zostało 12–24 GB | **zdecydowane (D50)** | bez dodatkowych zabezpieczeń; użytkownik sam zwolni miejsce |

## 7. Ryzyka

- **Pamięć karty:** 4 GB to dolna granica dla SDXL i FLUX oraz wyraźnie za mało dla wideo. Część modelu w RAM spowalnia generowanie. Krok 0 każdego etapu pokaże, ile.
- **Zależności:** nowe biblioteki (diffusers, coqui-tts) mogą wymagać innych wersji `transformers` i `torch` niż czat. Rozwiązanie awaryjne: osobny proces z osobnym środowiskiem `uv`.
- **Wzrost złożoności:** każdy silnik to kolejny proces, kolejne testy i kolejne przypadki brzegowe zwalniania karty. Dlatego etapy są osobne i każdy zaczyna się decyzją.
