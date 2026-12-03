"""Testy głosu: tekst do czytania, fragmenty, nagranie do rozpoznania (D84), katalog modeli, instalacja i rozpoznanie."""
from pathlib import Path

import pytest

import glos
from bezpieczenstwo import nie_pickle

GB = 1024**3


class TestTekstDoCzytania:
    def test_pomija_kod_i_znaczniki(self):
        md = ("# Nagłówek\n**Test dymny** to _szybki_ test. Zobacz [dokumentację](https://x.pl/a).\n\n"
              "```python\nprint('x')\n```\n- punkt pierwszy\n- punkt `drugi`\n> cytat\n")
        t = glos.tekst_do_czytania(md)
        assert "print" not in t and "```" not in t and "Fragment kodu pominięty" in t
        assert "Nagłówek" in t and "Test dymny to szybki test" in t and "dokumentację" in t
        assert "https" not in t and "**" not in t and "#" not in t and "`" not in t and ">" not in t
        assert "punkt pierwszy" in t and "punkt drugi" in t

    def test_tabela_i_nieskonczony_blok_kodu(self):
        t = glos.tekst_do_czytania("| Miasto | Ludność |\n|---|---|\n| Kraków | 800 tys. |\n```js\nniedokończony")
        assert "Kraków" in t and "---" not in t and "niedokończony" not in t

    def test_adres_jako_slowo_link(self):
        assert glos.tekst_do_czytania("Wejdź na https://huggingface.co/x teraz.") == "Wejdź na link teraz."


class TestFragmenty:
    def test_laczy_krotkie_zdania_do_limitu(self):
        f = glos.podziel_na_fragmenty("Ala ma kota. Kot ma Alę. " * 20, maks=100)
        assert all(len(x) <= 100 for x in f) and len(f) >= 4
        assert " ".join(f).count("Ala ma kota.") == 20

    def test_dzieli_bardzo_dlugie_zdanie(self):
        f = glos.podziel_na_fragmenty("słowo, " * 200, maks=120)
        assert all(len(x) <= 121 for x in f) and len(f) > 5

    def test_pusty(self):
        assert glos.podziel_na_fragmenty("  \n ") == []


def test_wzorce_instalacji():
    repo, wzorce = glos.wzorce_instalacji("mowa", "chatterbox")
    assert repo == "audio-cpp/audio.cpp-gguf" and wzorce == ["Chatterbox-GGUF/chatterbox-q8_0.gguf"]
    assert glos.wzorce_instalacji("mowa", "parakeet")[1] == ["Parakeet-TDT-0.6B-v3-GGUF/parakeet-tdt-0.6b-v3-q8_0.gguf"]
    with pytest.raises(glos.BladGlosu):
        glos.wzorce_instalacji("x", "chatterbox")  # nieznany rodzaj


def test_nie_pickle(tmp_path):
    (tmp_path / "ct2.bin").write_bytes(b"\x06\x00\x00\x00reszta")
    (tmp_path / "pickle.bin").write_bytes(b"\x80\x04\x95")
    (tmp_path / "torch.bin").write_bytes(b"PK\x03\x04")
    assert nie_pickle(tmp_path / "ct2.bin")
    assert not nie_pickle(tmp_path / "pickle.bin") and not nie_pickle(tmp_path / "torch.bin")


def test_nagranie_16k():
    """D84: nagranie z przeglądarki (tu WAV 24 kHz z glosy/) jako WAV 16 kHz mono dla Parakeeta."""
    import wave
    wav, sekundy = glos.nagranie_16k((glos.FOLDER_PROBEK / "bas.wav").read_bytes())
    with wave.open(__import__("io").BytesIO(wav)) as w:
        assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (16000, 1, 2)
        assert abs(w.getnframes() / 16000 - sekundy) < 0.01 and sekundy > 1
    for zle in (b"", b"to nie jest nagranie"):
        with pytest.raises(glos.BladGlosu):
            glos.nagranie_16k(zle)


@pytest.mark.parametrize("tekst,oczekiwany", [
    ("Haha, no weź! (śmiech) Serio?", "Haha, no weź! Serio?"),
    ("Kochanie (uśmiecham się czule), tęskniłam.", "Kochanie, tęskniłam."),
    ("*zastanawia się* Hmm, może tak.", "Hmm, może tak."),
    ("Super (ha ha)!", "Super!"),
    ("Pytanie (pyta z ciekawością): co dalej?", "Pytanie: co dalej?"),
    ("Kup 2 kg (np. 5 kg też ok).", "Kup 2 kg (np. 5 kg też ok)."),  # zwykłe nawiasy zostają
    ("Mocne strony (Strengths) i słabe.", "Mocne strony (Strengths) i słabe."),
    ("To jest *bardzo* ważne, a to **mocne**.", "To jest *bardzo* ważne, a to **mocne**."),
    ("Wynik (patrz niżej).", "Wynik (patrz niżej)."),
    ("Kod `print(\"(ha ha)\")` zostaje.", "Kod `print(\"(ha ha)\")` zostaje."),
])
def test_bez_opisow_emocji_w_nawiasach(tekst, oczekiwany):
    """D79: emocje wyraża głos - opisy w nawiasach i gwiazdkach znikają z tekstu i z czytania."""
    assert glos.bez_didaskaliow(tekst) == oczekiwany
    assert "(śmiech)" not in glos.tekst_do_czytania("Haha (śmiech) dobre!")


def test_prompt_postaci_bez_didaskaliow():
    import rodzaje
    tekst = rodzaje.prompt_rodzaju("przyjacielska", {}, "m")
    assert "(hahaha)" not in tekst and rodzaje.BEZ_DIDASKALIOW in tekst
    zapisane = {"przyjacielska": {"opis": rodzaje.STARE_OPISY["przyjacielska"], "imie": "Kuba"},
                "milosna": {"opis": "mój własny opis (hahaha)"}}
    po = rodzaje.bez_starych_opisow(zapisane)
    assert po["przyjacielska"]["opis"] == rodzaje.DOMYSLNE_RODZAJE["przyjacielska"]["opis"] and po["przyjacielska"]["imie"] == "Kuba"
    assert po["milosna"]["opis"] == "mój własny opis (hahaha)"  # zmienionego przez użytkownika nie ruszamy


def test_wybor_urzadzenia_rozpoznawania():
    """D84: karta zintegrowana (IGPU), a bez niej procesor - nigdy karta osobna (zostaje dla czatu i głosu)."""
    import mowa
    lista = ('available_devices=3\nVulkan:0 "Intel(R) UHD Graphics" [IGPU]\n'
             'Vulkan:1 "NVIDIA GeForce RTX 3050 Laptop GPU" [GPU]\nCPU:0 "13th Gen Intel(R) Core(TM) i7" [CPU]\n')
    assert mowa.karta_z_listy(lista) == 1 and mowa.karta_z_listy(lista, "IGPU") == 0
    assert mowa.nazwa_karty(lista, 0) == "Intel(R) UHD Graphics"
    s = mowa.SerwerRozpoznawania(Path("."), Path("."))
    s.lista_urzadzen = lambda exe: lista
    k = s._konfiguracja(Path("x.exe"), Path("m.gguf"))
    assert (k["backend"], k["device"]) == ("vulkan", 0) and k["models"][0]["family"] == "parakeet_tdt"
    assert s._urzadzenie == "zintegrowana karta (Intel(R) UHD Graphics)"
    s.lista_urzadzen = lambda exe: 'Vulkan:0 "NVIDIA GeForce RTX 3050 Laptop GPU" [GPU]\n'
    k = s._konfiguracja(Path("x.exe"), Path("m.gguf"))
    assert k["backend"] == "cpu" and "device" not in k and s._urzadzenie == "procesor"


def test_puste_nagranie_bez_uruchamiania_serwera(tmp_path):
    import io
    import wave

    import mowa
    cisza = io.BytesIO()
    with wave.open(cisza, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\x00\x00" * 800)  # 0,05 s
    s = mowa.SerwerRozpoznawania(tmp_path, tmp_path)
    assert s.rozpoznaj(cisza.getvalue())["uwaga"] == "Nagranie jest puste." and not s.dziala



# --- D103: model czytania do wyboru ---

def test_modele_czytania_i_glos_zastepczy():
    czytanie = glos.modele_czytania()
    assert set(czytanie) == {"chatterbox", "supertonic", "audio8"} and "parakeet" not in czytanie
    assert glos.wzorce_instalacji("mowa", "audio8") == ("audio-cpp/Audio8-TTS-Realistic-0.6b-GGUF",
                                                        ["audio8-tts-realistic-0.6b-q8_0.gguf"])
    assert glos.glos_modelu("supertonic", "baryton", "k") == "F1" and glos.glos_modelu("supertonic", "M4") == "M4"
    assert glos.glos_modelu("chatterbox", "F2", "m") == "baryton"
    assert all(glos.tekst_probki(g) for g in glos.GLOSY_PROBEK)  # Audio8 klonuje głos tylko z tekstem próbki
    assert {"M1", "F5", "bas"} <= set(glos.WSZYSTKIE_GLOSY)


def test_wynik_wyszukiwarki_mowy_do_zainstalowania():
    sprzet = {"vram": int(3.7 * 1024**3), "ram": 8 * 1024**3}
    w = glos.dopasuj_wynik({"id": "Supertone/supertonic-3", "nieobslugiwany": "jeszcze nieobsługiwane"}, sprzet)
    assert (w["glos"], w["nieobslugiwany"], w["dopasowanie"]) == ("supertonic", None, "ok")  # procesor - karta wolna
    assert glos.dopasuj_wynik({"id": "Edge0/Audio8-TTS-Realistic-0.6b"}, {"vram": 2 * 1024**3, "ram": 0})["dopasowanie"] == "za_duzy"
    obcy = {"id": "hexgrad/Kokoro-82M", "nieobslugiwany": "x"}
    assert glos.dopasuj_wynik(obcy, sprzet) == obcy
    assert "glos" not in glos.dopasuj_wynik({"id": glos.REPO_MOWY}, sprzet)  # wspólne repozytorium wielu modeli


def test_konfiguracja_serwera_dla_modelu(tmp_path):
    import mowa
    s = mowa.SerwerMowy(tmp_path, tmp_path)
    s.lista_urzadzen = lambda exe: 'Vulkan:0 "Intel" [IGPU]\nVulkan:1 "NVIDIA" [GPU]\n'
    k = s._konfiguracja(Path("x.exe"), Path("m.gguf"))
    assert (k["backend"], k["device"], k["models"][0]["family"]) == ("vulkan", 1, "chatterbox")
    assert k["models"][0]["session_options"]
    s.MODEL = "supertonic"
    k = s._konfiguracja(Path("x.exe"), Path("m.gguf"))
    assert k["backend"] == "cpu" and "device" not in k and k["models"][0] == {
        "id": "supertonic", "family": "supertonic", "path": "m.gguf", "task": "tts", "mode": "offline"}
    s.MODEL = "audio8"
    s.lista_urzadzen = lambda exe: 'Vulkan:0 "Intel" [IGPU]\n'
    with pytest.raises(glos.BladGlosu, match="Supertonic"):  # bez karty: podpowiedź modelu na procesorze
        s._konfiguracja(Path("x.exe"), Path("m.gguf"))
    with pytest.raises(glos.BladGlosu, match="Nieznany głos"):
        s.syntezuj("Cześć", "baryton", 1.0, model="supertonic")
