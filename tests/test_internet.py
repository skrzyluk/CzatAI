"""Testy dostępu modelu do internetu (D42) - bez sieci: atrapy silnika, narzędzi i DNS."""
import threading

import pytest

import internet
import prywatne as prywatne_


class Gen:
    def __init__(self, fragmenty):
        self.info = {"tokeny_promptu": 5, "kontekst": 4096, "usuniete": 0}
        self.fragmenty, self.zatrzymane = fragmenty, False

    def zatrzymaj(self):
        self.zatrzymane = True

    def __iter__(self):
        for f in self.fragmenty:
            yield "token", f
            if self.zatrzymane:
                break
        yield "koniec", {"tokeny": len(self.fragmenty), "czas": 0.5}


class Silnik:
    kontekst = 4096

    def __init__(self, odpowiedzi):
        self.odpowiedzi, self.wywolania = list(odpowiedzi), []

    def generuj(self, wiadomosci, parametry):
        self.wywolania.append([dict(w) for w in wiadomosci])
        return Gen(self.odpowiedzi.pop(0))


def zbierz(gen):
    zdarzenia = list(gen)
    tekst = "".join(d for t, d in zdarzenia if t == "token")
    return zdarzenia, tekst


def test_strumien_ukrywa_blok_narzedzia_podzielony_na_tokeny():
    g = Gen(["Sprawdzę. <tool", "_call>{\"name\": \"search\", ", "\"arguments\": {\"query\": \"x\"}}</tool_c", "all>", "śmieci"])
    zdarzenia = []
    wynik = None

    def zbieraj():
        nonlocal wynik
        wynik = yield from internet._strumien(g, threading.Event())

    zdarzenia = list(zbieraj())
    assert "".join(d for _, d in zdarzenia) == "Sprawdzę. "
    tekst, blok, _ = wynik
    assert tekst == "Sprawdzę. " and internet._parsuj(blok) == {"name": "search", "query": "x"}
    assert g.zatrzymane  # po zamknięciu bloku generowanie przerwane


def test_strumien_bez_narzedzia_oddaje_caly_tekst_takze_z_nawiasem():
    zdarzenia, tekst = zbierz(internet._strumien(Gen(["a < b", " i <n"]), threading.Event()))
    assert tekst == "a < b i <n"


def strumien(fragmenty):
    g = Gen(fragmenty)
    wynik = None

    def zbieraj():
        nonlocal wynik
        wynik = yield from internet._strumien(g, threading.Event())

    pokazane = "".join(d for _, d in zbieraj())
    return pokazane, wynik[0], wynik[1], g.zatrzymane


@pytest.mark.parametrize("fragmenty", [
    ['{"name":"fetch",', '"arguments":{"url":"https://twojapogoda.pl/warszawa"}}', " śmieci"],  # zgłoszony przypadek
    ["```json\n{", '\n  "name": "fetch", "arguments": {"url": "https://twojapogoda.pl/warszawa"}\n}', "\n```"],
    ['{"name":"fetch","arguments":{"url":"https://twojapogoda.pl/warszawa"', "}"],  # urwany na końcu generowania
])
def test_strumien_rozpoznaje_wywolanie_bez_znacznikow(fragmenty):
    pokazane, tekst, blok, _ = strumien(fragmenty)
    assert pokazane == "" and tekst == ""
    assert internet._parsuj(blok) == {"name": "fetch", "url": "https://twojapogoda.pl/warszawa"}


def test_strumien_wywolanie_json_po_tekscie_i_zwykly_json_widoczny():
    pokazane, tekst, blok, zatrzymane = strumien(["Sprawdzę. ", '{"name": "search", "arguments": {"query": "pogoda"}}', "x"])
    assert pokazane == tekst == "Sprawdzę. " and internet._parsuj(blok)["query"] == "pogoda" and zatrzymane
    pokazane, _, blok, _ = strumien(['Przykład: {"name": "Jan", "wiek": 3}', " i dalej ```python\nprint(1)\n```"])
    assert blok is None and pokazane == 'Przykład: {"name": "Jan", "wiek": 3} i dalej ```python\nprint(1)\n```'


def test_petla_wykonuje_narzedzie_i_konczy_odpowiedzia():
    s = Silnik([['<tool_call>{"name":"search","arguments":{"query":"pogoda"}}</tool_call>'], ["Jest ", "słonecznie."]])
    wykonane = []

    def atrapa(plan, limit):
        wykonane.append(plan)
        return {"opis": "Szukam: pogoda", "ok": True}, "1. Pogoda\nhttps://p.pl\nsłońce"

    zdarzenia, tekst = zbierz(internet.rozmowa(s, [{"role": "user", "content": "pogoda?"}], {}, threading.Event(), atrapa))
    assert tekst == "Jest słonecznie."
    assert [d for t, d in zdarzenia if t == "krok"] == [{"opis": "Szukam: pogoda", "ok": True}]
    koniec = zdarzenia[-1]
    assert koniec[0] == "koniec" and koniec[1]["kroki"] == 1 and koniec[1]["przerwano"] is False
    drugie = s.wywolania[1]
    assert "narzędzi" in drugie[0]["content"] and drugie[-1]["content"].startswith("<tool_response>")
    assert drugie[-2]["role"] == "assistant" and "<tool_call>" in drugie[-2]["content"]


def test_petla_zachowuje_prompt_uzytkownika_i_ma_limit_krokow():
    blok = '<tool_call>{"name":"search","arguments":{"query":"x"}}</tool_call>'
    s = Silnik([[blok]] * (internet.MAKS_KROKOW + 1))
    wiad = [{"role": "system", "content": "Mów krótko."}, {"role": "user", "content": "?"}]
    zdarzenia, _ = zbierz(internet.rozmowa(s, wiad, {}, threading.Event(),
                                           lambda b, l: ({"opis": "x", "ok": True}, "w" * 2000)))
    assert s.wywolania[0][0]["content"].startswith("Mów krótko.")
    kroki = [d for t, d in zdarzenia if t == "krok"]
    assert len(kroki) == internet.MAKS_KROKOW + 1 and kroki[-1]["ok"] is False
    ostatnie = s.wywolania[-1]
    assert sum("skrócono starszy wynik" in w["content"] for w in ostatnie) == internet.MAKS_KROKOW - 1


def test_petla_przerwana_miedzy_krokami():
    stop = threading.Event()
    s = Silnik([['<tool_call>{"name":"fetch","arguments":{"url":"https://a.pl"}}</tool_call>'], ["nie powinno"]])

    def atrapa(plan, limit):
        stop.set()  # użytkownik kliknął Zatrzymaj w trakcie pobierania strony
        return {"opis": "Czytam", "ok": True}, "treść"

    zdarzenia, tekst = zbierz(internet.rozmowa(s, [{"role": "user", "content": "?"}], {}, stop, atrapa))
    assert len(s.wywolania) == 1 and zdarzenia[-1][1]["przerwano"] is True


@pytest.mark.parametrize("adres", ["127.0.0.1", "10.0.0.5", "192.168.1.1", "169.254.169.254", "::1", "::ffff:127.0.0.1", "0.0.0.0"])
def test_blokada_adresow_lokalnych(monkeypatch, adres):
    monkeypatch.setattr(internet.socket, "getaddrinfo", lambda *a, **k: [(None, None, None, "", (adres, 80))])
    with pytest.raises(internet.BladNarzedzia, match="lokalnej"):
        internet.sprawdz_adres("http://zly.example/")


def test_adres_publiczny_i_zle_schematy(monkeypatch):
    monkeypatch.setattr(internet.socket, "getaddrinfo", lambda *a, **k: [(None, None, None, "", ("93.184.215.14", 443))])
    internet.sprawdz_adres("https://example.com/")
    for zly in ("file:///C:/Windows/win.ini", "ftp://example.com/", "example.com"):
        with pytest.raises(internet.BladNarzedzia):
            internet.sprawdz_adres(zly)


def test_wykonaj_zwraca_blad_modelowi_zamiast_wyjatku():
    krok, wynik = internet.wykonaj(internet.przygotuj("to nie json"), 1000)
    assert krok["ok"] is False and wynik.startswith("Błąd") and krok["odpowiedz"] == wynik  # dziennik pokazuje przyczynę
    krok, wynik = internet.wykonaj(internet.przygotuj('{"name":"fetch","arguments":{"url":"http://localhost:8000/api/modele"}}'), 1000)
    assert krok["ok"] is False and "zablokowano" in wynik and krok["zadanie"]["metoda"] == "GET"
    krok, _ = internet.wykonaj(internet.przygotuj('```json\n{"name":"formatuj"}\n```'), 1000)
    assert krok["opis"].startswith("Nieznane narzędzie")


def wywolanie(nazwa, **argumenty):
    return internet.json.dumps({"name": nazwa, "arguments": argumenty})


def test_plan_zgoda_tylko_przy_wysylaniu_albo_danych_prywatnych():
    assert not internet.przygotuj(wywolanie("search", query="kurs euro"))["zgoda"]
    assert not internet.przygotuj(wywolanie("fetch", url="https://nbp.pl/kursy"))["zgoda"]
    assert not internet.przygotuj(wywolanie("http", method="GET", url="https://api.nbp.pl/a"))["zgoda"]
    post = internet.przygotuj(wywolanie("http", method="POST", url="https://x.pl/f", body={"a": 1}))
    assert post["zgoda"] and post["wysyla"] and post["tresc"] == '{"a": 1}'
    assert internet.przygotuj(wywolanie("http", method="GET", url="https://x.pl", body="dane"))["wysyla"]  # treść = wysyłanie
    prywatne = internet.przygotuj(wywolanie("search", query="Jan Kowalski jan.kowalski@poczta.pl"))
    assert prywatne["zgoda"] and not prywatne["wysyla"] and prywatne["wykryte"][0]["rodzaj"] == "adres e-mail"
    w_adresie = internet.przygotuj(wywolanie("fetch", url="https://x.pl/?t=%2B48%20601%20234%20567"))
    assert w_adresie["zgoda"] and w_adresie["wykryte"][0]["rodzaj"] == "numer telefonu"  # także zakodowane w URL
    token = internet.przygotuj(wywolanie("http", url="https://x.pl", headers={"X-Klucz": "moj-sekret-123"}),
                               sekrety=["moj-sekret-123"])
    assert token["zgoda"] and token["wykryte"][0]["rodzaj"] == "zapisany token aplikacji"
    dziennik = internet.do_dziennika(post)
    assert dziennik["naglowki"]["User-Agent"] == internet.AGENT and dziennik["tresc"] == '{"a": 1}'


class Zgody(internet.Zgody):
    """Atrapa użytkownika: odpowiada od razu po pokazaniu okna."""

    def __init__(self, decyzja):
        super().__init__()
        self.decyzja, self.pytania = decyzja, 0

    def zglos(self, nr):
        super().zglos(nr)
        self.pytania += 1
        if self.decyzja is not None:
            self.rozstrzygnij(nr, self.decyzja)


POST = '<tool_call>{"name":"http","arguments":{"method":"POST","url":"https://x.pl/f","body":"tajne"}}</tool_call>'


@pytest.mark.parametrize("zgody,wykonano,powod", [
    (Zgody(True), True, None), (Zgody(False), False, "odrzucone"), (None, False, "bez decyzji")])
def test_petla_pyta_o_zgode_przed_wyslaniem(zgody, wykonano, powod):
    s = Silnik([[POST], ["Koniec."]])
    wykonane = []

    def atrapa(plan, limit):
        wykonane.append(plan)
        return {"opis": plan["opis"], "ok": True}, "Status: 200"

    zdarzenia, _ = zbierz(internet.rozmowa(s, [{"role": "user", "content": "?"}], {}, threading.Event(), atrapa, zgody))
    pytania = [d for t, d in zdarzenia if t == "zgoda"]
    krok = [d for t, d in zdarzenia if t == "krok"][0]
    assert bool(wykonane) == wykonano
    if zgody is not None:
        assert pytania[0]["metoda"] == "POST" and pytania[0]["tresc"] == "tajne" and pytania[0]["wysyla"]
    if wykonano:
        assert krok["zatwierdzono"] is True
    else:
        assert krok["odrzucono"] and krok["powod"] == powod and "nie zgodził" in s.wywolania[1][-1]["content"]


def test_zgoda_przerwana_przyciskiem_zatrzymaj():
    stop = threading.Event()
    zgody = internet.Zgody()
    zgody.zglos("a" * 32)
    threading.Timer(0.3, stop.set).start()
    assert zgody.czekaj("a" * 32, stop) is None
    assert not zgody.rozstrzygnij("a" * 32, True)  # już nie czeka


@pytest.mark.parametrize("tekst,rodzaj", [
    ("pisz na anna.nowak@example.com", "adres e-mail"),
    ("tel. +48 601 234 567", "numer telefonu"), ("tel 601-234-567", "numer telefonu"),
    ("PESEL 44051401359", "PESEL"),
    ("karta 4111 1111 1111 1111", "numer karty płatniczej"),
    ("konto PL61 1090 1014 0000 0712 1981 2874", "numer konta (IBAN)"),
    ("konto 61 1090 1014 0000 0712 1981 2874", "numer konta (NRB)"),
    ("klucz sk-proj-abcdefghijklmnopqrstuvwx", "klucz API"),
    ("hf_" + "a" * 34, "token Hugging Face"),
    ('{"password": "kot123"}', "hasło"),
    (r"plik C:\Users\Jan\Dokumenty\a.txt", "ścieżka profilu użytkownika"),
])
def test_wykrywanie_danych_prywatnych(tekst, rodzaj):
    assert rodzaj in [w["rodzaj"] for w in prywatne_.wykryj(tekst)]


@pytest.mark.parametrize("tekst", [
    "kurs euro NBP 4,3641", "https://www.meteoblue.com/pl/pogoda/tydzień/kraków_polska_3094802?day=2",
    "tabela 205/A/NBP/2026", "PESEL 44051401358", "4111 1111 1111 1112", "id=123456789",
])
def test_bez_falszywych_alarmow(tekst):
    assert prywatne_.wykryj(tekst) == []



@pytest.mark.parametrize("blok", [
    '{"name": "search", "arguments": {"query": "kurs euro"}}',
    '{"name": "search", "arguments": "{\\"query\\": \\"kurs euro\\"}"}',
    '{"nazwa": "szukaj", "zapytanie": "kurs euro"}',
    '<param name="na zw" value="szukaj"/>\n<param name="za py tan ie" value="kurs euro"/>',
    '<function=web_search>\n<parameter=query>\nkurs euro\n</parameter>\n</function>',
])
def test_parser_wywolan_w_roznych_formatach(blok):
    w = internet._parsuj(blok)
    assert internet.NAZWY[w["name"].replace("_", "")] == "search" and w["query"] == "kurs euro"


def test_parser_wynikow_duckduckgo():
    html = '''<div class="result"><h2><a rel="nofollow" class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fnbp.pl%2Fkursy&amp;rut=x">Kursy <b>NBP</b></a></h2>
    <a class="result__snippet" href="x">Średni kurs <b>euro</b> 4,25 zł</a></div>
    <div class="result"><a class="result__a" href="https://kantor.pl/">Kantor</a><div class="result__snippet">Kup euro</div></div>'''
    p = internet._WynikiDDG()
    p.feed(html)
    assert [w["url"] for w in p.wyniki] == ["https://nbp.pl/kursy", "https://kantor.pl/"]
    assert " ".join(p.wyniki[0]["opis"].split()) == "Średni kurs euro 4,25 zł"
    assert p.wyniki[1]["tytul"] == "Kantor"


def test_tekst_z_html_pomija_skrypty_i_nawigacje():
    tytul, tekst = internet.tekst_z_html(
        "<html><head><title> Strona </title><style>p{}</style></head><body><nav>Menu</nav>"
        "<script>alert(1)</script><h1>Nagłówek</h1><p>Akapit&nbsp;jeden &amp; dwa</p></body></html>")
    assert tytul == "Strona" and tekst == "Nagłówek\nAkapit jeden & dwa"


def test_wyszukiwanie_czyta_pierwszy_dzialajacy_wynik(monkeypatch):
    monkeypatch.setattr(internet, "szukaj", lambda q: [
        {"tytul": "A", "url": "https://a.pl/", "opis": "a"}, {"tytul": "B", "url": "https://b.pl/", "opis": "b"}])

    def zadanie(metoda, url, *a):
        if url == "https://a.pl/":
            raise internet.BladNarzedzia("brak połączenia")
        return {"status": 200, "typ": "text/html", "url": url, "tekst": "<main><p>" + "14 stopni, pochmurno. " * 20 + "</p></main>"}

    monkeypatch.setattr(internet, "zadanie", zadanie)
    krok, wynik = internet.wykonaj(internet.przygotuj('{"name":"search","arguments":{"query":"pogoda"}}'), 3000)
    assert krok["opis"].endswith("czytam: b.pl") and "(https://b.pl/)" in wynik and "14 stopni" in wynik
    assert [(o["url"], o.get("blad")) for o in krok["odczyty"]] == [("https://a.pl/", "brak połączenia"), ("https://b.pl/", None)]


# --- D104: wymuszone wyszukiwanie i zmyślone linki ---

class SilnikZPrefiksem(Silnik):
    def generuj(self, wiadomosci, parametry, kontynuacja=""):
        self.prefiksy = [*getattr(self, "prefiksy", []), kontynuacja]
        self.gramatyki = [*getattr(self, "gramatyki", []), parametry.get("gramatyka")]
        return super().generuj(wiadomosci, parametry)


@pytest.mark.parametrize("polecenie, wymuszone", [
    ("znajdź opis filmu w internecie i podaj mi link do działającej strony z recenzją", True),
    ("użyj internetu", True), ("podaj link do recenzji", True), ("szukam dobrego nowego filmu na Netflix", True),
    ("jakie są premiery w kinach", True), ("o czym jest ten film", False), ("napisz nowy wiersz", False),
    ("popraw ten kod", False)])
def test_prosba_o_siec(polecenie, wymuszone):
    assert internet.prosba_o_siec(polecenie) is wymuszone


def test_petla_wymusza_wyszukiwanie_przy_prosbie_o_link():
    """Bielik 7B w długiej rozmowie odpowiadał z głowy i zmyślał linki - aplikacja zaczyna odpowiedź od search."""
    s = SilnikZPrefiksem([['recenzja Shadows of the Past"}}\n</tool_call>'], ["Recenzja: https://filmweb.pl/f/1 ."]])
    wykonane = []

    def atrapa(plan, limit):
        wykonane.append(plan)
        return {"opis": "Szukam", "ok": True}, "1. Recenzja\nhttps://filmweb.pl/f/1\nopis"

    zdarzenia, tekst = zbierz(internet.rozmowa(s, [{"role": "user", "content": "podaj link do recenzji"}], {},
                                               threading.Event(), atrapa, polecenie="podaj link do recenzji"))
    assert s.prefiksy[0] == internet.POCZATEK_SZUKANIA and s.prefiksy[1] == ""  # tylko pierwszy krok
    assert wykonane[0]["zapytanie"] == "recenzja Shadows of the Past" and "<tool_call>" not in tekst
    assert "zmyslone_linki" not in zdarzenia[-1][1]  # link z wyników - bez ostrzeżenia


def test_bez_prosby_o_siec_model_decyduje_sam():
    s = SilnikZPrefiksem([["Kot to zwierzę."]])
    zbierz(internet.rozmowa(s, [{"role": "user", "content": "napisz o kocie"}], {}, threading.Event(), polecenie="napisz o kocie"))
    assert s.prefiksy == [""]


def test_ostrzezenie_o_zmyslonych_linkach():
    s = Silnik([["Oto link: [https://www.example.com/r](https://www.example.com/r) i https://twoj.pl/x."]])
    wiad = [{"role": "user", "content": "Moja strona to https://twoj.pl/x"}]
    zdarzenia, _ = zbierz(internet.rozmowa(s, wiad, {}, threading.Event()))
    assert zdarzenia[-1][1]["zmyslone_linki"] == ["https://www.example.com/r"]  # adres użytkownika jest znany
    assert internet.zmyslone_linki("https://f.pl/The%20Old%20Guard%202-2025", "wynik: https://f.pl/The+Old+Guard+2-2025") == []
    s = Silnik([["https://www.example.com/r"]])
    zdarzenia, _ = zbierz(internet.rozmowa(s, wiad, {}, threading.Event(), siec=False, folder=object()))
    assert "zmyslone_linki" not in zdarzenia[-1][1]  # bez internetu nie ma z czym porównać


# --- D105: prawdziwe linki pod odpowiedzią i przepisany przykład ---

def test_prosba_o_link_daje_linki_z_wynikow():
    """Bielik 7B streszczał recenzje zamiast podać link, a potem zmyślał adres - linki pokazuje aplikacja."""
    s = SilnikZPrefiksem([['Alfa recenzja"}}</tool_call>'], ["Recenzje są mieszane."]])
    wyniki = [{"tytul": "Alfa - Netflix", "url": "https://www.netflix.com/pl/title/81763251"},
              {"tytul": "Recenzje filmu Alfa - Filmweb", "url": "https://www.filmweb.pl/film/Alfa-2026-10065585/reviews"}]

    def atrapa(plan, limit):
        return {"opis": "Szukam", "ok": True, "wyniki": wyniki}, "1. Alfa\nhttps://www.netflix.com/pl/title/81763251"

    zdarzenia, _ = zbierz(internet.rozmowa(s, [{"role": "user", "content": "podaj link do filmweb"}], {}, threading.Event(),
                                           atrapa, polecenie="podaj link do filmweb"))
    linki = zdarzenia[-1][1]["linki"]
    assert [l["url"] for l in linki] == [wyniki[1]["url"], wyniki[0]["url"]]  # „filmweb” z prośby - pierwszy


def test_bez_prosby_o_link_bez_listy_linkow():
    s = SilnikZPrefiksem([['kurs"}}</tool_call>'], ["4,25 zł."]])
    zdarzenia, _ = zbierz(internet.rozmowa(s, [{"role": "user", "content": "jaki jest aktualny kurs"}], {}, threading.Event(),
                                           lambda p, l: ({"opis": "x", "ok": True, "wyniki": [{"tytul": "a", "url": "https://a.pl"}]}, "a"),
                                           polecenie="jaki jest aktualny kurs"))
    assert "linki" not in zdarzenia[-1][1]


def test_przepisany_przyklad_zastapiony_prosba_uzytkownika():
    s = SilnikZPrefiksem([['ku rs eu ro NBP"}}</tool_call>'], ["Oto link."]])
    wykonane = []

    def atrapa(plan, limit):
        wykonane.append(plan["zapytanie"])
        return {"opis": "x", "ok": True}, "wynik"

    wiad = [{"role": "user", "content": "wyszukaj hiperłącze do filmu Alfa"}, {"role": "assistant", "content": "Netflix."},
            {"role": "user", "content": "podaj link do filmweb"}]
    zbierz(internet.rozmowa(s, wiad, {}, threading.Event(), atrapa, polecenie="podaj link do filmweb"))
    assert wykonane == ["podaj link do filmweb wyszukaj hiperłącze do filmu Alfa"]  # odpowiedź bez tytułów
    wiad = [{"role": "user", "content": "podaj link do recenzji"},
            {"role": "assistant", "content": "Najnowsze: **The Old Guard 2** i *Alfa* (https://x.pl/'a')."},
            {"role": "user", "content": "(Teraz jest sobota, 14 listopada 2026, godz. 16:50.)\npodaj link do recenzji"}]
    assert internet.zapytanie_z_rozmowy(wiad, "podaj link do recenzji") == "podaj link do recenzji The Old Guard 2 Alfa"
    assert not internet._kopia_przykladu("kurs euro NBP", "jaki jest kurs euro")  # o kurs pytał użytkownik
    assert internet._kopia_przykladu("kurs euro NBP", "nie pytałem o nbp")  # zgłoszenie 2026-11-17
    assert internet._kopia_przykladu("...", "podaj link") and internet._kopia_przykladu(" . . ", "x")
    assert not internet._kopia_przykladu("kurs dolara", "podaj link")


def test_przyklad_bez_prosby_o_siec_nie_szuka():
    """Dyktowany tekst bez pytania: Bielik wywołał search z przykładem „kurs euro NBP” i mówił potem o NBP."""
    s = SilnikZPrefiksem([['<tool_call>{"name": "search", "arguments": {"query": "kurs euro NBP"}}</tool_call>'], ["Brzmi jak próba mikrofonu."]])
    wykonane = []
    polecenie = "To się robi trochę teatrzyk. Próba mikrofonu, raz, dwa, trzy."
    zdarzenia, tekst = zbierz(internet.rozmowa(s, [{"role": "user", "content": polecenie}], {}, threading.Event(),
                                               lambda p, l: wykonane.append(p) or ({"opis": "x", "ok": True}, "w"),
                                               polecenie=polecenie))
    assert wykonane == [] and tekst == "Brzmi jak próba mikrofonu." and not [d for t, d in zdarzenia if t == "krok"]
    assert internet.BEZ_PRZYKLADU in s.wywolania[1][-1]["content"]
    assert '"query": "..."' in s.wywolania[0][0]["content"] and "NBP" not in s.wywolania[0][0]["content"]


def test_urwana_strona_nie_przerywa_odpowiedzi(monkeypatch):
    """IncompleteRead przy czytaniu pierwszego wyniku kończył cały strumień - odpowiedź znikała (próba 2026-11-14)."""
    import http.client

    class Odp:
        headers = type("H", (), {"get": lambda self, k, d="": "text/html", "get_content_charset": lambda self: "utf-8"})()
        status, code = 200, 200
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def geturl(self): return "https://a.pl/x"
        def read(self, n): raise http.client.IncompleteRead(b"<p>czesc tresci</p>")

    monkeypatch.setattr(internet, "sprawdz_adres", lambda url: None)
    monkeypatch.setattr(internet._otwieracz, "open", lambda *a, **k: Odp())
    assert internet.zadanie("GET", "https://a.pl/x")["tekst"] == "<p>czesc tresci</p>"

    class Zerwane(Odp):
        def read(self, n): raise ConnectionResetError("zerwane")

    monkeypatch.setattr(internet._otwieracz, "open", lambda *a, **k: Zerwane())
    with pytest.raises(internet.BladNarzedzia, match="Nie udało się odczytać"):
        internet.zadanie("GET", "https://a.pl/x")


# --- D106: gramatyki llama.cpp ---

def test_gramatyka_przy_wymuszonym_wyszukiwaniu_tylko_w_gguf():
    for silnik_, oczekiwana in (("llamacpp", internet.GRAMATYKA_ZAPYTANIA), ("transformers", None)):
        s = SilnikZPrefiksem([['Alfa"}}\n</tool_call>'], ["Gotowe."]])
        s.silnik = silnik_
        zbierz(internet.rozmowa(s, [{"role": "user", "content": "podaj link"}], {}, threading.Event(),
                                lambda p, l: ({"opis": "x", "ok": True}, "w"), polecenie="podaj link"))
        assert s.gramatyki == [oczekiwana, None]  # tylko pierwszy krok


def test_zepsute_wywolanie_poprawione_z_gramatyka():
    """Model zaczyna blok, ale pisze w nim śmieci - aplikacja pisze wywołanie jeszcze raz z gramatyką."""
    s = SilnikZPrefiksem([["Sprawdzę. <tool_call>szukaj kina</tool_call>"],
                          ['{"name": "search", "arguments": {"query": "kina Kraków"}}\n</tool_call>'], ["Są trzy."]])
    s.silnik = "llamacpp"
    wykonane = []

    def atrapa(plan, limit):
        wykonane.append(plan["zapytanie"])
        return {"opis": "x", "ok": True}, "wynik"

    zdarzenia, tekst = zbierz(internet.rozmowa(s, [{"role": "user", "content": "gdzie kino"}], {}, threading.Event(), atrapa))
    assert wykonane == ["kina Kraków"] and s.prefiksy[1] == "Sprawdzę. <tool_call>\n"
    assert '"search" | "fetch" | "http"' in s.gramatyki[1] and tekst == "Sprawdzę. \n\nSą trzy."


def test_wyszukiwanie_metoda_get_a_post_jako_zapas(monkeypatch):
    """D111: DuckDuckGo odpowiadał na POST stroną „anomaly” (202) - zapytanie idzie w adresie (GET)."""
    html = '<a class="result__a" href="https://a.pl/x">Tytuł</a><a class="result__snippet">opis</a>'
    zadania = []

    def atrapa(metoda, url, naglowki=None, tresc=None):
        zadania.append((metoda, url))
        if metoda == "GET" and "blokuj-get" in url:
            return {"status": 202, "tekst": "anomaly", "typ": "text/html", "url": url}
        return {"status": 200, "tekst": html, "typ": "text/html", "url": url}

    monkeypatch.setattr(internet, "zadanie", atrapa)
    assert internet.szukaj("pogoda Kraków")[0]["url"] == "https://a.pl/x"
    assert zadania == [("GET", internet.DDG + "?q=pogoda+Krak%C3%B3w&kl=pl-pl")]
    internet.szukaj("blokuj-get")
    assert [m for m, _ in zadania[1:]] == ["GET", "POST"]
    plan = internet.przygotuj('{"name": "search", "arguments": {"query": "pogoda"}}')
    assert (plan["metoda"], plan["tresc"], plan["zgoda"]) == ("GET", None, False) and "q=pogoda" in plan["url"]


def test_wyszukiwanie_ponawia_po_zerwanym_polaczeniu(monkeypatch):
    """Chwilowe zerwanie połączenia przez DuckDuckGo (WinError 10054) - jedna ponowna próba, druga porażka to błąd."""
    html = '<a class="result__a" href="https://a.pl/x">Tytuł</a><a class="result__snippet">opis</a>'
    proby = []
    monkeypatch.setattr(internet.time, "sleep", lambda s: None)

    def atrapa(metoda, url, naglowki=None, tresc=None):
        proby.append(metoda)
        if len(proby) == 1:
            raise internet.BladNarzedzia("Nie udało się połączyć: [WinError 10054] Istniejące połączenie zostało gwałtownie zamknięte")
        return {"status": 200, "tekst": html, "typ": "text/html", "url": url}

    monkeypatch.setattr(internet, "zadanie", atrapa)
    assert internet.szukaj("pogoda")[0]["url"] == "https://a.pl/x" and proby == ["GET", "GET"]

    def zawsze_blad(*a, **k):
        raise internet.BladNarzedzia("brak połączenia")

    monkeypatch.setattr(internet, "zadanie", zawsze_blad)
    with pytest.raises(internet.BladNarzedzia, match="brak połączenia"):
        internet.szukaj("pogoda")
