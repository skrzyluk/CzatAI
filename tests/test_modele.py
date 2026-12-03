"""Testy modułu modele: lista zainstalowanych, plakietki, wyszukiwanie (z atrapą HF), odinstalowanie."""
import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

import modele

GB = 1024**3
# budżet z profilu sprzętu (sprzet.budzet): 4 GB VRAM - 0,3 GB rezerwy, RAM po odjęciu rezerwy
SPRZET = {"vram": int(3.7 * GB), "ram": 8 * GB}


def zrob_model(folder, repo_id, commit="abc123", safetensors=True, config=True, pliki_wag=None):
    repo = modele.folder_repo(folder, repo_id)
    snapshot = repo / "snapshots" / commit
    snapshot.mkdir(parents=True)
    (repo / "refs").mkdir()
    (repo / "refs" / "main").write_text(commit)
    if config:
        (snapshot / "config.json").write_text("{}")
    if pliki_wag:
        (snapshot / "model.safetensors.index.json").write_text(
            json.dumps({"weight_map": {f"w{i}": p for i, p in enumerate(pliki_wag)}}))
    elif safetensors:
        (snapshot / "model.safetensors").write_bytes(b"x" * 1000)
    return snapshot


# --- lista zainstalowanych ---

def test_repo_id_z_folderu():
    assert modele.repo_id_z_folderu("models--Qwen--Qwen2.5-0.5B-Instruct") == "Qwen/Qwen2.5-0.5B-Instruct"
    assert modele.repo_id_z_folderu("models--huihui-ai--Model--v2") == "huihui-ai/Model--v2"


def test_lista_lokalnych(tmp_path):
    snapshot = zrob_model(tmp_path, "Qwen/Qwen2.5-0.5B-Instruct")
    zrob_model(tmp_path, "autor/bez-safetensors", safetensors=False)
    zrob_model(tmp_path, "autor/bez-configu", config=False)
    lista = modele.lista_lokalnych(tmp_path)
    assert [m["id"] for m in lista] == ["Qwen/Qwen2.5-0.5B-Instruct"]
    assert lista[0]["sciezka"] == str(snapshot)
    assert lista[0]["rozmiar"] >= 1000
    assert lista[0]["kompletny"] is True


def test_lista_pomija_instalowany(tmp_path):
    zrob_model(tmp_path, "autor/model")
    assert modele.lista_lokalnych(tmp_path, pomin={"autor/model"}) == []


def test_lista_brak_folderu(tmp_path):
    assert modele.lista_lokalnych(tmp_path / "nie-ma") == []


def test_niekompletna_instalacja(tmp_path):
    snapshot = zrob_model(tmp_path, "autor/duzy", pliki_wag=["model-1.safetensors", "model-2.safetensors"])
    (snapshot / "model-1.safetensors").write_bytes(b"x")
    assert modele.brakujace_pliki(snapshot) == ["model-2.safetensors"]
    lista = modele.lista_lokalnych(tmp_path)
    assert lista[0]["kompletny"] is False and lista[0]["brakuje"] == ["model-2.safetensors"]
    assert modele.znajdz(tmp_path, "autor/duzy") is None  # niepełnego nie da się załadować
    assert modele.znajdz(tmp_path, "autor/duzy", tylko_kompletne=False) == snapshot


def test_lista_z_metadanymi(tmp_path):
    zrob_model(tmp_path / "m", "autor/model")
    modele.zapisz_metadane(tmp_path / "meta", "autor/model", {
        "karta": {"license": "llama3.2"}, "tagi": ["abliterated"], "typy_wag": {"BF16": 1234},
        "zainstalowano": "2026-10-20T10:00:00", "zgoda_na_kod": False})
    m = modele.lista_lokalnych(tmp_path / "m", tmp_path / "meta")[0]
    assert m["licencja"] == {"id": "llama3.2", "nazwa": "Llama 3.2", "wolna": False}
    assert m["bez_cenzury"] and m["parametry"] == 1234 and m["zainstalowano"] == "2026-10-20T10:00:00"


def test_licencja_z_readme_bez_metadanych(tmp_path):
    snapshot = zrob_model(tmp_path, "autor/model")
    (snapshot / "README.md").write_text("---\nlanguage: pl\nlicense: apache-2.0\n---\n# Model\n")
    assert modele.lista_lokalnych(tmp_path)[0]["licencja"]["wolna"] is True


def test_snapshot_bez_refs_main(tmp_path):
    snapshot = zrob_model(tmp_path, "autor/model")
    (modele.folder_repo(tmp_path, "autor/model") / "refs" / "main").unlink()
    assert modele.sciezka_snapshotu(modele.folder_repo(tmp_path, "autor/model")) == snapshot


def test_znajdz(tmp_path):
    snapshot = zrob_model(tmp_path, "autor/model")
    assert modele.znajdz(tmp_path, "autor/model") == snapshot
    assert modele.znajdz(tmp_path, "autor/inny") is None


# --- plakietki i oceny ---

def test_ocena_licencji():
    assert modele.ocena_licencji("apache-2.0") == {"id": "apache-2.0", "nazwa": "Apache 2.0", "wolna": True}
    assert modele.ocena_licencji("gemma")["wolna"] is False
    assert modele.ocena_licencji("gpl-3.0")["wolna"] is True
    assert modele.ocena_licencji(None)["wolna"] is None
    assert modele.ocena_licencji(["mit"])["wolna"] is True


def test_bez_cenzury():
    assert modele.bez_cenzury("huihui-ai/Qwen3-4B-abliterated", [])
    assert modele.bez_cenzury("autor/model", ["uncensored"])
    assert modele.bez_cenzury("autor/Qwen3-4B-Heretic", None)
    assert not modele.bez_cenzury("Qwen/Qwen2.5-0.5B-Instruct", ["text-generation"])


def test_polski():
    assert modele.polski("autor/model", ["text-generation", "pl"])        # tag języka
    assert modele.polski("autor/model", [], ["en", "pl"])                 # język w karcie modelu
    assert modele.polski("autor/model", [], "pl")
    assert modele.polski("MassivDash/Bielik-4.5B-v3-heretic", [])          # rodzina Bielik
    assert modele.polski("CYFRAGOVPL/PLLuM-4B-instruct-2512", None)        # rodzina PLLuM
    assert not modele.polski("Qwen/Qwen3-4B", ["en", "zh"], ["en"])
    assert not modele.polski("autor/maple-model", ["pla"])                 # nie myli z innymi tagami


def test_wymaga_kodu():
    assert modele.wymaga_kodu({"auto_map": {"AutoModel": "x.Y"}}, [])
    assert modele.wymaga_kodu({}, ["custom_code"])
    assert not modele.wymaga_kodu({}, [])


def test_pochodzenie():
    tagi = ["base_model:Qwen/Qwen3-4B", "base_model:finetune:Qwen/Qwen3-4B", "license:apache-2.0"]
    assert modele.pochodzenie(tagi) == [{"repo": "Qwen/Qwen3-4B", "relacja": "dostrojenie"}]
    assert modele.pochodzenie([], "autor/baza") == [{"repo": "autor/baza", "relacja": "pochodna"}]


def test_pobierany():
    assert modele.pobierany("model-00001-of-00002.safetensors")
    assert modele.pobierany("chat_template.jinja")  # szablon czatu nowszych modeli (np. Qwen3)
    assert modele.pobierany("merges.txt") and modele.pobierany("LICENSE")
    assert not modele.pobierany("pytorch_model.bin")
    assert not modele.pobierany("model.gguf")
    assert not modele.pobierany("onnx/model.json")  # podfoldery pomijamy
    assert not modele.pobierany("modeling_x.py") and modele.pobierany("modeling_x.py", z_kodem=True)


def test_bez_naglowka_yaml():
    assert modele.bez_naglowka_yaml("---\nlicense: mit\n---\n# Tytuł\nTreść") == "# Tytuł\nTreść"
    assert modele.bez_naglowka_yaml("# Bez nagłówka") == "# Bez nagłówka"


# --- wyszukiwanie z atrapą HfApi ---

def model_hf(id_, typy=None, licencja="apache-2.0", tagi=(), gated=False, pobrania=100, config=None):
    return SimpleNamespace(
        id=id_, author=id_.split("/")[0], tags=list(tagi), card_data={"license": licencja},
        config=config or {"model_type": "qwen2", "tokenizer_config": {"chat_template": "{{ x }}"}}, gated=gated, downloads=pobrania, likes=1,
        safetensors=SimpleNamespace(parameters=typy) if typy else None,
        last_modified=datetime(2026, 1, 1, tzinfo=timezone.utc), created_at=datetime(2025, 1, 1, tzinfo=timezone.utc),
    )


class AtrapaHf:
    def __init__(self, modele_):
        self.modele = modele_
        self.zapytania = []

    def list_models(self, search=None, limit=None, **opcje):
        self.zapytania.append((search, opcje))
        slowa = (search or "").lower().split()
        tagi = [t for t in (opcje.get("filter") or []) if t != "safetensors"]  # np. tag języka „pl”
        wynik = [m for m in self.modele
                 if all(s in m.id.lower() for s in slowa) and all(t in m.tags for t in tagi)]
        klucz = {"downloads": "downloads", "likes": "likes", "created_at": "created_at"}.get(opcje.get("sort"))
        if klucz:  # jak prawdziwe HF: najpierw sortowanie, potem limit
            wynik.sort(key=lambda m: getattr(m, klucz), reverse=True)
        return wynik[:limit] if limit else wynik


def test_szukaj_bez_cenzury_laczy_zapytania_i_filtruje():
    api = AtrapaHf([
        model_hf("a/Qwen-1B-abliterated", {"BF16": 1_000_000_000}, pobrania=50),
        model_hf("b/Llama-3B-uncensored", {"BF16": 3_000_000_000}, licencja="llama3.2", pobrania=90),
        model_hf("c/Qwen-1B-Instruct", {"BF16": 1_000_000_000}),
        model_hf("d/Qwen-abliterated-GGUF", None, tagi=["gguf"]),
        model_hf("e/Qwen-abliterated-mlx", {"U32": 10**8, "BF16": 10**6}, tagi=["mlx"]),
    ])
    wyniki = modele.szukaj(api, "", sprzet=SPRZET)["wyniki"]
    # D39: GGUF obsługiwany (llama.cpp) - osobne zapytania z filtrem „gguf”
    assert [w["id"] for w in wyniki] == ["d/Qwen-abliterated-GGUF", "b/Llama-3B-uncensored", "a/Qwen-1B-abliterated"]
    assert len(api.zapytania) == 2 * len(modele.SLOWA_BEZ_CENZURY)
    assert {tuple(o["filter"]) for _, o in api.zapytania} == {("safetensors",), ("gguf",)}
    bez_gguf = modele.szukaj(api, "", sprzet=SPRZET, pokaz_gguf=False)["wyniki"]
    assert [w["id"] for w in bez_gguf] == ["b/Llama-3B-uncensored", "a/Qwen-1B-abliterated"]  # wg pobrań
    skwantowane = modele.szukaj(api, "", sprzet=SPRZET, tylko_skwantowane=True, pokaz_bez_safetensors=True)["wyniki"]
    assert {w["id"] for w in skwantowane} == {"d/Qwen-abliterated-GGUF", "e/Qwen-abliterated-mlx"}
    opcje = api.zapytania[0][1]
    assert opcje["gated"] is False and opcje["filter"] == ["safetensors"] and opcje["num_parameters"] == "max:8B"
    assert opcje["token"] is False


def test_szukaj_fraza_wolne_licencje_i_plakietki():
    api = AtrapaHf([
        model_hf("a/Qwen-1B-abliterated", {"BF16": 1_000_000_000}),
        model_hf("b/Qwen-3B-abliterated", {"BF16": 3_000_000_000}, licencja="other"),
        model_hf("c/Qwen-14B-abliterated", {"BF16": 14_000_000_000}),
    ])
    wyniki = modele.szukaj(api, "qwen", tylko_wolne=True, max_parametrow=None, sprzet=SPRZET)["wyniki"]
    assert {w["id"] for w in wyniki} == {"a/Qwen-1B-abliterated", "c/Qwen-14B-abliterated"}
    assert api.zapytania[0][0] == "qwen abliterated"
    assert "num_parameters" not in api.zapytania[0][1]
    ocena = {w["id"]: w["dopasowanie"] for w in wyniki}
    # 14 B: w 4-bit nie zmieści się na karcie (a 4-bit nie przenosi warstw do RAM), w bf16 potrzebowałby ok. 24 GB RAM
    assert ocena == {"a/Qwen-1B-abliterated": "ok", "c/Qwen-14B-abliterated": "za_duzy"}


def test_szukaj_tylko_polski():
    api = AtrapaHf([
        model_hf("a/Bielik-4.5B-heretic", {"BF16": 4_000_000_000}),
        model_hf("b/Model-PL-abliterated", {"BF16": 1_000_000_000}, tagi=["pl"]),
        model_hf("c/Qwen-1B-abliterated", {"BF16": 1_000_000_000}),
    ])
    wszystkie = modele.szukaj(api, "", sprzet=SPRZET)["wyniki"]
    assert {w["id"]: w["polski"] for w in wszystkie} == {
        "a/Bielik-4.5B-heretic": True, "b/Model-PL-abliterated": True, "c/Qwen-1B-abliterated": False}
    przed = len(api.zapytania)
    polskie = modele.szukaj(api, "", sprzet=SPRZET, tylko_polski=True)["wyniki"]
    assert {w["id"] for w in polskie} == {"a/Bielik-4.5B-heretic", "b/Model-PL-abliterated"}
    zapytania = {(q, tuple(o["filter"])) for q, o in api.zapytania[przed:]}
    assert ("abliterated", ("safetensors", "pl")) in zapytania   # wprost o tag języka
    assert ("bielik heretic", ("safetensors",)) in zapytania       # i o polskie rodziny


def test_szukaj_polski_bez_filtra_cenzury():
    api = AtrapaHf([model_hf("a/Bielik-4.5B-Instruct", {"BF16": 4_000_000_000}),
                    model_hf("c/Qwen-1B", {"BF16": 1_000_000_000})])
    wyniki = modele.szukaj(api, "", tylko_bez_cenzury=False, tylko_polski=True, sprzet=SPRZET)["wyniki"]
    assert [w["id"] for w in wyniki] == ["a/Bielik-4.5B-Instruct"]


def test_szukaj_bez_filtra_cenzury_i_z_gguf():
    api = AtrapaHf([model_hf("c/Qwen-1B-Instruct", {"BF16": 10**9}), model_hf("d/Qwen-GGUF", None, tagi=["gguf"])])
    wyniki = modele.szukaj(api, "qwen", tylko_bez_cenzury=False, pokaz_bez_safetensors=True, pokaz_gated=True)["wyniki"]
    assert {w["id"]: w["safetensors"] for w in wyniki} == {"c/Qwen-1B-Instruct": True, "d/Qwen-GGUF": True}  # D39
    assert {w["id"]: w["format"] for w in wyniki} == {"c/Qwen-1B-Instruct": "safetensors", "d/Qwen-GGUF": "gguf"}
    assert "gated" not in api.zapytania[0][1] and api.zapytania[0][1]["filter"] is None


# --- odinstalowanie i sprzątanie ---

def test_usun(tmp_path):
    # ten sam commit w dwóch repo (np. kopia modelu) - usunięcie jednego nie może ruszyć drugiego
    zrob_model(tmp_path / "m", "autor/model", commit="wspolny")
    zrob_model(tmp_path / "m", "autor/inny", commit="wspolny")
    modele.zapisz_metadane(tmp_path / "meta", "autor/model", {"id": "autor/model"})
    modele.usun(tmp_path / "m", tmp_path / "meta", "autor/model")
    assert not modele.folder_repo(tmp_path / "m", "autor/model").exists()
    assert modele.folder_repo(tmp_path / "m", "autor/inny").exists()
    assert not modele.plik_metadanych(tmp_path / "meta", "autor/model").exists()


def test_usun_nieistniejacy(tmp_path):
    with pytest.raises(modele.BladModeli):
        modele.usun(tmp_path, tmp_path, "autor/nie-ma")


def test_sprzataj_niepelne(tmp_path):
    blobs = tmp_path / "models--a--b" / "blobs"
    blobs.mkdir(parents=True)
    (blobs / "abc.1234.incomplete").write_bytes(b"x" * 100)
    (blobs / "gotowy").write_bytes(b"y")
    assert modele.sprzataj_niepelne(tmp_path) == 100
    assert [p.name for p in blobs.iterdir()] == ["gotowy"]


# --- rodziny, modele bazowe, formaty, filtry, stronicowanie ---

def test_rodzina():
    assert modele.rodzina("MassivDash/Bielik-4.5B-v3-heretic", {"model_type": "mistral"}) == "Bielik"
    assert modele.rodzina("huihui-ai/Huihui-Qwen3-4B-abliterated", {"model_type": "qwen3"}) == "Qwen"
    assert modele.rodzina("autor/cos", {"model_type": "gemma3_text"}) == "Gemma"
    assert modele.rodzina("autor/Phi-4-mini-abliterated", {}) == "Phi"      # bez configu: po nazwie
    assert modele.rodzina("autor/zagadka", {"model_type": "nowy"}) is None


def test_czatowy():
    sz = {"tokenizer_config": {"chat_template": "{{ x }}"}}
    assert not modele.czatowy("Qwen/Qwen3-4B-Base", ["conversational"], sz)  # nazwa ma pierwszeństwo
    assert modele.czatowy("autor/Model-Instruct", [], {})
    assert modele.czatowy("google/gemma-3-4b-it", [], {})
    assert modele.czatowy("autor/Model-abliterated", [], sz)                 # szablon czatu
    assert modele.czatowy("autor/Model-abliterated", ["conversational"], {})
    assert not modele.czatowy("autor/Model-7B", [], {})


def test_nieobslugiwany():
    assert modele.nieobslugiwany(["peft"], {}, True).startswith("adapter LoRA")
    assert modele.nieobslugiwany([], {"peft": {}}, True).startswith("adapter LoRA")
    assert modele.nieobslugiwany(["gguf"], {}, False) is None  # D39: silnik llama.cpp
    assert modele.nieobslugiwany(["mlx"], {}, True).startswith("format MLX")
    assert modele.nieobslugiwany([], {}, False) == "brak plików safetensors"
    assert modele.nieobslugiwany(["safetensors"], {}, True) is None
    kwant = lambda metoda: modele.nieobslugiwany([], {"quantization_config": {"quant_method": metoda}}, True)
    assert kwant("bitsandbytes") is None
    assert "Windows" in kwant("gptq") and "RTX 50xx" in kwant("nvfp4")
    assert kwant("hqq") == "kwantyzacja hqq (CzatAI jej nie obsługuje)"


def test_szukaj_ukrywa_bazowe_i_adaptery():
    api = AtrapaHf([
        model_hf("a/Qwen-1B-abliterated", {"BF16": 10**9}),
        model_hf("b/Qwen-1B-Base-abliterated", {"BF16": 10**9}),
        model_hf("c/Qwen-LoRA-abliterated", {"BF16": 10**9}, tagi=["peft"]),
    ])
    assert [w["id"] for w in modele.szukaj(api, "")["wyniki"]] == ["a/Qwen-1B-abliterated"]
    z_bazowymi = modele.szukaj(api, "", ukryj_bazowe=False)["wyniki"]
    assert {w["id"] for w in z_bazowymi} == {"a/Qwen-1B-abliterated", "b/Qwen-1B-Base-abliterated"}


def test_szukaj_pomija_modele_innych_zadan():
    """GGUF bez pipeline_tag (D39): model obrazów i rozpoznawania mowy z szablonem czatu nie trafia do wyników czatu."""
    api = AtrapaHf([
        model_hf("a/Qwen-4B-abliterated-GGUF", None, tagi=["gguf", "conversational"]),
        model_hf("b/Qwen-Image-abliterated-GGUF", None, tagi=["gguf", "text-to-image", "conversational"]),
        model_hf("c/Qwen3-ASR-abliterated-gguf", None, tagi=["gguf", "automatic-speech-recognition"]),
        model_hf("d/Qwen-Image-Text-Encoder-abliterated-GGUF", None, tagi=["gguf", "text-encoder", "conversational"]),
    ])
    assert [w["id"] for w in modele.szukaj(api, "", ukryj_bazowe=False)["wyniki"]] == ["a/Qwen-4B-abliterated-GGUF"]


def test_szukaj_ukrywa_puste_modele_testowe():
    """trl-internal-testing/tiny-Qwen3ForCausalLM (kilka mln parametrów) - nie model do rozmowy; SmolLM2-135M zostaje."""
    api = AtrapaHf([
        model_hf("trl-internal-testing/tiny-Qwen3ForCausalLM", {"BF16": 4_000_000}, pobrania=900),
        model_hf("HuggingFaceTB/SmolLM2-135M-Instruct", {"BF16": 135_000_000}, pobrania=50),
        model_hf("x/Qwen-GGUF", None, tagi=["gguf"]),  # parametry nieznane - zostaje
    ])
    wyniki = modele.szukaj(api, "", tylko_bez_cenzury=False)["wyniki"]
    assert [w["id"] for w in wyniki] == ["x/Qwen-GGUF", "HuggingFaceTB/SmolLM2-135M-Instruct"]


def test_szukaj_bazowy_rozpoznany_po_rodzenstwie_instruct():
    """Qwen2.5-0.5B ma szablon czatu jak wersja Instruct; bazowy jest, bo obok jest dokładnie „…-Instruct”."""
    api = AtrapaHf([
        model_hf("Qwen/Qwen2.5-0.5B", {"BF16": 5 * 10**8}),
        model_hf("Qwen/Qwen2.5-0.5B-Instruct", {"BF16": 5 * 10**8}),
        model_hf("Qwen/Qwen3-4B", {"BF16": 4 * 10**9}),
        model_hf("Qwen/Qwen3-4B-Instruct-2507", {"BF16": 4 * 10**9}),
        model_hf("a/Foo-GGUF", None, tagi=["gguf"]),
        model_hf("a/Foo-it-GGUF", None, tagi=["gguf"]),
    ])
    ids = {w["id"] for w in modele.szukaj(api, "", tylko_bez_cenzury=False)["wyniki"]}
    assert ids == {"Qwen/Qwen2.5-0.5B-Instruct", "Qwen/Qwen3-4B", "Qwen/Qwen3-4B-Instruct-2507", "a/Foo-it-GGUF"}
    z_bazowymi = modele.szukaj(api, "", tylko_bez_cenzury=False, ukryj_bazowe=False)["wyniki"]
    assert {w["id"]: w["czatowy"] for w in z_bazowymi}["Qwen/Qwen2.5-0.5B"] is False  # plakietka „bazowy”


def test_szukaj_dopasowanie_i_rodzina():
    gemma = {"model_type": "gemma3", "tokenizer_config": {"chat_template": "x"}}
    api = AtrapaHf([
        model_hf("a/Qwen-1B-abliterated", {"BF16": 1_000_000_000}),
        model_hf("b/Qwen-7B-abliterated", {"BF16": 7_000_000_000}),
        model_hf("c/Qwen-30B-abliterated", {"BF16": 30_000_000_000}),
        model_hf("d/gemma-qwen-mix-abliterated", {"BF16": 1_000_000_000}, config=gemma),
    ])

    def ids(**opcje):
        return {w["id"] for w in modele.szukaj(api, "", max_parametrow=None, sprzet=SPRZET, **opcje)["wyniki"]}

    assert ids(dopasowanie_maks="vram") == {"a/Qwen-1B-abliterated", "d/gemma-qwen-mix-abliterated"}
    assert "c/Qwen-30B-abliterated" not in ids(dopasowanie_maks="bez_za_duzych")
    assert ids(rodzina_modelu="Gemma") == {"d/gemma-qwen-mix-abliterated"}
    assert api.zapytania[-1][0] == "gemma unfiltered"  # słowo rodziny trafia do zapytania


def test_szukaj_min_kontekst():
    api = AtrapaHf([model_hf("a/Krotki-abliterated", {"BF16": 10**9}), model_hf("b/Dlugi-abliterated", {"BF16": 10**9})])
    konteksty = {"a/Krotki-abliterated": 4096, "b/Dlugi-abliterated": 131072}
    wynik = modele.szukaj(api, "", min_kontekst=32768, kontekst_modelu=konteksty.get)["wyniki"]
    assert [(w["id"], w["kontekst"]) for w in wynik] == [("b/Dlugi-abliterated", 131072)]


def test_szukaj_stronicowanie_i_najnowsze():
    api = AtrapaHf([model_hf(f"a/Model{i:02d}-abliterated", {"BF16": 10**9}, pobrania=i) for i in range(50)])
    for i, m in enumerate(api.modele):
        m.created_at = datetime(2026, 1, 1 + i % 28, tzinfo=timezone.utc)
    pierwsza = modele.szukaj(api, "", limit=10)
    assert len(pierwsza["wyniki"]) == 10 and pierwsza["wiecej"] is True
    assert pierwsza["wyniki"][0]["id"] == "a/Model49-abliterated"   # wg pobrań
    calosc = modele.szukaj(api, "", limit=60)
    assert len(calosc["wyniki"]) == 50 and calosc["wiecej"] is False
    najnowsze = modele.szukaj(api, "", sort="najnowsze", limit=5)
    assert api.zapytania[-1][1]["sort"] == "created_at"
    daty = [w["utworzono"] for w in najnowsze["wyniki"]]
    assert daty == sorted(daty, reverse=True)


def test_skan_hf():
    czysty = SimpleNamespace(security_repo_status={"scansDone": True, "filesWithIssues": []})
    assert modele.skan_hf(czysty) == {"wykonany": True, "problemy": []}
    grozny = SimpleNamespace(security_repo_status={"scansDone": True, "filesWithIssues": [
        {"path": "pytorch_model.bin", "level": "unsafe"}, {"path": "model.safetensors", "level": "suspicious"}]})
    problemy = modele.skan_hf(grozny)["problemy"]
    assert [(p["plik"], p["pobierany"]) for p in problemy] == [("pytorch_model.bin", False), ("model.safetensors", True)]
    assert modele.skan_hf(SimpleNamespace()) == {"wykonany": False, "problemy": []}


# --- ikona modelu (logo twórcy modelu bazowego) ---

PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 20


def test_rozszerzenie_obrazu():
    assert modele.rozszerzenie_obrazu(PNG) == ".png"
    assert modele.rozszerzenie_obrazu(b"\xff\xd8\xff\xe0abc") == ".jpg"
    assert modele.rozszerzenie_obrazu(b"RIFF\x00\x00\x00\x00WEBPVP8 ") == ".webp"
    assert modele.rozszerzenie_obrazu(b"<svg onload='alert(1)'></svg>") is None  # SVG odrzucone


def test_tworca_bazowy_idzie_lancuchem():
    karty = {"piotr/bielik-heretic": {"base_model": ["speakleash/Bielik-11B"]}, "speakleash/Bielik-11B": {}}

    class Api:
        def model_info(self, repo_id, token=None):
            assert token is False  # zapytania anonimowe
            return SimpleNamespace(card_data=karty[repo_id])

    assert modele.tworca_bazowy(Api(), "radek/bielik-GGUF", {"base_model": "piotr/bielik-heretic"}) == "speakleash"
    assert modele.tworca_bazowy(Api(), "liquid/LFM", {}) == "liquid"  # bez modelu bazowego: autor repozytorium


def test_tworca_bazowy_przy_bledzie_zostaje_ostatni_znany():
    class Api:
        def model_info(self, repo_id, token=None):
            raise OSError("usunięty")

    assert modele.tworca_bazowy(Api(), "a/kwant", {"base_model": "b/model"}) == "b"


def test_ikona_zapis_odczyt_i_usuniecie_z_modelem(tmp_path):
    zrob_model(tmp_path / "m", "autor/model")
    modele.zapisz_ikone(tmp_path / "meta", "autor/model", b"<svg/>")  # nie-obraz: pomijany
    assert modele.plik_ikony(tmp_path / "meta", "autor/model") is None
    modele.zapisz_ikone(tmp_path / "meta", "autor/model", PNG)
    assert modele.plik_ikony(tmp_path / "meta", "autor/model").read_bytes() == PNG
    modele.usun(tmp_path / "m", tmp_path / "meta", "autor/model")
    assert modele.plik_ikony(tmp_path / "meta", "autor/model") is None


# --- wybór kwantyzacji GGUF (6.2.2) ---

PLIKI_GGUF = [("README.md", 5000), ("bielik.Q8_0.gguf", int(7.7 * GB)), ("bielik.Q4_K_M.gguf", int(4.4 * GB)),
              ("bielik.Q3_K_M.gguf", int(3.5 * GB)), ("mmproj-bielik.F16.gguf", GB), ("duzy.Q5_K_M-00001-of-00002.gguf", GB),
              ("pod/bielik.Q2_K.gguf", GB)]


def test_kandydaci_gguf_i_wybor_automatyczny():
    assert sorted(modele.kandydaci_gguf(PLIKI_GGUF)) == ["Q3_K_M", "Q4_K_M", "Q8_0"]  # bez mmproj, części, podfolderów
    assert modele.wybierz_plik_gguf(PLIKI_GGUF, 16 * GB) == "bielik.Q4_K_M.gguf"
    assert modele.wybierz_plik_gguf(PLIKI_GGUF, 2 * GB) == "bielik.Q3_K_M.gguf"  # nic się nie mieści: najmniejszy
    assert [modele.kwantyzacja_gguf(n) for n in ("m-Q3_K_XL.gguf", "m-Q3_K.gguf", "m.IQ4_XS.gguf")] == [
        "Q3_K_XL", "Q3_K", "IQ4_XS"]


def test_wybor_gguf_unsloth_ud_bez_pliku_pomocniczego():
    """Nemotron-3.5-Bolt (unsloth): „dflash-…-Q8_0” to model pomocniczy, a kwantyzacje to „UD-…_XL”."""
    pliki = [("m-UD-IQ2_M.gguf", int(3.5 * GB)), ("m-UD-Q3_K_XL.gguf", int(4.2 * GB)), ("m-UD-Q4_K_XL.gguf", int(5.1 * GB)),
             ("dflash-m-Q8_0.gguf", int(0.4 * GB)), ("m-draft-Q4_K_M.gguf", int(0.3 * GB))]
    assert "Q8_0" not in modele.kandydaci_gguf(pliki) and "Q4_K_M" not in modele.kandydaci_gguf(pliki)
    assert modele.wybierz_plik_gguf(pliki, 16 * GB) == "m-UD-Q4_K_XL.gguf"
    assert modele.wybierz_plik_gguf(pliki, 5 * GB) == "m-UD-Q3_K_XL.gguf"


def test_szczegoly_gguf_z_hf_maja_liste_kwantyzacji():
    d = modele._szczegoly("autor/bielik-GGUF", {}, {}, PLIKI_GGUF, None, [], {}, {"gguf": {"total": 7_000_000_000}},
                          SPRZET, None)
    assert [k["kwantyzacja"] for k in d["kwantyzacje"]] == ["Q3_K_M", "Q4_K_M", "Q8_0"]  # od najmniejszego
    assert d["techniczne"]["plik_gguf"] == "bielik.Q4_K_M.gguf"
    oceny = {k["kwantyzacja"]: k["ocena"] for k in d["kwantyzacje"]}
    assert oceny["Q3_K_M"] == "czesciowo" and oceny["Q8_0"] == "offload"  # 3,7 GB VRAM: Q8_0 w większości w RAM


def test_wybrany_gguf_spoza_listy_odrzucony(monkeypatch, capsys, tmp_path):
    """6.2.2: proces pobierania przyjmuje tylko plik GGUF, który CzatAI uruchomi - bez sieci (atrapa HF)."""
    import huggingface_hub

    import pobieranie
    pliki = [("m.Q4_K_M.gguf", 4), ("mmproj-m.F16.gguf", 1), ("m.Q8_0.gguf", 8)]
    info = SimpleNamespace(siblings=[SimpleNamespace(rfilename=n, size=r) for n, r in pliki], gated=False)
    monkeypatch.setattr(huggingface_hub, "HfApi", lambda: SimpleNamespace(model_info=lambda *a, **k: info))
    for zly in ("mmproj-m.F16.gguf", "../m.Q4_K_M.gguf", "nie-ma.Q5_K_M.gguf"):
        assert pobieranie.proces_pobierania("a/m-GGUF", str(tmp_path), False, wybrany_gguf=zly) == 1
        assert "nie ma pliku" in capsys.readouterr().out


def test_gguf_z_metadanymi_pomocniczego_pliku():
    """Zgłoszenie 2026-11-02: HF opisał plik FastMTP (1,86 B) w repozytorium Qwen3.8-27B - „Bez za dużych” go pokazywał."""
    assert [modele.parametry_z_nazwy(n) for n in ("a/Qwen3.8-27B-Uncensored-GGUF", "a/Qwen3-30B-A3B-GGUF",
                                                   "a/gemma-3-4b-it", "a/Bielik-11B-v2.3", "a/SmolLM2-135M")] == [
        27 * 10**9, 30 * 10**9, 4 * 10**9, 11 * 10**9, None]
    m = SimpleNamespace(id="HauhauCS/Qwen3.8-27B-Uncensored-HauhauCS-Aggressive-MTP-GGUF", author="HauhauCS",
                        tags=["gguf"], card_data=None, config=None, safetensors=None, gated=False, downloads=1, likes=0,
                        last_modified=None, created_at=None,
                        gguf={"total": 1863907840, "architecture": "qwen35", "chat_template": "{{x}}"})
    w = modele.wynik_wyszukiwania(m, SPRZET)
    assert w["parametry"] == 27 * 10**9 and w["dopasowanie"] == "za_duzy"
    pliki = [("Q-FastMTP-32K.gguf", int(0.8 * GB)), ("Q-IQ2_M.gguf", int(9.6 * GB))]
    d = modele._szczegoly(m.id, {}, {}, pliki, None, ["gguf"], {}, {"gguf": m.gguf}, SPRZET, None)
    assert d["techniczne"]["parametry"] == 27 * 10**9  # okno „Więcej” też nie pokazuje 1,9 B


def test_pobieranie_tylko_z_katalogu_glownego(monkeypatch, capsys, tmp_path):
    """2026-11-02: LFM2.5-2.6B-GGUF ma GGUF w katalogu głównym i safetensors w qad/ - pobrało się 10 GB z qad/."""
    import huggingface_hub

    import pobieranie
    pliki = [("LFM2.5-2.6B-Q4_K_M.gguf", 2 * GB), ("qad/model.safetensors", 10 * GB), ("qad/config.json", 1), ("README.md", 1)]
    info = SimpleNamespace(siblings=[SimpleNamespace(rfilename=n, size=r, lfs=None) for n, r in pliki], gated=False, sha="abc")
    monkeypatch.setattr(huggingface_hub, "HfApi", lambda: SimpleNamespace(model_info=lambda *a, **k: info))
    wywolania = []

    def snapshot_download(*a, **k):
        wywolania.append(k)
        raise RuntimeError("koniec testu")  # wystarczy plan pobierania
    monkeypatch.setattr(huggingface_hub, "snapshot_download", snapshot_download)
    pobieranie.proces_pobierania("LiquidAI/LFM2.5-2.6B-GGUF", str(tmp_path), False, budzet_gguf=16 * GB)
    k = wywolania[0]
    assert "LFM2.5-2.6B-Q4_K_M.gguf" in k["allow_patterns"] and k["ignore_patterns"] == ["*/*"]  # GGUF, bez qad/
    d = modele._szczegoly("LiquidAI/LFM2.5-2.6B-GGUF", {}, {"BF16": 2_600_000_000}, pliki, None, ["gguf"], {},
                          {"gguf": {"total": 2_600_000_000}}, SPRZET, None)
    assert d["techniczne"]["format"] == "gguf" and d["techniczne"]["plik_gguf"] == "LFM2.5-2.6B-Q4_K_M.gguf"


def test_zalecane_parametry_autora(tmp_path, monkeypatch):
    """D71: generation_config.json (Qwen3: 0,6 / 0,95 / 20), w granicach suwaków; GGUF - z modelu bazowego."""
    import pobieranie
    assert modele.zalecane_parametry({"temperature": 0.6, "top_p": 0.95, "top_k": 20, "do_sample": True,
                                      "bos_token_id": 1}) == {"temperature": 0.6, "top_p": 0.95, "top_k": 20}
    assert modele.zalecane_parametry({"temperature": 5, "top_k": True, "repetition_penalty": 1.1}) == {"repetition_penalty": 1.1}
    assert modele.zalecane_parametry({"temperature": 0.6, "do_sample": False}) == {}  # zachłanne - bez zaleceń
    assert modele.zalecane_parametry({"bos_token_id": 1}) == {} and modele.zalecane_parametry(None) == {}
    # GGUF: w repozytorium kwantyzacji nie ma generation_config.json - zalecenia modelu bazowego (dwa poziomy niżej)
    karty = {"kwant/Qwen3-4B-GGUF": "dostrojony/Qwen3-4B", "dostrojony/Qwen3-4B": "Qwen/Qwen3-4B"}
    konfiguracje = {"dostrojony/Qwen3-4B": {"bos_token_id": 1}, "Qwen/Qwen3-4B": {"temperature": 0.6, "top_p": 0.95}}
    api = SimpleNamespace(model_info=lambda repo, token: SimpleNamespace(card_data={"base_model": karty.get(repo)}))
    monkeypatch.setattr(pobieranie, "_generation_config", konfiguracje.get)
    info = SimpleNamespace(card_data={"base_model": "dostrojony/Qwen3-4B"})
    assert pobieranie._zalecane(api, info, tmp_path, "kwant/Qwen3-4B-GGUF") == {
        "parametry": {"temperature": 0.6, "top_p": 0.95}, "zrodlo": "Qwen/Qwen3-4B"}
    (tmp_path / "generation_config.json").write_text('{"temperature": 0.7, "top_k": 50}')
    assert pobieranie._zalecane(api, info, tmp_path, "a/b")["zrodlo"] == "a/b"  # własny plik ma pierwszeństwo


def test_szukaj_ocena_z_configu_jak_w_oknie_wiecej():
    """Lista HF nie ma wymiarów warstw: bez config.json PLLuM-4B „mieścił się” na liście, a w oknie był „za duży”."""
    pelny = {"model_type": "gemma3", "hidden_size": 2560, "num_hidden_layers": 34, "num_attention_heads": 8,
             "num_key_value_heads": 4, "head_dim": 256, "vocab_size": 262_208, "tie_word_embeddings": True,
             "tokenizer_config": {"chat_template": "{{ x }}"}}
    sprzet = {"vram": int(1.8 * GB), "ram": 0}
    parametry = {"BF16": 1_100_000_000}
    api = AtrapaHf([model_hf("a/Pllum-abliterated", parametry, config={"model_type": "gemma3",
                                                                      "tokenizer_config": {"chat_template": "{{ x }}"}})])
    bez = modele.szukaj(api, "", max_parametrow=None, sprzet=sprzet)["wyniki"][0]
    pobrane = []
    z = modele.szukaj(api, "", max_parametrow=None, sprzet=sprzet,
                      config_modelu=lambda repo: pobrane.append(repo) or pelny)["wyniki"][0]
    assert pobrane == ["a/Pllum-abliterated"] and z["pamiec"] > bez["pamiec"]
    assert bez["dopasowanie"] == "ok" and z["dopasowanie"] == "za_duzy"
    d = modele._szczegoly("a/Pllum-abliterated", pelny, parametry, [("model.safetensors", 1)], None, [], {}, {}, sprzet, None)
    assert z["dopasowanie"] == next(p["ocena"] for p in d["pamiec"] if p["tryb"] == "4bit")  # lista = okno „Więcej”
    api2 = AtrapaHf([model_hf("a/Pllum-abliterated", parametry, config=pelny)])  # config z listy kompletny - bez pobierania
    modele.szukaj(api2, "", max_parametrow=None, sprzet=sprzet, config_modelu=lambda repo: pytest.fail("niepotrzebne"))


def test_wiecej_rozpoznaje_bazowy_po_wersji_czatu():
    """D115 w oknie „Więcej”: wersja -Instruct u autora na HF, wielkość liter i -GGUF zachowane w zapytaniu."""
    pytane = []

    class Api:
        def repo_exists(self, repo_id, token=None):
            pytane.append(repo_id)
            return repo_id == "Qwen/Qwen2.5-0.5B-instruct-GGUF"

    assert modele.ma_wersje_czatu(Api(), "Qwen/Qwen2.5-0.5B-GGUF") and pytane == ["Qwen/Qwen2.5-0.5B-instruct-GGUF"]
    pytane.clear()
    assert not modele.ma_wersje_czatu(Api(), "a/Model-7B") and len(pytane) == len(modele.KONCOWKI_CZATU)
    pytane.clear()
    assert not modele.ma_wersje_czatu(Api(), "a/Model-7B-Instruct") and pytane == []  # bez zapytań

    class BezSieci:
        def repo_exists(self, repo_id, token=None):
            raise OSError("brak sieci")

    assert not modele.ma_wersje_czatu(BezSieci(), "a/Model-7B")
