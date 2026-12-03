"""Rozmowa z emocjami (D53-D55): rodzaje rozmowy, instalator programów z manifestu, serwer mowy."""
import hashlib
import io
import time
import types
import zipfile

import pytest

import llama_serwer
import mowa
import rodzaje


# --- rodzaje rozmowy (D53) ---

def test_prompt_rodzaju_formy_gramatyczne():
    tekst = rodzaje.prompt_rodzaju("przyjacielska", {}, "k")
    assert tekst.startswith("Nazywasz się Kuba.") and "kurwa" in tekst
    assert "„zrobiłem”" in tekst and "„zrobiłaś”" in tekst  # Kuba o sobie po męsku, do rozmówczyni po żeńsku
    wlasne = {"milosna": {"imie": "Tomek", "plec": "m", "glos": "baryton", "emocje": 1.0, "opis": "Kochasz."}}
    tekst = rodzaje.prompt_rodzaju("milosna", wlasne, "n")
    assert "Nazywasz się Tomek. Kochasz." in tekst and "„zrobiłem”" in tekst and "bez zakładania płci" in tekst


def test_z_rodzajem_dokleja_do_promptu_systemowego():
    w = [{"role": "system", "content": "Po polsku."}, {"role": "user", "content": "hej"}]
    assert rodzaje.z_rodzajem(w, "OPIS")[0]["content"] == "Po polsku.\n\nOPIS"
    assert rodzaje.z_rodzajem(w[1:], "OPIS") == [{"role": "system", "content": "OPIS"}, w[1]]
    assert w[0]["content"] == "Po polsku."  # oryginał bez zmian


def test_domyslne_rodzaje_maja_glosy_z_aplikacji():
    import glos
    for r in rodzaje.DOMYSLNE_RODZAJE.values():
        assert r["glos"] in glos.GLOSY_CHATTERBOX and (glos.FOLDER_PROBEK / f"{r['glos']}.wav").is_file()
    for nazwa in glos.GLOSY_CHATTERBOX:
        assert (glos.FOLDER_PROBEK / f"{nazwa}.wav").read_bytes()[:4] == b"RIFF"


# --- instalator programów z manifestu ---

def _program(tmp_path, monkeypatch, pliki: dict, *, zepsuj_archiwum=False):
    bufor = io.BytesIO()
    with zipfile.ZipFile(bufor, "w") as z:
        for nazwa, tresc in {**pliki, "inny.exe": b"nie z listy", "../poza.txt": b"zip-slip"}.items():
            z.writestr(nazwa, tresc)
    archiwum = tmp_path / "wydanie.zip"
    archiwum.write_bytes(bufor.getvalue())
    manifest = types.SimpleNamespace(WYDANIE="v1", WARIANTY={"test": {
        "url": archiwum.as_uri(), "rozmiar": len(bufor.getvalue()),
        "sha256": "0" * 64 if zepsuj_archiwum else hashlib.sha256(bufor.getvalue()).hexdigest(),
        "pliki": {n: hashlib.sha256(t).hexdigest() for n, t in pliki.items()}}})
    monkeypatch.setattr(llama_serwer, "wariant", lambda program=None: "test")
    return llama_serwer.Program(manifest, "prog", "serwer.exe", "Silnik testowy", "test.cpp", "Ustawieniach")


def test_instalator_tylko_pliki_z_listy_i_kontrola_sum(tmp_path, monkeypatch):
    dane = tmp_path / "dane"
    p = _program(tmp_path, monkeypatch, {"serwer.exe": b"EXE", "model_specs/a.json": b"{}"})
    i = llama_serwer.Instalator(dane, p)
    with pytest.raises(llama_serwer.BladLlama, match="nie jest zainstalowany"):
        llama_serwer.sciezka_serwera(dane, p)
    i._instaluj()
    folder = dane / "prog" / "v1-test"
    assert llama_serwer.sciezka_serwera(dane, p) == folder / "serwer.exe"
    assert (folder / "model_specs" / "a.json").is_file()  # podfolder z listy
    assert not (folder / "inny.exe").exists() and not (dane / "prog" / "poza.txt").exists()
    assert i.stan()["zainstalowany"]
    (folder / "serwer.exe").write_bytes(b"PODMIENIONY")
    with pytest.raises(llama_serwer.BladLlama, match="został zmieniony"):
        llama_serwer.sciezka_serwera(dane, p)
    i.odinstaluj()
    assert not folder.exists()


def test_instalator_z_pliku_lokalnego(tmp_path, monkeypatch):
    """D7: archiwum pobrane ręcznie przechodzi te same kontrole co pobranie (6.2.1 planu)."""
    p = _program(tmp_path, monkeypatch, {"serwer.exe": b"EXE"})
    p.manifest.WARIANTY["test"]["url"] = "https://niedostepny.invalid/wydanie.zip"  # bez sieci
    dane = tmp_path / "dane"
    i = llama_serwer.Instalator(dane, p)
    for zla in ("wydanie.zip", str(tmp_path / "nie-ma.zip"), "  "):
        with pytest.raises(llama_serwer.BladLlama, match="Nie znaleziono pliku"):
            i.zainstaluj(zla)
    inny = tmp_path / "inny.zip"
    inny.write_bytes(b"PK nie to wydanie")
    with pytest.raises(llama_serwer.BladLlama, match="Wskazany plik ma inną sumę SHA-256.*wydanie.zip"):
        i._instaluj(str(inny))
    i.zainstaluj(f' "{tmp_path / "wydanie.zip"}" ')  # jak z „Kopiuj jako ścieżkę” w Eksploratorze
    for _ in range(100):
        if not i.stan()["trwa"]:
            break
        time.sleep(0.05)
    assert i.stan()["zainstalowany"] and i.stan()["blad"] is None
    assert llama_serwer.sciezka_serwera(dane, p) == dane / "prog" / "v1-test" / "serwer.exe"


def test_instalator_odrzuca_archiwum_z_inna_suma(tmp_path, monkeypatch):
    p = _program(tmp_path, monkeypatch, {"serwer.exe": b"EXE"}, zepsuj_archiwum=True)
    with pytest.raises(llama_serwer.BladLlama, match="inną sumę SHA-256"):
        llama_serwer.Instalator(tmp_path / "dane", p)._instaluj()
    assert not (tmp_path / "dane" / "prog" / "v1-test").exists()


def test_manifest_mowy_wskazuje_serwer_i_chatterboxa():
    import audio_manifest
    pliki = audio_manifest.WARIANTY["win-vulkan-x64"]["pliki"]
    assert "audiocpp_server.exe" in pliki and "model_specs/chatterbox.json" in pliki
    assert "audiocpp_cli.exe" not in pliki and all(len(s) == 64 for s in pliki.values())


# --- serwer mowy (D55) ---

def test_karta_z_listy_pomija_zintegrowana():
    wynik = ('Vulkan:0 "Intel(R) UHD Graphics" [IGPU]\nVulkan:1 "NVIDIA GeForce RTX 3050 Laptop GPU" [GPU]\n'
             'CPU:0 "13th Gen Intel(R) Core(TM) i7-13620H" [CPU]\n')
    assert mowa.karta_z_listy(wynik) == 1
    assert mowa.karta_z_listy('Vulkan:0 "Intel" [IGPU]\nCPU:0 "x" [CPU]') is None


def test_ustawienia_syntezy():
    assert mowa.ustawienia_syntezy(0.5) == {"exaggeration": 0.5, "guidance_scale": 0.5, "temperature": 0.8,
                                            "text_chunk_size": 60}  # krótkie kawałki - inaczej brak pamięci na 4 GB
    assert mowa.ustawienia_syntezy(1.3)["guidance_scale"] == 0.3
    assert mowa.ustawienia_syntezy(9)["exaggeration"] == 2.0


def test_synteza_bez_miejsca_na_karcie_nie_uruchamia_serwera(tmp_path):
    s = mowa.SerwerMowy(tmp_path, tmp_path)
    with pytest.raises(mowa.glos.BladGlosu, match="Karta jest zajęta"):
        s.syntezuj("Cześć", "bas", 1.0, wolny_vram=lambda: 1024**3)
    with pytest.raises(mowa.glos.BladGlosu, match="Nieznany głos"):
        s.syntezuj("Cześć", "../../plik", 1.0)
    assert not s.dziala


def test_plik_modelu_z_rozszerzeniem_dla_audiocpp(tmp_path):
    import os
    blob = tmp_path / "modele" / "blobs" / "0eea"
    blob.parent.mkdir(parents=True)
    blob.write_bytes(b"GGUF" * 10)
    snapshot = tmp_path / "modele" / "snapshots" / "abc" / "chatterbox-q8_0.gguf"
    snapshot.parent.mkdir(parents=True)
    try:
        os.symlink(blob, snapshot)  # jak pamięć podręczna HF
    except OSError:
        pytest.skip("brak uprawnień do dowiązań symbolicznych")
    s = mowa.SerwerMowy(tmp_path / "dane", tmp_path / "modele")
    plik = s._plik_modelu(snapshot)
    assert plik.suffix == ".gguf" and os.path.samefile(plik, blob)  # twarde dowiązanie, bez kopii
    assert s._plik_modelu(snapshot) == plik
    zwykly = tmp_path / "model.gguf"
    zwykly.write_bytes(b"GGUF")
    assert s._plik_modelu(zwykly) == zwykly
    s.zapomnij_model()
    assert not plik.exists() and blob.exists()
