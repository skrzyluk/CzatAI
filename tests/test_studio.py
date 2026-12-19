"""Studio (D86): parametry, galeria, polecenie sd-server, stan zadania, bezczynność."""
import base64
import json
import time

import pytest

import grafika
import studio

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFBQIAX8jx0gAAAABJRU5ErkJggg==")
USTAWIENIA = {"kroki": 4, "cfg": 1.0, "sampler": "euler", "rozmiar": 1024}


def test_parametry_w_granicach_i_z_ustawien_rodziny():
    p = studio.sprawdz_parametry({"opis": "  lis  ", "szerokosc": 1000, "kroki": 999, "cfg": 50, "liczba": 9}, USTAWIENIA)
    assert p["opis"] == "lis" and p["szerokosc"] == 960 and p["wysokosc"] == 1024  # wielokrotność 64, brak - z rodziny
    assert p["kroki"] == studio.MAKS_KROKOW and p["cfg"] == 30 and p["liczba"] == studio.MAKS_OBRAZOW
    assert 0 <= p["ziarno"] < 2**31 and p["sampler"] == "euler"  # losowe ziarno, ale zapisane - da się powtórzyć
    assert studio.sprawdz_parametry({"opis": "x", "ziarno": 42, "cfg": 0}, USTAWIENIA)["ziarno"] == 42
    assert studio.sprawdz_parametry({"opis": "x", "cfg": 0}, USTAWIENIA)["cfg"] == 0
    with pytest.raises(grafika.BladGrafiki):
        studio.sprawdz_parametry({"opis": "x", "sampler": "; rm -rf"}, USTAWIENIA)


def test_galeria(tmp_path):
    g = studio.Galeria(tmp_path / "obrazy")
    id_ = g.zapisz(PNG, {"parametry": {"opis": "lis"}})
    assert g.plik(id_).read_bytes() == PNG and g.lista()[0]["id"] == id_
    for zly in ("../czatai.db", "..\\x", id_ + "/../x", "20261106-120000-zzzzzz"):
        with pytest.raises(grafika.BladGrafiki):
            g.plik(zly)
    with pytest.raises(grafika.BladGrafiki):
        g.zapisz(b"<html>", {})  # tylko PNG
    g.usun(id_)
    assert g.lista() == [] and not list((tmp_path / "obrazy").iterdir())


def _plik(folder, repo, plik):
    p = folder / f"models--{repo.replace('/', '--')}" / "snapshots" / "abc" / plik
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"x")
    return p


def test_polecenie_serwera(tmp_path):
    s = studio.SerwerGrafiki(tmp_path, tmp_path / "grafika")
    glowny = _plik(tmp_path / "grafika", "a/flux", "flux.gguf")
    t5 = _plik(tmp_path / "grafika", "s/enc", "t5.gguf")
    opis = {"repo": "a/flux", "plik": "flux.gguf", "flaga": "--diffusion-model", "opcje": ["--flow-shift", "3"],
            "skladniki": [{"repo": "s/enc", "plik": "t5.gguf", "flaga": "--t5xxl", "opis": "T5"}]}
    argumenty = s.polecenie(tmp_path / "sd-server.exe", opis, 1234)
    assert argumenty[1:] == ["--diffusion-model", str(glowny), "--t5xxl", str(t5), "--flow-shift", "3",
                             "--lora-model-dir", str(s.katalog_lora), "--listen-ip", "127.0.0.1", "--listen-port", "1234"]
    opis["skladniki"].append({"repo": "s/vae", "plik": "ae.safetensors", "flaga": "--vae", "opis": "VAE FLUX.1"})
    with pytest.raises(grafika.BladGrafiki, match="VAE"):
        s.polecenie(tmp_path / "sd-server.exe", opis, 1234)


def test_postep_zadania_i_bezczynnosc(tmp_path, monkeypatch):
    s = studio.SerwerGrafiki(tmp_path, tmp_path)
    monkeypatch.setattr(studio.SerwerGrafiki, "dziala", property(lambda s: True))
    odpowiedzi = [{"status": "generating", "preview": {"step": 2, "total_steps": 4, "pass": 1, "b64_json": "AAA"}},
                  {"status": "completed", "started": 1000, "completed": 4800, "result": {"images": [{"b64_json": "PNG"}]}}]
    monkeypatch.setattr(s, "_zapytanie", lambda *a, **k: (200, json.dumps(odpowiedzi.pop(0)).encode()))
    s.zadanie = {"id": "job_1", "status": "queued", "parametry": {}, "model": {}}
    assert s.postep()["krok"] == 2
    z = s.postep()
    assert z["status"] == "completed" and z["obrazy"] == ["PNG"] and z["czas_s"] == 3.8
    assert not s.bezczynny()
    s.ostatnia_praca = time.monotonic() - studio.LIMIT_BEZCZYNNOSCI_S - 1
    assert s.bezczynny()  # 5 min bez generowania - karta wraca do czatu
    s.zadanie["status"] = "generating"
    assert not s.bezczynny()  # trwające generowanie nie jest bezczynnością


def png_o_wymiarach(szer: int, wys: int) -> bytes:
    """PNG z podmienionym nagłówkiem IHDR - wystarczy do odczytu wymiarów (suma CRC nieważna)."""
    return PNG[:16] + szer.to_bytes(4, "big") + wys.to_bytes(4, "big") + PNG[24:]


def test_wymiary_png():
    assert studio.wymiary_png(PNG) == (1, 1)
    assert studio.wymiary_png(png_o_wymiarach(1024, 768)) == (1024, 768)
    with pytest.raises(grafika.BladGrafiki):
        studio.wymiary_png(b"<html>" * 10)


def test_poleceniez_powiekszaniem_i_bez_modelu(tmp_path):
    """D120: z zainstalowanym ESRGAN serwer dostaje --hires-upscalers-dir; bez modelu Studio - sam serwer powiększania."""
    s = studio.SerwerGrafiki(tmp_path, tmp_path / "grafika")
    koniec = ["--lora-model-dir", str(s.katalog_lora), "--listen-ip", "127.0.0.1", "--listen-port", "1234"]
    assert s.katalog_powiekszania() is None and s.polecenie(tmp_path / "sd.exe", None, 1234)[1:] == koniec
    esrgan = _plik(tmp_path / "grafika", grafika.POWIEKSZANIE["repo"], grafika.POWIEKSZANIE["plik"])
    assert s.katalog_powiekszania() == esrgan.parent
    assert s.polecenie(tmp_path / "sd.exe", None, 1234)[1:] == ["--hires-upscalers-dir", str(esrgan.parent), *koniec]
    glowny = _plik(tmp_path / "grafika", "a/sdxl", "sdxl.safetensors")
    opis = {"repo": "a/sdxl", "plik": "sdxl.safetensors", "flaga": "-m", "skladniki": []}
    assert s.polecenie(tmp_path / "sd.exe", opis, 1234)[1:] == ["-m", str(glowny), "--hires-upscalers-dir", str(esrgan.parent), *koniec]


def test_powieksz(tmp_path, monkeypatch):
    s = studio.SerwerGrafiki(tmp_path, tmp_path / "grafika")
    with pytest.raises(grafika.BladGrafiki, match="Brak modelu powiększania"):
        s.powieksz(PNG)
    _plik(tmp_path / "grafika", grafika.POWIEKSZANIE["repo"], grafika.POWIEKSZANIE["plik"])
    monkeypatch.setattr(studio.SerwerGrafiki, "dziala", property(lambda s: True))
    s.z_powiekszaniem = True  # działa już z modelem powiększania - bez restartu
    wyslane = []
    monkeypatch.setattr(s, "uruchom", lambda opis: pytest.fail("niepotrzebny restart serwera"))
    monkeypatch.setattr(s, "_zapytanie", lambda metoda, sciezka, dane=None, limit_s=30: wyslane.append((sciezka, dane))
                        or (200, json.dumps({"images": [{"b64_json": base64.b64encode(PNG).decode()}]}).encode()))
    assert s.powieksz(PNG) == PNG and not s.powieksza
    assert wyslane[0][0] == "/sdcpp/v1/upscale" and base64.b64decode(wyslane[0][1]["image"]) == PNG
    s.zadanie = {"status": "generating"}
    with pytest.raises(grafika.BladGrafiki, match="Trwa generowanie"):
        s.powieksz(PNG)
    s.zadanie = None
    s.z_powiekszaniem = False  # serwer z modelem Studio sprzed instalacji ESRGAN - start bez modelu
    uruchomiono = []
    monkeypatch.setattr(s, "uruchom", uruchomiono.append)
    s.powieksz(PNG)
    assert uruchomiono == [None]


def test_start_i_powiekszanie_to_praca_a_nie_bezczynnosc(tmp_path, monkeypatch):
    """Błąd 1 (D123): bezczynność zamykała sd-server w trakcie zmiany modelu albo powiększania (błąd 500)."""
    s = studio.SerwerGrafiki(tmp_path, tmp_path)
    monkeypatch.setattr(studio.SerwerGrafiki, "dziala", property(lambda s: True))
    monkeypatch.setattr(studio.llama_serwer, "sciezka_serwera", lambda *a: tmp_path / "sd-server.exe")
    s.ostatnia_praca -= studio.LIMIT_BEZCZYNNOSCI_S + 1
    widziane = []
    monkeypatch.setattr(studio.llama_serwer.Proces, "uruchom", lambda *a, **k: widziane.append((s.pracuje, s.bezczynny())))
    s.uruchom({"repo": "a/b"})
    assert widziane == [(True, False)] and not s.pracuje
    s.ostatnia_praca -= studio.LIMIT_BEZCZYNNOSCI_S + 1
    s.powieksza = True
    assert s.pracuje and not s.bezczynny()
