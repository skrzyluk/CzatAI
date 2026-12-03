"""M1b (D89): LoRA do grafiki - rodzina z tagu base_model, wybór pliku, wyszukiwanie, plan, pliki dla sd-server."""
import os
from types import SimpleNamespace

import pytest

import grafika
import lora
from test_grafika import AtrapaSesji, _plik_w_cache, naglowek_safetensors, plan_testowy


@pytest.mark.parametrize("baza, rodzina", [
    ("stabilityai/stable-diffusion-xl-base-1.0", "sdxl"), ("Bakanayatsu/Pony-Diffusion-V6-XL-for-Anime", "sdxl"),
    ("OnomaAIResearch/Illustrious-xl-early-release-v0", "sdxl"), ("runwayml/stable-diffusion-v1-5", "sd1"),
    ("black-forest-labs/FLUX.1-dev", "flux"), ("black-forest-labs/FLUX.1-Kontext-dev", None),
    ("Qwen/Qwen-Image-2.1", "qwen_image_2_1"), ("Qwen/Qwen-Image", "qwen_image"), ("Qwen/Qwen-Image-Edit-2509", None),
    ("Tongyi-MAI/Z-Image-Turbo", "z_image"), ("black-forest-labs/FLUX.2-klein-4B", "flux2_klein_4b"),
    ("Wan-AI/Wan2.2-I2V-A14B", None),
])
def test_rodzina_bazy(baza, rodzina):
    assert lora.rodzina_bazy(baza) == rodzina


def test_rodzina_z_tagow_i_wybor_pliku():
    assert lora.rodzina_lory(["lora", "base_model:adapter:black-forest-labs/FLUX.1-dev", "base_model:black-forest-labs/FLUX.1-dev"]) == "flux"
    assert lora.rodzina_lory(["base_model:runwayml/stable-diffusion-v1-5"]) == "sd1"  # bez „adapter:”
    assert lora.rodzina_lory(["base_model:quantized:x/y"]) is None
    pliki = [("pixel-art-xl-v1.safetensors", 100), ("epoka-5.safetensors", 200)]
    assert lora.domyslny_plik("nerijs/pixel-art-xl", pliki) == "pixel-art-xl-v1.safetensors"
    assert lora.domyslny_plik("a/zbior", pliki) == "epoka-5.safetensors"  # największy
    siblings = [SimpleNamespace(rfilename=n, size=r) for n, r in [("a.safetensors", 10), ("b.ckpt", 10), ("model.safetensors", 7 << 30)]]
    assert lora.pliki(siblings) == [("a.safetensors", 10)]  # bez pickle i bez całych modeli


def model_lory(id_, baza, pobrania=1, instance=None):
    return SimpleNamespace(id=id_, author=id_.split("/")[0], downloads=pobrania, likes=0, tags=["lora", f"base_model:adapter:{baza}"],
                           card_data={"license": "mit", **({"instance_prompt": instance} if instance else {})})


class AtrapaHfLora:
    def __init__(self, modele_, pliki=None, naglowek=None):
        self.modele, self.pliki, self.zapytania = modele_, pliki or {}, []

    def list_models(self, search=None, filter=None, limit=None, **opcje):
        self.zapytania.append((search, tuple(filter or [])))
        return [m for m in self.modele if all(f in m.tags for f in filter or [])][:limit]

    def model_info(self, repo, files_metadata=False, token=False):
        m = next(m for m in self.modele if m.id == repo)
        return SimpleNamespace(sha="abc", tags=m.tags, card_data=m.card_data,
                               siblings=[SimpleNamespace(rfilename=n, size=r) for n, r in self.pliki.get(repo, [])])


def test_szukaj_tylko_zgodne_z_rodzina():
    api = AtrapaHfLora([model_lory("a/pixel-xl", "stabilityai/stable-diffusion-xl-base-1.0", 9, "pixel art"),
                        model_lory("b/flux-styl", "black-forest-labs/FLUX.1-dev", 99),
                        model_lory("c/pony-styl", "x/Pony-Diffusion-V6-XL", 5)])
    w = lora.szukaj(api, "sdxl", zainstalowane_={"c/pony-styl"})
    assert [x["id"] for x in w] == ["a/pixel-xl", "c/pony-styl"] and w[0]["slowa"] == "pixel art" and w[1]["zainstalowana"]
    assert ((None, ("lora", "base_model:adapter:stabilityai/stable-diffusion-xl-base-1.0")) in api.zapytania)


def test_plan_lory():
    api = AtrapaHfLora([model_lory("a/pixel-xl", "stabilityai/stable-diffusion-xl-base-1.0", instance="pixel art"),
                        model_lory("b/model", "stabilityai/stable-diffusion-xl-base-1.0")],
                       {"a/pixel-xl": [("pixel.safetensors", 1000)], "b/model": [("caly.safetensors", 1000)]})
    sesja = AtrapaSesji({"pixel.safetensors": naglowek_safetensors({"lora_unet_input_blocks_4.lora_down.weight": [4, 320]}),
                         "caly.safetensors": naglowek_safetensors({"model.diffusion_model.input_blocks.0.0.weight": [320, 4, 3, 3]})})
    p = lora.plan(api, sesja, "a/pixel-xl", "sdxl")
    assert p["plik"] == "pixel.safetensors" and p["slowa"] == "pixel art" and p["lora"] and p["skladniki"] == []
    with pytest.raises(grafika.BladGrafiki, match="innego rodzaju"):
        lora.plan(api, sesja, "a/pixel-xl", "flux")
    with pytest.raises(grafika.BladGrafiki, match="nie jest plikiem LoRA|To nie jest plik LoRA"):
        lora.plan(api, sesja, "b/model", "sdxl")


def test_katalog_dla_serwera_i_odinstalowanie(tmp_path):
    folder, opisy_lora, opisy_modeli = tmp_path / "grafika", tmp_path / "lora", tmp_path / "modele"
    _plik_w_cache(folder, "a/pixel-xl", "pixel.safetensors")
    opis = {"repo": "a/pixel-xl", "plik": "pixel.safetensors", "rodzina": "sdxl"}
    pole = lora.przygotuj_katalog(tmp_path / "katalog", folder, [{"opis": opis, "sila": 0.75}])
    assert pole == [{"path": "a--pixel-xl.safetensors", "multiplier": 0.75}]
    assert os.path.samefile(tmp_path / "katalog" / "a--pixel-xl.safetensors", folder / "models--a--pixel-xl" / "snapshots" / "abc" / "pixel.safetensors")
    with pytest.raises(grafika.BladGrafiki):
        lora.przygotuj_katalog(tmp_path / "katalog", folder, [{"opis": {**opis, "repo": "x/brak"}, "sila": 1}])
    import modele
    modele.zapisz_metadane(opisy_lora, "a/pixel-xl", opis)
    assert [o["repo"] for o in lora.zainstalowane(folder, opisy_lora)] == ["a/pixel-xl"]
    (tmp_path / "katalog" / "a--pixel-xl.safetensors").unlink()
    lora.odinstaluj(folder, opisy_lora, opisy_modeli, "a/pixel-xl")
    assert lora.zainstalowane(folder, opisy_lora) == [] and not (folder / "models--a--pixel-xl").exists()
    # repozytorium, które jest też modelem graficznym, zostaje (np. Hyper-SD: model i LoRA w jednym repo)
    _plik_w_cache(folder, "b/model", "m.gguf")
    modele.zapisz_metadane(opisy_modeli, "b/model", plan_testowy("b/model", ()) | {"plik": "m.gguf"})
    modele.zapisz_metadane(opisy_lora, "b/model", {**opis, "repo": "b/model"})
    lora.odinstaluj(folder, opisy_lora, opisy_modeli, "b/model")
    assert (folder / "models--b--model").exists()
