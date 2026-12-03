---
version: 1
slug: "static-index-html"
primary_target: "static/index.html"
related_targets: ["static/style.css"]
---

# Surface brief: CzatAI – powłoka aplikacji (Czat, Modele, Ustawienia)

Tryb: Operate. Odbiorcy: twórca (techniczny) i osoby nietechniczne; długie rozmowy na pełnym ekranie, dyktowanie i czytanie na głos, testowanie modeli. Zadanie: rozmowa z lokalnym modelem, instalacja i ładowanie modeli, ustawienia. Priorytet: równowaga – rozmowa na pierwszym planie, stan modelu kompaktowo. Ograniczenia: zachować wszystkie funkcje i dymki z wyjaśnieniami; nazwa CzatAI, 5 akcentów, motyw ciemny/jasny/systemowy; czysty HTML/CSS/JS, czcionki lokalnie (bez CDN); WCAG 2.2 AA. Pułapka do uniknięcia: utrata funkcji.

## Direction contract

THESIS: Prywatność i weryfikacja jak w dokumencie z zabezpieczeniami: wszystko działa u użytkownika i wszystko jest sprawdzone. Odrzuca domyślny klon czatu z chmury (szary panel, wyśrodkowana kolumna, nic o pochodzeniu modelu).

OWN-WORLD: Papier zabezpieczony (jasny motyw: blady, chłodno-szałwiowy papier, nie krem; ciemny: atrament nocny) i głęboka „farba zabezpieczająca” w panelu bocznym, której odcień wynika z wybranego akcentu (zielony, granat, brąz, oliwka, grafit). Szeryfowe Spectral w nagłówkach i odpowiedziach modelu, Libre Franklin w interfejsie. Rozeta giloszowa jako jedyny ornament, cienkie linie zamiast kart, akcent na działaniach i fokusie.

STORY: Użytkownik od razu widzi, który model rozmawia, że działa lokalnie i co zostało zweryfikowane; czyta długie odpowiedzi jak dobrze złożony dokument; parametry i wyjaśnienia są pod ręką, ale nie zasłaniają rozmowy.

FIRST VIEWPORT: Lewy panel 264 px w farbie zabezpieczającej: logo, „Nowa rozmowa”, wyszukiwanie, historia z grupami dat, nawigacja Czat/Modele/Ustawienia na dole. Nagłówek: pieczęć-rozeta stanu modelu, nazwa modelu szeryfem, pod nią format i silnik; po prawej Karta, Szybkość, Kontekst jako dane z etykietą; wybór modelu i „Załaduj” w jednym rzędzie. Kolumna rozmowy ok. 760 px: pytanie z lewą linią akcentu, odpowiedź Spectral 19 px, pod nią dowód (lokalnie, tokeny, czas) i akcje. Pole wiadomości na dole w tej samej kolumnie, główna akcja okrągła w farbie panelu.

FORM: Papiery wartościowe (druki zabezpieczone, paszport 2018), pozycja 1 na mojej liście; IMPECCABLE’S PICK. seed:51a67be4cc16e104. Sygnatura: pieczęć-rozeta, która pokazuje dowód stanu (zweryfikowano SHA-256, gotowy z tok/s, ładowanie jako obracający się gilosz z alternatywą bez ruchu).

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
