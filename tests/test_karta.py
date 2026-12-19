"""Arbiter karty graficznej (D123): D49 (Studio) i D56 (głos) w jednym rejestrze „co oddać czatowi”."""
import threading
import time

import pytest

import karta
import studio

GB = 1024**3


class Czat:
    def __init__(self, na_procesorze=False):
        self.stan, self.model_id, self.na_procesorze = "gotowy", "autor/model", na_procesorze
        self.ostatnie_ladowanie = {"kwantyzacja": "4bit"}
        self.przeniesiono = []

    def wyladuj(self):
        self.stan = "brak"

    def przenies(self, na_procesorze):
        self.przeniesiono.append(na_procesorze)
        self.na_procesorze = na_procesorze
        return True


class Serwer:
    def __init__(self, dziala=False, na_karcie=True):
        self.dziala, self.na_karcie, self.zwolniono = dziala, na_karcie, 0

    def zwolnij(self):
        self.zwolniono += 1
        self.dziala = False


@pytest.fixture
def uklad():
    czat = Czat()
    serwery = {"grafika": Serwer(), "muzyka": Serwer(na_karcie=False), "glos": Serwer()}
    zaladowano, wolna = [], [6 * GB]

    def zaladuj(wraca):
        zaladowano.append(wraca)
        czat.stan, czat.na_procesorze = "gotowy", wraca["na_procesorze"]
        return True
    k = karta.Karta(lambda: czat, lambda: serwery, zaladuj, lambda: wolna[0], wolny_ram=lambda: 32 * GB,
                    ram_czatu=lambda: 5 * GB)
    return k, czat, serwery, zaladowano, wolna


def test_studio_wyladowuje_czat_i_oddaje_go_raz(uklad):
    k, czat, serwery, zaladowano, _ = uklad
    serwery["glos"].dziala = True
    k.zajmij("grafika")
    assert czat.stan == "brak" and serwery["glos"].zwolniono == 1
    assert serwery["muzyka"].zwolniono == 0  # muzyka na procesorze nie trzyma karty
    stan = k.stan()
    assert stan.pop("decyzja")["co"] == "wyladuj"
    assert stan == {"wlasciciel": "grafika", "czat": {"model_id": "autor/model", "kwantyzacja": "4bit",
                                                         "na_procesorze": False, "jak": "wyladuj"},
                         "powod": "Karta graficzna jest zajęta przez Studio.", "pracuje": False, "blad": None}
    k.zajmij("grafika")  # drugi obraz: czat już wyładowany - rejestr zostaje
    assert k.czat["model_id"] == "autor/model"
    assert k.oddaj("grafika")["model_id"] == "autor/model"
    assert k.oddaj("grafika") is None and len(zaladowano) == 1  # podwójne oddanie - czat wraca raz
    assert serwery["grafika"].zwolniono == 2 and k.stan()["wlasciciel"] is None and k.stan()["czat"] is None


def test_czat_wraca_z_ta_sama_kwantyzacja_i_na_to_samo_miejsce(uklad):
    k, czat, _, zaladowano, _ = uklad
    k.zajmij("muzyka")
    k.oddaj("muzyka")
    assert zaladowano[0]["kwantyzacja"] == "4bit" and zaladowano[0]["na_procesorze"] is False


def test_glos_przenosi_czat_na_procesor(uklad):
    k, czat, _, _, _ = uklad
    k.zajmij("glos", 3 * GB)
    k.zajmij("glos", 3 * GB)  # już na procesorze
    assert czat.przeniesiono == [True] and k.wlasciciel == "glos"
    k.oddaj("glos")
    k.oddaj("glos")
    assert czat.przeniesiono == [True, False]


def test_glos_potem_studio_czat_wraca_na_karte(uklad):
    """Błąd 3: głos przeniósł czat na procesor, potem Studio - po Studio czat zostawał na procesorze na stałe."""
    k, czat, serwery, zaladowano, wolna = uklad
    wolna[0] = 0
    k.zajmij("glos", 3 * GB)
    k.zajmij("grafika")  # czat na procesorze zostaje (decyzja użytkownika), głos oddaje kartę
    assert serwery["glos"].zwolniono == 1 and czat.stan == "gotowy" and k.oddaj("glos") is None
    k.oddaj("grafika")
    assert czat.przeniesiono == [True, False] and zaladowano == []


def test_zajety_czat_bez_skutkow_ubocznych(uklad):
    k, czat, serwery, _, _ = uklad
    czat.stan = "generuje"
    serwery["glos"].dziala = True
    with pytest.raises(karta.KartaZajeta) as e:
        k.zajmij("grafika")
    assert e.value.czeka_na == "czat" and serwery["glos"].zwolniono == 0 and k.stan()["wlasciciel"] is None


def test_wybor_uzytkownika_wygrywa(uklad):
    k, _, _, zaladowano, _ = uklad
    k.zajmij("grafika")
    k.czat_recznie()
    assert k.oddaj("grafika") is None and zaladowano == []


def test_sprzataj_oddaje_karte_po_bezczynnosci(uklad, monkeypatch, tmp_path):
    k, czat, serwery, zaladowano, _ = uklad
    grafika = studio.SerwerGrafiki(tmp_path, tmp_path)
    monkeypatch.setattr(studio.SerwerGrafiki, "dziala", property(lambda s: True))
    serwery["grafika"] = grafika
    k.zajmij("grafika")
    k.sprzataj()
    assert k.wlasciciel == "grafika"  # świeżo po pracy
    grafika.ostatnia_praca = time.monotonic() - studio.LIMIT_BEZCZYNNOSCI_S - 1
    k.sprzataj()
    assert k.wlasciciel is None and zaladowano[0]["model_id"] == "autor/model"


def test_wyscig_dwoch_oddan_czat_wraca_raz(uklad):
    k, _, _, zaladowano, _ = uklad
    k.zajmij("grafika")
    start = threading.Barrier(2)

    def oddaj():
        start.wait()
        k.oddaj("grafika")
    watki = [threading.Thread(target=oddaj) for _ in range(2)]
    for w in watki:
        w.start()
    for w in watki:
        w.join(5)
    assert len(zaladowano) == 1


# --- D123: poprawki błędów i zasada konfliktu (testy napisane przed poprawkami) ---

class Pracujacy(Serwer):
    def __init__(self, na_karcie=True):
        super().__init__(dziala=True, na_karcie=na_karcie)
        self.pracuje, self.bezczynny_ = False, False

    def bezczynny(self):
        return self.bezczynny_


def test_bezczynnosc_jednego_silnika_nie_zabija_pracy_drugiego(uklad):
    """Błąd 2: bezczynna muzyka na procesorze zwalniała też grafikę w trakcie obrazu (i przywracała czat)."""
    k, czat, serwery, zaladowano, _ = uklad
    serwery["grafika"], serwery["muzyka"] = Pracujacy(), Pracujacy(na_karcie=False)
    k.zajmij("grafika")
    serwery["grafika"].pracuje, serwery["muzyka"].bezczynny_ = True, True
    k.sprzataj()
    assert serwery["muzyka"].zwolniono == 1 and serwery["grafika"].zwolniono == 0 and zaladowano == []


def test_czat_zaladowany_na_procesor_dla_glosu_wraca_na_karte(uklad):
    """Błąd 4: interfejs ładuje czat na procesor, gdy głos potrzebuje karty - po czytaniu czat wracał tylko na procesor."""
    k, czat, _, _, _ = uklad
    czat.na_procesorze = True
    k.czat_recznie(na_procesorze=True)
    k.oddaj("glos")
    assert czat.przeniesiono == [False]


def test_nieudany_powrot_czatu_zostaje_w_pamieci_i_w_stanie(uklad):
    """Błąd 5: błąd przywrócenia czatu znikał razem z rejestrem (i wątkiem pilnującym)."""
    k, czat, serwery, zaladowano, _ = uklad
    k.zajmij("grafika")
    proby = []

    def nieudane(wraca):
        proby.append(wraca)
        raise RuntimeError("Trwa ładowanie modelu.")
    k.zaladuj_czat = nieudane
    k.oddaj("grafika")
    assert k.stan()["blad"] == "Trwa ładowanie modelu." and k.czat["model_id"] == "autor/model"
    k.zaladuj_czat = lambda wraca: zaladowano.append(wraca) or True
    k.czat_potrzebny()  # następna wiadomość próbuje jeszcze raz
    assert len(proby) == 1 and zaladowano[0]["model_id"] == "autor/model" and k.stan()["blad"] is None


def test_glos_nie_startuje_obok_pracy_studio(uklad):
    """Błąd 6: synteza w czasie pracy Studio uruchamiała drugi proces na karcie; bezczynne Studio oddaje kartę."""
    k, czat, serwery, _, _ = uklad
    serwery["grafika"] = Pracujacy()
    k.zajmij("grafika")
    serwery["grafika"].pracuje = True
    przed = (serwery["glos"].zwolniono, czat.stan, k.stan())
    with pytest.raises(karta.KartaZajeta) as e:
        k.zajmij("glos", 3 * GB)
    assert e.value.czeka_na == "grafika"
    assert (serwery["glos"].zwolniono, czat.stan, k.stan()) == przed  # 409 bez skutków ubocznych (błąd 7)
    serwery["grafika"].pracuje = False
    k.zajmij("glos", 3 * GB)
    assert serwery["grafika"].zwolniono == 1 and k.wlasciciel == "glos"


def test_zaladuj_nie_przerywa_pracy_studio(uklad):
    k, czat, serwery, _, _ = uklad
    serwery["grafika"] = Pracujacy()
    k.zajmij("grafika")
    serwery["grafika"].pracuje = True
    with pytest.raises(karta.KartaZajeta):
        k.czat_recznie(laduje=True)
    assert serwery["grafika"].zwolniono == 0 and k.czat is not None
    serwery["grafika"].pracuje = False
    k.czat_recznie(laduje=True)  # bezczynne Studio oddaje kartę, a czat nie wraca sam - użytkownik ładuje swój
    assert serwery["grafika"].zwolniono == 1 and k.stan()["wlasciciel"] is None and k.czat is None


def test_studio_nie_wyladowuje_czatu_na_procesorze(uklad):
    """Decyzja użytkownika (D123): czat na procesorze zostaje w czasie pracy Studio."""
    k, czat, _, zaladowano, _ = uklad
    czat.na_procesorze = True
    k.zajmij("grafika")
    assert czat.stan == "gotowy" and k.czat is None
    k.oddaj("grafika")
    assert zaladowano == [] and czat.przeniesiono == []


def test_karencja_po_obrazie_w_rozmowie(uklad):
    """D92: karta od razu dla obrazu; czat wraca po 60 s albo od razu po wysłaniu wiadomości."""
    k, czat, _, zaladowano, _ = uklad
    k.zajmij("grafika")
    assert k.oddaj("grafika", po_s=karta.KARENCJA_S) is None and k.wlasciciel == "grafika"
    k.sprzataj()
    assert zaladowano == []
    k.termin -= karta.KARENCJA_S + 1
    k.sprzataj()
    assert len(zaladowano) == 1 and k.wlasciciel is None
    k.zajmij("grafika")
    k.oddaj("grafika", po_s=karta.KARENCJA_S)
    k.czat_potrzebny()
    assert len(zaladowano) == 2


def test_wyjscie_ze_studio_w_trakcie_pracy(uklad):
    """Czat wraca zaraz po końcu obrazu, a nie po 5 min bezczynności."""
    k, czat, serwery, zaladowano, _ = uklad
    serwery["grafika"] = Pracujacy()
    k.zajmij("grafika")
    serwery["grafika"].pracuje = True
    assert k.oddaj("grafika") is None and serwery["grafika"].zwolniono == 0
    k.sprzataj()
    assert zaladowano == []
    with pytest.raises(karta.KartaZajeta) as e:
        k.czat_potrzebny()  # wiadomość w trakcie obrazu: powód zamiast „Najpierw załaduj model”
    assert e.value.czeka_na == "grafika"
    serwery["grafika"].pracuje = False
    k.sprzataj()
    assert serwery["grafika"].zwolniono == 1 and len(zaladowano) == 1


def test_powod_w_stanie(uklad):
    k, _, _, _, _ = uklad
    assert k.stan()["powod"] is None
    k.zajmij("grafika")
    assert "Studio" in k.stan()["powod"]


def test_czat_wraca_na_karte_po_zwolnieniu_pamieci(uklad, monkeypatch):
    k, czat, _, zaladowano, wolna = uklad
    k.potrzeba_czatu = lambda: 4 * GB
    odczyty = iter([1 * GB, 2 * GB, 5 * GB])
    k.wolny_vram = lambda: next(odczyty)
    monkeypatch.setattr(karta.time, "sleep", lambda s: None)
    k.zajmij("grafika")
    k.oddaj("grafika")
    assert len(zaladowano) == 1 and next(odczyty, None) is None  # trzy odczyty NVML, potem ładowanie
    assert karta.karta_wolna(None, 4 * GB) and not karta.karta_wolna(GB, 4 * GB)


def test_czekanie_na_pamiec_ma_limit(uklad, monkeypatch):
    k, czat, _, zaladowano, _ = uklad
    k.potrzeba_czatu, k.wolny_vram = lambda: 4 * GB, lambda: GB  # pamięć trzyma inny program
    monkeypatch.setattr(karta.Karta, "CZEKANIE_S", 0.3)
    k.zajmij("grafika")
    k.oddaj("grafika")
    assert len(zaladowano) == 1


def test_wiadomosc_przy_czacie_wyladowanym_dla_glosu(uklad):
    """Głos wziął kartę od bezczynnego Studio, które wyładowało czat (albo zabrakło RAM na czat obok głosu, D124):
    wiadomość zwalnia głos i przywraca czat na kartę."""
    k, czat, serwery, zaladowano, _ = uklad
    k.zajmij("grafika")
    k.zajmij("glos", 3 * GB)
    k.czat_potrzebny()
    assert zaladowano[0]["na_procesorze"] is False and serwery["glos"].zwolniono == 2 and k.wlasciciel is None
    k.czat_potrzebny()  # już działa - nic
    assert len(zaladowano) == 1


# --- D124: reguła RAM ---

@pytest.mark.parametrize("kto, vram, ram, na_karcie, wolny, wynik", [  # GB, round3/tuner.md; czat Bielik 7B: 5,2 GB
    ("glos", 2.9, 0.5, False, 8, "nic"),      # 1. czat na procesorze albo bez czatu
    ("glos", 0, 0, True, 8, "nic"),           # 2. Supertonic
    ("muzyka", 0, 6, True, 8, "nic"),         # 3. ACE-Step na procesorze
    ("glos", 2.9, 0.5, True, 8, "cpu"),       # 4. 5,7 <= 6
    ("glos", 2.9, 0.5, True, 7, "wyladuj"),   # 5. 5,7 > 5
    ("glos", 2.9, 1.8, True, 9, "cpu"),       # 6. granica: równo wolny - 2 GB
    ("grafika", 3.97, 4.3, True, 8, "wyladuj"),  # 7. FLUX
    ("muzyka", 2.0, 0.5, True, 8, "wyladuj"),    # 8. Stable Audio small na karcie: czat na procesor tylko dla głosu
])
def test_decyzja_tabela(kto, vram, ram, na_karcie, wolny, wynik):
    assert karta.decyzja(kto, int(vram * GB), int(ram * GB), na_karcie, int(5.2 * GB), int(wolny * GB)) == wynik


def test_decyzja_granica_co_do_bajta():
    wolny = 9 * GB
    zapas = wolny - karta.REZERWA_RAM_MIN - int(5.2 * GB)  # tyle RAM może zająć głos, żeby czat zmieścił się obok
    assert karta.decyzja("glos", 3 * GB, zapas, True, int(5.2 * GB), wolny) == "cpu"
    assert karta.decyzja("glos", 3 * GB, zapas + 1, True, int(5.2 * GB), wolny) == "wyladuj"


def test_za_malo_ram_na_czat_obok_glosu(uklad, capsys):
    k, czat, _, _, _ = uklad
    k.wolny_ram = lambda: 6 * GB  # 5 GB czatu + 0,5 GB głosu > 6 - 2
    k.zajmij("glos", 3 * GB)
    assert czat.stan == "brak" and czat.przeniesiono == []
    d = k.stan()["decyzja"]
    assert d["co"] == "wyladuj" and d["wolny_ram"] == 6 * GB and d["ram_czatu"] == 5 * GB  # liczby w statusie
    assert "wyladuj" in capsys.readouterr().out  # i w logu
