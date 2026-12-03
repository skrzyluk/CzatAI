"""Nagrania w rozmowie (D94): znaczniki i szacunek tokenów, model bez dźwięku, walidacja WAV w API, eksport."""
import base64
import struct

import backend_llamacpp as bl
import silnik as s
from test_api import AtrapaGenerowania, atrapa, klient  # noqa: F401
from test_obrazy import URL, Backend
import app as aplikacja


def wav(sekundy=1.0, czestotliwosc=16000, kanaly=1, bity=16) -> str:
    dane = b"\x00\x00" * int(sekundy * czestotliwosc * kanaly)
    naglowek = (b"RIFF" + struct.pack("<I", 36 + len(dane)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, kanaly, czestotliwosc,
                czestotliwosc * kanaly * bity // 8, kanaly * bity // 8, bity) + b"data" + struct.pack("<I", len(dane)))
    return "data:audio/wav;base64," + base64.b64encode(naglowek + dane).decode()


def test_znaczniki_i_szacunek_tokenow():
    b = Backend("<__media_X__>")
    n10 = wav(10)
    ids = b.tokeny([{"role": "user", "content": "co mówi?", "obrazy": [URL], "nagrania": [n10]}])
    assert ids.tekst == "[user]<__media_X__>\n<__media_X__>\nco mówi?"
    assert ids.obrazy == [URL.split(",")[1], n10.split(",")[1]]  # kolejność znaczników: obrazy, potem nagrania
    tekst = len("[user]\n\nco mówi?")
    assert len(ids) == tekst + bl.TOKENY_OBRAZU + bl.tokeny_nagrania(n10) and 260 <= bl.tokeny_nagrania(n10) <= 290  # ok. 26/s


def test_model_bez_dzwieku_dostaje_znacznik():
    rozmowa = [{"role": "user", "content": "a", "obrazy": [URL], "nagrania": [wav(1)]}]
    assert s.bez_obrazow(rozmowa)[0] == {"role": "user", "content": "[obraz]\n[nagranie]\na"}
    b = Backend("<__media_X__>")
    b.widzi, b.slyszy = True, False  # projektor tylko z obrazem
    assert s.dla_backendu(b, rozmowa)[0] == {"role": "user", "content": "[nagranie]\na", "obrazy": [URL]}
    b.slyszy = True
    assert s.dla_backendu(b, rozmowa) == rozmowa
    assert s.dla_backendu(Backend(None), rozmowa)[0]["content"] == "[obraz]\n[nagranie]\na"
    stare = [{"role": "user", "content": "x", "nagrania": [wav(1)]}, {"role": "assistant", "content": "y"}, {"role": "user", "content": "z"}]
    wynik, pominiete = s.bez_starych_obrazow(stare, lambda w: sum(len(m.get("nagrania") or []) * 100 for m in w), 50)
    assert pominiete == 1 and wynik[0]["content"] == "[nagranie]\nx"


def test_api_przyjmuje_tylko_wav_16k_mono_do_5_minut(atrapa, klient, monkeypatch):  # noqa: F811
    monkeypatch.setattr(aplikacja, "opis_chwili", lambda: "x")
    atrapa.generowanie = AtrapaGenerowania(["ok"])
    dobre = wav(2)
    odp = klient.post("/api/czat", json={"wiadomosci": [{"role": "user", "content": "?", "nagrania": [dobre]}]})
    assert odp.status_code == 200 and atrapa.ostatnie[0][-1]["nagrania"] == [dobre]
    for zle in (wav(1, czestotliwosc=44100), wav(1, kanaly=2), "data:audio/mpeg;base64,SUQz", "data:audio/wav;base64,TVqQAAMAAAAEAAAA//8AALgAAAAAAAAAQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=="):
        assert klient.post("/api/czat", json={"wiadomosci": [{"role": "user", "content": "?", "nagrania": [zle]}]}).status_code == 422
    za_dlugie = [wav(110)] * 3  # 330 s > 5 minut razem
    assert klient.post("/api/czat", json={"wiadomosci": [{"role": "user", "content": "?", "nagrania": za_dlugie}]}).status_code == 422
    assert klient.post("/api/czat", json={"wiadomosci": [{"role": "user", "content": "?", "nagrania": [wav(1)] * 4}]}).status_code == 422


def test_eksport_z_dopiskiem_o_nagraniu(atrapa, klient):  # noqa: F811
    r = klient.post("/api/rozmowy", json={"wiadomosci": [{"role": "user", "content": "posłuchaj",
                                                         "meta": {"nagrania": [{"dane": wav(1), "nazwa": "nagranie", "czas_s": 64.4}]}}]}).json()
    tekst = klient.get(f"/api/rozmowy/{r['id']}/eksport").text
    assert "*[nagranie: nagranie, 1:04]*\nposłuchaj" in tekst and "base64" not in tekst


def test_bez_narzedzi_mediow_przy_nagraniu(atrapa, klient, monkeypatch):  # noqa: F811
    """D94: przy wiadomości z nagraniem model nie dostaje create_image/create_music (Gemma brała nagranie za prośbę o utwór)."""
    monkeypatch.setattr(aplikacja, "opis_chwili", lambda: "x")
    wywolania = []
    monkeypatch.setattr(aplikacja, "_media_rozmowy", lambda: wywolania.append(1))
    for nagrania, oczekiwane in (([wav(1)], []), ([], [1])):
        atrapa.generowanie = AtrapaGenerowania(["ok"])
        wywolania.clear()
        assert klient.post("/api/czat", json={"wiadomosci": [{"role": "user", "content": "?", "nagrania": nagrania}]}).status_code == 200
        assert wywolania == oczekiwane
