"""Etap M1 (D86): rozpoznawanie rodzin modeli graficznych, składniki, plan i instalacja."""
import json
import struct
from types import SimpleNamespace

import pytest

import grafika

GB = 1024**3
SPRZET = {"vram": int(3.4 * GB), "ram": 12 * GB}


def naglowek_safetensors(tensory: dict) -> bytes:
    tresc = json.dumps({n: {"dtype": "F16", "shape": k, "data_offsets": [0, 0]} for n, k in tensory.items()}).encode()
    return struct.pack("<Q", len(tresc)) + tresc


def naglowek_gguf(tensory: dict) -> bytes:
    """Minimalny GGUF v3: bez kluczy, z opisami tensorów (kształt zapisany od najszybszego wymiaru)."""
    dane = b"GGUF" + struct.pack("<IQQ", 3, len(tensory), 0)
    for nazwa, ksztalt in tensory.items():
        n = nazwa.encode()
        dane += struct.pack("<Q", len(n)) + n + struct.pack("<I", len(ksztalt))
        dane += struct.pack(f"<{len(ksztalt)}Q", *reversed(ksztalt)) + struct.pack("<IQ", 0, 0)
    return dane


SD1 = {"model.diffusion_model.input_blocks.0.0.weight": [320, 4, 3, 3],
       "cond_stage_model.transformer.text_model.embeddings.token_embedding.weight": [49408, 768],
       "first_stage_model.decoder.conv_in.weight": [512, 4, 3, 3]}
FLUX = {"double_blocks.0.img_attn.qkv.weight": [9216, 3072], "single_blocks.0.linear1.weight": [21504, 3072],
        "img_in.weight": [3072, 64], "txt_in.weight": [3072, 4096]}


def test_odczyt_naglowkow_safetensors_i_gguf():
    assert grafika.tensory_safetensors(naglowek_safetensors(SD1)) == SD1
    assert grafika.tensory_gguf(naglowek_gguf(FLUX), 10 * GB) == FLUX  # kształty jak w safetensors
    with pytest.raises(grafika.BladGrafiki):
        grafika.tensory_safetensors(struct.pack("<Q", 100 << 20))


@pytest.mark.parametrize("tensory, nazwa, rodzina", [
    (SD1, "x/model", "sd1"),
    ({**SD1, "cond_stage_model.transformer.text_model.embeddings.token_embedding.weight": [49408, 1024]}, "x/m", "sd2"),
    ({**SD1, "conditioner.embedders.1.model.ln_final.weight": [1280]}, "x/m", "sdxl"),
    ({**SD1, "model.diffusion_model.input_blocks.0.0.weight": [320, 9, 3, 3]}, "x/inpaint", None),  # inpainting - bez obrazu nie
    (FLUX, "x/flux", "flux"),
    ({**FLUX, "img_in.weight": [3072, 384]}, "x/flux-fill", None),  # FLUX Fill potrzebuje maski
    ({**FLUX, "distilled_guidance_layer.in_proj.weight": [5120, 64]}, "x/chroma", "chroma"),
    ({**FLUX, "txt_in.weight": [3072, 3584]}, "x/longcat", "longcat"),
    ({**FLUX, "double_stream_modulation_img.lin.weight": [1, 1], "txt_in.weight": [3072, 7680]}, "x/klein", "flux2_klein_4b"),
    ({**FLUX, "double_stream_modulation_img.lin.weight": [1, 1], "txt_in.weight": [4096, 12288]}, "x/klein", "flux2_klein_9b"),
    ({"cap_embedder.0.weight": [3840], "layers.0.attention.qkv.weight": [1, 1]}, "x/z-image", "z_image"),
    ({"transformer_blocks.0.img_mod.1.weight": [1, 1], "img_in.weight": [3072, 64]}, "x/qwen", "qwen_image"),
    ({"transformer_blocks.0.img_mod.1.weight": [1, 1], "img_in.weight": [3072, 128]}, "x/mage", "mage_flow"),
    ({"model.diffusion_model.joint_blocks.0.x_block.attn.qkv.weight": [1, 1]}, "x/sd3", "sd3"),
    ({"lora_unet_down.weight": [4, 320]}, "x/lora", None),
])
def test_rozpoznanie_rodziny(tensory, nazwa, rodzina):
    wynik = grafika.rozpoznaj(tensory, nazwa)
    assert (wynik and wynik["id"]) == rodzina


def test_warianty_i_skladniki_w_pliku():
    flux = grafika.rozpoznaj(FLUX, "a/flux1-schnell")
    u, sk = grafika.ustawienia_i_skladniki(flux, FLUX, "a/flux1-schnell")
    assert u["kroki"] == 4 and [s["flaga"] for s in sk] == ["--clip_l", "--t5xxl", "--vae"]
    u, _ = grafika.ustawienia_i_skladniki(flux, {**FLUX, "guidance_in.in_layer.weight": [1, 1]}, "a/flux1-dev")
    assert u["kroki"] == 20  # FLUX dev: więcej kroków
    w_jednym = {**{f"model.diffusion_model.{n}": k for n, k in FLUX.items()}, "text_encoders.clip_l.x": [1],
                "text_encoders.t5xxl.x": [1], "vae.decoder.conv_in.weight": [1]}
    _, sk = grafika.ustawienia_i_skladniki(flux, w_jednym, "comfy/flux1-dev-fp8")
    assert sk == [] and grafika.flaga_pliku(flux, w_jednym) == "-m"  # wszystko w jednym pliku
    sdxl = grafika.rozpoznaj({**SD1, "conditioner.embedders.1.x": [1]}, "a/sdxl-turbo")
    assert grafika.ustawienia_i_skladniki(sdxl, {}, "stabilityai/sdxl-turbo")[0] == {"kroki": 4, "cfg": 1.0, "sampler": "euler_a", "rozmiar": 512}


def test_katalog_spojny():
    k = grafika.katalog()
    uzyte = {s if isinstance(s, str) else s["id"] for r in k["rodziny"]
             for s in r["skladniki"] + [x for w in r.get("warianty", []) for x in w.get("skladniki", [])]}
    assert uzyte <= set(k["skladniki"]) and len({r["id"] for r in k["rodziny"]}) == len(k["rodziny"])


def test_wybor_pliku_glownego():
    pliki = [("vae/diffusion_pytorch_model.safetensors", GB), ("text_encoders/t5.safetensors", 5 * GB),
             ("model-Q4_K_M.gguf", 3 * GB), ("model-Q8_0.gguf", 6 * GB), ("model-F16.gguf", 12 * GB),
             ("transformer/diffusion_pytorch_model-00001-of-00002.safetensors", 5 * GB), ("loras/styl.safetensors", GB),
             ("model-edit-Q4_K_M.gguf", 3 * GB), ("ae.safetensors", GB // 3), ("embedding.pt", GB)]
    lista = grafika.kandydaci(pliki)
    assert [n for n, _ in lista] == ["model-Q4_K_M.gguf", "model-edit-Q4_K_M.gguf", "model-Q8_0.gguf", "model-F16.gguf"]
    assert grafika.kolejnosc(lista, 8 * GB)[0] == "model-Q4_K_M.gguf" and grafika.kolejnosc(lista)[-1] == "model-edit-Q4_K_M.gguf"
    st = grafika.kandydaci([("m_fp32.safetensors", 13 * GB), ("m_fp16.safetensors", 6 * GB), ("m_mini.safetensors", GB)])
    assert grafika.domyslny_plik(st) == "m_fp16.safetensors"  # najmniejszy z dużych: fp16, bez małego dodatku


def test_ocena_dopasowania():
    assert grafika.ocena(2 * GB, SPRZET) == "ok"
    assert grafika.ocena(9 * GB, SPRZET) == "czesciowo"  # sd.cpp trzyma część wag w RAM (pomiar: FLUX 9,3 GB)
    assert grafika.ocena(20 * GB, SPRZET) == "za_duzy"
    assert grafika.ocena(None, SPRZET) == "nieznane"


class AtrapaSesji:
    def __init__(self, pliki: dict):
        self.pliki = pliki

    def get(self, adres, headers, timeout):
        od, do = map(int, headers["Range"].split("=")[1].split("-"))
        tresc = self.pliki[adres.split("/resolve/")[1].split("/", 1)[1]][od:do + 1]
        return SimpleNamespace(content=tresc, raise_for_status=lambda: None)


class AtrapaApi:
    def __init__(self, pliki: dict):
        self.pliki = pliki

    def model_info(self, repo, files_metadata=False, token=False):
        return SimpleNamespace(sha="abc", siblings=[SimpleNamespace(rfilename=n, size=r) for n, r in self.pliki.items()])

    def get_paths_info(self, repo, sciezki, token=False):
        return [SimpleNamespace(size=GB)]


def test_plan_z_naglowka_i_skladnikow():
    naglowek = naglowek_gguf(FLUX)
    api = AtrapaApi({"flux1-schnell-Q4_0.gguf": 6 * GB, "flux1-schnell-Q8_0.gguf": 12 * GB, "README.md": 1})
    plan = grafika.plan(api, AtrapaSesji({"flux1-schnell-Q4_0.gguf": naglowek}), "a/FLUX.1-schnell-gguf", SPRZET)
    assert plan["rodzina"] == "flux" and plan["plik"] == "flux1-schnell-Q4_0.gguf" and plan["flaga"] == "--diffusion-model"
    assert plan["rozmiar_calkowity"] == 9 * GB and plan["dopasowanie"] == "czesciowo" and plan["sprawdzone"]
    bez_modelu = AtrapaApi({"text_encoders/qwen.safetensors": 8 * GB})
    with pytest.raises(grafika.BladGrafiki, match="diffusers"):
        grafika.plan(bez_modelu, None, "a/b", SPRZET)


def _plik_w_cache(folder, repo, plik):
    p = folder / f"models--{repo.replace('/', '--')}" / "snapshots" / "abc" / plik
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"x")


class AtrapaMenedzera:
    def __init__(self, folder):
        self.folder, self.aktywne, self.pobrane = folder, None, []

    def start(self, repo, token=None, glos=None, civitai_=False, rewizja=None):
        _plik_w_cache(self.folder, repo, glos["wzorce"][0])
        self.pobrane.append((repo, glos["wzorce"][0]))
        self.wywolania = [*getattr(self, "wywolania", []), (repo, token, civitai_, rewizja)]  # D93: tryb Civitai

    def stan(self):
        return {"stan": "zakonczone"}

    def anuluj(self):
        pass


class AtrapaSilnikaGrafiki:
    def __init__(self, zainstalowany):
        self.zainstalowany, self.instalacje = zainstalowany, 0

    def stan(self):
        return {"zainstalowany": self.zainstalowany, "trwa": False, "blad": None}

    def zainstaluj(self):
        self.instalacje += 1
        self.zainstalowany = True


def plan_testowy(repo="a/flux", skladniki=(("s/enc", "t5.gguf"), ("s/vae", "ae.safetensors"))):
    return {"repo": repo, "rewizja": "abc", "plik": "m.gguf", "rozmiar": GB, "rodzina": "flux", "nazwa_rodziny": "FLUX.1",
            "sprawdzone": True, "flaga": "--diffusion-model", "opcje": [], "ustawienia": {"kroki": 4},
            "skladniki": [{"id": p, "repo": r, "plik": p, "flaga": "--vae", "opis": p, "rozmiar": GB} for r, p in skladniki],
            "rozmiar_calkowity": 3 * GB}


def test_instalacja_krok_po_kroku_i_odinstalowanie(tmp_path):
    folder, opisy = tmp_path / "grafika", tmp_path / "opisy"
    _plik_w_cache(folder, "s/vae", "ae.safetensors")  # wspólny składnik już jest
    menedzer, silnik = AtrapaMenedzera(folder), AtrapaSilnikaGrafiki(False)
    inst = grafika.Instalacja(menedzer, silnik, folder, opisy)
    inst.start(plan_testowy())
    while inst.stan()["trwa"]:
        pass
    assert inst.stan()["krokow"] == 3 and silnik.instalacje == 1  # silnik + model + enkoder; VAE pominięty
    assert menedzer.pobrane == [("a/flux", "m.gguf"), ("s/enc", "t5.gguf")]
    inst.start(plan_testowy("b/sdxl", (("s/vae", "ae.safetensors"),)))
    while inst.stan()["trwa"]:
        pass
    assert silnik.instalacje == 1 and [o["repo"] for o in grafika.zainstalowane(folder, opisy)] == ["a/flux", "b/sdxl"]
    grafika.odinstaluj(folder, opisy, "a/flux")
    assert not (folder / "models--a--flux").exists() and not (folder / "models--s--enc").exists()
    assert (folder / "models--s--vae").exists()  # VAE nadal potrzebny modelowi b/sdxl
    assert [o["repo"] for o in grafika.zainstalowane(folder, opisy)] == ["b/sdxl"]
