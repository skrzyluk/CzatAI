"""Testy profilu sprzętu (D25): wykrywanie raz, zapis, rezerwy, wykrywanie zmian."""
import sprzet

GB = 1024**3


class Ram:
    def __init__(self, calkowita, dostepna):
        self.total, self.available = calkowita, dostepna


def podstaw(monkeypatch, karta, ram_calk=16 * GB, ram_dost=12 * GB):
    monkeypatch.setattr(sprzet, "_nvidia_smi", lambda: karta)
    monkeypatch.setattr(sprzet, "_torch_cuda", lambda: None)
    monkeypatch.setattr(sprzet.psutil, "virtual_memory", lambda: Ram(ram_calk, ram_dost))


def test_wykryj_z_rezerwami(monkeypatch):
    podstaw(monkeypatch, {"gpu": "NVIDIA GPU", "vram_calkowite": 4 * GB, "vram_zajete": 0})
    p = sprzet.wykryj()
    assert p["gpu"] == "NVIDIA GPU"
    assert p["vram_rezerwa"] == sprzet.REZERWA_VRAM_MIN and p["vram_budzet"] == 4 * GB - sprzet.REZERWA_VRAM_MIN
    assert p["ram_rezerwa"] == 4 * GB and p["ram_budzet"] == 12 * GB  # zajęte przy wykrywaniu


def test_rezerwy_maja_gorne_granice(monkeypatch):
    # gra i przeglądarka przy wykrywaniu nie mogą na stałe zaniżyć ocen
    podstaw(monkeypatch, {"gpu": "NVIDIA GPU", "vram_calkowite": 4 * GB, "vram_zajete": int(3.3 * GB)},
            ram_dost=2 * GB)
    p = sprzet.wykryj()
    assert p["vram_rezerwa"] == sprzet.REZERWA_VRAM_MAX
    assert p["ram_rezerwa"] == 8 * GB  # najwyżej połowa RAM


def test_bez_karty(monkeypatch):
    podstaw(monkeypatch, None)
    p = sprzet.wykryj()
    assert p["gpu"] is None and p["vram_budzet"] == 0
    assert sprzet.budzet(p) == {"vram": 0, "ram": p["ram_budzet"]}


def test_profil_tylko_przy_pierwszym_starcie(monkeypatch, tmp_path):
    plik = tmp_path / "sprzet.json"
    podstaw(monkeypatch, {"gpu": "NVIDIA GPU", "vram_calkowite": 4 * GB, "vram_zajete": 0})
    pierwszy = sprzet.profil_przy_starcie(plik)
    assert plik.exists() and pierwszy["zmiana"] is None
    # inny komputer: profil NIE jest nadpisywany, ale zmiana jest wykrywana (podpowiedź w interfejsie)
    podstaw(monkeypatch, {"gpu": "RTX 4070", "vram_calkowite": 12 * GB, "vram_zajete": 0}, ram_calk=32 * GB)
    drugi = sprzet.profil_przy_starcie(plik)
    assert drugi["gpu"] == "NVIDIA GPU" and drugi["wykryto"] == pierwszy["wykryto"]
    assert "RTX 4070" in drugi["zmiana"] and "RAM" in drugi["zmiana"]
    assert sprzet.wczytaj(plik)["gpu"] == "NVIDIA GPU"


def test_bez_zmian_sprzetu(monkeypatch, tmp_path):
    plik = tmp_path / "sprzet.json"
    podstaw(monkeypatch, {"gpu": "NVIDIA GPU", "vram_calkowite": 4 * GB, "vram_zajete": 0})
    sprzet.profil_przy_starcie(plik)
    podstaw(monkeypatch, {"gpu": "NVIDIA GPU", "vram_calkowite": 4 * GB, "vram_zajete": 500 * 1024**2}, ram_dost=3 * GB)
    assert sprzet.profil_przy_starcie(plik)["zmiana"] is None  # zajętość pamięci to nie zmiana sprzętu
