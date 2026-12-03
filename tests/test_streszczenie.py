"""Streszczenie zamiast ucinania (6.4.1, D66): plan, podstawienie do promptu, wywołanie modelu, zapis w bazie."""
import sqlite3

import pytest

import streszczenie as s
from baza import Baza
from silnik import BladSilnika


def rozmowa(n: int) -> list[dict]:
    return [{"role": "system", "content": "Mów po polsku."}] + [
        {"role": "user" if i % 2 == 0 else "assistant", "content": f"w{i} " + "x" * 90} for i in range(n)]


def policz(wiadomosci):  # 1 token = 1 znak
    return sum(len(w["content"]) for w in wiadomosci)


def test_z_streszczeniem_podstawia_i_ignoruje_nieaktualne():
    r = rozmowa(6)
    wynik = s.z_streszczeniem(r, "Rozmawiali o pogodzie.", 4)
    assert wynik[0]["content"].startswith("Mów po polsku.\n\n" + s.NAGLOWEK) and wynik[0]["content"].endswith("pogodzie.")
    assert wynik[1:] == r[5:]  # zostają wiadomości od piątej
    assert s.z_streszczeniem(r, "x", 6) == r  # streszczenie obejmowałoby ostatnią wiadomość - nieaktualne
    assert s.z_streszczeniem(r, "  ", 4) == r and s.z_streszczeniem(r, "x", 0) == r


def test_plan_streszcza_rzadko_i_od_wiadomosci_uzytkownika():
    r = rozmowa(20)  # ok. 2000 znaków
    assert s.plan(policz, r, "", 0, 5000) == 0
    do = s.plan(policz, r, "", 0, 1500)
    assert do > 0 and r[1 + do]["role"] == "user"
    assert policz(s.z_streszczeniem(r, "S" * 50, do)) <= 1500 * s.ZAPAS + 60  # zapas na kolejne odpowiedzi
    assert s.plan(policz, r, "S" * 50, do, 1500) == 0  # następna odpowiedź już bez streszczania
    assert s.plan(policz, r + rozmowa(8)[1:], "S" * 50, do, 1500) > do  # kolejne streszczenie obejmuje więcej


class AtrapaSilnika:
    kontekst = 3000

    def __init__(self, tokeny, przerwano=False):
        self.tokeny, self.przerwano, self.zapytania = tokeny, przerwano, []

    def policz_tokeny(self, wiadomosci):
        return policz(wiadomosci)

    def generuj(self, wiadomosci, parametry):
        self.zapytania.append((wiadomosci, parametry))
        return iter([*(("token", t) for t in self.tokeny), ("koniec", {"przerwano": self.przerwano})])


def test_streszcz_laczy_poprzednie_streszczenie_z_nowym_fragmentem():
    r = rozmowa(10)
    silnik = AtrapaSilnika([" Nowe ", "streszczenie. "])
    assert s.streszcz(silnik, r, "Stare streszczenie.", 2, 6) == "Nowe streszczenie."
    (zapytanie, parametry), = silnik.zapytania
    tresc = zapytanie[1]["content"]
    assert "Stare streszczenie." in tresc and "w2 " in tresc and "w5 " in tresc and "w6 " not in tresc and "w1 " not in tresc
    assert parametry["max_new_tokens"] == s.DLUGOSC


def test_streszcz_dluga_zaleglosc_kawalkami_od_najstarszych():
    """Pomiar 2026-11-02: 20 tys. tokenów zaległości przy kontekście 4096 - pierwsza wersja gubiła fakty z początku."""
    silnik = AtrapaSilnika(["ok"])
    silnik.kontekst = s.DLUGOSC + 700  # mieści się tylko kilka wiadomości naraz
    s.streszcz(silnik, rozmowa(20), "", 0, 18)
    tresci = [z[0][1]["content"] for z in silnik.zapytania]
    assert len(tresci) > 2 and "w0 " in tresci[0] and "w17 " in tresci[-1]
    assert all("Dotychczasowe streszczenie:\nok" in t for t in tresci[1:])  # każdy kawałek dostaje poprzednie
    assert all(f"w{i} " in "".join(tresci) for i in range(18))  # żadna wiadomość nie przepadła
    olbrzym = rozmowa(2)
    olbrzym[1]["content"] = "y" * 5000  # jedna wiadomość dłuższa niż kontekst - przycięta, nie błąd
    s.streszcz(AtrapaSilnika(["ok"]), olbrzym, "", 0, 1)
    with pytest.raises(BladSilnika, match="przerwano"):
        s.streszcz(AtrapaSilnika(["x"], przerwano=True), rozmowa(10), "", 0, 6)
    with pytest.raises(BladSilnika, match="nie zwrócił"):
        s.streszcz(AtrapaSilnika(["  "]), rozmowa(10), "", 0, 6)


def test_baza_zapisuje_streszczenie_i_uzupelnia_stara_baze(tmp_path):
    stara = tmp_path / "stara.db"
    import re

    import baza
    # baza sprzed D53/D66: dzisiejszy schemat bez kolumn rodzaj, streszczenie, streszczono
    schemat = re.sub(r",\s*\n\s*rodzaj TEXT.*?\n\);", "\n);", baza.SCHEMAT, count=1, flags=re.S)
    assert "streszczono" not in schemat and "rodzaj" not in schemat
    with sqlite3.connect(stara) as db:
        db.executescript(schemat + "PRAGMA user_version = 2;")
    b = Baza(stara)
    rid = b.utworz_rozmowe("t", None, "", {}, "milosna")
    assert b.zapisz_rozmowe(rid, streszczenie="Ola i Kuba planują wyjazd.", streszczono=12)
    r = b.pobierz_rozmowe(rid)
    assert (r["rodzaj"], r["streszczenie"], r["streszczono"]) == ("milosna", "Ola i Kuba planują wyjazd.", 12)
    b.zamknij()
