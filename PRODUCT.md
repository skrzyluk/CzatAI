# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

- **Twórca (główny użytkownik):** osoba techniczna, zna modele, kwantyzację i parametry generowania. Prowadzi długie rozmowy na pełnym ekranie, często dyktuje i słucha odpowiedzi czytanych na głos, regularnie szuka, instaluje i porównuje modele.
- **Inne osoby, także nietechniczne:** dostaną aplikację na swój komputer. Nie znają pojęć typu kwantyzacja, VRAM, GGUF czy kontekst — interfejs musi je prowadzić (sensowne wartości domyślne, wyjaśnienia, jasne stany), nie ukrywając jednak pełnej kontroli przed twórcą.

## Product Purpose

Lokalny czat z modelami językowymi o otwartych wagach, działający w całości na komputerze użytkownika. Pozwala w prosty sposób znaleźć, zainstalować, uruchomić i odinstalować model oraz rozmawiać z nim po polsku — bez chmury, bez telemetrii, bez filtrowania treści po stronie aplikacji. Sukces: płynna rozmowa po polsku z modelem dobranym do sprzętu, bez wiedzy technicznej.

## Positioning

Pełna kontrola i prywatność zamiast usługi w chmurze: modele bez odmów (abliterated / uncensored), polski na pierwszym planie (Bielik, PLLuM, domyślny prompt po polsku), automatyczne dopasowanie modelu i silnika do sprzętu (transformers dla safetensors, llama.cpp dla GGUF — np. Bielik 7B na karcie 4 GB), instalacja z weryfikacją bezpieczeństwa (SHA-256, kontrola nagłówków, wykrywanie podszywania się autorów).

## Operating Context

- Aplikacja uruchamiana na komputerze użytkownika (start.bat), interfejs w przeglądarce pod 127.0.0.1 — niedostępny z sieci, więc telefon nie jest scenariuszem użycia; wąskie okno (np. pół ekranu) jest.
- Typowa sesja: długa rozmowa na pełnym ekranie; dyktowanie (Ctrl+M) i czytanie odpowiedzi na głos; przeglądanie wyników wyszukiwania modeli z Hugging Face z plakietkami (bez odmów, polski, licencja, dopasowanie do sprzętu, GGUF).
- Sprzęt od laptopa bez karty po mocne GPU; docelowo także macOS. Profil sprzętu wykrywany przy pierwszym starcie.
- Trzy widoki: Czat (z historią rozmów i panelem parametrów), Modele (zainstalowane / wyszukiwarka / okno „Więcej”), Ustawienia (folder modeli, token HF, ładowanie, domyślne parametry, głos, silnik GGUF, sprzęt, prywatność, wygląd).

## Capabilities and Constraints

- Backend: FastAPI (Python), frontend: czysty HTML/CSS/JS bez frameworka i bez CDN (biblioteki lokalnie w static/lib: marked, DOMPurify, highlight.js). Redesign zostaje w tym stosie.
- Interfejs wyłącznie po polsku.
- Funkcje do zachowania: strumieniowanie odpowiedzi, Stop/Ponów/Edytuj/Kopiuj, historia z wyszukiwaniem (także bez polskich znaków), eksport do .md, szablony promptów, suwaki parametrów, dyktowanie i czytanie na głos, instalacja/odinstalowanie modeli z postępem, okno „Więcej” (dane techniczne, pamięć, bezpieczeństwo, pliki), profil sprzętu, dymki z wyjaśnieniami przy każdym parametrze (D35), ochrona API nagłówkiem X-CzatAI.
- Brak filtrowania treści po stronie aplikacji (D6) — interfejs nie dodaje ostrzeżeń o treści.

## Brand Commitments

- Nazwa: **CzatAI**.
- Wybór koloru akcentu w Ustawieniach: szary, zielony, niebieski, czerwony; do tego stałe złote ozdobniki (funkcja wiążąca; odcienie mogą się zmienić).
- Motywy: ciemny, jasny i „systemowy”.

## Evidence on Hand

- Pomiary wydajności: `dane/pomiary/*.json`, podsumowanie w `docs/ANALIZA.md` (sekcja 2).
- Brak logo poza literą „C” w kwadracie, brak zrzutów marketingowych, opinii czy klientów — nie wymyślać.

## Product Principles

1. **Prowadź nietechnicznych, nie ograniczaj technicznych** — dobre wartości domyślne i wyjaśnienia na wierzchu, pełne parametry pod ręką.
2. **Prywatność i kontrola są widoczne** — użytkownik zawsze wie, co działa lokalnie, co łączy się z Hugging Face i co zostało zweryfikowane.
3. **Polski na pierwszym planie** — język interfejsu, domyślny prompt, wyróżnienie polskich modeli.
4. **Uczciwe stany** — szybkość, pamięć i dopasowanie modelu pokazane wprost; żadnych cichych spowolnień.
5. **Rozmowa jest głównym zadaniem** — czytelność długich odpowiedzi (kod, Markdown) i wygoda pisania/dyktowania ponad ozdobność.

## Accessibility & Inclusion

WCAG 2.2 AA: kontrast w obu motywach i wszystkich akcentach, pełna obsługa klawiaturą, widoczny fokus, etykiety i opisy dla czytników ekranu (dymki przez aria-describedby), poszanowanie ustawienia „ogranicz ruch”.
