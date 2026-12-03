"""Propozycje faktów do „O mnie” z całej rozmowy (plan 6.5a.12, D113).

Pomiar 2026-11-17 (Bielik 7B GGUF, 4 rozmowy, 8 trwałych faktów): jedno zadanie „wypisz trwałe fakty” na całą
rozmowę z odpowiedzią wymuszoną gramatyką JSON - 8/8 faktów (w D72, fakt po fakcie: 1/4). Model dopisywał jednak
prośby („Użytkownik poprosił o wierszyk”), plany i terminy - odsiewa je `FILTR`; o resztę decyduje użytkownik.
"""
import json
import re

from baza import normalizuj
from pliki import _slowa

INSTRUKCJA = ("Przeczytaj rozmowę i wypisz tylko trwałe fakty o samym użytkowniku: imię, wiek, zawód, gdzie mieszka, "
              "rodzina, dieta i zdrowie, stałe upodobania i nawyki. NIE wypisuj: o co użytkownik prosił, co zrobi albo "
              "planuje, jak się dziś czuje, terminów, podziękowań ani niczego o rozmowie. Każdy fakt jednym krótkim "
              "zdaniem w pierwszej osobie, np. „Mam na imię Marta.” Najwyżej 5 faktów. Jeśli w rozmowie nie ma "
              "trwałych faktów o użytkowniku, zwróć pustą listę - to częsty i poprawny wynik.")
MAKS_FAKTOW = 5
MAKS_ROZMOWY = 6000  # znaków wypowiedzi użytkownika (najnowsze) - zadanie mieści się w małym kontekście
GRAMATYKA = r'''root ::= "{\"fakty\": [" ( napis ( ", " napis ){0,4} )? "]}"
napis ::= "\"" zn{1,200} "\""
zn ::= [^"\\\n]'''
# śmieci z pomiaru: prośby i reakcje w rozmowie, plany i terminy, opis braku faktów
FILTR = re.compile(r"(?<!\w)(?:użytkownik|poprosił\w*|prosi\w*|podziękował\w*|zaakceptował\w*|planuj\w*|jutro|dziś|dzisiaj|"
                   r"wczoraj|teraz|rozmow\w*|nie podano|brak informacji)(?!\w)", re.I)
NOTATKA_CZASU = re.compile(r"\(Teraz jest [^)]*\)\s*")
# rdzenie słów, które nie świadczą o oparciu faktu w rozmowie („Mieszkam…”, „Lubię…”)
OGOLNE = set(_slowa("mieszkam jestem lubię lubie pracuję pracuje praca mam moje moja mój ulubione ulubiony wolę "
                    "nie jem często zawsze bardzo jako"))


def zapytanie(wypowiedzi: list[str]) -> list[dict]:
    tekst = "\n".join(f"Użytkownik: {NOTATKA_CZASU.sub('', w).strip()}" for w in wypowiedzi if w.strip())
    return [{"role": "system", "content": INSTRUKCJA}, {"role": "user", "content": f"Rozmowa:\n{tekst[-MAKS_ROZMOWY:]}"}]


def odczytaj(tekst: str) -> list[str]:
    """Fakty z odpowiedzi modelu (JSON; bez gramatyki - pierwszy obiekt JSON w tekście)."""
    try:
        dane = json.loads(tekst[tekst.index("{"):tekst.rindex("}") + 1])
    except ValueError:
        return []
    fakty = dane.get("fakty") if isinstance(dane, dict) else None
    return [f.strip() for f in fakty if isinstance(f, str) and f.strip()] if isinstance(fakty, list) else []


def wybierz(fakty: list[str], o_mnie: str, wypowiedzi: list[str] | None = None) -> list[str]:
    """Bez śmieci, powtórzeń i tego, co już jest w „O mnie” (porównanie bez znaków diakrytycznych).
    wypowiedzi: fakt musi mieć choć jedno znaczące słowo z wypowiedzi użytkownika - w próbie z rozmową o wierszyku
    Bielik zmyślił „Mieszkam w Warszawie” i „Jestem nauczycielką”."""
    znane = normalizuj(o_mnie)
    slowa_rozmowy = set(_slowa(" ".join(wypowiedzi))) - OGOLNE if wypowiedzi is not None else None
    wynik = []
    for f in fakty:
        klucz = normalizuj(f).rstrip(".")
        if FILTR.search(f) or not klucz or klucz in znane or any(klucz == normalizuj(w).rstrip(".") for w in wynik):
            continue
        if slowa_rozmowy is not None and not (set(_slowa(f)) - OGOLNE) & slowa_rozmowy:
            continue
        wynik.append(f if f.endswith((".", "!", "?")) else f + ".")
    return wynik[:MAKS_FAKTOW]


def propozycje(silnik, wypowiedzi: list[str], o_mnie: str, gguf: bool) -> list[str]:
    tekst = ""
    parametry = {"temperature": 0.2, "max_new_tokens": 400, **({"gramatyka": GRAMATYKA} if gguf else {})}
    for typ, dane in silnik.generuj(zapytanie(wypowiedzi), parametry):
        if typ == "token":
            tekst += dane
    return wybierz(odczytaj(tekst), o_mnie, wypowiedzi)
