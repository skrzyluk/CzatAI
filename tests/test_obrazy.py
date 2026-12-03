"""Obrazy w rozmowie (6.5.3, D76): projektor przy instalacji, znacznik serwera, szacunek tokenów, pomijanie obrazów, API."""
import base64
import struct
import zlib
from types import SimpleNamespace

import pytest

import backend_llamacpp as bl
import modele
import silnik as s

GB = 1024 ** 3


def png(szer=2, wys=2):
    def blok(typ, dane):
        return struct.pack(">I", len(dane)) + typ + dane + struct.pack(">I", zlib.crc32(typ + dane))
    wiersze = b"".join(b"\x00" + b"\xff\x00\x00" * szer for _ in range(wys))
    return (b"\x89PNG\r\n\x1a\n" + blok(b"IHDR", struct.pack(">IIBBBBB", szer, wys, 8, 2, 0, 0, 0))
            + blok(b"IDAT", zlib.compress(wiersze)) + blok(b"IEND", b""))


URL = "data:image/png;base64," + base64.b64encode(png()).decode()


def test_wybor_projektora():
    pliki = [("m.Q4_K_M.gguf", 4 * GB), ("mmproj-m-BF16.gguf", 900), ("mmproj-m-F16.gguf", 900), ("mmproj-m-Q8_0.gguf", 500),
             ("sub/mmproj-F32.gguf", 1)]
    assert modele.wybierz_mmproj(pliki) == ("mmproj-m-F16.gguf", 900)
    assert modele.wybierz_mmproj([("m.Q4_K_M.gguf", 1)]) is None
    d = modele._szczegoly("a/m-GGUF", {}, {}, pliki, None, [], {}, {"gguf": {"total": 7 * 10**9}},
                          {"vram": 4 * GB, "ram": 8 * GB}, None)
    assert d["obrazy"] == {"plik": "mmproj-m-F16.gguf", "rozmiar": 900, "zainstalowany": False}
    assert "mmproj-m-F16.gguf" not in [k["plik"] for k in d["kwantyzacje"]]  # projektor to nie kwantyzacja modelu


def test_instalacja_z_projektorem(monkeypatch, tmp_path):
    import huggingface_hub

    import pobieranie
    pliki = [("m.Q4_K_M.gguf", 4 * GB), ("mmproj-m-F16.gguf", 900), ("README.md", 1)]
    info = SimpleNamespace(siblings=[SimpleNamespace(rfilename=n, size=r, lfs=None) for n, r in pliki], gated=False, sha="abc")
    zapytania = []
    monkeypatch.setattr(huggingface_hub, "HfApi", lambda: SimpleNamespace(
        model_info=lambda *a, **k: zapytania.append(k) or info))
    wywolania = []

    def snapshot_download(*a, **k):
        wywolania.append(k)
        raise RuntimeError("koniec testu")
    monkeypatch.setattr(huggingface_hub, "snapshot_download", snapshot_download)
    pobieranie.proces_pobierania("a/m-GGUF", str(tmp_path), False, budzet_gguf=16 * GB, obrazy=True, rewizja="abc")
    pobieranie.proces_pobierania("a/m-GGUF", str(tmp_path), False, budzet_gguf=16 * GB)
    assert "mmproj-m-F16.gguf" in wywolania[0]["allow_patterns"] and "mmproj-m-F16.gguf" not in wywolania[1]["allow_patterns"]
    assert zapytania[0]["revision"] == "abc" and zapytania[1]["revision"] is None  # doinstalowanie: ta sama wersja


def test_lista_i_backend_pomijaja_projektor(tmp_path):
    snap = modele.folder_repo(tmp_path, "a/m-GGUF") / "snapshots" / "abc"
    snap.mkdir(parents=True)
    (snap / "m.Q4_K_M.gguf").write_bytes(b"x")
    (snap / "mmproj-m-F16.gguf").write_bytes(b"x")
    m = modele.lista_lokalnych(tmp_path)[0]
    assert m["kwantyzacja_pliku"] == "Q4_K_M" and m["obrazy"] is True
    with pytest.raises(bl.BladBackendu, match="nie przeszedł kontroli"):  # model, nie projektor; nagłówek sprawdzony
        bl.BackendLlamaCpp(tmp_path).zaladuj(snap, "auto", 4096, False)


class Backend(bl.BackendLlamaCpp):
    def __init__(self, znacznik):
        super().__init__()
        self.znacznik = znacznik
        self._szablon = bl._szablon("{% for m in messages %}[{{ m.role }}]{{ m.content }}{% endfor %}")
        self.wyslane = []

    def _zapytanie(self, metoda, sciezka, dane=None, limit_s=120):
        self.wyslane.append(dane["content"])
        return {"tokens": list(range(len(dane["content"])))}


def test_znacznik_serwera_i_szacunek_tokenow():
    b = Backend("<__media_X__>")
    rozmowa = [{"role": "user", "content": "co to?", "obrazy": [URL, URL]}]
    ids = b.tokeny(rozmowa)
    assert isinstance(ids, bl.PromptZObrazami) and ids.tekst == "[user]<__media_X__>\n<__media_X__>\nco to?"
    assert b.wyslane[-1] == "[user]\n\nco to?"  # znaczniki nie liczą się jako tekst
    assert len(ids) == len("[user]\n\nco to?") + 2 * bl.TOKENY_OBRAZU and ids.obrazy == [URL.split(",")[1]] * 2
    assert b.tokeny([{"role": "user", "content": "bez obrazu", "obrazy": []}]) == list(range(len("[user]bez obrazu")))
    bez = Backend(None)  # model bez projektora - obrazy ignorowane przez backend (silnik zamienia je wcześniej)
    assert not isinstance(bez.tokeny(rozmowa), bl.PromptZObrazami)


def test_obrazy_jako_znacznik_i_najpierw_najstarsze():
    rozmowa = [{"role": "user", "content": "a", "obrazy": [URL]}, {"role": "assistant", "content": "b"},
               {"role": "user", "content": "c", "obrazy": [URL, URL]}, {"role": "assistant", "content": "d"},
               {"role": "user", "content": "e", "obrazy": [URL]}]
    assert s.bez_obrazow(rozmowa)[0] == {"role": "user", "content": "[obraz]\na"}
    policz = lambda w: sum(len(x["content"]) + 100 * len(x.get("obrazy") or []) for x in w)  # noqa: E731
    wynik, pominiete = s.bez_starych_obrazow(rozmowa, policz, 250)
    assert pominiete == 3 and wynik[2]["content"] == "[obraz]\n[obraz]\nc" and wynik[4]["obrazy"] == [URL]  # ostatnia zostaje
    assert s.bez_starych_obrazow(rozmowa, policz, 10_000) == (rozmowa, 0)


# --- API ---

from test_api import AtrapaGenerowania, atrapa, klient, zdarzenia  # noqa: E402, F401
import app as aplikacja  # noqa: E402


def test_api_przyjmuje_tylko_prawdziwe_obrazy(atrapa, klient, monkeypatch):  # noqa: F811
    monkeypatch.setattr(aplikacja, "opis_chwili", lambda: "x")
    atrapa.generowanie = AtrapaGenerowania(["ok"])
    odp = klient.post("/api/czat", json={"wiadomosci": [{"role": "user", "content": "co to?", "obrazy": [URL]}]})
    assert odp.status_code == 200 and atrapa.ostatnie[0][-1]["obrazy"] == [URL]
    falszywy = "data:image/png;base64," + base64.b64encode(b"MZ\x90\x00 to nie obraz").decode()
    for zly in (falszywy, "data:image/svg+xml;base64,PHN2Zz4=", "https://x.pl/a.png"):
        assert klient.post("/api/czat", json={"wiadomosci": [{"role": "user", "content": "?", "obrazy": [zly]}]}).status_code == 422
    za_duzo = {"wiadomosci": [{"role": "user", "content": "?", "obrazy": [URL] * (aplikacja.MAKS_OBRAZOW + 1)}]}
    assert klient.post("/api/czat", json=za_duzo).status_code == 422


def test_eksport_z_obrazami(atrapa, klient):  # noqa: F811
    r = klient.post("/api/rozmowy", json={"wiadomosci": [{"role": "user", "content": "co to?", "meta": {"obrazy": [URL]}}]}).json()
    tekst = klient.get(f"/api/rozmowy/{r['id']}/eksport").text
    assert f"![obraz 1]({URL})\nco to?" in tekst


def test_doinstalowanie_projektora(atrapa, klient, monkeypatch, tmp_path):  # noqa: F811
    meta = {"plik_gguf": "m.Q4_K_M.gguf", "rewizja": "abc", "pliki": [["m.Q4_K_M.gguf", 4], ["mmproj-m-F16.gguf", 1]]}
    monkeypatch.setattr(aplikacja.modele, "wczytaj_metadane", lambda folder, r: meta)
    monkeypatch.setattr(aplikacja.modele, "znajdz", lambda *a, **k: tmp_path)
    uruchomione = {}
    monkeypatch.setattr(aplikacja.menedzer, "start", lambda repo, **k: uruchomione.update(k, repo=repo))
    assert klient.post("/api/modele/obrazy", json={"repo_id": "a/m-GGUF"}).status_code == 202
    assert uruchomione["obrazy"] and uruchomione["rewizja"] == "abc" and uruchomione["plik_gguf"] == "m.Q4_K_M.gguf"
    meta["pliki"] = [["m.Q4_K_M.gguf", 4]]
    assert klient.post("/api/modele/obrazy", json={"repo_id": "a/m-GGUF"}).status_code == 422
