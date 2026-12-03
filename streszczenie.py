"""Streszczenie zamiast ucinania najstarszych wiadomości (6.4.1, D66).

Gdy rozmowa przestaje mieścić się w kontekście modelu, model streszcza najstarszą część (razem z poprzednim
streszczeniem), a streszczenie trafia do promptu systemowego zamiast tych wiadomości. Za jednym razem
zwalniamy tyle, żeby rozmowa zajmowała najwyżej ZAPAS limitu - streszczanie zdarza się rzadko, a nie przy
każdej odpowiedzi. Historia w bazie i na ekranie zostaje cała; `streszczono` mówi, ile pierwszych
wiadomości model widzi już tylko jako streszczenie.
"""
from silnik import BladSilnika, przytnij

ZAPAS = 0.6        # po streszczeniu rozmowa zajmuje najwyżej tyle limitu promptu
DLUGOSC = 400      # tokenów na samo streszczenie
NAGLOWEK = "Streszczenie wcześniejszej części tej rozmowy (starszych wiadomości już nie widzisz):\n"
# pomiar 2026-11-02: przy ogólnym poleceniu fakty z początku (imię psa, data wyjazdu) ginęły przy kolejnych kawałkach
POLECENIE = ("Streść poniższy fragment rozmowy użytkownika z asystentem po polsku, w najwyżej 150 słowach. "
             "Najpierw wypisz wszystkie fakty o użytkowniku i jego bliskich: imiona, zwierzęta, miejsca, daty, plany, "
             "ustalenia i sprawy otwarte; imiona i nazwy zapisuj w mianowniku, dokładnie jak w rozmowie. "
             "Potem w jednym lub dwóch zdaniach opisz przebieg rozmowy. Jeśli podano "
             "dotychczasowe streszczenie, przenieś z niego wszystkie fakty - nic nie pomijaj. "
             "Pisz zwięźle, w trzeciej osobie, bez wstępu i bez komentarzy.")


def _podziel(wiadomosci: list[dict]) -> tuple[str, list[dict]]:
    if wiadomosci and wiadomosci[0]["role"] == "system":
        return wiadomosci[0]["content"], list(wiadomosci[1:])
    return "", list(wiadomosci)


def _aktualne(streszczenie: str, streszczono: int, reszta: list[dict]) -> int:
    """Ile wiadomości obejmuje streszczenie; 0, gdy go nie ma albo jest nieaktualne (np. po edycji)."""
    return streszczono if streszczenie.strip() and 0 < streszczono < len(reszta) else 0


def z_streszczeniem(wiadomosci: list[dict], streszczenie: str, streszczono: int) -> list[dict]:
    """Prompt systemowy ze streszczeniem zamiast pierwszych `streszczono` wiadomości."""
    system, reszta = _podziel(wiadomosci)
    if not (ile := _aktualne(streszczenie, streszczono, reszta)):
        return wiadomosci
    tekst = (system.strip() + "\n\n" if system.strip() else "") + NAGLOWEK + streszczenie.strip()
    return [{"role": "system", "content": tekst}, *reszta[ile:]]


def plan(policz, wiadomosci: list[dict], streszczenie: str, streszczono: int, limit: int) -> int:
    """Ile pierwszych wiadomości ma objąć nowe streszczenie; 0 = rozmowa mieści się w limicie."""
    if policz(z_streszczeniem(wiadomosci, streszczenie, streszczono)) <= limit:
        return 0
    _, reszta = _podziel(wiadomosci)
    ile = _aktualne(streszczenie, streszczono, reszta)
    aktualne = z_streszczeniem(wiadomosci, streszczenie, streszczono)
    _, usuniete = przytnij(aktualne, policz, int(limit * ZAPAS))  # nowy początek: wiadomość użytkownika
    return ile + usuniete


def _zapytanie(poprzednie: str, fragment: list[dict]) -> list[dict]:
    rozmowa = "\n\n".join(f"{'Użytkownik' if w['role'] == 'user' else 'Asystent'}: {w['content']}" for w in fragment)
    dotad = f"\n\nDotychczasowe streszczenie:\n{poprzednie}" if poprzednie else ""
    return [{"role": "system", "content": ""},
            {"role": "user", "content": f"{POLECENIE}{dotad}\n\nFragment rozmowy:\n{rozmowa}"}]


def _wygeneruj(silnik, zapytanie: list[dict]) -> str:
    tekst, koniec = "", {}
    for typ, dane in silnik.generuj(zapytanie, {"temperature": 0.3, "max_new_tokens": DLUGOSC}):
        if typ == "token":
            tekst += dane
        elif typ == "koniec":
            koniec = dane
    if koniec.get("przerwano"):
        raise BladSilnika("Streszczanie przerwano.")
    if not tekst.strip():
        raise BladSilnika("Model nie zwrócił streszczenia.")
    return tekst.strip()


def streszcz(silnik, wiadomosci: list[dict], streszczenie: str, streszczono: int, do: int) -> str:
    """Nowe streszczenie wiadomości [0, do): poprzednie streszczenie + dalsze wiadomości.

    Zaległość dłuższa niż kontekst (stara długa rozmowa, model z mniejszym kontekstem) jest streszczana
    kawałkami od najstarszych - każdy kawałek dostaje streszczenie poprzednich, więc fakty z początku nie giną.
    """
    _, reszta = _podziel(wiadomosci)
    ile = _aktualne(streszczenie, streszczono, reszta)
    tekst = streszczenie.strip() if ile else ""
    limit = silnik.kontekst - DLUGOSC
    miesci = lambda fragment: (silnik.policz_tokeny(_zapytanie(tekst, fragment)) or 0) <= limit  # noqa: E731
    od = ile
    while od < do:
        koniec = od + 1
        while koniec < do and miesci(reszta[od:koniec + 1]):
            koniec += 1
        fragment = reszta[od:koniec]
        while not miesci(fragment) and len(fragment[0]["content"]) > 200:  # jedna wiadomość dłuższa niż kontekst
            fragment = [{**fragment[0], "content": "…" + fragment[0]["content"][len(fragment[0]["content"]) // 2:]}]
        tekst = _wygeneruj(silnik, _zapytanie(tekst, fragment))
        od = koniec
    return tekst
