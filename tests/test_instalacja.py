"""Test sieciowy: prawdziwa instalacja, anulowanie i odinstalowanie przez MenedzerPobierania."""
import time

import pytest

import modele
import pobieranie

MALY = "HuggingFaceTB/SmolLM2-135M-Instruct"    # ok. 270 MB
WIEKSZY = "HuggingFaceTB/SmolLM2-360M-Instruct"  # ok. 720 MB - do testu anulowania

pytestmark = pytest.mark.siec


def czekaj(menedzer, warunek, limit=600):
    koniec = time.monotonic() + limit
    while not warunek(menedzer.stan()):
        assert time.monotonic() < koniec, f"przekroczono czas, stan: {menedzer.stan()}"
        time.sleep(0.2)


def test_instalacja_metadane_i_odinstalowanie(tmp_path):
    stany = []
    m = pobieranie.MenedzerPobierania(tmp_path / "modele", tmp_path / "meta", po_zakonczeniu=stany.append)
    m.start(MALY)
    with pytest.raises(pobieranie.Zajete):
        m.start(WIEKSZY)
    czekaj(m, lambda s: s["stan"] in ("zakonczone", "blad"))
    s = m.stan()
    assert s["stan"] == "zakonczone", s["blad"]
    assert s["pobrane"] == s["calkowite"] > 200 * 1024**2
    czekaj(m, lambda _: stany)  # po_zakonczeniu wywołane

    lista = modele.lista_lokalnych(tmp_path / "modele", tmp_path / "meta")
    assert [x["id"] for x in lista] == [MALY] and lista[0]["kompletny"]
    meta = modele.wczytaj_metadane(tmp_path / "meta", MALY)
    assert meta["zainstalowano"] and meta["karta"]["license"] == "apache-2.0"
    assert meta["weryfikacja"]["pliki"] >= 1 and meta["weryfikacja"]["bajty"] > 200 * 1024**2  # SHA-256 sprawdzone
    assert len(meta["rewizja"]) == 40 and meta["skan"]["wykonany"]                            # przypięty commit, skan HF
    snapshot = modele.znajdz(tmp_path / "modele", MALY)
    pliki = {p.name for p in snapshot.iterdir()}
    assert "model.safetensors" in pliki and "tokenizer.json" in pliki
    assert not any(p.endswith((".bin", ".gguf", ".onnx")) for p in pliki)

    d = modele.szczegoly_lokalne(tmp_path / "modele", tmp_path / "meta", MALY, {"vram": 4 * 1024**3, "ram": 16 * 1024**3})
    assert d["techniczne"]["parametry"] > 100_000_000 and d["opis"]

    zwolnione = modele.usun(tmp_path / "modele", tmp_path / "meta", MALY)
    assert zwolnione > 200 * 1024**2
    pozostale = [p for p in (tmp_path / "modele").rglob("*") if p.is_file() and p.name not in
                 ("CACHEDIR.TAG", ".huggingface-shared-blobs") and ".locks" not in p.parts]
    assert pozostale == []


def test_anulowanie_sprzata_niepelne_pliki(tmp_path):
    m = pobieranie.MenedzerPobierania(tmp_path / "modele", tmp_path / "meta")
    m.start(WIEKSZY)
    czekaj(m, lambda s: s["stan"] == "pobiera" and s["pobrane"] > s["na_dysku"] + 20 * 1024**2, limit=180)
    assert m.stan()["predkosc"] > 0
    m.anuluj()
    czekaj(m, lambda s: s["stan"] in ("anulowano", "blad"), limit=30)
    assert m.stan()["stan"] == "anulowano"
    time.sleep(1)
    assert list((tmp_path / "modele").rglob("*.incomplete")) == []
    assert modele.znajdz(tmp_path / "modele", WIEKSZY) is None
