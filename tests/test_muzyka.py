"""M3 (D90): muzyka - urządzenie z profilu sprzętu, szacunek czasu, pliki dla audio.cpp, odinstalowanie pliku."""
import os

import pytest

import grafika
import muzyka

GB = 1024**3
ACE = {"id": "ace", "karta_gb": 12.6, "ram_gb": 6, "procesor": True, "rtf": {"karta": 0.3, "procesor": 4.2}}
SA = {"id": "sa", "karta_gb": 2.0, "ram_gb": 3, "procesor": True, "rtf": {"karta": 0.3, "procesor": 13}}


@pytest.mark.parametrize("sprzet, ace, sa", [
    ({"vram": int(3.4 * GB), "ram": 12 * GB}, "procesor", "karta"),   # RTX 3050 4 GB
    ({"vram": 16 * GB, "ram": 32 * GB}, "karta", "karta"),            # duża karta
    ({"vram": 0, "ram": 4 * GB}, None, "procesor"),                    # bez karty, mało RAM
])
def test_urzadzenie_z_profilu(sprzet, ace, sa):
    assert muzyka.urzadzenie(ACE, sprzet) == ace and muzyka.urzadzenie(SA, sprzet) == sa
    assert muzyka.ocena(ACE, sprzet) == {"karta": "ok", "procesor": "procesor", None: "za_duzy"}[ace]


def test_szacunek_czasu_i_katalog():
    assert muzyka.szacowany_czas(ACE, {"vram": 3 * GB, "ram": 12 * GB}, 30) == 126.0
    assert muzyka.szacowany_czas(ACE, {"vram": 0, "ram": 1 * GB}, 30) is None
    ids = {w["id"] for w in muzyka.katalog()}
    assert {"ace-step-1.5-turbo", "stable-audio-3-small-music"} <= ids
    for w in muzyka.katalog():  # każdy wpis ma to, czego potrzebuje serwer i ocena; RTF tylko zmierzone (D96)
        assert {"repo", "plik", "rodzina", "karta_gb", "ram_gb", "pamiec_gb"} <= set(w)
        assert "rtf" in w or w.get("sprawdzone") is False
    niesprawdzony = next(w for w in muzyka.katalog() if w.get("sprawdzone") is False and not w.get("rtf"))
    assert muzyka.szacowany_czas(niesprawdzony, {"vram": 99 * GB, "ram": 99 * GB}, 30) is None
    with pytest.raises(grafika.BladGrafiki):
        muzyka.wpis("nie-ma")


def _cache(folder, repo, plik, blob_nazwa):
    """Struktura pamięci HF: blob + plik w snapshots (twarde dowiązanie zamiast symlinku - działa bez uprawnień)."""
    repo_dir = folder / f"models--{repo.replace('/', '--')}"
    blob = repo_dir / "blobs" / blob_nazwa
    blob.parent.mkdir(parents=True, exist_ok=True)
    blob.write_bytes(b"GGUF" + b"x" * 100)
    cel = repo_dir / "snapshots" / "abc" / plik
    cel.parent.mkdir(parents=True, exist_ok=True)
    os.link(blob, cel)
    return blob, cel


def test_dowiazanie_i_odinstalowanie_jednego_pliku(tmp_path, monkeypatch):
    folder = tmp_path / "muzyka"
    w1 = {"id": "a", "repo": "audio-cpp/audio.cpp-gguf", "plik": "A-GGUF/a-q8_0.gguf"}
    w2 = {"id": "b", "repo": "audio-cpp/audio.cpp-gguf", "plik": "B-GGUF/b-q8_0.gguf"}
    _, plik1 = _cache(folder, w1["repo"], w1["plik"], "h1")
    _cache(folder, w2["repo"], w2["plik"], "h2")
    link = muzyka.plik_dla_audiocpp(plik1, tmp_path / "dowiazania")
    assert link.suffix == ".gguf" and os.path.samefile(link, plik1) and link.parent.name == "A-GGUF"
    link.unlink()  # serwer zwolniony, dowiązania usunięte przed odinstalowaniem
    monkeypatch.setattr(muzyka, "katalog", lambda: [w1, w2])  # test bez prawdziwego polecane.json
    assert muzyka.zainstalowane(folder) == {"a", "b"}
    assert muzyka.odinstaluj(folder, "a") == 104
    assert muzyka.zainstalowane(folder) == {"b"}  # drugi model z tego samego repozytorium zostaje
    muzyka.odinstaluj(folder, "b")
    assert not (folder / "models--audio-cpp--audio.cpp-gguf").exists()  # ostatni plik - całe repozytorium


def test_odinstalowanie_usuwa_blob_ze_wspolnego_magazynu(tmp_path, monkeypatch):
    """D95: HF 2.x trzyma bloby we wspólnym blobs/ folderu (dowiązania twarde) - po odinstalowaniu nie może zostać 7 GB."""
    folder = tmp_path / "muzyka"
    w1 = {"id": "a", "repo": "audio-cpp/audio.cpp-gguf", "plik": "A-GGUF/a-q8_0.gguf"}
    w2 = {"id": "b", "repo": "audio-cpp/audio.cpp-gguf", "plik": "B-GGUF/b-q8_0.gguf"}
    for w, h in ((w1, "aa11"), (w2, "bb22")):
        blob = folder / "blobs" / h[:2] / h
        blob.parent.mkdir(parents=True, exist_ok=True)
        blob.write_bytes(b"GGUF" + b"x" * 100)
        cel = folder / "models--audio-cpp--audio.cpp-gguf" / "snapshots" / "abc" / w["plik"]
        cel.parent.mkdir(parents=True, exist_ok=True)
        os.link(blob, cel)
    monkeypatch.setattr(muzyka, "katalog", lambda: [w1, w2])
    assert muzyka.odinstaluj(folder, "a") == 104
    assert not (folder / "blobs" / "aa" / "aa11").exists() and (folder / "blobs" / "bb" / "bb22").exists()
    muzyka.odinstaluj(folder, "b")
    assert not any(p.is_file() for p in (folder / "blobs").rglob("*"))


def test_zapytanie_wedlug_rodziny():
    """D96: pola Studio -> opcje audio.cpp różne dla rodzin."""
    p = {"opis": "indie pop", "tekst": "[Verse] la", "dlugosc": 30, "ziarno": 7}
    kat = {w["id"]: w for w in muzyka.katalog()}
    assert muzyka.zapytanie(kat["ace-step-1.5-turbo"], p) == {"text": "indie pop", "options": {"seed": 7, "duration_sec": 30, "lyrics": "[Verse] la"}}
    assert muzyka.zapytanie(kat["ace-step-1.5-turbo"], {**p, "tekst": ""})["options"]["enable_thinking"] is False
    assert muzyka.zapytanie(kat["yue2-3b"], p) == {"text": "[Verse] la", "options": {"seed": 7, "style": "indie pop", "cot": "off",
                                                                                  "semantic_max_tokens": 750}}
    assert muzyka.zapytanie(kat["magenta-realtime-2-small"], p) == {"text": "indie pop", "options": {"seed": 7, "duration_sec": 30}}
    with pytest.raises(grafika.BladGrafiki, match="tylko z tekstem"):
        muzyka.zapytanie(kat["minimax-music3"], {**p, "tekst": ""})


def test_dopasowanie_wynikow_i_polecane():
    """D96: oryginał albo paczka GGUF -> modele z katalogu; wspólne repozytorium i inne modele - bez zmian."""
    sprzet = {"vram": 3.5 * GB, "ram": 12 * GB}
    w = muzyka.dopasuj({"id": "google/magenta-realtime-2", "nieobslugiwany": "jeszcze nieobsługiwane"}, sprzet)
    assert w["nieobslugiwany"] is None and w["muzyka"] == ["magenta-realtime-2-small", "magenta-realtime-2-base"] and w["dopasowanie"] == "ok"
    assert muzyka.dopasuj({"id": "audio-cpp/Yue2-3B-GGUF"}, sprzet)["muzyka"] == ["yue2-3b"]
    for inny in ("facebook/musicgen-small", "audio-cpp/audio.cpp-gguf"):
        assert "muzyka" not in muzyka.dopasuj({"id": inny, "nieobslugiwany": "x"}, sprzet)
    import zadania
    assert {p["id"] for p in zadania.polecane("muzyka", sprzet)} == {"ace-step-1.5-turbo", "stable-audio-3-small-music"}


def test_paczka_plikow_kompletna_i_odinstalowana(tmp_path, monkeypatch):
    """D96: model z wielu plików jest zainstalowany dopiero z kompletem; odinstalowanie usuwa wszystkie."""
    folder = tmp_path / "muzyka"
    w = {"id": "p", "repo": "a/Pakiet-GGUF", "plik": "m-q4.gguf", "pliki": ["vae.gguf", "sidecars/c.json"], "rodzina": "yue2"}
    monkeypatch.setattr(muzyka, "katalog", lambda: [w])
    for i, f in enumerate(muzyka.pliki(w)[:-1]):
        _cache(folder, w["repo"], f, f"h{i}")
    assert muzyka.zainstalowane(folder) == set()  # brakuje sidecars/c.json
    _cache(folder, w["repo"], "sidecars/c.json", "h9")
    assert muzyka.zainstalowane(folder) == {"p"}
    assert muzyka.odinstaluj(folder, "p") == 3 * 104 and not (folder / "models--a--Pakiet-GGUF").exists()
