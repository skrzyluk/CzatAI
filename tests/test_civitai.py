"""D93: Civitai - wyniki i filtry, plan modelu i LoRA, instalacja w trybie Civitai, pobieranie ze wznawianiem."""
import io
import urllib.request

import pytest

import civitai
import grafika
from test_grafika import SD1, AtrapaMenedzera, AtrapaSilnikaGrafiki, _plik_w_cache

SHA = "AB" * 32


def plik(nazwa, mb, fmt="SafeTensor", typ="Model"):
    return {"name": nazwa, "sizeKB": mb * 1024, "type": typ, "metadata": {"format": fmt}, "hashes": {"SHA256": SHA},
            "downloadUrl": f"https://civitai.com/api/download/models/1?n={nazwa}"}


def model(id_, baza, pliki, typ="Checkpoint", nsfw=False, komercyjnie=()):
    obraz = {"type": "image", "url": "https://image.civitai.com/x/abc/original=true/"}
    return {"id": id_, "name": f"model {id_}", "type": typ, "nsfw": nsfw, "allowCommercialUse": list(komercyjnie),
            "creator": {"username": "autor"}, "stats": {"downloadCount": 10, "thumbsUpCount": 2},
            "modelVersions": [{"id": id_ * 10, "name": "v2", "baseModel": baza, "availability": "Public", "files": pliki,
                               "images": [{"type": "video", "url": "https://image.civitai.com/x/film/original=true/"}, obraz],
                               "trainedWords": ["pixel art", " "], "publishedAt": "2026-01-02T00:00:00Z"},
                              {"id": id_ * 10 - 1, "name": "v1", "baseModel": baza, "files": pliki[:1]}]}


@pytest.fixture
def api_civitai(monkeypatch):
    """Atrapa API: lista modeli i szczegóły; zapisuje parametry zapytań."""
    stan = {"modele": [], "zapytania": []}

    def json_(sciezka, parametry=None, klucz=None):
        stan["zapytania"].append((sciezka, parametry, klucz))
        if sciezka == "/models":
            return {"items": stan["modele"], "metadata": {}}
        return next(m for m in stan["modele"] if sciezka == f"/models/{m['id']}")
    monkeypatch.setattr(civitai, "_json", json_)
    return stan


def test_wyniki_filtry_i_rodzina(api_civitai):
    api_civitai["modele"] = [
        model(1, "SD 1.5", [plik("a-full.safetensors", 4000), plik("a-pruned.safetensors", 2000), plik("a.ckpt", 2000, "PickleTensor")],
              nsfw=True, komercyjnie=["Sell"]),
        model(2, "Wan Video 2.2 I2V-A14B", [plik("wan.safetensors", 9000)]),
        model(3, "SD 1.5", [plik("tylko.ckpt", 2000, "PickleTensor")]),
        model(4, "Other", [plik("inny.gguf", 3000, "GGUF")]),
    ]
    w = civitai.szukaj("", "pobrania", {"vram": 4 << 30, "ram": 16 << 30}, 30)
    assert [x["id"] for x in w["wyniki"]] == ["civitai.com/1", "civitai.com/4"]  # wideo i sam pickle ukryte
    a = w["wyniki"][0]
    assert a["rodzina"] == "Stable Diffusion 1.x" and a["rozmiar"] == 2000 << 20  # mniejszy plik (pruned) - jak w grafice z HF
    assert a["miniatura"] == "https://image.civitai.com/x/abc/width=112/" and a["licencja"]["wolna"] and a["bez_odmow"]
    assert a["strona"] == "https://civitai.com/models/1" and a["zrodlo"] == "civitai"
    assert w["wyniki"][1]["format"] == "gguf" and not w["wyniki"][1]["nieobslugiwany"]  # „Other”: rodzinę ustali nagłówek
    pelne = civitai.szukaj("", "pobrania", {}, 30, pokaz_nieobslugiwane=True, pokaz_gguf=False, tylko_wolne=True)
    assert [x["id"] for x in pelne["wyniki"]] == ["civitai.com/1"]
    civitai.szukaj("lis", "najnowsze", {}, 30, rodzina="Stable Diffusion XL")
    _, parametry, _ = api_civitai["zapytania"][-1]
    assert parametry["baseModels"] == civitai.BAZY["sdxl"] and parametry["sort"] == "Newest" and parametry["query"] == "lis"
    assert parametry["nsfw"] == "true" and parametry["types"] == ["Checkpoint"]
    assert civitai.szukaj("", rodzina="Iris")["wyniki"] == []  # rodzina, której Civitai nie ma - bez zapytania


def test_lory_tylko_zgodne(api_civitai):
    api_civitai["modele"] = [model(5, "Pony", [plik("pony.safetensors", 100)], typ="LORA"),
                             model(6, "SD 1.5", [plik("sd.safetensors", 100)], typ="LORA"),
                             model(7, "Pony", [plik("duza.safetensors", 5000)], typ="LORA")]  # za duża na LoRA
    w = civitai.szukaj_lory("sdxl", "pixel")
    assert [x["id"] for x in w] == ["civitai.com/5"] and w[0]["slowa"] == "pixel art"
    assert api_civitai["zapytania"][-1][1]["types"] == civitai.TYPY_LORA


def test_nazwy_plikow_bez_sciezki():
    """Nazwę pliku nadaje autor modelu; trafia do ścieżki zapisu, więc nie może wyjść poza folder modelu."""
    zle = ["../x.safetensors", "..\\x.safetensors", "C:x.safetensors", "a/b.safetensors"]
    wersja = {"files": [plik(n, 100) for n in [*zle, "dobry.safetensors"]]}
    assert [p["name"] for p in civitai.pliki_modelu(wersja)] == ["dobry.safetensors"]
    assert [p["name"] for p in civitai.pliki_lory(wersja)] == ["dobry.safetensors"]


def test_plan_modelu_i_lory(api_civitai, monkeypatch):
    api_civitai["modele"] = [model(1, "SD 1.5", [plik("a-pruned.safetensors", 2000)]),
                             model(5, "SD 1.5", [plik("styl.safetensors", 100)], typ="LORA")]
    odczyty = []

    def tensory(sesja, adres, rozmiar, naglowki=None, gguf=None):
        odczyty.append((adres, gguf, sesja.klucz))
        return {"lora_unet_x.lora_down.weight": [4, 4]} if "styl" in adres else SD1
    monkeypatch.setattr(grafika, "tensory_z_hf", tensory)
    p = civitai.plan(None, 1, {"vram": 4 << 30, "ram": 16 << 30}, klucz="k")
    assert p["repo"] == "civitai.com/1" and p["rewizja"] == "10" and p["rodzina"] == "sd1" and p["skladniki"] == []
    assert p["sha256"] == SHA.lower() and p["flaga"] == "-m" and [w["id"] for w in p["wersje"]] == [10, 9]
    assert odczyty[-1] == (p_url := "https://civitai.com/api/download/models/1?n=a-pruned.safetensors", False, "k")
    assert civitai.plan(None, 1, {}, wersja=9)["wersja"] == 9 and p_url
    with pytest.raises(civitai.BladCivitai, match="wersji"):
        civitai.plan(None, 1, {}, wersja=123)
    with pytest.raises(civitai.BladCivitai, match="LoRA dodasz"):
        civitai.plan(None, 5, {})
    pl = civitai.plan_lory(5, "sd1")
    assert pl["lora"] and pl["plik"] == "styl.safetensors" and pl["slowa"] == "pixel art"
    with pytest.raises(civitai.BladCivitai, match="innego rodzaju"):
        civitai.plan_lory(5, "sdxl")


def test_instalacja_w_trybie_civitai(tmp_path):
    folder = tmp_path / "grafika"
    menedzer = AtrapaMenedzera(folder)
    inst = grafika.Instalacja(menedzer, AtrapaSilnikaGrafiki(True), folder, tmp_path / "opisy")
    plan_ = {"repo": "civitai.com/1", "rewizja": "10", "plik": "a.safetensors", "zrodlo": "civitai", "nazwa": "model 1",
             "skladniki": [{"repo": "s/vae", "plik": "ae.safetensors", "opis": "VAE"}], "wersje": [{"id": 10}]}
    inst.start(plan_, token="hf_x", klucz_civitai="klucz")
    while inst.stan()["trwa"]:
        pass
    assert menedzer.wywolania == [("civitai.com/1", "klucz", True, "10"), ("s/vae", "hf_x", False, None)]
    opis = grafika.zainstalowane(folder, tmp_path / "opisy")[0]
    assert opis["nazwa"] == "model 1" and "wersje" not in opis  # lista wersji tylko do okna instalacji


class Odpowiedz(io.BytesIO):
    def __init__(self, dane, status):
        super().__init__(dane)
        self.status = status

    def geturl(self):
        return "https://b2.civitai.com/plik"


def test_pobieranie_wznawia_i_nie_przenosi_klucza(tmp_path, monkeypatch):
    dane = bytes(range(256)) * 40
    cel = tmp_path / "s" / "m.safetensors"
    cel.parent.mkdir()
    cel.with_name("m.safetensors.incomplete").write_bytes(dane[:1000])
    zadania = []

    def urlopen(z, timeout):
        zadania.append(z)
        od = int(z.get_header("Range", "bytes=0-").split("=")[1].split("-")[0])
        return Odpowiedz(dane[od:], 206 if od else 200)
    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    postep = []
    civitai.pobierz("https://civitai.com/api/download/models/1", cel, len(dane), postep.append, "tajny")
    assert cel.read_bytes() == dane and sum(postep) == len(dane)
    z = zadania[0]
    assert z.get_header("Range") == "bytes=1000-" and "Authorization" in z.unredirected_hdrs and "Authorization" not in z.headers


def test_wersja_innego_modelu_odrzucona(monkeypatch):
    wersja = {"modelId": 2, "files": [plik("a.safetensors", 2000)]}
    monkeypatch.setattr(civitai, "_json", lambda *a, **k: wersja)
    with pytest.raises(civitai.BladCivitai, match="innego modelu"):
        civitai.info_wersji(10, "civitai.com/1", "a.safetensors")
    wersja["modelId"] = 1
    info, adres = civitai.info_wersji(10, "civitai.com/1", "a.safetensors")
    assert info.siblings[0].lfs.sha256 == SHA.lower() and info.sha == "10" and adres.startswith("https://civitai.com/")
    with pytest.raises(civitai.BladCivitai):
        civitai.id_modelu("civitai.com/../x")


def test_inna_wersja_i_paczka_nie_pomijaja_pobrania(tmp_path):
    """Przegląd D96: plik innej wersji z Civitai (ta sama nazwa) i niepełna paczka nie mogą pominąć kroku."""
    folder = tmp_path / "grafika"
    stara = folder / "models--civitai.com--1" / "snapshots" / "9" / "a.safetensors"
    stara.parent.mkdir(parents=True)
    stara.write_bytes(b"x")
    menedzer = AtrapaMenedzera(folder)
    inst = grafika.Instalacja(menedzer, AtrapaSilnikaGrafiki(True), folder, tmp_path / "opisy")
    inst.start({"repo": "civitai.com/1", "rewizja": "10", "plik": "a.safetensors", "zrodlo": "civitai", "skladniki": []})
    while inst.stan()["trwa"]:
        pass
    assert menedzer.wywolania == [("civitai.com/1", None, True, "10")]
    paczka = {"repo": "a/Pakiet", "rewizja": "abc", "plik": "m.gguf", "wzorce": ["m.gguf", "vae.gguf", "sidecars/c.json"], "skladniki": []}
    for f in paczka["wzorce"][:2]:
        _plik_w_cache(folder, "a/Pakiet", f)
    menedzer.wywolania, menedzer.pobrane = [], []
    menedzer.start = lambda repo, token=None, glos=None, civitai_=False, rewizja=None: menedzer.wywolania.append(glos["wzorce"])
    inst.start(paczka)
    while inst.stan()["trwa"]:
        pass
    assert menedzer.wywolania == [paczka["wzorce"]]  # brak jednego pliku - cała paczka w jednym kroku


def test_pobranie_wersji_usuwa_inne_wersje(tmp_path, monkeypatch):
    """Przegląd D96: po pobraniu nowej wersji na dysku zostaje tylko ona."""
    import hashlib
    import pobieranie
    from types import SimpleNamespace
    dane = b"wagi v10"
    plik_ = SimpleNamespace(rfilename="m.txt", size=len(dane), lfs=SimpleNamespace(sha256=hashlib.sha256(dane).hexdigest(), size=len(dane)))
    monkeypatch.setattr(civitai, "info_wersji", lambda *a: (SimpleNamespace(id="civitai.com/1", sha="10", siblings=[plik_]), "https://x"))
    monkeypatch.setattr(civitai, "pobierz", lambda adres, cel, rozmiar, postep, klucz=None: (cel.parent.mkdir(parents=True), cel.write_bytes(dane)))
    monkeypatch.setattr(pobieranie, "_wypisz", lambda *a, **k: None)
    stara = tmp_path / "models--civitai.com--1" / "snapshots" / "9" / "m.txt"
    stara.parent.mkdir(parents=True)
    stara.write_bytes(b"wagi v9")
    assert pobieranie.proces_civitai("civitai.com/1", str(tmp_path), "m.txt", "10") == 0
    assert [p.name for p in (tmp_path / "models--civitai.com--1" / "snapshots").iterdir()] == ["10"]


def test_odczyt_naglowka_tylko_zamowione_bajty(monkeypatch):
    """Przegląd D96: serwer ignorujący Range nie może wciągnąć do pamięci całego pliku."""
    monkeypatch.setattr(urllib.request, "urlopen", lambda z, timeout: Odpowiedz(b"x" * 100_000, 200))
    assert len(civitai.Sesja().get("https://civitai.com/api/download/models/1", {"Range": "bytes=0-7"}).content) == 8
