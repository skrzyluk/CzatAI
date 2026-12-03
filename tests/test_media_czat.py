"""M5 (D92): obraz i muzyka w rozmowie - narzędzia modelu, karta zgody z poprawkami, wynik kończy odpowiedź."""
import threading

import internet
import media_czat
from test_internet import Silnik, Zgody

OBRAZ = {"repo": "a/sdxl", "nazwa": "sdxl", "rozmiar": "512×512"}
MUZYKA = {"id": "ace", "nazwa": "ACE-Step", "wokal": True, "gdzie": "procesor", "czas_30s": 126}


def media(wywolania, blad=None):
    def obraz(prompt, stop):
        wywolania.append(("obraz", prompt))
        yield "media_postep", {"rodzaj": "obraz", "krok": 2, "krokow": 4}
        if blad:
            raise RuntimeError(blad)
        return {"rodzaj": "obraz", "id": "20261107-120000-aaaaaa", "repo": "a/sdxl", "opis": prompt}

    def muzyka(styl, tekst, dlugosc, stop):
        wywolania.append(("muzyka", styl, tekst, dlugosc))
        yield "media_postep", {"rodzaj": "muzyka", "uplynelo_s": 5}
        return {"rodzaj": "muzyka", "id": "20261107-120000-bbbbbb", "opis": styl, "tekst": tekst, "dlugosc": dlugosc}
    return media_czat.MediaRozmowy(OBRAZ, MUZYKA, obraz, muzyka)


def test_plan_narzedzi_i_instrukcja():
    m = media([])
    assert m.narzedzia == ("create_image", "create_music")
    p = internet.przygotuj('{"name": "narysuj", "arguments": {"prompt": "a fox"}}', media=m)
    assert p["media"] == "obraz" and p["zgoda"] and p["karta"]["opis"] == "a fox" and p["karta"]["model"] == "sdxl"
    p = internet.przygotuj('{"name": "create_music", "arguments": {"style": "pop", "lyrics": "[Verse] la", "duration": 50}}', media=m)
    assert p["dlugosc"] == 60 and p["tekst"] == "[Verse] la" and p["karta"]["gdzie"] == "procesor"
    assert "blad" in internet.przygotuj('{"name": "create_image", "arguments": {}}', media=m)
    tylko_obraz = media_czat.MediaRozmowy(OBRAZ, None, None, None)
    assert tylko_obraz.narzedzia == ("create_image",)
    assert "blad" in internet.przygotuj('{"name": "create_music", "arguments": {"style": "pop"}}', media=tylko_obraz)
    systemowa = internet.z_instrukcja([{"role": "user", "content": "x"}], siec=False, media=m)[0]["content"]
    assert "create_image(prompt)" in systemowa and "create_music(style, lyrics, duration)" in systemowa and "create_image" in systemowa.split("Dostępne")[0]


def test_rozmowa_obraz_za_zgoda_z_poprawka_konczy_odpowiedz():
    wywolania = []
    zgody = Zgody(None)
    blok = 'Tworzę lisa.<tool_call>{"name": "create_image", "arguments": {"prompt": "a fox"}}</tool_call>'
    silnik = Silnik([[blok], ["nie powinno być drugiego generowania"]])

    def decyzja():
        while not zgody._czekajace:
            pass
        nr = next(iter(zgody._czekajace))
        zgody.rozstrzygnij(nr, True, {"opis": "a red fox in snow", "tekst": "", "dlugosc": None})
    threading.Thread(target=decyzja, daemon=True).start()
    zdarzenia = list(internet.rozmowa(silnik, [{"role": "user", "content": "narysuj lisa"}], {}, threading.Event(),
                                      zgody=zgody, siec=False, media=media(wywolania)))
    typy = [t for t, _ in zdarzenia]
    karta = next(d for t, d in zdarzenia if t == "zgoda")
    assert karta["rodzaj"] == "media" and karta["typ"] == "obraz" and karta["opis"] == "a fox"
    assert wywolania == [("obraz", "a red fox in snow")]  # poprawiony opis z karty
    assert "media_postep" in typy and typy.index("media") < typy.index("koniec") and len(silnik.wywolania) == 1
    assert next(d for t, d in zdarzenia if t == "media")["id"] == "20261107-120000-aaaaaa"


def test_odmowa_i_blad_wracaja_do_modelu():
    for decyzja, blad in ((False, None), (True, "brak pamięci")):
        wywolania = []
        blok = '<tool_call>{"name": "create_music", "arguments": {"style": "pop"}}</tool_call>'
        silnik = Silnik([[blok], ["Dobrze, bez utworu."]])
        m = media(wywolania, blad)
        if blad:  # błąd przy tworzeniu obrazu - sprawdzamy na narzędziu obrazu
            blok = '<tool_call>{"name": "create_image", "arguments": {"prompt": "x"}}</tool_call>'
            silnik = Silnik([[blok], ["Nie udało się."]])
        zdarzenia = list(internet.rozmowa(silnik, [{"role": "user", "content": "zrób"}], {}, threading.Event(),
                                          zgody=Zgody(decyzja), siec=False, media=m))
        krok = next(d for t, d in zdarzenia if t == "krok")
        assert not krok["ok"] and "media" not in [t for t, _ in zdarzenia] and len(silnik.wywolania) == 2
        ostatnia = silnik.wywolania[1][-1]["content"]
        assert ("nie chce" in ostatnia) if not decyzja else ("brak pamięci" in ostatnia)


def test_znacznik_tool_response_przed_golym_json_ukryty():
    """D92: Bielik 7B pisał „<tool_response>” przed gołym JSON-em wywołania - nie może trafić do odpowiedzi."""
    from test_internet import Gen
    for fragmenty, widac in (([f"Tworzę.\n<tool_res", 'ponse>{"name": "create_music", "arguments": {"style": "x"}}'], "Tworzę.\n"),
                             (["Tekst <tool_response> zwykły."], "Tekst <tool_response> zwykły.")):
        g = internet._strumien(Gen(fragmenty), threading.Event())
        pokazane = []
        try:
            while True:
                pokazane.append(next(g)[1])
        except StopIteration:
            pass
        assert "".join(pokazane) == widac
