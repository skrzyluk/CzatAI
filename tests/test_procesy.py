"""Klasa Proces (D123) na fałszywym serwerze: start, brak pamięci, przekroczony limit, czyste środowisko, sprzątanie.

Bez modeli i bez prawdziwych programów silników - zamiast nich Python z tests/falszywy_serwer.py.
"""
import os
import sys
from pathlib import Path

import psutil
import pytest

import backend_llamacpp
import glos
import llama_serwer
import mowa
import plik_gguf
import muzyka
import studio
import wektory

FALSZYWY = str(Path(__file__).with_name("falszywy_serwer.py"))
EXE = Path(sys.executable)


class Blad(Exception):
    pass


def proces():
    return llama_serwer.Proces("Silnik testowy", Blad, "Za mało pamięci (test).")


def gotowy(p):
    return lambda: p.zapytanie("GET", "/health", limit_s=2)[0] == 200


def test_start_klucz_i_czyste_srodowisko(monkeypatch):
    monkeypatch.setenv("HF_TOKEN", "hf_TAJNY")
    p = proces()
    try:
        p.uruchom(lambda port: [str(EXE), FALSZYWY, "ok", "--port", str(port)], EXE, gotowy(p), 30, klucz=True)
        assert p.dziala and p.klucz
        log = "\n".join(p.log)
        system32 = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32"
        assert f"PATH={EXE.parent}{os.pathsep}{system32}" in log  # bez PATH użytkownika
        assert "HF_TOKEN=nie" in log and p.klucz not in log  # token aplikacji nie przechodzi, klucz nie w argumentach
        p.klucz = "zly"
        assert p.zapytanie("GET", "/health")[0] == 401  # serwer przyjmuje tylko klucz ze zmiennej środowiskowej
    finally:
        p.zatrzymaj()


def test_brak_pamieci_przy_starcie_konczy_proces():
    p = proces()
    with pytest.raises(Blad, match="Za mało pamięci"):
        p.uruchom(lambda port: [str(EXE), FALSZYWY, "oom", "--port", str(port)], EXE, gotowy(p), 30)
    assert not p.dziala and p.pid is None


def test_limit_startu_konczy_proces_i_zatrzymanie_dwa_razy():
    p, pidy = proces(), []
    p.przy_linii = lambda linia: pidy.append(p.pid)
    with pytest.raises(Blad, match="nie uruchomił się w ciągu 1 s"):
        p.uruchom(lambda port: [str(EXE), FALSZYWY, "cisza", "--port", str(port)], EXE, gotowy(p), 1)
    assert pidy and not psutil.pid_exists(pidy[0])  # bez osieroconego procesu
    p.zatrzymaj()
    p.zatrzymaj()  # wielokrotnie - bez błędu


def test_opis_bledu_z_logu():
    p = llama_serwer.Proces("Silnik GGUF", Blad, "Brak pamięci.", {"unknown model architecture": "Nieznana architektura."})
    p.log.extend(["info", "llama_model_load: error loading model: unknown model architecture: 'xyz'"])
    assert p.opis_bledu("Start") == "Nieznana architektura."
    p.log.extend(["E cudaMalloc failed: out of memory"])
    assert p.opis_bledu("Start") == "Brak pamięci."
    p.log.clear()
    p.log.extend(["linia 1", "[E] zepsute", "linia 3"])
    assert p.opis_bledu("Start") == "Start: [E] zepsute"
    p.log.clear()
    assert p.opis_bledu("Start") == "Start: nieznany błąd"


@pytest.fixture
def falszywe_silniki(monkeypatch, tmp_path):
    """Prawdziwe klasy serwerów, ale program silnika podmieniony na fałszywy serwer (te same argumenty)."""
    popen = llama_serwer.subprocess.Popen
    monkeypatch.setattr(llama_serwer.subprocess, "Popen",
                        lambda polecenie, **k: popen([str(EXE), FALSZYWY, "ok", *polecenie[1:]], **k))
    monkeypatch.setattr(llama_serwer, "sciezka_serwera", lambda *a, **k: EXE)
    model = tmp_path / "model.gguf"
    model.write_bytes(b"GGUF")
    return model


def test_wektory_na_falszywym_serwerze(falszywe_silniki, monkeypatch, tmp_path):
    monkeypatch.setattr(wektory, "sciezka_modelu", lambda folder: falszywe_silniki)
    s = wektory.SerwerWektorow(tmp_path, tmp_path)
    try:
        v = s.osadz(["a", "b"])
        assert v.shape == (2, 2) and s.dziala
        s.zwolnij_gdy_bezczynny()
        assert s.dziala  # świeżo użyty
        monkeypatch.setattr(wektory, "BEZCZYNNOSC_S", -1)
        s.zwolnij_gdy_bezczynny()
        assert not s.dziala
    finally:
        s.zwolnij()


def test_grafika_na_falszywym_serwerze(falszywe_silniki, tmp_path):
    s = studio.SerwerGrafiki(tmp_path, tmp_path / "grafika")
    try:
        s.uruchom(None)  # sam serwer powiększania - bez modelu
        assert s.dziala and s.model is None
    finally:
        s.zwolnij()
    assert not s.dziala


def test_mowa_na_falszywym_serwerze(falszywe_silniki, monkeypatch, tmp_path):
    monkeypatch.setattr(glos, "sciezka_mowy", lambda folder, model: falszywe_silniki)
    s = mowa.SerwerMowy(tmp_path, tmp_path)
    try:
        assert s.syntezuj("Dzień dobry.", "F1", 0.5, model="supertonic").startswith(b"RIFF")  # port z pliku --config
    finally:
        s.zwolnij()
    assert not s.dziala


def test_muzyka_na_falszywym_serwerze_i_brak_pamieci(falszywe_silniki, monkeypatch, tmp_path):
    monkeypatch.setattr(muzyka, "sciezka", lambda folder, w: falszywe_silniki)
    monkeypatch.setattr(muzyka, "plik_dla_audiocpp", lambda plik, *a: plik)
    s = muzyka.SerwerMuzyki(tmp_path, tmp_path)
    try:
        s.uruchom({"id": "test", "rodzina": "ace_step", "plik": "model.gguf", "nazwa": "Test", "repo": "a/b"}, "procesor")
        assert s.dziala and s.model == "test" and not s.na_karcie
    finally:
        s.zwolnij()
    assert not s.dziala and s.model is None
    assert llama_serwer.WZORZEC_PAMIECI.search("CUDA error: out of memory")  # D123: wspólny wzorzec - także muzyka


def test_llama_na_falszywym_serwerze(falszywe_silniki, monkeypatch, tmp_path):
    monkeypatch.setattr(plik_gguf, "czytaj", lambda plik: {"szablon": "{% for m in messages %}{{ m.content }}{% endfor %}",
                                                           "kontekst": 4096})
    b = backend_llamacpp.BackendLlamaCpp(tmp_path)
    try:
        assert b.zaladuj(falszywe_silniki.parent, "auto", 2048, False)["kontekst"] == 2048
        assert b.tokeny([{"role": "user", "content": "hej"}]) == [1, 2, 3]  # zapytania z kluczem ze startu
    finally:
        b.zwolnij()
