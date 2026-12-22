# CzatAI

Lokalny czat z modelami językowymi o otwartych wagach, pobieranymi z Hugging Face i uruchamianymi wyłącznie na tym komputerze. Bez chmury, bez telemetrii, bez filtrowania treści po stronie aplikacji. Interfejs jest po polsku.

**Stan projektu:** zakończony 2026-12-02, z późniejszymi poprawkami (2026-12-19: wspólna obsługa procesów silników i arbiter karty graficznej). Podsumowanie, otwarte sprawy i to, jak wznowić prace, opisuje [docs/HISTORIA_I_ROZWOJ.md, p. 7](docs/HISTORIA_I_ROZWOJ.md#7-zamknięcie-projektu-2026-12-02).

## Co potrafi

- **Rozmowa** z modelami w dwóch formatach: safetensors (transformers, także 4- i 8-bit) i GGUF (llama.cpp). Warianty odpowiedzi, „Kontynuuj”, rozgałęzienia, porównanie dwóch modeli, streszczanie długich rozmów, widoczny tok myślenia, postacie i rodzaje rozmowy (postać może sama zagadywać), „O mnie” z propozycjami faktów do zapamiętania, akcje na zaznaczonym fragmencie odpowiedzi.
- **Załączniki i pliki:** obrazy (modele z plakietką „obrazy”) i nagrania w wiadomościach, folder roboczy z wyszukiwaniem po znaczeniu, odpowiedziami ze źródłami i zapisem plików za Twoją zgodą.
- **Narzędzia modelu:** internet (każde wysłanie danych czeka na zgodę, z dziennikiem), kalkulator, zadania cykliczne uruchamiane o ustalonej porze.
- **Modele:** wyszukiwarka Hugging Face, ModelScope i Civitai z filtrami (m.in. „bez odmów”, polski, rozmiar, licencja, rodzina) i oceną dopasowania do sprzętu, polecane dla tego komputera, instalacja ze sprawdzaniem SHA-256, wybór kwantyzacji GGUF, aktualizacje, szybkość liczona z zapisanych odpowiedzi.
- **Głos:** dyktowanie (Parakeet), czytanie odpowiedzi głosem z emocjami (Chatterbox, Supertonic, Audio8), rozmowa głosowa, własne głosy z próbki mikrofonu.
- **Studio:** obrazy (stable-diffusion.cpp, LoRA, obraz wejściowy, powiększanie ×4) i muzyka (audio.cpp); obraz i muzykę można też zamówić w rozmowie.
- **Karta graficzna:** czat, obrazy, głos i muzyka dzielą kartę – aplikacja sama przenosi czat na procesor i z powrotem, a gdy karta jest zajęta, prośba czeka (z przyciskiem „Anuluj czekanie”) zamiast przerywać trwającą pracę.
- **Dane:** rozmowy w SQLite z wyszukiwaniem, przypinaniem, folderami i archiwum; eksport (JSON, Markdown, HTML) i import; kopia zapasowa w zip; token HF i klucz Civitai zaszyfrowane kluczem konta Windows.
- **API zgodne z OpenAI** (`/v1`) dla innych programów na tym komputerze – z kluczem, domyślnie wyłączone (Ustawienia → API dla innych programów).

Serwer nasłuchuje tylko na 127.0.0.1 i odrzuca zapytania z obcych stron.

## Dokumentacja

| Dokument | Zawartość |
|---|---|
| [docs/DOKUMENTACJA_TECHNICZNA.md](docs/DOKUMENTACJA_TECHNICZNA.md) | architektura, moduły, przepływy, API, dane, bezpieczeństwo, testy, rozwiązywanie problemów |
| [docs/ANALIZA.md](docs/ANALIZA.md) | cel i zasady, pomiary wydajności, pokrycie specyfikacji, odstępstwa, bezpieczeństwo, ryzyka, **rejestr decyzji D1–D124**, specyfikacja v0.1 |
| [docs/HISTORIA_I_ROZWOJ.md](docs/HISTORIA_I_ROZWOJ.md) | jak powstawał projekt, ustalenia, stan obecny, **kolejne kroki rozwoju**, dziennik etapów |

## Wymagania

- Windows 11 (64-bit), najlepiej karta NVIDIA ze sterownikiem obsługującym CUDA 13.0 lub nowszą (sprawdzisz to poleceniem `nvidia-smi`); bez niej modele działają na procesorze, znacznie wolniej
- ok. 6 GB miejsca na środowisko oraz miejsce na modele, internet podczas instalacji

## Instalacja

**Instalator dla innych osób** (`Zainstaluj CzatAI.bat`, `Odinstaluj CzatAI.bat`, `instalacja\`) jest odłożony poza repozytorium do czasu wersji instalacyjnej do testów na innym komputerze (D65 i D119).

**Ręcznie** (deweloper, z zainstalowanym [uv](https://docs.astral.sh/uv/)), w PowerShell w folderze projektu:

```powershell
uv venv --python 3.12 .venv
uv pip install --python .venv\Scripts\python.exe --index-strategy unsafe-best-match -r requirements.txt
```

`--index-strategy unsafe-best-match` jest potrzebne, bo część pakietów jest tylko w PyPI, a uv domyślnie bierze pakiet z pierwszego indeksu (pytorch.org). Oba indeksy są oficjalne, a wersje przypięte.

Sprawdzenie, czy PyTorch widzi kartę graficzną (powinno wypisać `True` i nazwę karty):

```powershell
.venv\Scripts\python.exe -c "import torch; print(torch.cuda.is_available(), torch.cuda.get_device_name(0))"
```

## Uruchamianie

Kliknij dwukrotnie `start.bat`. Otworzy się okno konsoli z serwerem i okno CzatAI (silnik Edge WebView2, wbudowany w Windows 11); zamknięcie okna CzatAI kończy aplikację. Bez WebView2 albo z włączonym „Otwieraj w przeglądarce” (Ustawienia → Wygląd) aplikacja otwiera się w przeglądarce pod adresem http://127.0.0.1:8000 i kończy ją zamknięcie okna konsoli. Skrót na pulpicie możesz zrobić sam i ustawić mu ikonę `static\ikona.ico` (Właściwości → „Zmień ikonę…”).

Alternatywnie: `.venv\Scripts\python.exe app.py` (opcje: `--port 8001`, `--bez-przegladarki`, `--dane <folder>`).

## Pierwsze kroki

1. **Model:** Modele → Szukaj → Zainstaluj. Źródłem jest Hugging Face albo ModelScope (przełącznik nad wyszukiwarką; tam m.in. Bieliki v3 bez zakładania konta), a przy zadaniu Grafika także Civitai. Na kartach 4–8 GB wybieraj modele z plakietką „GGUF”. Najpierw raz zainstaluj silnik w **Ustawienia → Silnik GGUF (llama.cpp)** (ok. 31 MB, sprawdzany sumami SHA-256).
2. **Czat:** wybierz model w górnym pasku i rozmawiaj. Przycisk ⚙ otwiera parametry rozmowy: prompt systemowy, szablony, temperaturę.
3. **Głos (opcjonalnie):** Ustawienia → Głos → zainstaluj silnik mowy (audio.cpp), model rozpoznawania (Parakeet) i głos. Przycisk mikrofonu przy polu wiadomości dyktuje (albo Ctrl+M), „Przeczytaj” czyta odpowiedź.
4. **Internet dla modelu (opcjonalnie):** Ustawienia → Internet. Wysłanie danych zawsze czeka na Twoją zgodę.
5. **Własne pliki (opcjonalnie):** przycisk z folderem w nagłówku czatu → wybierz folder z plikami TXT, MD, DOCX, ODT, PDF, RTF, XLSX, ODS, CSV, HTML, JSON, XML albo LOG. Model odpowiada na ich podstawie i podaje źródła, a odpowiedź zapiszesz w tym folderze przyciskiem „Zapisz w folderze”. Model może też sam przeczytać plik i zaproponować zapis nowego – każdy zapis czeka na Twoją zgodę.
6. **Obrazy (opcjonalnie):** modele GGUF z plakietką „obrazy” (np. Gemma-4) widzą obrazy – spinacz przy polu wiadomości, Ctrl+V albo przeciągnięcie pliku.
7. **Porównanie modeli:** pod odpowiedzią „Porównaj z…” – drugi model odpowiada na to samo pytanie, odpowiedzi stoją obok siebie, a rozmowa toczy się dalej z tą, którą wybierzesz.
8. **Postać sama zagaduje:** w rozmowie z postacią (np. przyjacielską) model wita się w nowej rozmowie i odzywa się po 5 minutach ciszy.
9. **Studio (opcjonalnie):** w Modele → Szukaj wybierz zadanie Grafika albo Muzyka i zainstaluj model, potem twórz w zakładce Studio. Silnik grafiki instaluje się razem z pierwszym modelem graficznym, a muzyka korzysta z silnika mowy (audio.cpp) z Ustawienia → Głos.

Raz na dobę przy starcie aplikacja sprawdza, czy autorzy zainstalowanych modeli coś w nich zmienili (Modele → Zainstalowane: plakietka „aktualizacja” i przycisk „Aktualizuj”).

Rozmowy, ustawienia i token HF są w `dane/`, a modele w `modele/`. Oba foldery są poza gitem.

## Testy

```powershell
.venv\Scripts\python.exe -m pytest -m "not gpu and not siec"   # szybkie testy, bez karty i internetu
```

Pełny opis testów, w tym testów interfejsu w jsdom, jest w [dokumentacji technicznej](docs/DOKUMENTACJA_TECHNICZNA.md#10-testy).

## Licencja

MIT – zob. [LICENSE](LICENSE).
