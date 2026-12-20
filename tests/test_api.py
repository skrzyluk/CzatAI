"""Testy API z atrapą silnika (bez ładowania modelu)."""
import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient

import app as aplikacja
from silnik import BladSilnika, Zajety


class AtrapaGenerowania:
    def __init__(self, fragmenty, blad=None):
        self.info = {"tokeny_promptu": 12, "kontekst": 8192, "usuniete": 0}
        self.fragmenty = fragmenty
        self.blad = blad
        self.zatrzymane = False

    def zatrzymaj(self):
        self.zatrzymane = True

    def __iter__(self):
        for f in self.fragmenty:
            yield "token", f
        if self.blad:
            raise self.blad
        yield "koniec", {"tokeny": len(self.fragmenty), "czas": 0.1, "tok_s": 30.0, "przerwano": False}


class AtrapaSilnika:
    kontekst = 8192

    def __init__(self):
        self.generowanie = None
        self.wyjatek = None
        self.zaladowano = None
        self.zatrzymano = False

    def generuj(self, wiadomosci, parametry, kontynuacja=""):
        if self.wyjatek:
            raise self.wyjatek
        self.ostatnie, self.kontynuacja = (wiadomosci, parametry), kontynuacja
        return self.generowanie

    def policz_tokeny(self, wiadomosci):
        return 7 * len(wiadomosci)

    def limit_promptu(self, parametry=None):
        return self.kontekst - 1024

    model_id = "autor/zaladowany"
    stan = "gotowy"

    def status(self):
        return {"stan": "gotowy", "model_id": self.model_id, "kwantyzacja": "brak", "kontekst": 8192,
                "blad": None, "cuda": True, "gpu": "Test", "ram": {"uzyte": 1, "calkowite": 2},
                "vram": {"uzyte": 1, "calkowite": 4 * 1024**3}}

    na_procesorze = False
    ostatnie_ladowanie = None  # D123: z kwantyzacją do przywrócenia czatu

    def zaladuj_w_tle(self, model_id, folder, kwantyzacja, max_kontekst=8192, zaufaj_kodowi=False, na_procesorze=False):
        self.zaladowano = (model_id, folder, kwantyzacja)
        self.na_procesorze = na_procesorze
        self.max_kontekst = max_kontekst
        self.zaufano = zaufaj_kodowi

    def przenies(self, na_procesorze):
        self.przeniesiono = getattr(self, "przeniesiono", []) + [na_procesorze]
        self.na_procesorze = na_procesorze
        return True

    def wyladuj(self):
        raise Zajety("Model generuje odpowiedź.")

    def stop(self):
        self.zatrzymano = True


PROFIL_TESTOWY = {"wersja": 2, "typ": "cuda", "rdzenie_wydajne": 4, "gpu": "Test GPU", "vram_calkowite": 4 * 1024**3, "vram_budzet": int(3.7 * 1024**3),
                  "ram_calkowite": 16 * 1024**3, "ram_budzet": 8 * 1024**3, "zmiana": None}


@pytest.fixture
def atrapa(monkeypatch, tmp_path):
    s = AtrapaSilnika()
    monkeypatch.setattr(aplikacja, "silnik", s)
    monkeypatch.setattr(aplikacja, "karta_", aplikacja.nowa_karta())  # D123: bez stanu karty z innych testów
    monkeypatch.setattr(aplikacja, "wolny_vram", lambda: None)  # nie prawdziwa karta (arbiter czeka na wolną pamięć)
    monkeypatch.setattr(aplikacja, "wolny_ram", lambda: 32 * 1024**3)  # D124: nie prawdziwy RAM komputera
    monkeypatch.setattr(aplikacja, "_media_rozmowy", lambda: None)  # D92: bez zależności od modeli na tym komputerze
    # profil sprzętu i baza nie mogą trafić do prawdziwego folderu dane/
    monkeypatch.setattr(aplikacja, "PLIK_SPRZETU", tmp_path / "sprzet.json")
    monkeypatch.setattr(aplikacja, "_profil", dict(PROFIL_TESTOWY))
    baza_testowa = aplikacja.Baza(tmp_path / "czatai.db")
    monkeypatch.setattr(aplikacja, "_baza", baza_testowa)
    monkeypatch.setattr(aplikacja, "DOMYSLNE_USTAWIENIA",
                        {**aplikacja.DOMYSLNE_USTAWIENIA, "folder_modeli": str(tmp_path / "modele"),
                         "kalkulator": False})  # zwykła ścieżka czatu; kalkulator (D112) - osobny test
    yield s
    baza_testowa.zamknij()


@pytest.fixture
def klient():
    # Host i nagłówek jak z interfejsu - inaczej straż hosta odrzuci żądanie
    return TestClient(aplikacja.app, base_url=f"http://127.0.0.1:{aplikacja.PORT}", headers={"X-CzatAI": "1"})


def test_straz_hosta_odrzuca_obce_strony(atrapa, monkeypatch):
    monkeypatch.delenv("CZATAI_BEZ_STRAZY", raising=False)
    obcy = TestClient(aplikacja.app, base_url="http://zly.pl")  # DNS rebinding: obca domena wskazuje na 127.0.0.1
    assert obcy.get("/api/ustawienia").status_code == 400
    swoj = TestClient(aplikacja.app, base_url=f"http://127.0.0.1:{aplikacja.PORT}")
    assert swoj.get("/api/ustawienia", headers={"Origin": "http://zly.pl"}).status_code == 403
    assert swoj.put("/api/ustawienia", json={"internet": True}).status_code == 403  # bez X-CzatAI
    assert swoj.put("/api/ustawienia", json={"internet": True}, headers={"X-CzatAI": "1"}).status_code == 200


def zdarzenia(tekst):
    wynik = []
    for blok in tekst.strip().split("\n\n"):
        linie = dict(linia.split(": ", 1) for linia in blok.split("\n"))
        wynik.append((linie["event"], json.loads(linie["data"])))
    return wynik


def test_czat_strumien(atrapa, klient, monkeypatch):
    monkeypatch.setattr(aplikacja, "opis_chwili", lambda: "niedziela, 2 listopada 2026, godz. 15:42")
    atrapa.generowanie = AtrapaGenerowania(["Cześć", ",\nświecie"])
    odp = klient.post("/api/czat", json={"wiadomosci": [{"role": "user", "content": "hej"}]})
    assert odp.status_code == 200
    assert odp.headers["content-type"].startswith("text/event-stream")
    z = zdarzenia(odp.text)
    assert z[0] == ("start", atrapa.generowanie.info)
    assert z[1:3] == [("token", "Cześć"), ("token", ",\nświecie")]
    assert z[3][0] == "koniec"
    assert atrapa.generowanie.zatrzymane  # sprzątanie po zakończeniu strumienia
    wiadomosci, parametry = atrapa.ostatnie
    assert wiadomosci == [{"role": "user", "content": "(Teraz jest niedziela, 2 listopada 2026, godz. 15:42.)\nhej",
                           "obrazy": [], "nagrania": []}]  # D67, D94
    assert parametry["temperature"] == 0.7


def test_czat_blad_w_trakcie(atrapa, klient):
    atrapa.generowanie = AtrapaGenerowania(["a"], blad=BladSilnika("Zabrakło pamięci GPU"))
    z = zdarzenia(klient.post("/api/czat", json={"wiadomosci": [{"role": "user", "content": "x"}]}).text)
    assert z[-1] == ("blad", {"komunikat": "Zabrakło pamięci GPU"})


def test_czat_zajety_409(atrapa, klient):
    atrapa.wyjatek = Zajety("Model już generuje odpowiedź.")
    odp = klient.post("/api/czat", json={"wiadomosci": [{"role": "user", "content": "x"}]})
    assert odp.status_code == 409
    assert odp.json()["detail"] == "Model już generuje odpowiedź."


def test_czat_brak_modelu_400(atrapa, klient):
    atrapa.wyjatek = BladSilnika("Najpierw załaduj model.")
    assert klient.post("/api/czat", json={"wiadomosci": [{"role": "user", "content": "x"}]}).status_code == 400


def test_czat_z_internetem(atrapa, klient, monkeypatch):
    assert klient.get("/api/ustawienia").json()["internet"] is False  # domyślnie wyłączony
    assert klient.put("/api/ustawienia", json={"internet": True}).json()["internet"] is True
    odpowiedzi = [AtrapaGenerowania(['<tool_call>{"name":"search","arguments":{"query":"x"}}</tool_call>']),
                  AtrapaGenerowania(["Gotowe"])]
    atrapa.generuj = lambda wiadomosci, parametry: odpowiedzi.pop(0)
    monkeypatch.setattr(aplikacja.internet, "wykonaj", lambda plan, limit: ({"opis": "Szukam: x", "ok": True}, "wynik"))
    z = zdarzenia(klient.post("/api/czat", json={"wiadomosci": [{"role": "user", "content": "?"}]}).text)
    assert [t for t, _ in z] == ["start", "krok", "token", "koniec"]
    assert z[2][1] == "Gotowe" and z[3][1]["kroki"] == 1
    assert not atrapa.zatrzymano  # zakończona normalnie: nie przerywa cudzego generowania
    odp = klient.post("/api/czat/zgoda", json={"id": "0" * 32, "zezwol": True})
    assert odp.status_code == 404  # nic nie czeka na decyzję
    assert klient.post("/api/czat/zgoda", json={"id": "zly", "zezwol": True}).status_code == 422
    atrapa.wyjatek = Zajety("Model już generuje odpowiedź.")
    del atrapa.generuj
    assert klient.post("/api/czat", json={"wiadomosci": [{"role": "user", "content": "x"}]}).status_code == 409


def test_czat_walidacja_parametrow(atrapa, klient):
    odp = klient.post("/api/czat", json={"wiadomosci": [{"role": "user", "content": "x"}],
                                          "parametry": {"temperature": 5}})
    assert odp.status_code == 422


def test_czat_stop(atrapa, klient):
    assert klient.post("/api/czat/stop").json() == {"ok": True}
    assert atrapa.zatrzymano


def test_odrzucony_czat_z_internetem_nie_odbiera_przycisku_stop(atrapa, klient, monkeypatch):
    trwajacy = aplikacja.threading.Event()  # pętla narzędzi czatu, który już odpowiada (np. w innej karcie)
    monkeypatch.setattr(aplikacja, "_stop_czatu", trwajacy)
    klient.put("/api/ustawienia", json={"internet": True})
    atrapa.wyjatek = Zajety("Model już generuje odpowiedź.")
    assert klient.post("/api/czat", json={"wiadomosci": [{"role": "user", "content": "x"}]}).status_code == 409
    klient.post("/api/czat/stop")
    assert trwajacy.is_set()


def test_tokeny(atrapa, klient):
    odp = klient.post("/api/tokeny", json={"wiadomosci": [{"role": "user", "content": "a"}] * 3})
    assert odp.json() == {"tokeny": 21, "kontekst": 8192}


@pytest.fixture
def foldery(monkeypatch, tmp_path):
    monkeypatch.setattr(aplikacja, "FOLDER_MODELI", tmp_path / "modele")
    monkeypatch.setattr(aplikacja, "FOLDER_METADANYCH", tmp_path / "meta")
    (tmp_path / "modele").mkdir()
    return tmp_path


def test_zaladuj_nieznany_model_404(atrapa, klient, foldery):
    odp = klient.post("/api/silnik/zaladuj", json={"model_id": "autor/nie-ma"})
    assert odp.status_code == 404
    assert atrapa.zaladowano is None


def test_zaladuj(atrapa, klient, foldery):
    from tests.test_modele import zrob_model
    snapshot = zrob_model(foldery / "modele", "autor/model")
    odp = klient.post("/api/silnik/zaladuj", json={"model_id": "autor/model", "kwantyzacja": "4bit"})
    assert odp.status_code == 202
    assert atrapa.zaladowano == ("autor/model", snapshot, "4bit")
    assert atrapa.zaufano is False and atrapa.na_procesorze is False
    klient.post("/api/silnik/zaladuj", json={"model_id": "autor/model", "na_procesorze": True})
    assert atrapa.na_procesorze is True  # D56: czytanie włączone - karta dla głosu


def test_zaladuj_model_z_kodem_wymaga_zgody(atrapa, klient, foldery):
    from tests.test_modele import zrob_model
    snapshot = zrob_model(foldery / "modele", "autor/kod")
    (snapshot / "config.json").write_text('{"auto_map": {"AutoModelForCausalLM": "m.M"}}')
    assert klient.post("/api/silnik/zaladuj", json={"model_id": "autor/kod"}).status_code == 409
    aplikacja.modele.zapisz_metadane(foldery / "meta", "autor/kod", {"zgoda_na_kod": True})
    assert klient.post("/api/silnik/zaladuj", json={"model_id": "autor/kod"}).status_code == 202
    assert atrapa.zaufano is True


def test_lista_modeli(atrapa, klient, foldery):
    from tests.test_modele import zrob_model
    zrob_model(foldery / "modele", "autor/model")
    dane = klient.get("/api/modele").json()
    assert [m["id"] for m in dane["modele"]] == ["autor/model"]
    assert dane["wolne"] > 0 and "zajete" in dane


def test_odinstaluj_zaladowany_409(atrapa, klient, foldery):
    from tests.test_modele import zrob_model
    zrob_model(foldery / "modele", "autor/zaladowany")
    assert klient.delete("/api/modele/autor/zaladowany").status_code == 409


def test_odinstaluj(atrapa, klient, foldery):
    from tests.test_modele import zrob_model
    zrob_model(foldery / "modele", "autor/model")
    assert klient.delete("/api/modele/autor/model").status_code == 200
    assert klient.get("/api/modele").json()["modele"] == []
    assert klient.delete("/api/modele/autor/model").status_code == 404


def test_szczegoly_lokalne(atrapa, klient, foldery):
    from tests.test_modele import zrob_model
    zrob_model(foldery / "modele", "autor/model")
    d = klient.get("/api/modele/szczegoly", params={"id": "autor/model"}).json()
    assert d["id"] == "autor/model" and d["zainstalowany"] is True
    assert klient.get("/api/modele/szczegoly", params={"id": "autor/nie-ma"}).status_code == 404


def test_szukaj_bez_internetu_503(atrapa, klient, monkeypatch):
    def brak_sieci(*a, **k):
        raise ConnectionError("brak sieci")
    monkeypatch.setattr(aplikacja.modele, "szukaj", brak_sieci)
    odp = klient.get("/api/hf/szukaj", params={"q": "qwen"})
    assert odp.status_code == 503
    assert "internetu" in odp.json()["detail"]


def test_szukaj_dociaga_brakujace_ikony(atrapa, klient, foldery, monkeypatch):
    import modele
    from tests.test_modele import zrob_model
    zrob_model(foldery / "modele", "radek/bielik-GGUF")
    zrob_model(foldery / "modele", "autor/z-logo")
    modele.zapisz_ikone(foldery / "meta", "autor/z-logo", b"\x89PNG\r\n\x1a\nstare")
    monkeypatch.setattr(aplikacja, "_ikony_sprawdzone", set())
    monkeypatch.setattr(aplikacja.modele, "szukaj", lambda *a, **k: {"wyniki": [], "wiecej": False})
    pytane = []
    monkeypatch.setattr(aplikacja.hf, "model_info", lambda repo, token: pytane.append(repo) or type(
        "Info", (), {"card_data": {"base_model": "speakleash/Bielik"} if repo == "radek/bielik-GGUF" else {}})())
    monkeypatch.setattr(aplikacja.modele, "pobierz_awatar", lambda konto, sesja: b"\x89PNG\r\n\x1a\n" + konto.encode())

    class OdRazu:  # wątek wykonany w miejscu: test bez czekania
        def __init__(self, target, daemon):
            self.target = target

        def start(self):
            self.target()
    monkeypatch.setattr(aplikacja.threading, "Thread", OdRazu)

    assert klient.get("/api/hf/szukaj").status_code == 200
    assert modele.plik_ikony(foldery / "meta", "radek/bielik-GGUF").read_bytes().endswith(b"speakleash")
    assert modele.plik_ikony(foldery / "meta", "autor/z-logo").read_bytes().endswith(b"stare")  # istniejące zostaje
    klient.get("/api/hf/szukaj")
    assert pytane == ["radek/bielik-GGUF", "speakleash/Bielik"]  # drugie wyszukiwanie nie pyta HF ponownie


def test_szukaj_jak_z_przegladarki(atrapa, klient, foldery, monkeypatch):
    """Zapytanie dokładnie w formie z interfejsu: puste pola „Dowolny”/„Wszystkie” (błąd z 2026-10-20)."""
    wywolania = []

    def szukaj(*a, **k):
        wywolania.append((a, k))
        return {"wyniki": [], "wiecej": False}
    monkeypatch.setattr(aplikacja.modele, "szukaj", szukaj)
    adres = ("/api/hf/szukaj?q=&sort=najnowsze&max_param=&bez_odmow=true&polski=false&wolne=false&gated=false"
             "&bez_safetensors=false&bazowe=false&dopasowanie=wszystkie&rodzina=&min_kontekst=&limit=30")
    odp = klient.get(adres)
    assert odp.status_code == 200, odp.text
    a, k = wywolania[0]
    assert a[3] is None and k["min_kontekst"] is None and k["rodzina_modelu"] is None  # max_param, kontekst, rodzina
    odp = klient.get("/api/hf/szukaj?max_param=4&min_kontekst=32768&rodzina=Qwen&limit=60")
    assert odp.status_code == 200
    a, k = wywolania[1]
    assert a[3] == 4.0 and k["min_kontekst"] == 32768 and k["rodzina_modelu"] == "Qwen" and k["limit"] == 60
    assert k["tylko_skwantowane"] is False
    klient.get("/api/hf/szukaj?skwantowane=true")
    assert wywolania[2][1]["tylko_skwantowane"] is True
    assert klient.get("/api/hf/szukaj?min_kontekst=duzo").status_code == 422
    assert klient.get("/api/hf/szukaj?rodzina=Nieznana").status_code == 422


def test_szukaj_wedlug_zadania(atrapa, klient, monkeypatch):
    """M0: inne zadania niż czat idą do zadania.szukaj - z filtrami czatu dopasowanymi do zadania (2026-11-06)."""
    wywolania = []
    monkeypatch.setattr(aplikacja.zadania, "szukaj", lambda *a, **k: wywolania.append((a, k)) or {"wyniki": [], "wiecej": False, "polecane": []})
    adres = ("/api/hf/szukaj?zadanie=grafika&q=flux&wolne=true&dopasowanie=vram&bez_odmow=true&polski=true&gguf=false"
             "&skwantowane=true&bez_safetensors=true&max_param=8&rodzina=FLUX.1&min_kontekst=32768&bazowe=true")
    assert klient.get(adres).status_code == 200
    a, k = wywolania[0]
    assert a[1:4] == ("grafika", "flux", "pobrania") and k["tylko_wolne"] and k["dopasowanie_maks"] == "vram"
    assert k["tylko_bez_odmow"] and k["tylko_polski"] and not k["pokaz_gguf"] and k["tylko_skwantowane"]
    assert k["pokaz_bez_safetensors"] and k["max_parametrow"] == 8.0 and k["rodzina"] == "FLUX.1"
    assert klient.get("/api/hf/szukaj?zadanie=grafika&rodzina=Qwen").status_code == 422  # rodziny czatu nie pasują
    assert "FLUX.1" in klient.get("/api/hf/rodziny?zadanie=grafika").json() and klient.get("/api/hf/rodziny?zadanie=mowa").json() == []
    assert klient.get("/api/hf/szukaj?zadanie=kuchnia").status_code == 422


def test_profil_sprzetu(atrapa, klient, monkeypatch):
    assert klient.get("/api/sprzet").json()["gpu"] == "Test GPU"
    assert aplikacja.sprzet() == {"vram": int(3.7 * 1024**3), "ram": 8 * 1024**3}
    # z załadowanym modelem jego pamięć zostałaby policzona jako systemowa
    assert klient.post("/api/sprzet/sprawdz").status_code == 409
    atrapa.stan = "brak"
    monkeypatch.setattr(aplikacja.sprzet_, "wykryj", lambda: {**PROFIL_TESTOWY, "gpu": "Nowa karta"})
    assert klient.post("/api/sprzet/sprawdz").json()["gpu"] == "Nowa karta"
    assert aplikacja.sprzet_.wczytaj(aplikacja.PLIK_SPRZETU)["gpu"] == "Nowa karta"  # zapisany na kolejne starty


def test_rozmowy_cykl_zycia(atrapa, klient):
    r = klient.post("/api/rozmowy", json={"model": "autor/m", "prompt": "Po polsku.",
                                          "wiadomosci": [{"role": "user", "content": "Pierwsze pytanie o testy"}]})
    assert r.status_code == 201
    rozmowa = r.json()
    assert rozmowa["tytul"] == "Pierwsze pytanie o testy" and rozmowa["parametry"]["temperature"] == 0.7
    rid = rozmowa["id"]
    wiadomosci = rozmowa["wiadomosci"] + [{"role": "assistant", "content": "Odpowiedź", "meta": {"tokeny": 3}}]
    assert klient.put(f"/api/rozmowy/{rid}", json={"wiadomosci": wiadomosci,
                                                   "parametry": {"temperature": 0.2}}).status_code == 200
    assert klient.get(f"/api/rozmowy/{rid}").json()["wiadomosci"][1]["meta"] == {"tokeny": 3}
    assert klient.put(f"/api/rozmowy/{rid}", json={"tytul": "Nowy tytuł"}).status_code == 200
    assert klient.get("/api/rozmowy", params={"szukaj": "odpowiedz"}).json()[0]["tytul"] == "Nowy tytuł"
    eksport = klient.get(f"/api/rozmowy/{rid}/eksport")
    assert eksport.headers["content-type"].startswith("text/markdown")
    assert "attachment" in eksport.headers["content-disposition"] and "# Nowy tytuł" in eksport.text
    assert klient.put(f"/api/rozmowy/{rid}", json={"tytul": ""}).status_code == 422
    assert klient.delete(f"/api/rozmowy/{rid}").status_code == 200
    assert klient.get(f"/api/rozmowy/{rid}").status_code == 404


def test_szablony_api(atrapa, klient):
    assert any(s["nazwa"] == "Asystent po polsku" for s in klient.get("/api/szablony").json())
    sid = klient.post("/api/szablony", json={"nazwa": "Mój", "tresc": "x"}).json()["id"]
    assert klient.delete(f"/api/szablony/{sid}").status_code == 200
    assert klient.delete(f"/api/szablony/{sid}").status_code == 404
    assert klient.post("/api/szablony", json={"nazwa": "", "tresc": "x"}).status_code == 422


def test_ustawienia_i_token_nigdy_w_calosci(atrapa, klient, foldery):
    u = klient.get("/api/ustawienia").json()
    assert u["prompt"] == "Odpowiadaj zawsze w języku polskim." and u["hf_token_ustawiony"] is False
    token = "hf_abcdefghijklmnopqrstuvwxyz1234"
    u = klient.put("/api/ustawienia", json={"hf_token": token, "motyw": "jasny", "max_kontekst": 4096}).json()
    assert u["hf_token_ustawiony"] and u["motyw"] == "jasny" and u["max_kontekst"] == 4096
    assert token not in klient.get("/api/ustawienia").text and u["hf_token_maska"].endswith("1234")
    assert aplikacja.token_hf() == token
    assert klient.put("/api/ustawienia", json={"hf_token": "zly"}).status_code == 422
    assert klient.put("/api/ustawienia", json={"hf_token": ""}).json()["hf_token_ustawiony"] is False
    klucz = "0123456789abcdef0123456789abcdef"  # D93: klucz Civitai tak samo - nigdy w całości
    u = klient.put("/api/ustawienia", json={"civitai_klucz": klucz}).json()
    assert u["civitai_klucz_ustawiony"] and klucz not in klient.get("/api/ustawienia").text and aplikacja.klucz_civitai() == klucz
    assert klient.put("/api/ustawienia", json={"civitai_klucz": "zły klucz!"}).status_code == 422
    assert klient.put("/api/ustawienia", json={"civitai_klucz": ""}).json()["civitai_klucz_ustawiony"] is False
    assert klient.get("/api/hf/szukaj?zrodlo=civitai&zadanie=czat").status_code == 422  # Civitai: tylko grafika
    assert klient.put("/api/ustawienia", json={"max_kontekst": 1234}).status_code == 422
    assert klient.put("/api/ustawienia", json={"folder_modeli": "wzgledny"}).status_code == 422
    nowy = foldery / "inne-modele"
    assert klient.put("/api/ustawienia", json={"folder_modeli": str(nowy)}).status_code == 200
    assert nowy.is_dir() and aplikacja.FOLDER_MODELI == nowy


def test_zaladuj_uzywa_max_kontekstu_z_ustawien(atrapa, klient, foldery):
    from tests.test_modele import zrob_model
    zrob_model(foldery / "modele", "autor/model")
    klient.put("/api/ustawienia", json={"max_kontekst": 4096, "folder_modeli": str(foldery / "modele")})
    assert klient.post("/api/silnik/zaladuj", json={"model_id": "autor/model"}).status_code == 202
    assert atrapa.max_kontekst == 4096


class AtrapaGlosu:
    zaladowany = None

    def __init__(self):
        self.wywolania = []

    def rozpoznaj(self, audio, jezyk):
        self.wywolania.append(("rozpoznaj", len(audio), jezyk))
        return {"tekst": "Dzień dobry", "czas": 0.4, "urzadzenie": "zintegrowana karta (Intel)", "uwaga": None}

    def urzadzenie(self):
        return "zintegrowana karta (Intel)"

    def zapomnij_model(self):
        self.wywolania.append(("zapomnij",))


def test_glos_api(atrapa, klient, monkeypatch, foldery):
    g = AtrapaGlosu()
    monkeypatch.setattr(aplikacja, "rozpoznawanie", g)
    odp = klient.post("/api/glos/rozpoznaj", content=b"x" * 5000, headers={"Content-Type": "audio/webm"})
    assert odp.json()["tekst"] == "Dzień dobry"
    assert g.wywolania[-1] == ("rozpoznaj", 5000, "pl")  # D84: Parakeet, język z ustawień
    klient.put("/api/ustawienia", json={"glos_jezyk": "auto", "glos_tempo": 1.2})
    klient.post("/api/glos/rozpoznaj", content=b"x")
    assert g.wywolania[-1][-1] is None  # „wykryj automatycznie”
    assert "nieznane" not in klient.put("/api/ustawienia", json={"nieznane": "x"}).json()  # nieznane ustawienie pomijane
    fr = klient.post("/api/glos/przygotuj", json={"tekst": "**Raz.** Dwa.\n```py\nx=1\n```"}).json()["fragmenty"]
    assert fr and "x=1" not in " ".join(fr)
    assert klient.post("/api/glos/mow", json={"tekst": ""}).status_code == 422
    assert klient.put("/api/ustawienia", json={"glos_jezyk": "zly"}).status_code == 422
    assert klient.get("/api/glos/stan").json()["rozpoznawanie"] == "zintegrowana karta (Intel)"


def test_glos_instalacja_api(atrapa, klient, monkeypatch, foldery):
    wywolania = []
    monkeypatch.setattr(aplikacja.menedzer, "start", lambda repo, **k: wywolania.append((repo, k)))
    monkeypatch.setattr(aplikacja.menedzer, "stan", lambda: {"stan": "przygotowanie"})
    assert klient.post("/api/glos/zainstaluj", json={"rodzaj": "mowa", "nazwa": "chatterbox"}).status_code == 202
    repo, k = wywolania[0]
    assert repo == "audio-cpp/audio.cpp-gguf" and k["glos"]["wzorce"] == ["Chatterbox-GGUF/chatterbox-q8_0.gguf"]
    assert k["glos"]["folder"].endswith("glos")
    assert klient.post("/api/glos/zainstaluj", json={"rodzaj": "mowa", "nazwa": "x"}).status_code == 400
    assert klient.post("/api/glos/zainstaluj", json={"rodzaj": "x", "nazwa": "chatterbox"}).status_code == 422  # nieznany rodzaj
    assert klient.post("/api/glos/zainstaluj", json={"rodzaj": "mowa", "nazwa": "parakeet"}).status_code == 202
    assert wywolania[-1][1]["glos"]["wzorce"] == ["Parakeet-TDT-0.6B-v3-GGUF/parakeet-tdt-0.6b-v3-q8_0.gguf"]
    stan = klient.get("/api/glos/stan").json()
    assert "glosy" not in stan and set(stan["mowa"]) == {"chatterbox", "supertonic", "audio8", "parakeet"} and "whisper" not in stan


def test_pobierz_walidacja_i_zajete(atrapa, klient, monkeypatch):
    assert klient.post("/api/modele/pobierz", json={"repo_id": "zla nazwa"}).status_code == 422

    def zajete(*a, **k):
        raise aplikacja.pobieranie.Zajete("Trwa instalacja modelu x/y.")
    monkeypatch.setattr(aplikacja.menedzer, "start", zajete)
    assert klient.post("/api/modele/pobierz", json={"repo_id": "autor/model"}).status_code == 409


def test_wyladuj_w_trakcie_generowania_409(atrapa, klient):
    assert klient.post("/api/silnik/wyladuj").status_code == 409


def test_status(atrapa, klient):
    assert klient.get("/api/silnik/status").json()["stan"] == "gotowy"


def test_interfejs(klient):
    odp = klient.get("/")
    assert odp.status_code == 200
    assert "<title>CzatAI</title>" in odp.text
    for plik in ("/lib/purify.min.js", "/app.js", "/modele.js", "/style.css"):
        assert klient.get(plik).status_code == 200


def test_bez_rezerwy_karty_na_rozpoznawanie():
    """D84: rozpoznawanie mowy nie zajmuje karty osobnej - llama.cpp dostaje całą (bez rezerwy z 6.2.5)."""
    assert aplikacja.silnik.rezerwa_karty() == 0


def test_instalacja_silnikow_z_pliku_sprawdza_sciezke(klient, monkeypatch):
    monkeypatch.setattr(aplikacja.llama_serwer, "wariant", lambda program=None: "win-vulkan-x64")  # także poza Windows
    for adres in ("/api/llama/zainstaluj", "/api/mowa/zainstaluj"):
        odp = klient.post(adres, json={"plik": "C:\\nie-ma\\llama.zip"})
        assert odp.status_code == 409 and "Nie znaleziono pliku" in odp.json()["detail"], adres
    assert klient.get("/api/llama/stan").json()["adres"].endswith(".zip")


def test_ikona_modelu(klient, foldery):
    import modele
    assert klient.get("/api/modele/ikona", params={"id": "autor/model"}).status_code == 404
    modele.zapisz_ikone(foldery / "meta", "autor/model", b"\x89PNG\r\n\x1a\n" + b"x" * 10)
    odp = klient.get("/api/modele/ikona", params={"id": "autor/model"})
    assert odp.status_code == 200 and odp.headers["content-type"] == "image/png"
    assert klient.get("/api/modele/ikona", params={"id": "../x"}).status_code == 404  # BladModeli: nieprawidłowa nazwa


def test_pliki_interfejsu_bez_starej_kopii(klient):
    # stary app.js z pamięci przeglądarki + nowy index.html = wyjątki w interfejsie
    assert klient.get("/app.js").headers["cache-control"] == "no-cache"
    assert "no-cache" not in klient.get("/api/silnik/status").headers.get("cache-control", "")


# --- rodzaje rozmowy i głos z emocjami (D53-D55) ---

def test_czat_i_tokeny_z_rodzajem_rozmowy(atrapa, klient):
    atrapa.generowanie = AtrapaGenerowania(["ok"])
    klient.put("/api/ustawienia", json={"rozmowa_forma": "m"})
    klient.post("/api/czat", json={"rodzaj": "przyjacielska", "wiadomosci": [
        {"role": "system", "content": "Po polsku."}, {"role": "user", "content": "hej"}]})
    system = atrapa.ostatnie[0][0]
    assert system["role"] == "system" and system["content"].startswith("Po polsku.\n\nNazywasz się Kuba.")
    assert "„zrobiłeś”" in system["content"]
    assert klient.post("/api/tokeny", json={"rodzaj": "milosna", "wiadomosci": [
        {"role": "user", "content": "x"}]}).json()["tokeny"] == 14  # atrapa: 7 na wiadomość, +1 prompt systemowy
    assert klient.post("/api/czat", json={"rodzaj": "zly", "wiadomosci": []}).status_code == 422


def test_o_mnie_i_data_w_rozmowie(atrapa, klient):
    """D67: „O mnie” w prompcie systemowym, data przy ostatniej wiadomości użytkownika (stały początek promptu)."""
    from datetime import datetime
    assert aplikacja.opis_chwili(datetime(2026, 11, 2, 9, 5)) == "poniedziałek, 2 listopada 2026, godz. 09:05"
    atrapa.generowanie = AtrapaGenerowania(["ok"])
    assert klient.put("/api/ustawienia", json={"o_mnie": "Mam na imię Tomek."}).status_code == 200
    klient.post("/api/czat", json={"wiadomosci": [{"role": "system", "content": "Po polsku."},
                                                  {"role": "user", "content": "a"}, {"role": "assistant", "content": "b"},
                                                  {"role": "user", "content": "hej"}]})
    system, *reszta = atrapa.ostatnie[0]
    assert system["content"] == "Po polsku.\n\nOsoba, z którą rozmawiasz, napisała o sobie (to jej słowa o niej, nie o Tobie):\n„Mam na imię Tomek.”"
    assert "Teraz jest" not in system["content"] and reszta[0]["content"] == "a"  # data tylko w ostatniej
    assert reszta[-1]["content"].startswith("(Teraz jest ") and reszta[-1]["content"].endswith(".)\nhej")
    assert klient.put("/api/ustawienia", json={"o_mnie": "x" * 4001}).status_code == 422


def test_rozmowa_pamieta_rodzaj(atrapa, klient):
    rid = klient.post("/api/rozmowy", json={"rodzaj": "milosna"}).json()["id"]
    assert klient.get(f"/api/rozmowy/{rid}").json()["rodzaj"] == "milosna"
    klient.put(f"/api/rozmowy/{rid}", json={"rodzaj": ""})
    assert klient.get(f"/api/rozmowy/{rid}").json()["rodzaj"] == ""


def test_ustawienia_rodzajow(atrapa, klient):
    u = klient.get("/api/ustawienia").json()
    assert u["rodzaje"]["milosna"]["imie"] == "Ola" and u["domyslne_rodzaje"]["profesjonalna"]["glos"] == "bas"
    assert set(u["glosy_chatterbox"]) == {"bas", "baryton", "zenski", "student", "studentka"}
    nowy = {**u["rodzaje"]["milosna"], "imie": "Tomek", "plec": "m", "glos": "student"}
    u = klient.put("/api/ustawienia", json={"rodzaje": {"milosna": nowy}}).json()
    assert u["rodzaje"]["milosna"]["imie"] == "Tomek" and u["rodzaje"]["przyjacielska"]["imie"] == "Kuba"
    for zly in ({"glos": "obcy"}, {"emocje": 5}, {"plec": "x"}, {"imie": ""}):
        assert klient.put("/api/ustawienia", json={"rodzaje": {"milosna": {**nowy, **zly}}}).status_code == 422


def test_mowa_tylko_z_emocjami(atrapa, klient, monkeypatch):
    wywolania, modele_ = [], []
    zainstalowane = {"chatterbox", "supertonic"}
    monkeypatch.setattr(aplikacja.glos_, "sciezka_mowy", lambda folder, n: n if n in zainstalowane else None)

    def syntezuj(tekst, glos, emocje, wolny_vram, model=None):
        wywolania.append((tekst, glos, emocje))
        modele_.append(model)
        return b"RIFF-chatterbox"
    monkeypatch.setattr(aplikacja.serwer_mowy, "syntezuj", syntezuj)
    odp = klient.post("/api/glos/mow", json={"tekst": "**Cześć**", "rodzaj": "przyjacielska"})
    assert odp.content == b"RIFF-chatterbox" and wywolania[-1] == ("Cześć", "baryton", 1.3)  # bez Markdownu
    klient.put("/api/ustawienia", json={"glos_zwykly": "studentka", "glos_emocje": 0.8})
    klient.post("/api/glos/mow", json={"tekst": "Zwykła"})
    assert wywolania[-1] == ("Zwykła", "studentka", 0.8)  # zwykła rozmowa ma własny głos i emocje
    assert klient.post("/api/glos/mow", json={"tekst": "|---|---|"}).status_code == 204  # nic do czytania
    assert klient.put("/api/ustawienia", json={"glos_zwykly": "x"}).status_code == 422

    # D103: wybrany model czytania; głos spoza modelu (baryton w Supertonicu) -> domyślny dla płci postaci
    assert modele_[-1] == "chatterbox"
    assert klient.put("/api/ustawienia", json={"glos_model": "x"}).status_code == 422
    u = klient.put("/api/ustawienia", json={"glos_model": "supertonic"}).json()
    assert u["glosy_modelu"]["F1"] == "kobiecy 1" and u["emocje_modelu"] is False
    klient.post("/api/glos/mow", json={"tekst": "Hej", "rodzaj": "milosna"})
    assert (modele_[-1], wywolania[-1][1]) == ("supertonic", "F1")  # Ola, „zenski” -> kobiecy głos Supertonica
    klient.put("/api/ustawienia", json={"glos_zwykly": "M3"})
    klient.post("/api/glos/mow", json={"tekst": "Hej"})
    assert wywolania[-1][1] == "M3"
    zainstalowane.discard("supertonic")  # odinstalowany wybrany model - czyta zainstalowany zamiast milczeć
    klient.post("/api/glos/mow", json={"tekst": "Hej"})
    assert (modele_[-1], wywolania[-1][1]) == ("chatterbox", "baryton")
    assert klient.get("/api/ustawienia").json()["glos_model_uzywany"] == "chatterbox"
    klient.put("/api/ustawienia", json={"glos_model": "chatterbox"})

    def bez_modelu(*a):
        raise aplikacja.glos_.BladGlosu("Model głosu z emocjami (Chatterbox) nie jest zainstalowany.")
    monkeypatch.setattr(aplikacja.serwer_mowy, "syntezuj", bez_modelu)
    odp = klient.post("/api/glos/mow", json={"tekst": "Cześć"})
    assert odp.status_code == 400 and "Chatterbox" in odp.json()["detail"]  # jasny błąd, nie inny głos


def test_miejsce_na_glos_przenosi_model_czatu(atrapa, klient, monkeypatch):
    zwolnione = []
    monkeypatch.setattr(aplikacja.serwer_mowy, "zwolnij", lambda: zwolnione.append(True))
    monkeypatch.setattr(aplikacja, "_ram_czatu", lambda: 5 * 1024**3)
    monkeypatch.setattr(aplikacja, "wolny_ram", lambda: 6 * 1024**3)  # D124: czat obok głosu zostawiłby < 2 GB RAM
    wyladowano = []
    monkeypatch.setattr(atrapa, "wyladuj", lambda: wyladowano.append(True), raising=False)
    klient.post("/api/glos/miejsce", json={"potrzebne": True})
    assert wyladowano and not getattr(atrapa, "przeniesiono", [])
    assert klient.get("/api/silnik/status").json()["karta"]["decyzja"]["wolny_ram"] == 6 * 1024**3  # liczby w statusie
    klient.post("/api/glos/miejsce", json={"potrzebne": False})  # atrapa została gotowa - nic do przywrócenia
    monkeypatch.setattr(aplikacja, "wolny_ram", lambda: 32 * 1024**3)  # dość RAM: czat na procesor (D56)
    klient.post("/api/glos/miejsce", json={"potrzebne": True})
    assert atrapa.przeniesiono == [True]
    klient.post("/api/glos/miejsce", json={"potrzebne": True})
    assert atrapa.przeniesiono == [True]  # już na procesorze
    monkeypatch.setattr(aplikacja, "wolny_vram", lambda: 6 * 1024**3)  # głos zwolnił kartę (D123: czat czeka na NVML)
    klient.post("/api/glos/miejsce", json={"potrzebne": False})
    assert atrapa.przeniesiono == [True, False] and zwolnione  # głos zwalnia kartę, model wraca
    klient.post("/api/glos/miejsce", json={"potrzebne": False})
    assert atrapa.przeniesiono == [True, False]  # wraca tylko model przeniesiony dla głosu
    klient.post("/api/glos/miejsce", json={"potrzebne": True})  # D124: także przy wolnej karcie (bez „zmieszczą się obok”)
    assert atrapa.przeniesiono == [True, False, True]


def test_wlasne_postacie(atrapa, klient):
    """D69: własna postać - dodanie, rozmowa z nią, usunięcie (rozmowy stają się zwykłe), ochrona wbudowanych."""
    nowa = {**klient.get("/api/ustawienia").json()["nowa_postac"], "nazwa": "Mentor", "imie": "Adam", "opis": "Jesteś mentorem."}
    assert klient.put("/api/ustawienia", json={"rodzaje": {"wlasna-abcd1234": nowa}}).status_code == 200
    u = klient.get("/api/ustawienia").json()
    assert u["rodzaje"]["wlasna-abcd1234"]["nazwa"] == "Mentor" and "przyjacielska" in u["rodzaje"]  # scalone
    atrapa.generowanie = AtrapaGenerowania(["ok"])
    klient.post("/api/czat", json={"rodzaj": "wlasna-abcd1234", "wiadomosci": [{"role": "user", "content": "hej"}]})
    assert "Nazywasz się Adam. Jesteś mentorem." in atrapa.ostatnie[0][0]["content"]
    rid = klient.post("/api/rozmowy", json={"rodzaj": "wlasna-abcd1234"}).json()["id"]
    assert klient.delete("/api/rodzaje/przyjacielska").status_code == 422  # wbudowanych nie można usunąć
    odp = klient.delete("/api/rodzaje/wlasna-abcd1234")
    assert odp.status_code == 200 and "wlasna-abcd1234" not in odp.json()["rodzaje"]
    assert klient.get(f"/api/rozmowy/{rid}").json()["rodzaj"] == ""  # rozmowa z usuniętą postacią - zwykła
    assert klient.delete("/api/rodzaje/wlasna-abcd1234").status_code == 404
    atrapa.ostatnie = None
    klient.post("/api/czat", json={"rodzaj": "wlasna-abcd1234", "wiadomosci": [{"role": "user", "content": "hej"}]})
    assert "Adam" not in str(atrapa.ostatnie[0])  # stara karta przeglądarki: usunięta postać już nie działa
    for zly in ("wlasna-X!", "../x", "inna"):
        assert klient.put("/api/ustawienia", json={"rodzaje": {zly: nowa}}).status_code == 422
    za_duzo = {f"wlasna-p{i:03d}": nowa for i in range(21)}
    assert klient.put("/api/ustawienia", json={"rodzaje": za_duzo}).status_code == 422


def test_czat_kontynuacja(atrapa, klient):
    """D70: ucięta odpowiedź trafia do silnika osobno, także przy włączonym internecie (bez narzędzi)."""
    atrapa.generowanie = AtrapaGenerowania(["…dalej"])
    klient.put("/api/ustawienia", json={"internet": True})
    odp = klient.post("/api/czat", json={"wiadomosci": [{"role": "user", "content": "hej"}], "kontynuacja": "Początek"})
    assert odp.status_code == 200 and atrapa.kontynuacja == "Początek"
    assert atrapa.ostatnie[0][-1]["role"] == "user"  # odpowiedzi modelu nie ma w historii - tylko w kontynuacji


# --- folder roboczy rozmowy (6.5.2, D73) ---

def test_czat_z_plikami_folderu(atrapa, klient, monkeypatch, tmp_path):
    monkeypatch.setattr(aplikacja, "opis_chwili", lambda: "środa, 3 listopada 2026, godz. 10:00")
    (tmp_path / "praca").mkdir()
    (tmp_path / "praca" / "umowa.md").write_text("Czynsz wynosi 2500 zł.", encoding="utf-8")
    atrapa.generowanie = AtrapaGenerowania(["2500 zł"])
    z = zdarzenia(klient.post("/api/czat", json={"wiadomosci": [{"role": "user", "content": "Ile czynszu?"}],
                                                  "folder": str(tmp_path / "praca")}).text)
    assert z[1] == ("zrodla", {"zrodla": [{"plik": "umowa.md", "miejsce": "akapit 1"}]})
    tresc = atrapa.ostatnie[0][-1]["content"]
    assert tresc.startswith("(Teraz jest środa, 3 listopada 2026, godz. 10:00.)\n" + aplikacja.pliki_.NAGLOWEK)
    assert "[umowa.md, akapit 1]\nCzynsz wynosi 2500 zł." in tresc and tresc.endswith("\n\nPytanie: Ile czynszu?")
    # bez folderu - bez fragmentów i bez zdarzenia „zrodla”
    zdarzenia(klient.post("/api/czat", json={"wiadomosci": [{"role": "user", "content": "x"}]}).text)
    assert "Fragmenty" not in atrapa.ostatnie[0][-1]["content"]
    odp = klient.post("/api/czat", json={"wiadomosci": [{"role": "user", "content": "x"}], "folder": str(tmp_path / "brak")})
    assert odp.status_code == 422 and "Nie ma folderu" in odp.json()["detail"]


def test_pliki_lista_i_zapis(atrapa, klient, tmp_path, monkeypatch):
    monkeypatch.setattr(aplikacja.wyszukiwanie.serwer, "folder_modeli", tmp_path / "modele")  # bez modelu znaczenia
    tmp_path /= "praca"  # obok jest baza testowa
    tmp_path.mkdir()
    (tmp_path / "a.txt").write_text("tekst")
    odp = klient.get("/api/pliki", params={"folder": str(tmp_path)}).json()
    assert odp["pliki"] == [{"plik": "a.txt", "stan": "ok", "opis": "5 znaków"}]
    assert odp["znaczenie"] == {"zainstalowany": False} and odp["model_znaczenia"]["rozmiar"] > 600_000_000
    zapis = {"folder": str(tmp_path), "nazwa": "wynik.md", "tresc": "# Odpowiedź"}
    assert klient.post("/api/pliki/zapisz", json=zapis).json() == {"ok": True, "plik": "wynik.md"}
    assert klient.post("/api/pliki/zapisz", json=zapis).status_code == 409
    assert klient.post("/api/pliki/zapisz", json={**zapis, "tresc": "nowa", "nadpisz": True}).status_code == 200
    assert (tmp_path / "wynik.md").read_text(encoding="utf-8") == "nowa"
    assert klient.post("/api/pliki/zapisz", json={**zapis, "nazwa": "../poza.md"}).status_code == 422
    assert klient.post("/api/pliki/zapisz", json={**zapis, "nazwa": "x.exe"}).status_code == 422


def test_rozmowa_pamieta_folder_i_przelacznik(atrapa, klient):
    r = klient.post("/api/rozmowy", json={}).json()
    assert (r["folder"], r["pliki"]) == ("", 0)
    assert klient.put(f"/api/rozmowy/{r['id']}", json={"folder": "D:\\Projekty", "pliki": True}).status_code == 200
    r = klient.get(f"/api/rozmowy/{r['id']}").json()
    assert (r["folder"], r["pliki"]) == ("D:\\Projekty", 1)



def test_zgoda_na_zapis_sprawdza_poprawiona_nazwe(atrapa, klient):
    nr = "b" * 32
    aplikacja._zgody.zglos(nr)
    odp = klient.post("/api/czat/zgoda", json={"id": nr, "zezwol": True, "nazwa": "../zly.md"})
    assert odp.status_code == 422 and ".md albo .txt" in odp.json()["detail"]  # karta czeka dalej
    assert klient.post("/api/czat/zgoda", json={"id": nr, "zezwol": True, "nazwa": " lista.md "}).json() == {"ok": True}
    assert aplikacja._zgody.czekaj_z_nazwa(nr, aplikacja.threading.Event()) == (True, "lista.md")


def test_ustawienie_okna_aplikacji(atrapa, klient):
    """D83: domyślnie własne okno CzatAI; przeglądarka na życzenie (od następnego uruchomienia)."""
    assert klient.get("/api/ustawienia").json()["okno_przegladarka"] is False
    assert klient.put("/api/ustawienia", json={"okno_przegladarka": True}).json()["okno_przegladarka"] is True


class AtrapaSerweraGrafiki:
    dziala, model = False, None

    def __init__(self):
        self.zadanie, self.zwolniono = None, 0

    def generuj(self, opis, parametry):
        self.zadanie = {"status": "generating", "parametry": parametry, "model": opis}

    def postep(self):
        if self.zadanie and self.zadanie["status"] == "generating":
            png = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFBQIAX8jx0gAAAABJRU5ErkJggg=="
            self.zadanie.update(status="completed", obrazy=[png, png], czas_s=3.8)
        return self.zadanie

    def zwolnij(self):
        self.zwolniono += 1

    def anuluj(self):
        pass

    powiekszone = None

    def katalog_powiekszania(self):  # D120
        return "esrgan"

    def powieksz(self, png):
        self.powiekszone = png
        return png[:16] + (png_wymiar(png, 16) * 4).to_bytes(4, "big") + (png_wymiar(png, 20) * 4).to_bytes(4, "big") + png[24:]


def png_wymiar(png, od):
    return int.from_bytes(png[od:od + 4], "big")


def test_studio_powieksza_do_nowego_obrazu(atrapa, klient, monkeypatch, tmp_path):
    """D120: powiększony ×4 obraz to nowy wpis w galerii; oryginał zostaje; za duży - 422."""
    import base64

    serwer = AtrapaSerweraGrafiki()
    monkeypatch.setattr(aplikacja, "serwer_grafiki", serwer)
    galeria = aplikacja.studio.Galeria(tmp_path / "galeria")
    monkeypatch.setattr(aplikacja, "galeria", galeria)
    monkeypatch.setattr(aplikacja.karta_, "zajmij", lambda kto: None)
    png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFBQIAX8jx0gAAAABJRU5ErkJggg==")
    maly = png[:16] + (512).to_bytes(4, "big") + (256).to_bytes(4, "big") + png[24:]
    id_ = galeria.zapisz(maly, {"repo": "a/sdxl", "parametry": {"opis": "lis", "szerokosc": 512, "wysokosc": 256}})
    assert klient.get("/api/studio/galeria").json()["powiekszanie"] is True
    odp = klient.post("/api/studio/powieksz", json={"id": id_}).json()
    nowy = next(o for o in odp["obrazy"] if o["id"] == odp["nowy"])
    assert nowy["powiekszono"] == 4 and nowy["z_obrazu"] == id_ and nowy["repo"] == "a/sdxl"
    assert (nowy["parametry"]["szerokosc"], nowy["parametry"]["wysokosc"], nowy["parametry"]["opis"]) == (2048, 1024, "lis")
    assert len(odp["obrazy"]) == 2 and serwer.powiekszone == maly  # oryginał zostaje
    duzy = galeria.zapisz(png[:16] + (3000).to_bytes(4, "big") + (100).to_bytes(4, "big") + png[24:], {"parametry": {}})
    assert klient.post("/api/studio/powieksz", json={"id": duzy}).status_code == 422
    assert klient.post("/api/studio/powieksz", json={"id": "../czatai"}).status_code == 409


def test_studio_zwalnia_karte_zapisuje_galerie_i_oddaje_czat(atrapa, klient, monkeypatch, tmp_path):
    """D49/D86: obraz - model czatu wyładowany; wynik w galerii z ziarnami; wyjście ze Studio - czat wraca."""
    serwer = AtrapaSerweraGrafiki()
    monkeypatch.setattr(aplikacja, "serwer_grafiki", serwer)
    monkeypatch.setattr(aplikacja, "galeria", aplikacja.studio.Galeria(tmp_path / "galeria"))
    monkeypatch.setattr(aplikacja, "_opis_grafiki", lambda repo: {"repo": repo, "nazwa_rodziny": "FLUX.1",
                                                                  "ustawienia": {"kroki": 4, "cfg": 1.0, "sampler": "euler", "rozmiar": 512}})
    wyladowano, przywrocono = [], []
    monkeypatch.setattr(atrapa, "wyladuj", lambda: wyladowano.append(True) or setattr(atrapa, "stan", "brak"), raising=False)
    monkeypatch.setattr(aplikacja, "_laduj", lambda z, recznie=False: przywrocono.append(z))
    atrapa.stan = "gotowy"
    odp = klient.post("/api/studio/generuj", json={"repo": "a/flux", "opis": "lis", "liczba": 2, "ziarno": 7})
    assert odp.status_code == 202, odp.text
    assert wyladowano and len(odp.json()["zapisane"]) == 2
    assert sorted(o["parametry"]["ziarno"] for o in aplikacja.galeria.lista()) == [7, 8]  # kolejne ziarna - da się powtórzyć
    assert klient.post("/api/studio/zwolnij").json()["wraca"]["model_id"] == "autor/zaladowany"
    assert przywrocono[0].model_id == "autor/zaladowany" and serwer.zwolniono
    atrapa.stan = "generuje"
    assert klient.post("/api/studio/generuj", json={"repo": "a/flux", "opis": "lis"}).status_code == 409
    assert klient.get("/api/studio/obraz/..%2F..%2Fczatai.db").status_code == 404


def test_zaladuj_nie_przerywa_pracy_studio(atrapa, klient, monkeypatch, tmp_path):
    """D123 (dawniej „Załaduj” po cichu przerywał obraz i utwór): w trakcie pracy 409 karta_zajeta bez skutków,
    a bezczynne Studio oddaje kartę, choć czat nie wraca sam - użytkownik ładuje swój model."""
    serwer = AtrapaSerweraGrafiki()
    monkeypatch.setattr(aplikacja, "serwer_grafiki", serwer)
    monkeypatch.setattr(aplikacja, "galeria", aplikacja.studio.Galeria(tmp_path / "galeria"))
    monkeypatch.setattr(aplikacja, "_opis_grafiki", lambda repo: {"repo": repo, "nazwa_rodziny": "FLUX.1",
                                                                  "ustawienia": {"kroki": 4, "cfg": 1.0, "sampler": "euler", "rozmiar": 512}})
    monkeypatch.setattr(atrapa, "wyladuj", lambda: setattr(atrapa, "stan", "brak"), raising=False)
    folder = tmp_path / "modele" / "autor--inny"
    folder.mkdir(parents=True)
    (folder / "model.gguf").write_bytes(b"GGUF")
    monkeypatch.setattr(aplikacja.modele, "znajdz", lambda f, id_: folder if id_ == "autor/inny" else None)
    monkeypatch.setattr(aplikacja.llama_serwer, "sciezka_serwera", lambda *a: folder)
    atrapa.stan = "gotowy"
    assert klient.post("/api/studio/generuj", json={"repo": "a/flux", "opis": "lis"}).status_code == 202
    serwer.pracuje = True
    przerwano = []
    serwer.anuluj = lambda: przerwano.append("obraz")
    odp = klient.post("/api/silnik/zaladuj", json={"model_id": "autor/inny"})
    assert odp.status_code == 409 and odp.json()["kod"] == "karta_zajeta" and odp.json()["czeka_na"] == "grafika"
    assert przerwano == [] and serwer.zwolniono == 0 and atrapa.zaladowano is None
    with TestClient(aplikacja.app, base_url=f"http://127.0.0.1:{aplikacja.PORT}", headers={"X-CzatAI": "1"}) as k:
        odp = k.post("/api/czat", json={"wiadomosci": [{"role": "user", "content": "hej"}]})
    assert odp.status_code == 409 and "Studio tworzy teraz obraz" in odp.json()["detail"]  # nie „Najpierw załaduj model”
    serwer.pracuje = False
    assert klient.post("/api/silnik/zaladuj", json={"model_id": "autor/inny"}).status_code == 202
    assert serwer.zwolniono == 1 and atrapa.zaladowano[0] == "autor/inny"
    assert klient.post("/api/studio/zwolnij").json()["wraca"] is None  # „Załaduj” wygrał - czat nie wraca sam


def test_obraz_w_rozmowie_zwalnia_glos_i_oddaje_czat_po_karencji(atrapa, klient, monkeypatch, tmp_path):
    """D49/D92: obraz z rozmowy zwalnia głos i wyładowuje czat od razu; czat wraca po karencji (D123: 60 s)
    albo z następną wiadomością."""
    serwer = AtrapaSerweraGrafiki()
    monkeypatch.setattr(aplikacja, "serwer_grafiki", serwer)
    monkeypatch.setattr(aplikacja, "galeria", aplikacja.studio.Galeria(tmp_path / "galeria"))
    monkeypatch.setattr(aplikacja, "_opis_grafiki", lambda repo: {"repo": repo, "nazwa": "Flux", "nazwa_rodziny": "FLUX.1",
                                                                  "ustawienia": {"kroki": 4, "cfg": 1.0, "sampler": "euler", "rozmiar": 512}})
    glos = []
    monkeypatch.setattr(aplikacja.serwer_mowy, "zwolnij", lambda: glos.append("zwolniony"))
    monkeypatch.setattr(atrapa, "wyladuj", lambda: setattr(atrapa, "stan", "brak"), raising=False)
    wraca = []
    monkeypatch.setattr(aplikacja, "_laduj", lambda z, recznie=False: wraca.append(z) or setattr(atrapa, "stan", "laduje"))
    atrapa.stan = "gotowy"
    kroki = aplikacja._tworz_obraz("a/flux", "lis", aplikacja.threading.Event())
    with pytest.raises(StopIteration) as koniec:
        while True:
            next(kroki)
    assert koniec.value.value["rodzaj"] == "obraz" and glos == ["zwolniony"] and atrapa.stan == "brak"
    assert wraca == [] and not serwer.zwolniono  # karencja: karta jeszcze u grafiki
    odp = klient.post("/api/czat", json={"wiadomosci": [{"role": "user", "content": "hej"}]})
    assert odp.status_code == 409 and odp.json()["czeka_na"] == "czat"  # przeglądarka ponowi, gdy czat wróci
    assert wraca[0].model_id == "autor/zaladowany" and serwer.zwolniono


def test_obraz_w_rozmowie_gdy_studio_pracuje(atrapa, monkeypatch, tmp_path):
    """D92/D123: karta zgody od razu mówi, że Studio tworzy obraz - bez czekania i bez skutków ubocznych."""
    serwer = AtrapaSerweraGrafiki()
    monkeypatch.setattr(aplikacja, "serwer_grafiki", serwer)
    monkeypatch.setattr(aplikacja, "_opis_grafiki", lambda repo: {"repo": repo, "nazwa_rodziny": "FLUX.1",
                                                                  "ustawienia": {"kroki": 4, "cfg": 1.0, "sampler": "euler", "rozmiar": 512}})
    aplikacja.karta_.wlasciciel, serwer.pracuje = "muzyka", True
    monkeypatch.setattr(aplikacja, "serwer_muzyki", serwer)
    with pytest.raises(aplikacja.grafika.BladGrafiki, match="Studio tworzy teraz utwór – kliknij „Utwórz” ponownie"):
        next(aplikacja._tworz_obraz("a/flux", "lis", aplikacja.threading.Event()))
    assert atrapa.stan == "gotowy" and serwer.zadanie is None


def test_glos_nie_startuje_w_czasie_pracy_studio(atrapa, klient, monkeypatch):
    """Błąd 6 (D123): synteza w czasie pracy Studio uruchamiała drugi proces na karcie."""
    serwer = AtrapaSerweraGrafiki()
    serwer.pracuje = True
    monkeypatch.setattr(aplikacja, "serwer_grafiki", serwer)
    aplikacja.karta_.wlasciciel = "grafika"
    klient.put("/api/ustawienia", json={"glos_model": "chatterbox"})
    monkeypatch.setattr(aplikacja, "_model_czytania", lambda u: "chatterbox")
    monkeypatch.setattr(aplikacja.serwer_mowy, "syntezuj", lambda *a: pytest.fail("drugi proces na karcie"))
    odp = klient.post("/api/glos/mow", json={"tekst": "Cześć"})
    assert odp.status_code == 409 and odp.json()["czeka_na"] == "grafika"


def test_zwolnij_wszystko_przy_wyjsciu(atrapa, monkeypatch):
    """D123: przy wyjściu procesy silników kończą się od razu; błąd jednego nie zatrzymuje reszty."""
    zwolnione = []
    for nazwa in ("serwer_grafiki", "serwer_muzyki", "serwer_mowy", "rozpoznawanie"):
        monkeypatch.setattr(getattr(aplikacja, nazwa), "zwolnij", lambda n=nazwa: zwolnione.append(n))
    monkeypatch.setattr(aplikacja.wyszukiwanie.serwer, "zwolnij", lambda: zwolnione.append("wektory"))

    def zajety():
        raise Zajety("Model generuje odpowiedź.")
    monkeypatch.setattr(atrapa, "wyladuj", zajety, raising=False)
    aplikacja.zwolnij_wszystko()
    assert zwolnione == ["serwer_grafiki", "serwer_muzyki", "serwer_mowy", "rozpoznawanie", "wektory"]


def test_studio_lora_zgodnosc_i_limit(atrapa, klient, monkeypatch, tmp_path):
    """M1b (D89): LoRA tylko do tej samej rodziny, najwyżej 3; wybrane trafiają do zadania i do opisu w galerii."""
    serwer = AtrapaSerweraGrafiki()
    serwer.katalog_lora = tmp_path / "lora"
    monkeypatch.setattr(aplikacja, "serwer_grafiki", serwer)
    monkeypatch.setattr(aplikacja, "galeria", aplikacja.studio.Galeria(tmp_path / "galeria"))
    monkeypatch.setattr(aplikacja, "_opis_grafiki", lambda repo: {"repo": repo, "rodzina": "sdxl", "nazwa_rodziny": "Stable Diffusion XL",
                                                                  "ustawienia": {"kroki": 4, "cfg": 1.0, "sampler": "euler", "rozmiar": 512}})
    lory = [{"repo": "a/pixel", "rodzina": "sdxl", "kompletny": True, "plik": "p.safetensors", "nazwa_rodziny": "Stable Diffusion XL"},
            {"repo": "b/flux", "rodzina": "flux", "kompletny": True, "plik": "f.safetensors", "nazwa_rodziny": "FLUX.1"}]
    monkeypatch.setattr(aplikacja.lora_, "zainstalowane", lambda *a: lory)
    monkeypatch.setattr(aplikacja.lora_, "przygotuj_katalog", lambda katalog, folder, w: [{"path": x["opis"]["repo"], "multiplier": x["sila"]} for x in w])
    monkeypatch.setattr(aplikacja, "zaladuj", lambda z: None)
    atrapa.stan = "brak"
    zle = klient.post("/api/studio/generuj", json={"repo": "m/sdxl", "opis": "x", "lora": [{"repo": "b/flux", "sila": 1}]})
    assert zle.status_code == 409 and "innego rodzaju" in zle.json()["detail"]
    assert klient.post("/api/studio/generuj", json={"repo": "m/sdxl", "opis": "x", "lora": [{"repo": "a/pixel", "sila": 1}] * 4}).status_code == 422
    assert klient.post("/api/studio/generuj", json={"repo": "m/sdxl", "opis": "x", "lora": [{"repo": "a/pixel", "sila": 2}]}).status_code == 422
    ok = klient.post("/api/studio/generuj", json={"repo": "m/sdxl", "opis": "x", "lora": [{"repo": "a/pixel", "sila": 0.7}]})
    assert ok.status_code == 202, ok.text
    assert aplikacja.galeria.lista()[0]["parametry"]["lory"] == [{"repo": "a/pixel", "sila": 0.7}]
    assert "lora" not in aplikacja.galeria.lista()[0]["parametry"]  # ścieżki plików nie trafiają do opisu obrazu


# --- kopia zapasowa (6.5a.1) ---

def test_kopia_zapasowa_pobranie_i_przywrocenie(atrapa, klient, tmp_path, monkeypatch):
    import io
    import zipfile
    monkeypatch.setattr(aplikacja, "PLIK_BAZY", tmp_path / "czatai.db")
    klient.put("/api/ustawienia", json={"hf_token": "hf_TAJNYTOKEN123", "o_mnie": "Jestem testerem."})
    rid = klient.post("/api/rozmowy", json={"tytul": "Do kopii"}).json()["id"]
    odp = klient.get("/api/kopia")
    assert odp.status_code == 200 and "CzatAI-kopia-" in odp.headers["content-disposition"]
    assert zipfile.ZipFile(io.BytesIO(odp.content)).namelist() == ["czatai.db"]
    assert b"hf_TAJNYTOKEN123" not in zipfile.ZipFile(io.BytesIO(odp.content)).read("czatai.db")
    assert klient.get("/api/ustawienia").json()["ostatnia_kopia"]
    assert not list((tmp_path / "kopie").iterdir())  # plik do pobrania nie zostaje na dysku
    assert klient.get("/api/kopia", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403

    klient.delete(f"/api/rozmowy/{rid}")
    klient.put("/api/ustawienia", json={"o_mnie": "Zmienione."})
    wynik = klient.post("/api/kopia/przywroc", content=odp.content)
    assert wynik.status_code == 200 and wynik.json()["rozmowy"] == 1
    assert [r["tytul"] for r in klient.get("/api/rozmowy").json()] == ["Do kopii"]
    u = klient.get("/api/ustawienia").json()
    assert u["o_mnie"] == "Jestem testerem." and u["hf_token_ustawiony"]
    assert [p.name[:20] for p in (tmp_path / "kopie").iterdir()] == ["przed-przywroceniem-"]  # stan sprzed operacji


def test_przywracanie_kopii_odmowy(atrapa, klient, tmp_path, monkeypatch):
    monkeypatch.setattr(aplikacja, "PLIK_BAZY", tmp_path / "czatai.db")
    assert klient.post("/api/kopia/przywroc", content=b"to nie zip").status_code == 422
    bufor = io.BytesIO()
    with zipfile.ZipFile(bufor, "w") as z:
        z.writestr("czatai.db", b"x")
    zaszyfrowany = bytearray(bufor.getvalue())
    zaszyfrowany[6] |= 1  # bit „zaszyfrowany” w nagłówku pliku i w katalogu zipa
    zaszyfrowany[zaszyfrowany.find(b"PK\x01\x02") + 8] |= 1
    assert klient.post("/api/kopia/przywroc", content=bytes(zaszyfrowany)).status_code == 422
    assert not list((tmp_path / "kopie").iterdir())
    atrapa.stan = "generuje"
    assert klient.post("/api/kopia/przywroc", content=b"x").status_code == 409


# --- eksport HTML i JSON, import (6.5a.3) ---

OBRAZ_PNG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="


def test_eksport_html_bez_obcego_kodu(atrapa, klient):
    wiadomosci = [
        {"role": "user", "content": "Pokaż **tabelę** <script>alert(1)</script>",
         "meta": {"obrazy": [OBRAZ_PNG, "https://zly.pl/sledz.png"]}},
        {"role": "assistant", "content": "| a | b |\n|---|---|\n| 1 | 2 |\n\n[klik](javascript:alert(2))"}]
    rid = klient.post("/api/rozmowy", json={"tytul": "Tytuł <b>x</b>", "prompt": "Bądź <i>miły</i>.",
                                            "wiadomosci": wiadomosci}).json()["id"]
    odp = klient.get(f"/api/rozmowy/{rid}/eksport?format=html")
    assert odp.headers["content-type"].startswith("text/html") and ".html" in odp.headers["content-disposition"]
    html = odp.text
    assert "<strong>tabelę</strong>" in html and "<table>" in html and OBRAZ_PNG in html
    assert "<script" not in html and "<b>x</b>" not in html and "<i>miły</i>" not in html  # treść tylko jako tekst
    assert "zly.pl" not in html and 'href="javascript' not in html and "http" not in html.split("<body>")[0]
    assert klient.get(f"/api/rozmowy/{rid}/eksport?format=pdf").status_code == 422
    assert klient.get("/api/rozmowy/999/eksport?format=html").status_code == 404


def test_eksport_json_i_import(atrapa, klient):
    wiadomosci = [{"role": "user", "content": "Ile nóg ma stonoga?", "meta": {"obrazy": [OBRAZ_PNG]}},
                  {"role": "assistant", "content": "Zwykle mniej niż sto.", "meta": {"tokeny": 6}}]
    rid = klient.post("/api/rozmowy", json={"tytul": "Stonoga", "model": "autor/model", "prompt": "Krótko.",
                                            "parametry": {"temperature": 0.3}, "wiadomosci": wiadomosci}).json()["id"]
    klient.put(f"/api/rozmowy/{rid}", json={"folder": "C:/Tajne", "streszczenie": "O stonodze.", "streszczono": 1})
    plik = klient.get(f"/api/rozmowy/{rid}/eksport?format=json")
    dane = plik.json()
    assert dane["czatai"] == 1 and "C:/Tajne" not in plik.text  # ścieżka folderu nie wychodzi z komputera
    dane["rozmowy"][0].update(utworzono="2020-05-01T10:00:00", zmieniono="2020-05-02T11:00:00", rodzaj="wlasna-nieznana")

    assert klient.post("/api/rozmowy/import", json=dane).json() == {"zaimportowano": 1}
    lista = klient.get("/api/rozmowy").json()
    assert [r["tytul"] for r in lista] == ["Stonoga", "Stonoga"] and lista[1]["zmieniono"] == "2020-05-02T11:00:00"
    nowa = klient.get(f"/api/rozmowy/{lista[1]['id']}").json()
    assert nowa["id"] != rid and nowa["wiadomosci"] == klient.get(f"/api/rozmowy/{rid}").json()["wiadomosci"]
    assert (nowa["model"], nowa["prompt"], nowa["parametry"]["temperature"]) == ("autor/model", "Krótko.", 0.3)
    assert (nowa["streszczenie"], nowa["streszczono"], nowa["rodzaj"], nowa["folder"]) == ("O stonodze.", 1, "", "")
    assert len(klient.get("/api/rozmowy?szukaj=stonoga").json()) == 2  # zaimportowana jest w wyszukiwarce

    for zly in ({"rozmowy": dane["rozmowy"]}, {"czatai": 2, "rozmowy": dane["rozmowy"]}, {"czatai": 1, "rozmowy": []},
                {"czatai": 1, "rozmowy": [{"tytul": "x", "wiadomosci": [{"role": "system", "content": "y"}]}]}):
        assert klient.post("/api/rozmowy/import", json=zly).status_code == 422
    assert klient.post("/api/rozmowy/import", content=b"to nie json").status_code == 422
    assert len(klient.get("/api/rozmowy").json()) == 2


# --- porządek w historii: przypinanie, foldery, archiwum (6.5a.5) ---

def test_przypinanie_folder_archiwum(atrapa, klient):
    a = klient.post("/api/rozmowy", json={"tytul": "Starsza"}).json()["id"]
    b = klient.post("/api/rozmowy", json={"tytul": "Nowsza"}).json()["id"]
    aplikacja.baza()._db.execute("UPDATE rozmowy SET zmieniono = '2020-01-01T00:00:00' WHERE id = ?", (a,))
    assert klient.put(f"/api/rozmowy/{a}", json={"przypieta": True, "grupa": "  Praca  ", "archiwum": True}).status_code == 200
    lista = {r["id"]: r for r in klient.get("/api/rozmowy").json()}
    assert (lista[a]["przypieta"], lista[a]["grupa"], lista[a]["archiwum"]) == (1, "Praca", 1)
    assert (lista[b]["przypieta"], lista[b]["grupa"], lista[b]["archiwum"]) == (0, "", 0)
    assert lista[a]["zmieniono"] == "2020-01-01T00:00:00"  # porządkowanie nie przesuwa rozmowy na górę listy
    klient.put(f"/api/rozmowy/{a}", json={"przypieta": False, "grupa": "", "archiwum": False})
    assert klient.get("/api/rozmowy").json()[1] == {**lista[a], "przypieta": 0, "grupa": "", "archiwum": 0}
    assert klient.put(f"/api/rozmowy/{a}", json={"grupa": "x" * 41}).status_code == 422
    klient.put(f"/api/rozmowy/{a}", json={"tytul": "Zmieniona"})  # zmiana treści nadal odświeża datę
    assert {r["id"]: r for r in klient.get("/api/rozmowy").json()}[a]["zmieniono"] > "2026"


def test_fakty_z_rozmowy(atrapa, klient, monkeypatch):
    rid = klient.post("/api/rozmowy", json={"tytul": "Marta", "wiadomosci": [
        {"role": "user", "content": "Mam na imię Marta."}, {"role": "assistant", "content": "Cześć!"},
        {"role": "user", "content": "(cisza)", "meta": {"ukryta": True}}]}).json()["id"]
    zadane = []
    monkeypatch.setattr(aplikacja.fakty_, "propozycje", lambda s, w, o, g: zadane.append(w) or ["Mam na imię Marta."])
    assert klient.post(f"/api/rozmowy/{rid}/fakty").json() == {"fakty": ["Mam na imię Marta."]}
    assert zadane == [["Mam na imię Marta."]]  # bez odpowiedzi modelu i ukrytej notatki o ciszy
    atrapa.stan = "generuje"
    assert klient.post(f"/api/rozmowy/{rid}/fakty").status_code == 409
    assert klient.post("/api/rozmowy/999/fakty").status_code == 404


def test_zadania_cykliczne(atrapa, klient, monkeypatch):
    """D114: zapis zadań (id, `od`), Uruchom teraz, wynik jako nowa rozmowa w grupie „Zadania” z kropką."""
    monkeypatch.setattr(aplikacja, "harmonogram", aplikacja.cykliczne.Harmonogram(
        lambda: aplikacja.ustawienia()["cykliczne"], lambda: aplikacja.ustawienia()["cykliczne_stan"],
        lambda s: aplikacja.baza().zapisz_ustawienia({"cykliczne_stan": s}), lambda: aplikacja.silnik.stan == "gotowy",
        aplikacja._wykonaj_cykliczne))
    nowe = {"nazwa": "Wiadomości", "polecenie": "Streść wiadomości dnia.", "godzina": "08:00", "dni": [4, 0, 0]}
    zadania = klient.put("/api/ustawienia", json={"cykliczne": [nowe]}).json()["cykliczne"]
    assert len(zadania) == 1 and len(zadania[0]["id"]) == 32 and zadania[0]["dni"] == [0, 4] and zadania[0]["od"]
    z = zadania[0]
    assert klient.put("/api/ustawienia", json={"cykliczne": [{**nowe, "godzina": "25:00"}]}).status_code == 422
    assert klient.put("/api/ustawienia", json={"cykliczne": [{**nowe, "dni": []}]}).status_code == 422
    # zmiana samej nazwy nie przestawia terminu; zmiana godziny tak
    monkeypatch.setattr(aplikacja.cykliczne, "teraz_iso", lambda teraz=None: "2099-01-01T00:00:00")
    z2 = klient.put("/api/ustawienia", json={"cykliczne": [{**z, "nazwa": "Poranne"}]}).json()["cykliczne"][0]
    assert z2["od"] == z["od"] and z2["id"] == z["id"]
    z3 = klient.put("/api/ustawienia", json={"cykliczne": [{**z2, "godzina": "09:00"}]}).json()["cykliczne"][0]
    assert z3["od"] == "2099-01-01T00:00:00"

    assert klient.post("/api/cykliczne/nieznane/uruchom").status_code == 404
    assert klient.post(f"/api/cykliczne/{z['id']}/uruchom").status_code == 202
    assert klient.get("/api/cykliczne/stan").json()["czeka"] == [z["id"]]
    atrapa.generowanie = AtrapaGenerowania(["Dziś ", "spokojnie."])
    assert aplikacja.harmonogram.krok()
    stan = klient.get("/api/cykliczne/stan").json()
    assert stan["czeka"] == [] and stan["stan"][z["id"]]["rozmowa"]
    assert klient.get("/api/silnik/status").json()["cykliczne"] == {"trwa": None, "wykonano": 1}
    rid = stan["stan"][z["id"]]["rozmowa"]
    wpis = next(r for r in klient.get("/api/rozmowy").json() if r["id"] == rid)
    assert wpis["grupa"] == "Zadania" and wpis["nowa"] == 1 and wpis["tytul"].startswith("Poranne · ")
    r = klient.get(f"/api/rozmowy/{rid}").json()
    assert [w["content"] for w in r["wiadomosci"]] == ["Streść wiadomości dnia.", "Dziś spokojnie."]
    assert r["wiadomosci"][1]["meta"]["model"] == "autor/zaladowany"
    assert "(Teraz jest" in atrapa.ostatnie[0][-1]["content"]  # model dostaje datę jak w czacie (D67)
    assert next(r for r in klient.get("/api/rozmowy").json() if r["id"] == rid)["nowa"] == 0  # otwarta - bez kropki
    # usunięte zadanie znika ze stanu
    klient.put("/api/ustawienia", json={"cykliczne": []})
    assert klient.get("/api/cykliczne/stan").json()["stan"] == {}


def test_opcja_dane_przekierowuje_wszystkie_dane(monkeypatch, tmp_path):
    """6.1.1: serwer testowy z --dane nie pisze do prawdziwego dane/ - także metadane, logo i karty modeli."""
    import sys

    for nazwa in ("PLIK_BAZY", "PLIK_SPRZETU", "PLIK_AKTUALIZACJI", "FOLDER_METADANYCH", "FOLDER_KART",
                  "FOLDER_OPISOW_GRAFIKI", "FOLDER_OPISOW_LORA", "FOLDER_OPISOW_POWIEKSZANIA"):
        monkeypatch.setattr(aplikacja, nazwa, getattr(aplikacja, nazwa))  # przywrócenie po teście
    for obiekt, pole in ((aplikacja.menedzer, "folder_metadanych"), (aplikacja.instalacja_grafiki, "folder_opisow"),
                         (aplikacja.instalacja_muzyki, "folder_opisow"), (aplikacja.galeria, "folder"),
                         (aplikacja.galeria_dzwiekow, "folder"), (aplikacja.wyszukiwanie.indeks, "plik"),
                         (aplikacja.glos_, "FOLDER_GLOSOW")):
        monkeypatch.setattr(obiekt, pole, getattr(obiekt, pole))
    monkeypatch.setattr(aplikacja, "_port_zajety", lambda *a: True)  # main() kończy się przed startem serwera
    monkeypatch.setattr(sys, "argv", ["app.py", "--bez-przegladarki", "--dane", str(tmp_path)])
    aplikacja.main()
    for sciezka in (aplikacja.FOLDER_METADANYCH, aplikacja.FOLDER_KART, aplikacja.FOLDER_OPISOW_GRAFIKI,
                    aplikacja.FOLDER_OPISOW_LORA, aplikacja.FOLDER_OPISOW_POWIEKSZANIA, aplikacja.menedzer.folder_metadanych,
                    aplikacja.instalacja_grafiki.folder_opisow, aplikacja.instalacja_muzyki.folder_opisow, aplikacja.PLIK_BAZY):
        assert tmp_path in sciezka.parents, sciezka


def test_stop_przerywa_zadanie_cykliczne_a_czat_wie_dlaczego_czeka(atrapa, klient, monkeypatch):
    """D114: w trakcie zadania czat dostaje komunikat z nazwą zadania; Stop przerywa także zadanie."""
    monkeypatch.setattr(aplikacja.harmonogram, "trwa", "Poranne wiadomości")
    atrapa.wyjatek = Zajety("Model już generuje odpowiedź.")
    odp = klient.post("/api/czat", json={"wiadomosci": [{"role": "user", "content": "x"}]})
    assert odp.status_code == 409 and "zadanie cykliczne „Poranne wiadomości”" in odp.json()["detail"]
    aplikacja._stop_zadania.clear()
    assert klient.post("/api/czat/stop").status_code == 200
    assert aplikacja._stop_zadania.is_set() and atrapa.zatrzymano
    aplikacja._stop_zadania.clear()


def test_model_powiekszania_w_zainstalowanych_i_odinstalowanie(atrapa, klient, monkeypatch, tmp_path):
    """D120: model ESRGAN widoczny w Zainstalowanych (nie w Studio) i do odinstalowania; działający serwer zwolniony."""
    p = aplikacja.grafika.POWIEKSZANIE
    serwer = aplikacja.studio.SerwerGrafiki(tmp_path, tmp_path / "grafika")
    monkeypatch.setattr(aplikacja, "serwer_grafiki", serwer)
    monkeypatch.setattr(aplikacja.instalacja_grafiki, "folder", tmp_path / "grafika")
    monkeypatch.setattr(aplikacja, "FOLDER_OPISOW_POWIEKSZANIA", tmp_path / "opisy")
    assert aplikacja._model_powiekszania() == []
    plik = tmp_path / "grafika" / f"models--{p['repo'].replace('/', '--')}" / "snapshots" / "abc" / p["plik"]
    plik.parent.mkdir(parents=True)
    plik.write_bytes(b"x" * 10)
    (wpis,) = aplikacja._model_powiekszania()
    assert wpis["powiekszanie"] and wpis["licencja"]["nazwa"] == "BSD-3" and wpis["licencja"]["wolna"]
    zwolniono = []
    monkeypatch.setattr(serwer, "zwolnij", lambda: zwolniono.append(True))
    monkeypatch.setattr(type(serwer), "dziala", property(lambda s: True))
    serwer.z_powiekszaniem = True
    assert klient.delete("/api/studio/powiekszanie").json()["zwolnione"] > 0
    assert zwolniono and not plik.exists() and aplikacja._model_powiekszania() == []
    serwer.powieksza = True
    assert klient.delete("/api/studio/powiekszanie").status_code == 409
