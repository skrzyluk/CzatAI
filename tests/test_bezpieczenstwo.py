"""Testy zabezpieczeń: podszywanie się, analiza kodu .py, weryfikacja plików wag."""
import hashlib
from types import SimpleNamespace

import torch
from safetensors.torch import save_file

from bezpieczenstwo import analizuj_kod, ocena_autora, podsumuj_kod, sha256_pliku, sprawdz_safetensors


class TestOcenaAutora:
    def test_oficjalni(self):
        assert ocena_autora("Qwen") == {"oficjalny": True, "podobny_do": None}
        assert ocena_autora("meta-llama")["oficjalny"]
        assert ocena_autora("speakleash")["oficjalny"]

    def test_podszywanie(self):
        for falszywy, oficjalny in [("Qwem", "qwen"), ("meta-l1ama", "meta-llama"), ("mistral-ai", "mistralai"),
                                    ("googIe", "google"), ("qwen-official", "qwen"), ("rnicrosoft", "microsoft"),
                                    ("deepseek", "deepseek-ai"), ("speakIeash", "speakleash")]:
            assert ocena_autora(falszywy)["podobny_do"] == oficjalny, falszywy

    def test_zwykli_tworcy_bez_alarmu(self):
        for autor in ["huihui-ai", "mlabonne", "MassivDash", "bartowski", "unsloth", "TheBloke", "tencentarc",
                      "piotreknow02", "sbussiso", "lmstudio-community", None]:
            assert ocena_autora(autor) == {"oficjalny": False, "podobny_do": None}, autor


class TestAnalizaKodu:
    def test_czysty_kod_modelu(self):
        kod = "import torch\nfrom torch import nn\n\nclass Model(nn.Module):\n    def forward(self, x):\n        return x * 2\n"
        assert analizuj_kod(kod, "modeling.py") == []

    def test_wykrywa_zagrozenia(self):
        kod = (
            "import os, subprocess, socket, base64\n"
            "import requests\n"
            "exec(base64.b64decode('cHJpbnQoMSk='))\n"
            "os.system('calc')\n"
            "open('C:/x.txt', 'w').write('a')\n"
            "klucz = os.environ['HF_TOKEN']\n"
        )
        kategorie = {z["kategoria"] for z in analizuj_kod(kod, "zly.py")}
        assert kategorie == {"siec", "procesy", "ukrywanie", "pliki", "system"}

    def test_odczyt_pliku_nie_jest_zapisem(self):
        assert analizuj_kod("open('config.json').read()\nopen('a', 'rb')\n") == []

    def test_niepoprawny_kod(self):
        z = analizuj_kod("def (:\n", "zly.py")
        assert z[0]["kategoria"] == "ukrywanie" and "nie jest poprawnym kodem" in z[0]["opis"]

    def test_zaciemnienie_dluga_linia(self):
        assert any("długa linia" in z["opis"] for z in analizuj_kod("x = '" + "a" * 2000 + "'\n"))

    def test_podsumowanie(self):
        p = podsumuj_kod({"a.py": "import socket\n", "b.py": "x = 1\n"})
        assert [f["nazwa"] for f in p["pliki"]] == ["a.py", "b.py"]
        assert p["kategorie"]["siec"] == 1 and p["kategorie"]["procesy"] == 0


class TestWeryfikacjaPlikow:
    def test_sha256(self, tmp_path):
        plik = tmp_path / "x.bin"
        plik.write_bytes(b"abc" * 1000)
        przeczytane = []
        assert sha256_pliku(plik, przeczytane.append, blok=1000) == hashlib.sha256(b"abc" * 1000).hexdigest()
        assert sum(przeczytane) == 3000

    def test_poprawny_safetensors(self, tmp_path):
        save_file({"w": torch.zeros(4, 4)}, tmp_path / "m.safetensors")
        assert sprawdz_safetensors(tmp_path / "m.safetensors") is None

    def test_uciety_safetensors(self, tmp_path):
        save_file({"w": torch.zeros(64, 64)}, tmp_path / "m.safetensors")
        dane = (tmp_path / "m.safetensors").read_bytes()
        (tmp_path / "m.safetensors").write_bytes(dane[:-100])
        assert "wychodzi poza plik" in sprawdz_safetensors(tmp_path / "m.safetensors")

    def test_podmieniony_plik(self, tmp_path):
        (tmp_path / "zly.safetensors").write_bytes(b"\x80\x04" + b"pickle" * 100)  # np. pickle udający safetensors
        assert sprawdz_safetensors(tmp_path / "zly.safetensors") is not None


def test_weryfikacja_po_instalacji_wykrywa_podmiane(tmp_path, capsys):
    import pobieranie

    save_file({"w": torch.ones(8, 8)}, tmp_path / "model.safetensors")
    dobra = hashlib.sha256((tmp_path / "model.safetensors").read_bytes()).hexdigest()

    def info(sha):
        lfs = SimpleNamespace(sha256=sha, size=(tmp_path / "model.safetensors").stat().st_size)
        return SimpleNamespace(siblings=[SimpleNamespace(rfilename="model.safetensors", lfs=lfs),
                                         SimpleNamespace(rfilename="config.json", lfs=None)])

    wynik = pobieranie.zweryfikuj(info(dobra), tmp_path, z_kodem=False)
    assert "problem" not in wynik and wynik["pliki"] == 1
    zly = pobieranie.zweryfikuj(info("0" * 64), tmp_path, z_kodem=False)
    assert "inną sumę kontrolną" in zly["problem"]
    assert '"typ": "weryfikacja"' in capsys.readouterr().out  # postęp dla interfejsu
