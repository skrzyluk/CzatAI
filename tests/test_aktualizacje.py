"""Aktualizacje zainstalowanych modeli (D75): porównanie plików, nowsze wersje, zapis wyniku, sprzątanie, API."""
import hashlib
import json
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

import aktualizacje as a
import modele


def plik(nazwa, tresc=b"", lfs=False):
    if lfs:
        return SimpleNamespace(rfilename=nazwa, size=len(tresc), blob_id="x" * 40,
                               lfs=SimpleNamespace(sha256=hashlib.sha256(tresc).hexdigest(), size=len(tresc)))
    return SimpleNamespace(rfilename=nazwa, size=len(tresc), lfs=None,
                           blob_id=hashlib.sha1(b"blob %d\0" % len(tresc) + tresc).hexdigest())


def info(sha, *pliki):
    return SimpleNamespace(sha=sha, siblings=list(pliki))


@pytest.fixture
def snapshot(tmp_path):
    s = tmp_path / "snap"
    s.mkdir()
    (s / "model.Q4_K_M.gguf").write_bytes(b"wagi")
    (s / "README.md").write_bytes(b"opis")
    return s


def test_rodzaje_plikow():
    assert [a.rodzaj_pliku(n) for n in ("m.gguf", "model-00001.safetensors", "README.md", "LICENSE", "tokenizer_config.json",
                                        "chat_template.jinja", "generation_config.json", "config.json", "merges.txt")] == [
        "wagi", "wagi", "opis", "opis", "szablon", "szablon", "parametry", "konfiguracja", "szablon"]


def test_porownanie_tylko_pobieranych_plikow(snapshot):
    meta = {"rewizja": "a", "plik_gguf": "model.Q4_K_M.gguf"}
    zdalne = info("b", plik("model.Q4_K_M.gguf", b"wagi", lfs=True), plik("README.md", b"opis"),
                  plik("model.Q8_0.gguf", b"inne", lfs=True), plik("config.json", b"{}"))  # Q8 i config - nie pobieramy
    assert a.porownaj(zdalne, snapshot, meta) == {"zmiany": [], "plik_gguf_usuniety": False}
    zdalne.siblings[0] = plik("model.Q4_K_M.gguf", b"nowe wagi", lfs=True)
    zmiany = a.porownaj(zdalne, snapshot, meta)["zmiany"]
    assert zmiany == [{"plik": "model.Q4_K_M.gguf", "rodzaj": "wagi", "rozmiar": 9, "nowy": False}]
    bez_pliku = a.porownaj(info("b", plik("README.md", b"opis")), snapshot, meta)
    assert bez_pliku["plik_gguf_usuniety"] and bez_pliku["zmiany"][0]["usuniety"]


def test_sam_opis_to_nie_aktualizacja(snapshot):
    meta = {"rewizja": "a", "plik_gguf": "model.Q4_K_M.gguf"}
    api = SimpleNamespace(model_info=lambda *a_, **k: info("b", plik("model.Q4_K_M.gguf", b"wagi", lfs=True),
                                                           plik("README.md", b"nowy opis")),
                          list_models=lambda **k: [])
    w = a.sprawdz_model("x/m", snapshot, meta, api)
    assert w["stan"] == "aktualny" and w["zmiany"][0]["rodzaj"] == "opis"
    api.model_info = lambda *a_, **k: info("a")  # ta sama rewizja - bez porównywania plików
    assert a.sprawdz_model("x/m", snapshot, meta, api)["zmiany"] == []


def test_skrot_z_nazwy_blobu(tmp_path):
    blob = tmp_path / "blobs" / ("a" * 64)
    blob.parent.mkdir()
    blob.write_bytes(b"cokolwiek")
    link = tmp_path / "m.gguf"
    try:
        link.symlink_to(blob)
    except OSError:
        pytest.skip("system bez dowiązań symbolicznych")
    assert a.skrot_lokalny(link, sha256=True) == "a" * 64  # bez czytania pliku
    assert a.skrot_lokalny(tmp_path / "brak", sha256=True) is None


def test_nowsze_wersje_po_nazwie():
    repo = ["speakleash/Bielik-11B-v2.2-Instruct", "speakleash/Bielik-11B-v2.6-Instruct", "speakleash/Bielik-11B-v3.0-Instruct",
            "speakleash/Bielik-11B-v2.6-Instruct-GGUF", "speakleash/Bielik-11B-v2.1-Instruct", "speakleash/Bielik-4.5B-v3.0-Instruct"]
    api = SimpleNamespace(list_models=lambda **k: [SimpleNamespace(id=r) for r in repo])
    assert a.nowsze_wersje(api, "speakleash/Bielik-11B-v2.2-Instruct") == ["speakleash/Bielik-11B-v3.0-Instruct",
                                                                         "speakleash/Bielik-11B-v2.6-Instruct"]
    assert a.nowsze_wersje(api, "x/Qwen2.5-0.5B") == []  # „0.5B” to rozmiar, nie wersja; inny autor bez dopasowań
    assert a.nowsze_wersje(api, "x/gemma-4-E2B") == []  # bez numeru wersji z kropką


def test_raz_na_dobe_i_bez_sieci_bez_zmiany_daty(tmp_path, monkeypatch):
    teraz = datetime(2026, 11, 3, 12)
    assert a.pora_sprawdzic({"sprawdzono": None}) and a.pora_sprawdzic({}, teraz)
    assert not a.pora_sprawdzic({"sprawdzono": (teraz - timedelta(hours=3)).isoformat()}, teraz)
    assert a.pora_sprawdzic({"sprawdzono": (teraz - timedelta(hours=25)).isoformat()}, teraz)
    monkeypatch.setattr(modele, "lista_lokalnych", lambda *a_: [{"id": "x/m", "sciezka": str(tmp_path)}])
    monkeypatch.setattr(modele, "wczytaj_metadane", lambda *a_: {"rewizja": "a"})

    def bez_sieci(*a_, **k):
        raise OSError("brak połączenia")
    plik_ = tmp_path / "akt.json"
    d = a.sprawdz_wszystkie(tmp_path, tmp_path, SimpleNamespace(model_info=bez_sieci), None, plik_)
    assert d["sprawdzono"] is None and not plik_.exists()  # następny start sprawdzi ponownie


def test_wynik_nieaktualny_po_aktualizacji():
    dane = {"modele": {"x/m": {"stan": "aktualizacja", "rewizja_lokalna": "a"}, "x/b": {"stan": "blad", "rewizja_lokalna": "a"}}}
    assert a.dla_modelu(dane, "x/m", {"rewizja": "a"})["stan"] == "aktualizacja"
    assert a.dla_modelu(dane, "x/m", {"rewizja": "b"}) is None and a.dla_modelu(dane, "x/b", {"rewizja": "a"}) is None


def test_usuniecie_starych_rewizji(tmp_path):
    repo = modele.folder_repo(tmp_path, "x/m")
    for r in ("stara", "nowa"):
        (repo / "snapshots" / r).mkdir(parents=True)
        (repo / "snapshots" / r / "config.json").write_text("{}")
    (repo / "refs").mkdir()
    (repo / "refs" / "main").write_text("nowa")
    modele.usun_stare_rewizje(tmp_path, "x/m")
    assert [p.name for p in (repo / "snapshots").iterdir()] == ["nowa"]


# --- API ---

from test_api import atrapa, klient  # noqa: E402, F401
import app as aplikacja  # noqa: E402


def test_api_lista_z_aktualizacja_i_aktualizuj(atrapa, klient, monkeypatch, tmp_path):  # noqa: F811
    plik_ = tmp_path / "akt.json"
    plik_.write_text(json.dumps({"sprawdzono": "2026-11-03T09:12:00", "modele": {
        "x/m": {"stan": "aktualizacja", "rewizja_lokalna": "a", "zmiany": [], "plik_gguf_usuniety": True}}}))
    monkeypatch.setattr(aplikacja, "PLIK_AKTUALIZACJI", plik_)
    monkeypatch.setattr(aplikacja.modele, "lista_lokalnych", lambda *a_, **k: [{"id": "x/m"}, {"id": "x/inny"}])
    monkeypatch.setattr(aplikacja.modele, "wczytaj_metadane",
                        lambda folder, r: {"rewizja": "a", "plik_gguf": "m.Q4.gguf", "zgoda_na_kod": False} if r == "x/m" else {})
    odp = klient.get("/api/modele").json()
    assert odp["aktualizacje_sprawdzono"] == "2026-11-03T09:12:00"
    assert odp["modele"][0]["aktualizacja"]["stan"] == "aktualizacja" and odp["modele"][1]["aktualizacja"] is None
    monkeypatch.setattr(aplikacja.modele, "znajdz", lambda *a_, **k: tmp_path)
    uruchomione = {}
    monkeypatch.setattr(aplikacja.menedzer, "start", lambda repo, **k: uruchomione.update(k, repo=repo))
    atrapa.model_id, atrapa.stan = "x/m", "gotowy"
    assert klient.post("/api/modele/aktualizuj", json={"repo_id": "x/m"}).status_code == 409  # załadowany
    atrapa.stan = "brak"
    assert klient.post("/api/modele/aktualizuj", json={"repo_id": "x/m"}).status_code == 202
    assert uruchomione["repo"] == "x/m" and uruchomione["plik_gguf"] is None  # usunięty z repo - dobór od nowa
    monkeypatch.setattr(aplikacja.modele, "znajdz", lambda *a_, **k: None)
    assert klient.post("/api/modele/aktualizuj", json={"repo_id": "x/inny"}).status_code == 404
