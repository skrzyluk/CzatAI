# Próbki głosów dla Chatterboxa (D55)

Chatterbox mówi barwą i sposobem mówienia z krótkiej próbki WAV. Te pliki to próbki dla pięciu głosów rozmowy. Wybrał je użytkownik po odsłuchu 2026-10-30.

| Plik | Głos | Pochodzenie |
|---|---|---|
| `bas.wav` | bas | Piper `pl_PL-bass-high` (licencja Apache 2.0) |
| `baryton.wav` | baryton | Piper `pl_PL-darkman-medium` (zbiór danych CC0) |
| `zenski.wav` | żeński | wygenerowana przez Chatterbox z próbki Piper `pl_PL-gosia-medium` (CC0), z mocnymi emocjami (`exaggeration` 1,8), dwie rundy, wybrana najbardziej ekspresyjna |
| `studentka.wav` | studentka | jak żeński, z próbki gosia podniesionej o około 1,3 półtonu |
| `student.wav` | student | jak żeński, z próbki Piper `pl_PL-mc_speech-medium` (CC0) podniesionej o około 2 półtony |

Teksty próbek są w `teksty.json` (rozpoznane Parakeetem, D103): Audio8 klonuje głos tylko z tekstem próbki. Nowa próbka potrzebuje tam swojego tekstu.

Wszystkie próbki to tekst czytany syntetycznym głosem, a nie nagrania prawdziwych osób. Własną próbkę (10–20 s żywej mowy, tylko własny głos albo głos osoby, która się zgodziła) dodaje się w aplikacji: Ustawienia → Głos → Własne głosy (D117). Trafia do `dane/glosy`, nie do tego folderu; przy starcie aplikacja kopiuje tam także powyższe próbki, bo audio.cpp czyta głosy z jednego folderu.
