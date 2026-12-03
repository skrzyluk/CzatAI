"""Zadania cykliczne (6.5a.13, D114): termin, nadrabianie, kolejka „Uruchom teraz”, czekanie na model."""
from datetime import datetime

from cykliczne import Harmonogram, nalezne
from silnik import Zajety

ZADANIE = {"id": "a" * 32, "nazwa": "Wiadomości", "polecenie": "Streść", "godzina": "08:00",
           "dni": [0, 1, 2, 3, 4, 5, 6], "wlaczone": True, "od": "2026-11-01T10:00:00"}
SRODA_9 = datetime(2026, 11, 18, 9, 0)  # środa


def test_nalezne():
    assert nalezne(ZADANIE, "", SRODA_9)
    assert nalezne(ZADANIE, "2026-11-17T08:00:10", SRODA_9)  # wczoraj wykonane, dziś jeszcze nie
    assert not nalezne(ZADANIE, "2026-11-18T08:00:10", SRODA_9)  # dziś już wykonane
    assert not nalezne(ZADANIE, "", datetime(2026, 11, 18, 7, 59))  # przed terminem
    assert nalezne(ZADANIE, "", datetime(2026, 11, 18, 8, 0))  # dokładnie o czasie
    assert not nalezne({**ZADANIE, "dni": [0, 1]}, "", SRODA_9)  # nie w środę
    assert not nalezne({**ZADANIE, "wlaczone": False}, "", SRODA_9)
    # dodane albo przestawione dziś o 8:30 - pierwszy raz jutro, nie od razu
    assert not nalezne({**ZADANIE, "od": "2026-11-18T08:30:00"}, "", SRODA_9)
    assert nalezne({**ZADANIE, "od": "2026-11-18T07:30:00"}, "", SRODA_9)


def harmonogram(gotowy=True, wykonaj=None, zadania=(ZADANIE,), stan=None):
    pamiec = {"stan": dict(stan or {}), "wykonane": []}

    def zapisz(s):
        pamiec["stan"] = s

    def wykonaj_(z):
        pamiec["wykonane"].append(z["id"])
        return 7

    h = Harmonogram(lambda: list(zadania), lambda: pamiec["stan"], zapisz, lambda: gotowy, wykonaj or wykonaj_,
                    teraz=lambda: SRODA_9)
    return h, pamiec


def test_wykonuje_raz_dziennie_i_zapisuje_stan():
    h, p = harmonogram()
    assert h.krok()
    assert p["wykonane"] == ["a" * 32]
    assert p["stan"]["a" * 32] == {"ostatnio": "2026-11-18T09:00:00", "rozmowa": 7}
    assert h.wykonano == 1 and h.trwa is None
    assert not h.krok()  # drugi raz tego samego dnia - nic
    assert h.czekajace() == []


def test_czeka_na_model():
    h, p = harmonogram(gotowy=False)
    assert not h.krok()
    assert p["wykonane"] == [] and h.czekajace() == ["a" * 32]


def test_uruchom_teraz_mimo_wykonania():
    h, p = harmonogram(stan={"a" * 32: {"ostatnio": "2026-11-18T08:00:05"}})
    assert not h.krok()
    h.uruchom_teraz("a" * 32)
    h.uruchom_teraz("a" * 32)  # podwójne kliknięcie - jedno wykonanie
    assert h.czekajace() == ["a" * 32]
    assert h.krok() and not h.krok()
    assert p["wykonane"] == ["a" * 32]
    h.uruchom_teraz("b" * 32)  # usunięte zadanie w kolejce jest pomijane
    assert h.czekajace() == []


def test_blad_zapisany_bez_ponawiania_a_zajety_ponawiany():
    def blad(z):
        raise RuntimeError("Najpierw załaduj model.")

    h, p = harmonogram(wykonaj=blad)
    assert h.krok()
    assert p["stan"]["a" * 32]["blad"] == "Najpierw załaduj model."
    assert not h.krok()

    def zajety(z):
        raise Zajety("Model już generuje odpowiedź.")

    h, p = harmonogram(wykonaj=zajety)
    assert not h.krok()
    assert p["stan"] == {} and h.czekajace() == ["a" * 32] and h.trwa is None
