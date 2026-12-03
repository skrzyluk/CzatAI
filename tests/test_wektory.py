"""Wyszukiwanie w plikach po znaczeniu (plan 6.5a.10, D109) - bez prawdziwego modelu: atrapa serwera embeddingów."""
import threading
import time

import numpy as np

import pliki
import wektory


class AtrapaSerwera:
    """Wektor z trzech „pojęć”: najem, pralka, sen - jak model, który rozumie parafrazy."""
    folder_modeli = None
    POJECIA = {"najem": ("najem", "czynsz", "wyprowadz", "wypowiedz", "lokal"),
               "pralka": ("pralk", "bęb", "woda", "pran"), "sen": ("sen", "śpi", "zaśnię", "łóżk")}

    def __init__(self):
        self.wywolania = 0

    def osadz(self, teksty):
        self.wywolania += 1
        v = np.array([[sum(t.lower().count(s) for s in slowa) + 0.01 for slowa in self.POJECIA.values()] for t in teksty],
                     dtype=np.float32)
        return v / np.linalg.norm(v, axis=1, keepdims=True)


def folder_z_plikami(tmp_path):
    f = tmp_path / "praca"
    f.mkdir()
    (f / "umowa.txt").write_text("Czynsz za lokal płatny do 10 dnia. Wypowiedzenie umowy najmu - trzy miesiące.", encoding="utf-8")
    (f / "pralka.txt").write_text("Gdy woda nie odpływa z bębna pralki, wyczyść filtr pompy.", encoding="utf-8")
    (f / "sen.txt").write_text("Przed zaśnięciem odłóż telefon; łóżko i sen lubią chłód.", encoding="utf-8")
    return f


def test_indeks_w_tle_i_dobor_po_znaczeniu(tmp_path, monkeypatch):
    monkeypatch.setattr(wektory.Wyszukiwanie, "zainstalowany", property(lambda self: True))
    w = wektory.Wyszukiwanie(AtrapaSerwera(), wektory.Indeks(tmp_path / "wektory.db"))
    folder = folder_z_plikami(tmp_path)
    teksty = pliki.teksty_folderu(folder)
    assert w.oceny("pytanie", teksty) is None  # indeks jeszcze pusty - dobór po słowach
    stan = w.stan(folder, teksty)
    assert stan["zainstalowany"] and stan["wszystkie"] == 3
    for _ in range(100):
        if not w.stan(folder, teksty)["trwa"]:
            break
        time.sleep(0.02)
    assert w.stan(folder, teksty) == {"zainstalowany": True, "gotowe": 3, "wszystkie": 3, "trwa": False, "blad": None}
    # parafraza bez wspólnych słów z fragmentem: po słowach nic, po znaczeniu - umowa najmu
    pytanie = "Kiedy muszę uprzedzić, że się wyprowadzam?"
    assert pliki.fragmenty_do_pytania(folder, pytanie, 60) == (pliki.BRAK, [])
    _, zrodla = pliki.fragmenty_do_pytania(folder, pytanie, 100, w.oceny)
    assert zrodla == [{"plik": "umowa.txt", "miejsce": "akapit 1"}]
    wywolania = w.serwer.wywolania
    w.stan(folder, teksty)  # zapisany indeks - nic się nie liczy od nowa
    assert w.serwer.wywolania == wywolania


def test_zmiana_pliku_liczy_tylko_nowy_fragment(tmp_path, monkeypatch):
    monkeypatch.setattr(wektory.Wyszukiwanie, "zainstalowany", property(lambda self: True))
    indeks = wektory.Indeks(tmp_path / "wektory.db")
    indeks.zapisz([(wektory.klucz("stary"), np.ones(3, dtype=np.float32))])
    assert indeks.brakujace([wektory.klucz("stary"), wektory.klucz("nowy")]) == [wektory.klucz("nowy")]
    assert indeks.wektory([wektory.klucz("stary"), wektory.klucz("nowy")]) is None


def test_blad_serwera_zostaje_w_stanie(tmp_path, monkeypatch):
    monkeypatch.setattr(wektory.Wyszukiwanie, "zainstalowany", property(lambda self: True))

    class Zepsuty(AtrapaSerwera):
        def osadz(self, teksty):
            raise wektory.BladWektorow("Serwer wyszukiwania po znaczeniu zakończył pracę przy starcie.")

    w = wektory.Wyszukiwanie(Zepsuty(), wektory.Indeks(tmp_path / "wektory.db"))
    folder = folder_z_plikami(tmp_path)
    w.stan(folder, pliki.teksty_folderu(folder))
    for t in threading.enumerate():
        if t.name == "wektory-indeks":
            t.join(2)
    s = w.stan(folder, pliki.teksty_folderu(folder))
    assert s["trwa"] is False and "przy starcie" in s["blad"]  # po błędzie bez natychmiastowej ponownej próby


def test_bez_modelu_tylko_po_slowach(tmp_path, monkeypatch):
    monkeypatch.setattr(wektory.Wyszukiwanie, "zainstalowany", property(lambda self: False))
    w = wektory.Wyszukiwanie(AtrapaSerwera(), wektory.Indeks(tmp_path / "wektory.db"))
    assert w.stan(tmp_path, ["a"]) == {"zainstalowany": False} and w.oceny("x", ["a"]) is None
    assert not (tmp_path / "wektory.db").exists()  # baza otwiera się dopiero przy pierwszym użyciu
