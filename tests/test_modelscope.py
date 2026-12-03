"""ModelScope (D64): adapter danych do kształtu HF, wyszukiwanie, porównanie z oryginałem, bezpieczne pobieranie - bez sieci."""
import hashlib
import io
from types import SimpleNamespace

import pytest

import modele
import modelscope

GB = 1024**3
SPRZET = {"vram": int(3.7 * GB), "ram": 8 * GB}


def dane_ms(**zmiany):
    """Kształt odpowiedzi /api/v1/models (skrócony, pola jak w prawdziwym API z 2026-11-02)."""
    d = {"Path": "speakleash", "Name": "Bielik-4.5B-v3.0-Instruct", "Tags": ["finetuned", "gguf"],
         "Libraries": ["safetensors"], "Language": ["pl"], "License": "apache-2.0", "BaseModel": ["speakleash/x"],
         "Architectures": ["LlamaForCausalLM"], "ModelType": ["llama"], "Downloads": 47, "Stars": 1,
         "LastUpdatedTime": 1769636688, "CreatedTime": 1767495162,
         "ModelInfos": {"safetensor": {"model_size": "4757260288", "tensor_type": "['BF16']", "chat_template": "{{x}}"}}}
    d.update(zmiany)
    return d


PLIKI = [{"Path": "config.json", "Size": 600, "Sha256": "a" * 64, "Type": "blob"},
         {"Path": "model.safetensors", "Size": 9 * GB, "Sha256": "b" * 64, "Type": "blob"},
         {"Path": "podfolder", "Size": 0, "Sha256": "", "Type": "tree"}]


def test_adapter_w_ksztalcie_hf_dziala_z_plakietkami():
    m = modelscope.model_info(dane_ms(), PLIKI)
    assert m.id == "speakleash/Bielik-4.5B-v3.0-Instruct" and m.safetensors.parameters == {"BF16": 4757260288}
    assert "gguf" not in m.tags  # fałszywy tag z ModelScope przy repozytorium safetensors
    assert [s.rfilename for s in m.siblings] == ["config.json", "model.safetensors"]  # bez katalogów
    assert m.siblings[1].lfs.sha256 == "b" * 64  # SHA-256 każdego pliku do pobieranie.zweryfikuj
    assert m.sha == modelscope.model_info(dane_ms(), list(reversed(PLIKI))).sha  # odcisk niezależny od kolejności
    w = modelscope.oznacz_wynik(modele.wynik_wyszukiwania(m, SPRZET))
    assert w["polski"] and w["czatowy"] and w["format"] == "safetensors" and w["nieobslugiwany"] is None
    assert w["zrodlo"] == "modelscope" and w["autor_ocena"]["oficjalny"] is False  # lustro, nie konto SpeakLeash


def test_adapter_rozpoznaje_nieobslugiwane_i_gguf():
    mlx = modele.wynik_wyszukiwania(modelscope.model_info(dane_ms(Libraries=["mlx", "safetensors"])), SPRZET)
    assert mlx["nieobslugiwany"].startswith("format MLX")
    fp8 = dane_ms(ModelInfos={"safetensor": {"model_size": "4757260288", "tensor_type": "['BF16', 'F8_E4M3']"}})
    assert "fp8" in modele.wynik_wyszukiwania(modelscope.model_info(fp8), SPRZET)["nieobslugiwany"]
    gguf = dane_ms(ModelInfos={"gguf": {"model_size": "1945950", "architecture": "llama", "chat_template": "{{x}}",
                                        "gguf_file_list": "[{'file_info': [{'model_size': 1945950}]}, "
                                                          "{'file_info': [{'model_size': 11168796672}]}]"}})
    m = modelscope.model_info(gguf)
    assert m.gguf["total"] == 11168796672 and "gguf" in m.tags  # model_size z imatrix poprawiony
    assert modele.wynik_wyszukiwania(m, SPRZET)["format"] == "gguf"


def test_list_models_filtry_i_liczba_parametrow(monkeypatch):
    zapytania = []
    maly, duzy = dane_ms(Name="maly"), dane_ms(Name="duzy", ModelInfos={"safetensor": {"model_size": str(20 * 10**9)}})
    monkeypatch.setattr(modelscope, "_zapytanie", lambda m, s, d: zapytania.append(d) or {"Model": {"Models": [maly, duzy]}})
    wynik = modelscope.ApiModelScope().list_models(search="bielik", limit=30, filter=["gguf", "pl"],
                                                    pipeline_tag="text-generation", sort="likes", num_parameters="max:8B")
    assert [m.id for m in wynik] == ["speakleash/maly"]
    z = zapytania[0]
    assert z["Name"] == "bielik" and z["SortBy"] == "StarsCount" and z["PageSize"] == 30
    assert {(k["category"], k["values"][0]) for k in z["Criterion"]} == {
        ("libraries", "gguf"), ("language", "pl"), ("tasks", "text-generation")}


def test_oryginal_na_hf():
    m = modelscope.model_info(dane_ms(), PLIKI)
    plik = lambda sha: SimpleNamespace(rfilename="model.safetensors", lfs=SimpleNamespace(sha256=sha))  # noqa: E731

    class Hf:
        def __init__(self, repozytoria):
            self.r = repozytoria

        def list_models(self, **_):
            return [SimpleNamespace(id=i) for i in self.r]

        def model_info(self, repo, **_):
            if repo not in self.r:
                raise KeyError(repo)
            return SimpleNamespace(siblings=[plik(self.r[repo])], gated="auto")

    assert modelscope.oryginal_na_hf(Hf({m.id: "b" * 64}), m) == {"stan": "zgodny", "repo": m.id, "gated": True}
    assert modelscope.oryginal_na_hf(Hf({"meta/x": "b" * 64}), m)["repo"] == "meta/x"  # inna nazwa, te same pliki
    assert modelscope.oryginal_na_hf(Hf({m.id: "c" * 64}), m)["stan"] == "rozny"
    assert modelscope.oryginal_na_hf(Hf({}), m) == {"stan": "brak"}


@pytest.mark.parametrize("nazwa", ["../x.bin", "a/../../x", "/etc/passwd", "C:/x", "a\\b", ""])
def test_bezpieczna_sciezka_odrzuca_wyjscie_z_folderu(nazwa):
    with pytest.raises(modelscope.BladModelScope):
        modelscope.bezpieczna_sciezka(nazwa)


class Odpowiedz(io.BytesIO):
    def __init__(self, dane, status=200):
        super().__init__(dane)
        self.status = status

    def geturl(self):
        return "https://cdn.modelscope.cn/plik"

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def test_pobierz_wznawia_i_pilnuje_rozmiaru(monkeypatch, tmp_path):
    tresc = b"0123456789" * 1000
    zadania = []

    def urlopen(zadanie, timeout):
        zadania.append(zadanie.headers.get("Range"))
        poczatek = int(zadanie.headers["Range"][6:-1]) if "Range" in zadanie.headers else 0
        return Odpowiedz(tresc[poczatek:], 206 if poczatek else 200)

    monkeypatch.setattr(modelscope.urllib.request, "urlopen", urlopen)
    (tmp_path / "pod").mkdir()
    (tmp_path / "pod" / "w.bin.incomplete").write_bytes(tresc[:4000])  # przerwane wcześniej
    postep = []
    modelscope.pobierz("a/b", [("pod/w.bin", len(tresc))], tmp_path, postep.append)
    assert (tmp_path / "pod" / "w.bin").read_bytes() == tresc and zadania == ["bytes=4000-"]
    assert sum(postep) == len(tresc)
    with pytest.raises(modelscope.BladModelScope, match="większy"):
        modelscope.pobierz("a/b", [("x.bin", 10)], tmp_path, lambda n: None)
    assert hashlib.sha256((tmp_path / "pod" / "w.bin").read_bytes()).hexdigest()  # plik kompletny
