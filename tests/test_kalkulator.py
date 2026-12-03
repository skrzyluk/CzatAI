"""Kalkulator dla modelu (plan 6.5a.11, D112)."""
import threading

import pytest

import internet
import kalkulator


@pytest.mark.parametrize("wyrazenie, wynik", [
    ("17*23", "391"), ("12,5 * 4", "50"), ("2^10", "1024"), ("1200 × 0,23", "276"), ("12 500 / 4", "3125"),
    ("max(1,2)", "2"), ("sqrt(2)", "1.41421356237"), ("0.1+0.2", "0.3"), ("-(3-5)", "2"), ("factorial(5)", "120"),
    ("round(2.567, 2)", "2.57"), ("(1200 * 0.23) + 50", "326"), ("pi * 2", "6.28318530718")])
def test_wyniki(wyrazenie, wynik):
    assert kalkulator.oblicz(wyrazenie) == wynik


@pytest.mark.parametrize("wyrazenie, komunikat", [
    ('__import__("os").system("calc")', "Dozwolone"), ("open('x')", "Dozwolone"), ("(1).__class__", "Dozwolone"),
    ("9**9**9", "Wykładnik"), ("10**200", "za duży"), ("1/0", "zero"), ("(1+2", "Niepoprawne"), ("", "puste"),
    ("factorial(200)", "Silnia"), ("1" * 301, "dłuższe"), ("True + 1", "Dozwolone")])
def test_odrzucane(wyrazenie, komunikat):
    with pytest.raises(kalkulator.BladRachunku, match=komunikat):
        kalkulator.oblicz(wyrazenie)


class Gen:
    info = {"tokeny_promptu": 5, "kontekst": 4096, "usuniete": 0}

    def __init__(self, fragmenty):
        self.fragmenty = fragmenty

    def zatrzymaj(self):
        pass

    def __iter__(self):
        yield from (("token", f) for f in self.fragmenty)
        yield "koniec", {"tokeny": 1, "czas": 0.1}


class Silnik:
    kontekst = 4096

    def __init__(self, odpowiedzi):
        self.odpowiedzi, self.wywolania = list(odpowiedzi), []

    def generuj(self, wiadomosci, parametry, kontynuacja=""):
        self.wywolania.append([dict(w) for w in wiadomosci])
        return Gen(self.odpowiedzi.pop(0))


def test_petla_liczy_kalkulatorem_bez_internetu():
    s = Silnik([['<tool_call>{"name": "calculate", "arguments": {"expression": "1200 * 0.23"}}</tool_call>'],
                ["VAT wynosi 276 zł."]])
    zdarzenia = list(internet.rozmowa(s, [{"role": "user", "content": "Ile to 23% z 1200?"}], {}, threading.Event(),
                                      lambda p, l: pytest.fail("bez internetu"), siec=False, kalkulator=True))
    kroki = [d for t, d in zdarzenia if t == "krok"]
    assert kroki == [{"opis": "Liczę: 1200 * 0.23 = 276", "ok": True, "rachunek": "1200 * 0.23"}]
    assert "".join(d for t, d in zdarzenia if t == "token") == "VAT wynosi 276 zł."
    instrukcja = s.wywolania[0][0]["content"]
    assert "calculate(expression)" in instrukcja and "search(query)" not in instrukcja and "Teraz jest" not in instrukcja
    assert s.wywolania[1][-1]["content"] == "<tool_response>\n276\n</tool_response>"


def test_bez_kalkulatora_narzedzie_nieznane():
    plan = internet.przygotuj('{"name": "calculate", "arguments": {"expression": "1+1"}}', siec=True)
    assert "Nieznane narzędzie" in plan["opis"] and "calculate" not in plan["blad"]
    plan = internet.przygotuj('{"name": "oblicz", "arguments": {"wyrażenie": "2+2"}}', siec=False, kalkulator=True)
    assert (plan["narzedzie"], plan["wyrazenie"]) == ("calculate", "2+2")


@pytest.mark.parametrize("wyrazenie, wynik", [("4399 * 23%", "1011.77"), ("4399 + 4399 * 23 %", "5410.77"),
                                              ("7 % 3", "1"), ("12,5%", "0.125")])
def test_procent(wyrazenie, wynik):
    assert kalkulator.oblicz(wyrazenie) == wynik


@pytest.mark.parametrize("polecenie, wymuszone", [
    ("Ile to jest 1847 razy 293?", True), ("Kupiłem laptop za 4399 zł netto. Ile zapłacę brutto z VAT 23%?", True),
    ("Mam kredyt 250 000 zł na 25 lat, oprocentowanie 7,5% rocznie. Jaka będzie rata?", True), ("12*7", True),
    ("Napisz wierszyk o kocie.", False), ("Spotkajmy się 12 listopada o 18", False), ("W 2024 roku było 5 kotów", False)])
def test_prosba_o_rachunek(polecenie, wymuszone):
    assert internet.prosba_o_rachunek(polecenie) is wymuszone


def test_wymuszony_rachunek_z_gramatyka():
    """Bielik 7B bez wymuszenia liczył VAT w pamięci i źle, pisząc, że użył calculate."""
    class S(Silnik):
        silnik = "llamacpp"

        def generuj(self, wiadomosci, parametry, kontynuacja=""):
            self.prefiksy = [*getattr(self, "prefiksy", []), (kontynuacja, parametry.get("gramatyka"))]
            return super().generuj(wiadomosci, parametry)

    s = S([['4399 * 1.23"}}\n</tool_call>'], ["Brutto: 5410,77 zł."]])
    p = "Ile zapłacę brutto za 4399 zł netto z VAT 23%?"
    zdarzenia = list(internet.rozmowa(s, [{"role": "user", "content": p}], {}, threading.Event(),
                                      siec=False, kalkulator=True, polecenie=p))
    assert s.prefiksy[0] == (internet.POCZATEK_RACHUNKU, internet.GRAMATYKA_RACHUNKU) and s.prefiksy[1] == ("", None)
    assert [d["opis"] for t, d in zdarzenia if t == "krok"] == ["Liczę: 4399 * 1.23 = 5410.77"]
