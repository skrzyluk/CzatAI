"""Własne głosy (6.5a.15, D117): folder dane/glosy, zgoda, długość próbki, tekst dla Audio8, usuwanie."""
import io
import wave

import pytest
from fastapi.testclient import TestClient

import app as aplikacja
import glos
from test_api import atrapa  # noqa: F401 - fikstura

PROBKA = (glos.FOLDER_PROBEK / "zenski.wav").read_bytes()  # 12,5 s


def cisza(sekundy: float) -> bytes:
    plik = io.BytesIO()
    with wave.open(plik, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16_000)
        w.writeframes(b"\0\0" * int(16_000 * sekundy))
    return plik.getvalue()


@pytest.fixture
def folder(atrapa, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr(aplikacja.serwer_mowy, "zwolnij", lambda: None)
    glos.przygotuj_folder_glosow(tmp_path / "glosy")
    yield tmp_path / "glosy"
    glos._odswiez_liste({})  # wspólny słownik głosów bez wpisów z testu
    glos.FOLDER_GLOSOW = glos.FOLDER_PROBEK


@pytest.fixture
def klient():
    return TestClient(aplikacja.app, base_url=f"http://127.0.0.1:{aplikacja.PORT}", headers={"X-CzatAI": "1"})


def dodaj(klient, audio=PROBKA, **pola):
    return klient.post("/api/wlasne-glosy", content=audio, headers={"Content-Type": "audio/wav"},
                       params={"nazwa": "Mój głos", "tekst": "Dzień dobry, to ja.", "zgoda": True, **pola})


def test_folder_z_wbudowanymi_probkami(folder):
    assert {p.name for p in folder.glob("*.wav")} >= {"bas.wav", "zenski.wav"}
    assert glos.wlasne_glosy() == {}


def test_dodanie_odsluch_i_usuniecie(folder, klient):
    assert dodaj(klient, zgoda=False).status_code == 422  # bez potwierdzenia zgody
    odp = dodaj(klient)
    assert odp.status_code == 200
    (g,) = odp.json()["glosy_wlasne"]
    assert g["nazwa"] == "Mój głos" and g["id"].startswith("wlasny-") and 12 <= g["sekundy"] <= 13
    with wave.open(str(folder / f"{g['id']}.wav")) as w:
        assert (w.getframerate(), w.getnchannels()) == (24_000, 1)
    # głos widzą modele klonujące: lista w Rodzajach, walidacja i tekst próbki dla Audio8
    assert g["id"] in glos.MODELE_MOWY["chatterbox"]["glosy"] and g["id"] in glos.MODELE_MOWY["audio8"]["glosy"]
    assert g["id"] not in glos.MODELE_MOWY["supertonic"]["glosy"]
    assert glos.tekst_probki(g["id"]) == "Dzień dobry, to ja."
    assert klient.put("/api/ustawienia", json={"glos_zwykly": g["id"]}).status_code == 200
    assert klient.get(f"/api/wlasne-glosy/{g['id']}/probka").content[:4] == b"RIFF"
    assert klient.delete(f"/api/wlasne-glosy/{g['id']}").json()["glosy_wlasne"] == []
    assert not (folder / f"{g['id']}.wav").exists() and g["id"] not in glos.GLOSY_PROBEK
    assert glos.glos_modelu("chatterbox", g["id"], "k") == "zenski"  # usunięty głos - domyślny dla płci
    assert klient.get(f"/api/wlasne-glosy/{g['id']}/probka").status_code == 400


def test_dlugosc_probki_i_limit(folder, klient, monkeypatch):
    odp = dodaj(klient, audio=cisza(2))
    assert odp.status_code == 400 and "od 5 do 30 s" in odp.json()["detail"]
    assert dodaj(klient, audio=b"nie audio").status_code == 400
    assert dodaj(klient, tekst=" ").status_code == 422
    monkeypatch.setattr(glos, "MAKS_WLASNYCH", 1)
    assert dodaj(klient).status_code == 200
    assert "najwyżej 1" in dodaj(klient).json()["detail"]


def test_glosy_wlasne_przezywaja_ponowne_uruchomienie(folder, klient):
    id_ = dodaj(klient).json()["glosy_wlasne"][0]["id"]
    glos._odswiez_liste({})  # jak po starcie aplikacji
    glos.przygotuj_folder_glosow(folder)
    assert id_ in glos.GLOSY_PROBEK
