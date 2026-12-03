"""Etap M0: wyszukiwanie modeli według zadania (grafika, mowa, muzyka, wideo)."""
from types import SimpleNamespace

import zadania
from test_modele import AtrapaHf, model_hf

GB = 1024**3
SPRZET = {"vram": int(3.7 * GB), "ram": 8 * GB}


def test_rozmiar_diffusers_bez_kopii_w_katalogu_glownym():
    pliki = [("model_index.json", 1), ("sd_xl_base_1.0.safetensors", int(6.46 * GB)),
             ("unet/diffusion_pytorch_model.safetensors", int(9.56 * GB)),
             ("unet/diffusion_pytorch_model.fp16.safetensors", int(4.78 * GB)),
             ("text_encoder/model.safetensors", int(0.46 * GB)), ("text_encoder/model.fp16.safetensors", int(0.23 * GB)),
             ("text_encoder/model.onnx", int(0.46 * GB)), ("text_encoder/openvino_model.bin", int(0.46 * GB)),
             ("vae/diffusion_pytorch_model.fp16.safetensors", int(0.16 * GB))]
    assert zadania.rozmiar_z_plikow(pliki) == int(4.78 * GB) + int(0.23 * GB) + int(0.16 * GB)


def test_rozmiar_czesci_gguf_i_pominiete_dodatki():
    czesci = [("unet/diffusion_pytorch_model-00001-of-00002.safetensors", 9 * GB),
              ("unet/diffusion_pytorch_model-00002-of-00002.safetensors", 1 * GB)]
    assert zadania.rozmiar_z_plikow(czesci) == 10 * GB  # części jednego pliku się sumują
    gguf = [("Wan-Q4_K_M.gguf", int(3.2 * GB)), ("Wan-Q8_0.gguf", 5 * GB), ("Wan-F16.gguf", 10 * GB),
            ("VAE/Wan_VAE.safetensors", int(1.3 * GB)), ("loras/styl.safetensors", 2 * GB)]
    assert zadania.rozmiar_z_plikow(gguf) == int(3.2 * GB) + int(1.3 * GB)  # preferowana kwantyzacja jak w czacie
    assert zadania.rozmiar_z_plikow([("README.md", 10)]) is None
    zbior = [(f"Model{i}-GGUF/m-q8_0.gguf", GB) for i in range(zadania.MAKS_SKLADNIKOW + 1)]
    assert zadania.rozmiar_z_plikow(zbior) is None  # repozytorium-zbiór wielu modeli


class AtrapaZadan(AtrapaHf):
    def __init__(self, modele_, pliki):
        super().__init__(modele_)
        self.pliki = pliki
        self.info = []

    def list_models(self, search=None, limit=None, pipeline_tag=None, **opcje):
        return [m for m in super().list_models(search, limit, **opcje) if pipeline_tag in m.tags]

    def model_info(self, repo_id, files_metadata=False, token=False):
        assert files_metadata
        self.info.append(repo_id)
        return SimpleNamespace(siblings=[SimpleNamespace(rfilename=n, size=r) for n, r in self.pliki[repo_id]])


def test_szukaj_wideo_dwa_tagi_ocena_z_plikow_i_polecane():
    api = AtrapaZadan(
        [model_hf("a/sd15", tagi=["text-to-video", "safetensors"], pobrania=50), model_hf("b/edytor", tagi=["image-to-video", "safetensors"], pobrania=90),
         model_hf("c/flux", tagi=["text-to-video", "safetensors"], licencja="other", pobrania=70), model_hf("d/czat", tagi=["text-generation"])],
        {"a/sd15": [("unet/model.safetensors", 2 * GB)], "b/edytor": [("model.safetensors", 5 * GB)],
         "c/flux": [("flux.safetensors", 30 * GB)]})
    w = zadania.szukaj(api, "wideo", sprzet=SPRZET)
    assert [x["id"] for x in w["wyniki"]] == ["b/edytor", "c/flux", "a/sd15"]  # oba tagi, wg pobrań, bez czatu
    oceny = {x["id"]: x["dopasowanie"] for x in w["wyniki"]}
    assert oceny == {"a/sd15": "ok", "b/edytor": "offload", "c/flux": "za_duzy"}
    assert all(x["nieobslugiwany"] == zadania.NIEOBSLUGIWANE and x["zadanie"] == "wideo" for x in w["wyniki"])
    assert w["polecane"] == []
    zadania.szukaj(api, "wideo", sprzet=SPRZET)
    assert len(api.info) == 3  # rozmiary z pamięci podręcznej
    assert [x["id"] for x in zadania.szukaj(api, "wideo", tylko_wolne=True, dopasowanie_maks="bez_za_duzych",
                                            sprzet=SPRZET)["wyniki"]] == ["b/edytor", "a/sd15"]
    assert all(o.get("gated") is False for _, o in api.zapytania)
    mowa = zadania.szukaj(api, "mowa", sprzet=SPRZET)
    assert mowa["wyniki"] == [] and mowa["polecane"][0]["nazwa"] == "Chatterbox Q8"
    assert mowa["polecane"][0]["dopasowanie"] == "ok"  # 2,8 GB na karcie 3,7 GB


def test_szukaj_grafiki_z_rodzina_i_instalacja(monkeypatch):
    """D86: grafikę CzatAI uruchamia - wynik ma rodzinę z nagłówka pliku i rozmiar z kompletem składników."""
    api = AtrapaZadan([model_hf("a/flux", tagi=["text-to-image", "gguf"], pobrania=9), model_hf("b/diffusers", tagi=["text-to-image", "safetensors"], pobrania=5)], {})
    oceny = {"a/flux": {"nazwa_rodziny": "FLUX.1", "sprawdzone": True, "rozmiar": 9 * GB, "plik": "f.gguf"},
             "b/diffusers": {"nieobslugiwany": "brak pliku modelu"}}
    monkeypatch.setattr(zadania, "ocena_grafiki", lambda api_, m, sprzet, token=False: oceny[m.id])
    w = {x["id"]: x for x in zadania.szukaj(api, "grafika", sprzet={"vram": int(3.4 * GB), "ram": 12 * GB}, pokaz_bez_safetensors=True)["wyniki"]}
    assert w["a/flux"]["rodzina"] == "FLUX.1" and w["a/flux"]["nieobslugiwany"] is None and w["a/flux"]["dopasowanie"] == "czesciowo"
    assert w["b/diffusers"]["nieobslugiwany"] == "brak pliku modelu" and w["b/diffusers"]["dopasowanie"] == "nieznane"


def test_filtry_czatu_dla_zadan(monkeypatch):
    """Decyzja 2026-11-06: te same filtry co w czacie, dopasowane do zadania."""
    modele_ = [model_hf("a/flux-uncensored-gguf", tagi=["text-to-image", "gguf"], pobrania=9),
               model_hf("b/sdxl-pl", {"F16": 3_000_000_000}, tagi=["text-to-image", "safetensors", "pl"], licencja="other", pobrania=8),
               model_hf("c/kokoro-pth", tagi=["text-to-image"], pobrania=7),  # tylko .pth/.bin - jak „bez safetensors” w czacie
               model_hf("d/duzy", {"F16": 20_000_000_000}, tagi=["text-to-image", "safetensors"], pobrania=6)]
    api = AtrapaZadan(modele_, {})
    oceny = {"a/flux-uncensored-gguf": {"nazwa_rodziny": "FLUX.1", "sprawdzone": True, "rozmiar": 9 * GB, "plik": "f.gguf"},
             "b/sdxl-pl": {"nazwa_rodziny": "Stable Diffusion XL", "sprawdzone": True, "rozmiar": 6 * GB, "plik": "x.safetensors"},
             "c/kokoro-pth": {"nieobslugiwany": "brak pliku modelu"},
             "d/duzy": {"nazwa_rodziny": "Qwen-Image", "sprawdzone": False, "rozmiar": 40 * GB, "plik": "q.safetensors"}}
    monkeypatch.setattr(zadania, "ocena_grafiki", lambda api_, m, sprzet, token=False: oceny[m.id])
    s = {"vram": int(3.4 * GB), "ram": 12 * GB}
    ids = lambda **k: [w["id"] for w in zadania.szukaj(api, "grafika", sprzet=s, **k)["wyniki"]]  # noqa: E731
    assert ids() == ["a/flux-uncensored-gguf", "b/sdxl-pl", "d/duzy"]  # bez nieobsługiwanych formatów
    assert "c/kokoro-pth" in ids(pokaz_bez_safetensors=True)
    assert ids(tylko_bez_cenzury=True) == ["a/flux-uncensored-gguf"]
    import modele
    assert {q for q, _ in api.zapytania[-len(modele.SLOWA_BEZ_CENZURY):]} == set(modele.SLOWA_BEZ_CENZURY)  # słowo na zapytanie
    assert ids(tylko_polski=True) == ["b/sdxl-pl"]
    assert ids(pokaz_gguf=False) == ["b/sdxl-pl", "d/duzy"]
    assert ids(tylko_skwantowane=True) == ["a/flux-uncensored-gguf"]
    assert ids(max_parametrow=8) == ["a/flux-uncensored-gguf", "b/sdxl-pl"]  # nieznana liczba parametrów zostaje
    assert ids(rodzina="Stable Diffusion XL") == ["b/sdxl-pl"]
    assert ids(tylko_wolne=True) == ["a/flux-uncensored-gguf", "d/duzy"]
    assert ids(dopasowanie_maks="bez_za_duzych") == ["a/flux-uncensored-gguf", "b/sdxl-pl"]
    assert "Stable Diffusion XL" in zadania.rodziny("grafika") and zadania.rodziny("mowa") == []
