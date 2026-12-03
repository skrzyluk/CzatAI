"""Dostęp modelu do internetu (D42): narzędzia search / fetch / http i pętla rozmowy z narzędziami.

Model wywołuje narzędzie blokiem <tool_call>{json}</tool_call> (format Hermes/Qwen - najczęstszy
w danych treningowych modeli otwartych) opisanym w prompcie systemowym, więc działa z każdym modelem
instruct, także gdy jego szablon nie obsługuje narzędzi. Wynik wraca jako wiadomość użytkownika
w bloku <tool_response>. Włączane przełącznikiem w Ustawieniach (domyślnie wyłączone).

Żądania do adresów lokalnych (ten komputer, sieć domowa) są blokowane - inaczej model mógłby
sterować API samej aplikacji albo urządzeniami w sieci LAN.

Ta sama pętla obsługuje narzędzia plików folderu roboczego rozmowy (D74, pliki.py): odczyt bez pytania,
zapis za zgodą, a po odczycie pliku każde żądanie do internetu też czeka na zgodę.
"""
import http.client
import ipaddress
import json
import re
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from html.parser import HTMLParser

import kalkulator as kalkulator_
import pliki
import prywatne

OTWARCIE, ZAMKNIECIE = "<tool_call>", "</tool_call>"
MAKS_KROKOW = 6               # wywołań narzędzi na jedną odpowiedź
LIMIT_POBRANIA = 2_000_000    # bajtów odpowiedzi serwera
LIMIT_DZIENNIKA = 4000        # znaków wysłanej treści i odpowiedzi zapisywanych z rozmową
CZAS_ZADANIA = 20             # s
CZAS_ZGODY = 600              # s czekania na decyzję użytkownika, potem odmowa
METODY = ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD")
WYSYLAJACE = {"POST", "PUT", "PATCH", "DELETE"}
DDG = "https://html.duckduckgo.com/html/"
NAGLOWKI_DDG = {"Content-Type": "application/x-www-form-urlencoded"}
# DuckDuckGo odrzuca nietypowych klientów; przedstawiamy się jak zwykła przeglądarka
AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36"
TEKSTOWE = ("text/", "json", "xml", "javascript", "x-www-form-urlencoded")

INSTRUKCJA = """# Narzędzia
{dostep}
Aby użyć narzędzia, napisz dokładnie taki blok (JSON) i na nim zakończ wypowiedź:
<tool_call>
{przyklad}
</tool_call>
Dostępne narzędzia:
{lista}
Wynik dostaniesz w następnej wiadomości w bloku <tool_response>. {zasady}"""
NARZEDZIA_SIECI = """- search(query) - wyszukiwarka DuckDuckGo; zwraca tytuły, adresy i fragmenty stron.
- fetch(url) - treść strony jako tekst.
- http(method, url, headers, body) - dowolne żądanie HTTP (GET, POST, PUT, PATCH, DELETE, HEAD), np. do API; headers to obiekt JSON, body to tekst."""
ZASADY_SIECI = ("Używaj narzędzi, gdy potrzebujesz aktualnych danych albo masz coś wykonać w internecie; zwykle najpierw "
                "search, potem fetch wybranej strony. Gdy masz już potrzebne informacje, odpowiedz normalnie (bez bloku) "
                "i podaj adresy źródeł. Nigdy nie zgaduj aktualnych danych: jeśli narzędzie zawiodło, powiedz wprost, "
                "że nie udało się ich sprawdzić. Podawaj tylko adresy, które są dosłownie w wynikach narzędzi - "
                "nigdy nie wymyślaj ani nie skracaj linków. Nie pisz, że coś sprawdziłeś, jeśli nie użyłeś narzędzia.")
# Prośba wprost o internet, link albo aktualne dane: pierwszy krok to wyszukiwanie wymuszone przez aplikację.
# Pomiar 2026-11-14 (Bielik 7B): w długiej rozmowie, w której model wcześniej odpowiadał z głowy („sprawdziłem…”),
# powtarza ten wzór i nie wywołuje search nawet na „użyj internetu”; w nowej rozmowie wyszukuje.
PROSBA_O_SIEC = re.compile(
    r"(?<!\w)(?:wyszukaj|poszukaj|wygoogluj|wyguglaj|znajd[źz]\w*\s+(?:\w+\s+){0,4}w\s+(?:internecie|sieci)|"
    r"(?:w|z)\s+(?:internetu|internecie|sieci)|użyj\s+internetu|internet\w*|link\w*|adres\w*\s+(?:stron\w*|www)|"
    r"url|źródł\w*|aktualn\w*|najnowsz\w*|nowości\w*|recenzj\w*|dzisiejsz\w*|wczorajsz\w*|premier\w*|"
    r"now(?:y|e|a|ego|ych|ej)\s+(?:\w+\s+){0,2}(?:film|serial|odcin|wiadomo|wersj|wydani)\w*)(?!\w)", re.I)
# początek wywołania wyszukiwania, który model tylko dokańcza zapytaniem (prefill, jak „Kontynuuj” w D70)
POCZATEK_SZUKANIA = '<tool_call>\n{"name": "search", "arguments": {"query": "'
ADRES_W_TEKSCIE = re.compile(r"https?://[^\s<>()\[\]\"'`]+")


# D105: prośba o sam adres - aplikacja pokazuje pod odpowiedzią linki z wyników wyszukiwania (model ich nie przepisuje)
PROSBA_O_LINK = re.compile(r"(?<!\w)(?:link\w*|hiperłącz\w*|odnośnik\w*|adres\w*|url|źródł\w*)(?!\w)", re.I)
MAKS_LINKOW = 5


# D106: gramatyki GBNF dla silnika GGUF - model może napisać tylko poprawne wywołanie narzędzia.
# Po POCZATEK_SZUKANIA: samo zapytanie (bez cudzysłowu i nowej linii) i domknięcie bloku.
GRAMATYKA_ZAPYTANIA = r'''root ::= zn{1,200} "\"}}\n</tool_call>"
zn ::= [^"\\\n]'''
_GRAMATYKA_WYWOLANIA = r'''root ::= "{\"name\": \"" nazwa "\", \"arguments\": " obiekt "}\n</tool_call>"
nazwa ::= {nazwy}
obiekt ::= "{" ( para ( ", " para )* )? "}"
para ::= napis ": " wartosc
wartosc ::= napis | liczba | obiekt
napis ::= "\"" zn{0,4000} "\""
zn ::= [^"\\\n] | "\\" ["\\/nt]
liczba ::= "-"? [0-9]+ ("." [0-9]+)?'''


def gramatyka_wywolania(nazwy) -> str:
    """Pełne wywołanie {"name", "arguments"} z nazwą tylko z dostępnych narzędzi (po „<tool_call>\\n”)."""
    return _GRAMATYKA_WYWOLANIA.replace("{nazwy}", " | ".join(f'"{n}"' for n in nazwy))


def prosba_o_siec(polecenie: str) -> bool:
    return bool(PROSBA_O_SIEC.search(polecenie or ""))


def linki_dla_prosby(polecenie: str, wyniki: list[dict]) -> list[dict]:
    """Linki z wyników do pokazania pod odpowiedzią: najpierw pasujące do słów prośby (np. „filmweb”), bez powtórzeń."""
    slowa = {s for s in re.findall(r"\w{4,}", (polecenie or "").lower())
             if not PROSBA_O_LINK.fullmatch(s) and s not in ("podaj", "wyszukaj", "znajdź", "prawdziwy", "działający")}
    unikalne = list({w["url"]: w for w in wyniki}.values())
    pasuje = lambda w: any(s in f"{w['url']} {w['tytul']}".lower() for s in slowa)  # noqa: E731
    return sorted(unikalne, key=lambda w: not pasuje(w))[:MAKS_LINKOW]


def _kopia_przykladu(zapytanie: str, polecenie: str) -> bool:
    """Zapytanie przepisane z przykładu w instrukcji, nie z prośby użytkownika: puste „...” (obecny przykład) albo
    dawny przykład „kurs euro NBP”, który Bielik 7B przepisywał („kuurs euo NBP”), zostając przy nim w dalszej
    rozmowie, także gdy użytkownik odpowiadał „nie pytałem o nbp” (zgłoszenie 2026-11-17)."""
    z = re.sub(r"[\W_]", "", zapytanie.lower())
    return not z or ("nbp" in z and "euro" in z and not re.search(r"kurs\w*\s+(?:euro|walut)", (polecenie or "").lower()))


# Odpowiedź dla modelu, gdy sam wywołał wyszukiwanie z przykładem, a użytkownik o nic w internecie nie prosił.
BEZ_PRZYKLADU = ("Nie wyszukano: to zapytanie to przykład z instrukcji, a nie prośba użytkownika. Nie używaj narzędzi "
                 "bez potrzeby - odpowiedz na ostatnią wiadomość użytkownika.")


NOTATKA_CZASU = re.compile(r"\(Teraz jest [^)]*\)\s*")  # dopisek aplikacji do wiadomości (app.z_dodatkami)
# tytuły wyróżnione w odpowiedzi modelu: *Alfa*, **The Old Guard 2**, 'Alfa', „Alfa”
TYTUL = re.compile(r"\*{1,2}([^*\n]{2,60})\*{1,2}|'([^'\n]{2,60})'|„([^”\n]{2,60})”|\"([^\"\n]{2,60})\"")


def zapytanie_z_rozmowy(wiadomosci: list[dict], polecenie: str) -> str:
    """Zapytanie zastępcze: prośba użytkownika i tytuły z ostatniej odpowiedzi modelu („podaj link do filmweb” + „Alfa”);
    bez tytułów - z poprzednią prośbą. Prośba o „ten film” sama nic nie znajduje (próba 2026-11-14)."""
    tresci = [(w["role"], NOTATKA_CZASU.sub("", w["content"]).strip()) for w in wiadomosci
              if w["role"] in ("user", "assistant") and isinstance(w.get("content"), str)
              and not w["content"].startswith("<tool_response>")]
    polecenie = NOTATKA_CZASU.sub("", polecenie or "").strip()
    odpowiedzi = [t for r, t in tresci if r == "assistant" and t]
    tytuly = [next(g for g in m.groups() if g).strip() for m in TYTUL.finditer(odpowiedzi[-1])] if odpowiedzi else []
    tytuly = [t for t in dict.fromkeys(tytuly) if not ADRES_W_TEKSCIE.search(t)][:2]
    if not tytuly:
        prosby = [t for r, t in tresci if r == "user" and t and t != polecenie]
        tytuly = prosby[-1:]
    return " ".join([polecenie, *tytuly])[:200].strip()


def zmyslone_linki(odpowiedz: str, znane: str) -> list[str]:
    """Adresy z odpowiedzi, których nie było w wynikach narzędzi ani w rozmowie - prawdopodobnie zmyślone."""
    # adresy porównywane po odkodowaniu: „The%20Old%20Guard” i „The+Old+Guard” to ten sam link (próba 2026-11-14)
    norm = lambda u: urllib.parse.unquote_plus(u.rstrip(".,;:!?…")).rstrip("/").lower()  # noqa: E731
    znane_adresy = {norm(u) for u in ADRES_W_TEKSCIE.findall(znane)}
    wynik = []
    for url in ADRES_W_TEKSCIE.findall(odpowiedz):
        url = url.rstrip(".,;:!?…")
        if norm(url) not in znane_adresy and url not in wynik:
            wynik.append(url)
    return wynik
ZASADY_PLIKOW = "Gdy masz już potrzebne informacje, odpowiedz normalnie (bez bloku)."
PRZYKLAD = '<tool_call>\n{"name": "search", "arguments": {"query": "..."}}\n</tool_call>'
SIEC = ("search", "fetch", "http")
# nazwy narzędzi i pól, które modele piszą zamiennie (także po polsku i z ucięciem)
NAZWY = {"search": "search", "websearch": "search", "szukaj": "search", "wyszukaj": "search",
         "fetch": "fetch", "read": "fetch", "open": "fetch", "browse": "fetch", "czytaj": "fetch", "pobierz": "fetch",
         "http": "http", "request": "http", "httprequest": "http",
         "listfiles": "list_files", "listplikow": "list_files", "listaplikow": "list_files", "pliki": "list_files",
         "readfile": "read_file", "czytajplik": "read_file", "przeczytajplik": "read_file", "openfile": "read_file",
         "writefile": "write_file", "savefile": "write_file", "zapiszplik": "write_file", "zapisz": "write_file",
         # M5 (D92): obraz i muzyka w rozmowie
         "createimage": "create_image", "generateimage": "create_image", "image": "create_image", "obraz": "create_image",
         "narysuj": "create_image", "draw": "create_image", "createmusic": "create_music", "generatemusic": "create_music",
         "music": "create_music", "song": "create_music", "muzyka": "create_music", "piosenka": "create_music"}
MEDIA = ("create_image", "create_music")
KALKULATOR = "calculate"  # D112
NAZWY.update({"calculate": KALKULATOR, "calculator": KALKULATOR, "calc": KALKULATOR, "math": KALKULATOR,
              "kalkulator": KALKULATOR, "oblicz": KALKULATOR, "policz": KALKULATOR, "licz": KALKULATOR})
OPIS_KALKULATORA = ("- calculate(expression) - kalkulator: działania + - * / ** %, nawiasy, sqrt, round, min, max, log; "
                    "np. (1200 * 0.23) + 50.")
ZASADY_KALKULATORA = "Każdy rachunek licz narzędziem calculate, nie w pamięci, i podaj wynik z narzędzia."
# D112: prośba o rachunek - co najmniej dwie liczby i słowo albo znak działania. Pomiar (Bielik 7B): bez wymuszenia
# kalkulator w 1 z 3 rachunków, raz z fałszywym „obliczono narzędziem calculate” i złym wynikiem (VAT od 4399 zł).
PROSBA_O_RACHUNEK = re.compile(
    r"(?<!\w)(?:ile|oblicz\w*|policz\w*|wylicz\w*|sum\w*|różnic\w*|iloczyn\w*|razy|podziel\w*|pomnóż\w*|"
    r"procent\w*|vat|brutto|netto|rat\w*|odset\w*|średni\w*|średnia|kosztuj\w*|zapłac\w*)(?!\w)"
    r"|\d\s*(?:[-+*/×÷^%]|x\s*\d)", re.I)
POCZATEK_RACHUNKU = '<tool_call>\n{"name": "calculate", "arguments": {"expression": "'
GRAMATYKA_RACHUNKU = r'''root ::= zn{1,200} "\"}}\n</tool_call>"
zn ::= [0-9a-z +*/().,%^-]'''


def prosba_o_rachunek(polecenie: str) -> bool:
    return len(re.findall(r"\d+(?:[.,]\d+)?", polecenie or "")) >= 2 and bool(PROSBA_O_RACHUNEK.search(polecenie or ""))
POLA = {"name": "name", "nazwa": "name", "nazw": "name", "tool": "name", "function": "name",
        "query": "query", "q": "query", "zapytanie": "query", "zapyt": "query", "url": "url", "link": "url",
        "adres": "url", "method": "method", "metoda": "method", "headers": "headers", "naglowki": "headers",
        "body": "body", "data": "body", "json": "body", "tresc": "body",
        "path": "path", "file": "path", "filename": "path", "filepath": "path", "plik": "path", "sciezka": "path",
        "nazwapliku": "path", "content": "content", "text": "content", "zawartosc": "content",
        "prompt": "prompt", "description": "prompt", "opis": "prompt", "style": "style", "styl": "style", "genre": "style",
        "lyrics": "lyrics", "slowa": "lyrics", "tekstpiosenki": "lyrics", "duration": "duration", "dlugosc": "duration",
        "seconds": "duration", "length": "duration",
        "expression": "expression", "expr": "expression", "wyrazenie": "expression", "wyrażenie": "expression", "dzialanie": "expression", "działanie": "expression",
        "formula": "expression"}


class BladNarzedzia(Exception):
    """Błąd narzędzia - jego treść trafia do modelu jako wynik, żeby mógł spróbować inaczej."""


# --- bezpieczeństwo adresów ---

def sprawdz_adres(url: str) -> None:
    """Przepuszcza tylko http(s) do adresów publicznych w internecie."""
    u = urllib.parse.urlsplit(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise BladNarzedzia("Dozwolone są tylko pełne adresy http:// i https://.")
    try:
        adresy = {a[4][0] for a in socket.getaddrinfo(u.hostname, u.port or 443, proto=socket.IPPROTO_TCP)}
    except (socket.gaierror, UnicodeError, ValueError):
        raise BladNarzedzia(f"Nie znaleziono serwera {u.hostname}.") from None
    for adres in adresy:
        ip = ipaddress.ip_address(adres.split("%")[0])
        if ip.version == 6 and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        if not ip.is_global:
            raise BladNarzedzia(f"Adres {u.hostname} prowadzi do tego komputera albo sieci lokalnej - zablokowano.")


class _Przekierowania(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        sprawdz_adres(newurl)  # każde przekierowanie sprawdzane jak pierwszy adres
        return super().redirect_request(req, fp, code, msg, headers, newurl)


# shortcut: adres sprawdzany przed połączeniem, a urllib rozwiązuje DNS ponownie (teoretyczny DNS
# rebinding); API aplikacji i tak odrzuca obcy nagłówek Host. Pełne rozwiązanie: łączyć się z IP.
_otwieracz = urllib.request.build_opener(_Przekierowania)


def naglowki_wysylane(naglowki: dict | None) -> dict:
    """Komplet nagłówków żądania - te same pokazuje okno zgody i dziennik."""
    return {"User-Agent": AGENT, "Accept-Language": "pl,en;q=0.8",
            **{str(k): str(v) for k, v in (naglowki or {}).items()},
            "Accept-Encoding": "identity"}  # bez kompresji: odpowiedź czytamy jako tekst


def zadanie(metoda: str, url: str, naglowki: dict | None = None, tresc: str | None = None) -> dict:
    """Wykonuje żądanie HTTP. Odpowiedź z kodem błędu (np. 404) też jest wynikiem, nie wyjątkiem."""
    metoda = (metoda or "GET").upper()
    if metoda not in METODY:
        raise BladNarzedzia(f"Nieobsługiwana metoda {metoda}. Dozwolone: {', '.join(METODY)}.")
    sprawdz_adres(url)
    dane = tresc.encode("utf-8") if isinstance(tresc, str) and tresc else None
    # urllib nie powtarza treści POST przy przekierowaniu 307/308 - dane nie trafią po cichu pod inny adres
    zad = urllib.request.Request(url, data=dane, method=metoda, headers=naglowki_wysylane(naglowki))
    try:
        odp = _otwieracz.open(zad, timeout=CZAS_ZADANIA)
    except urllib.error.HTTPError as e:
        odp = e
    except (urllib.error.URLError, OSError) as e:
        raise BladNarzedzia(f"Nie udało się połączyć z {url}: {getattr(e, 'reason', e)}") from None
    with odp:
        try:
            surowe = odp.read(LIMIT_POBRANIA + 1)
        except http.client.IncompleteRead as e:  # serwer urwał przesyłanie (próba 2026-11-14) - to, co doszło
            surowe = e.partial
        except (http.client.HTTPException, OSError) as e:  # wcześniej przerywało całą odpowiedź modelu
            raise BladNarzedzia(f"Nie udało się odczytać {url}: {e}") from None
        typ = odp.headers.get("Content-Type", "")
        kodowanie = odp.headers.get_content_charset() or "utf-8"
        status = getattr(odp, "status", None) or odp.code
        adres = odp.geturl()
    przyciete = len(surowe) > LIMIT_POBRANIA
    if surowe and not any(t in typ.lower() for t in TEKSTOWE) and b"\0" in surowe[:1024]:
        tekst = f"[plik binarny {typ or 'nieznanego typu'}, {len(surowe)} B - pominięto]"
    else:
        try:
            tekst = surowe[:LIMIT_POBRANIA].decode(kodowanie, errors="replace")
        except LookupError:
            tekst = surowe[:LIMIT_POBRANIA].decode("utf-8", errors="replace")
    return {"status": status, "typ": typ, "tekst": tekst, "url": adres, "przyciete": przyciete}


# --- HTML -> tekst ---

class _Tekst(HTMLParser):
    POMIJANE = {"script", "style", "noscript", "svg", "template", "iframe", "nav"}
    PUSTE = {"img", "br", "hr", "input", "meta", "link", "source", "area", "base", "col", "embed", "wbr", "track"}
    BLOKOWE = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article",
               "header", "footer", "table", "pre", "blockquote", "ul", "ol", "dd", "dt", "form"}

    # menu, listy języków, banery cookies: zjadają limit znaków, zanim model dojdzie do treści
    SMIECI = re.compile(r"dropdown|menu|navbox|sidebar|cookie|breadcrumb|lang", re.I)
    ROLE_SMIECI = {"navigation", "menu", "menubar", "search", "banner", "contentinfo", "dialog"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.czesci, self.glowne, self.tytul, self._w_tytule, self._w_glownej = [], [], "", False, 0
        self._pomin, self._pomin_tag = 0, None  # głębokość pomijanego elementu i jego znacznik

    def _dopisz(self, tekst):
        self.czesci.append(tekst)
        if self._w_glownej:
            self.glowne.append(tekst)

    def _smieci(self, tag, attrs):
        if tag in self.POMIJANE:
            return True
        if tag in ("html", "body", "main", "article") or tag in self.PUSTE:  # puste nie mają końca
            return False
        a = dict(attrs)
        return (a.get("role") in self.ROLE_SMIECI or a.get("aria-hidden") == "true"
                or bool(self.SMIECI.search(f"{a.get('class') or ''} {a.get('id') or ''}")))

    def handle_starttag(self, tag, attrs):
        if self._pomin:
            self._pomin += tag == self._pomin_tag
            return
        if tag in ("main", "article"):
            self._w_glownej += 1
        if tag == "title":
            self._w_tytule = True
        elif self._smieci(tag, attrs):
            self._pomin, self._pomin_tag = 1, tag
        elif tag in self.BLOKOWE:
            self._dopisz("\n")

    def handle_startendtag(self, tag, attrs):  # <br/>, <img/>: bez zawartości, nie otwierają pomijania
        if not self._pomin and tag in self.BLOKOWE:
            self._dopisz("\n")

    def handle_endtag(self, tag):
        if self._pomin:
            self._pomin -= tag == self._pomin_tag
            return
        if tag in ("main", "article"):
            self._w_glownej = max(0, self._w_glownej - 1)
        if tag == "title":
            self._w_tytule = False
        elif tag in ("td", "th"):
            self._dopisz(" | ")  # komórki tabel (kursy, ceny) bez sklejania
        elif tag in self.BLOKOWE:
            self._dopisz("\n")

    def handle_data(self, data):
        if self._w_tytule:
            self.tytul += data
        elif not self._pomin:
            self._dopisz(data)


def tekst_z_html(html: str) -> tuple[str, str]:
    """(tytuł, czytelny tekst strony) bez skryptów, stylów i nawigacji; z <main>/<article>, jeśli są."""
    p = _Tekst()
    p.feed(html)
    p.close()
    tresc = "".join(p.glowne) if "".join(p.glowne).strip() else "".join(p.czesci)
    linie = (re.sub(r"[ \t\r\f\v\xa0]+", " ", linia).strip(" |") for linia in tresc.split("\n"))
    return " ".join(p.tytul.split()), "\n".join(linia for linia in linie if linia)


# --- narzędzia ---

class _WynikiDDG(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.wyniki, self._pole = [], None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        klasy = (a.get("class") or "").split()
        if tag == "a" and "result__a" in klasy:
            self.wyniki.append({"tytul": "", "url": _adres_ddg(a.get("href") or ""), "opis": ""})
            self._pole = "tytul"
        elif "result__snippet" in klasy and self.wyniki:
            self._pole = "opis"

    def handle_endtag(self, tag):
        if tag in ("a", "div", "td"):
            self._pole = None

    def handle_data(self, data):
        if self._pole:
            self.wyniki[-1][self._pole] += data


def _adres_ddg(href: str) -> str:
    """DuckDuckGo czasem podaje adres przez własne przekierowanie (/l/?uddg=...)."""
    if href.startswith("//"):
        href = "https:" + href
    u = urllib.parse.urlsplit(href)
    if u.path.startswith("/l/"):
        return urllib.parse.parse_qs(u.query).get("uddg", [href])[0]
    return href


def _formularz_ddg(zapytanie: str) -> str:
    return urllib.parse.urlencode({"q": zapytanie, "kl": "pl-pl"})


def adres_szukania(zapytanie: str) -> str:
    """D111: zapytanie w adresie (GET) - od 2026-11 DuckDuckGo odpowiada na POST stroną „anomaly” (kod 202)."""
    return f"{DDG}?{_formularz_ddg(zapytanie)}"


def _wyniki_ddg(odp: dict) -> list[dict]:
    p = _WynikiDDG()
    p.feed(odp["tekst"])
    return [{k: " ".join(v.split()) for k, v in w.items()} for w in p.wyniki
            if w["url"].startswith("http") and "duckduckgo.com/y.js" not in w["url"]]  # bez reklam


def _z_ponowieniem(*argumenty) -> dict:
    """Chwilowe zerwanie połączenia przez DuckDuckGo (np. WinError 10054, próba 2026-11-18) - jedna ponowna próba."""
    try:
        return zadanie(*argumenty)
    except BladNarzedzia:
        time.sleep(1)
        return zadanie(*argumenty)


def szukaj(zapytanie: str, ile: int = 8) -> list[dict]:
    if not zapytanie.strip():
        raise BladNarzedzia("Puste zapytanie.")
    odp = _z_ponowieniem("GET", adres_szukania(zapytanie))
    wyniki = _wyniki_ddg(odp)
    if not wyniki and ("anomaly" in odp["tekst"] or odp["status"] != 200):
        odp = _z_ponowieniem("POST", DDG, NAGLOWKI_DDG, _formularz_ddg(zapytanie))  # druga droga, gdyby GET był blokowany
        wyniki = _wyniki_ddg(odp)
    if not wyniki and ("anomaly" in odp["tekst"] or odp["status"] != 200):
        raise BladNarzedzia("DuckDuckGo tymczasowo odmówił wyszukiwania. Spróbuj za chwilę albo przeczytaj stronę bezpośrednio.")
    return wyniki[:ile]


def _przytnij(tekst: str, limit: int) -> str:
    return tekst if len(tekst) <= limit else tekst[:limit] + f"\n…(ucięto, pełna treść ma {len(tekst)} znaków)"


def przygotuj(blok: str, sekrety=(), folder=None, siec: bool = True, media=None, kalkulator: bool = False) -> dict:
    """Plan wywołania z bloku <tool_call>: co dokładnie wyjdzie do sieci, wykryte dane prywatne i czy potrzebna zgoda.

    Plan z kluczem "blad" nie jest wykonywany - błąd wraca do modelu.
    folder: folder roboczy rozmowy (narzędzia plików, D74); siec: czy są narzędzia internetu.
    """
    try:
        w = _parsuj(blok)
    except BladNarzedzia as e:
        return {"opis": "Nieudane wywołanie narzędzia", "blad": str(e)}
    nazwa = NAZWY.get(re.sub(r"[\W_]", "", str(w.get("name", "")).lower()))
    if nazwa in pliki.NARZEDZIA and folder is not None:
        return pliki.plan_narzedzia(nazwa, w, folder)
    if nazwa in MEDIA and media is not None and nazwa in media.narzedzia:
        return media.plan(nazwa, w)
    if nazwa == KALKULATOR and kalkulator:  # D112: bez sieci i bez danych - zawsze bez pytania
        wyrazenie = str(w.get("expression") or w.get("query") or "").strip()
        return {"opis": f"Liczę: {wyrazenie}", "narzedzie": KALKULATOR, "wyrazenie": wyrazenie}
    if nazwa not in SIEC or not siec:
        dostepne = ", ".join([*(SIEC if siec else ()), *(pliki.NARZEDZIA if folder is not None else ()),
                              *(media.narzedzia if media is not None else ()), *((KALKULATOR,) if kalkulator else ())])
        return {"opis": f"Nieznane narzędzie: {w.get('name') or '?'}",
                "blad": f"nieznane narzędzie. Dostępne: {dostepne}. Przykład:\n{PRZYKLAD}"}
    if nazwa == "search":
        zapytanie = str(w.get("query") or "")
        plan = {"opis": f"Szukam: {zapytanie}", "zapytanie": zapytanie, "metoda": "GET", "url": adres_szukania(zapytanie),
                "naglowki": {}, "tresc": None}
        sprawdzane = [zapytanie]
    elif nazwa == "fetch":
        url = str(w.get("url") or "")
        plan = {"opis": f"Czytam: {url}", "metoda": "GET", "url": url, "naglowki": {}, "tresc": None}
        sprawdzane = [url, urllib.parse.unquote_plus(url)]
    else:  # http
        metoda, url = str(w.get("method") or "GET").upper(), str(w.get("url") or "")
        naglowki, tresc = w.get("headers") or {}, w.get("body")
        if not isinstance(naglowki, dict):
            return {"opis": f"{metoda} {url}", "blad": "Pole „headers” musi być obiektem JSON."}
        if tresc is not None and not isinstance(tresc, str):
            tresc = json.dumps(tresc, ensure_ascii=False)
        if tresc and not any(k.lower() == "content-type" for k in naglowki):
            try:  # modele często pomijają ten nagłówek - bez niego JSON trafia do serwera jako formularz
                json.loads(tresc)
                naglowki = {**naglowki, "Content-Type": "application/json"}
            except json.JSONDecodeError:
                pass
        plan = {"opis": f"{metoda} {url}", "metoda": metoda, "url": url, "naglowki": naglowki, "tresc": tresc or None}
        sprawdzane = [url, urllib.parse.unquote_plus(url), *(f"{k}: {v}" for k, v in naglowki.items()),
                      tresc or "", urllib.parse.unquote_plus(tresc or "")]
    plan["narzedzie"] = nazwa
    plan["wykryte"] = prywatne.wykryj("\n".join(sprawdzane), sekrety)
    # wyszukiwanie i odczyt bez pytania; wysyłanie danych (metoda albo treść żądania) i dane prywatne - za zgodą
    plan["wysyla"] = nazwa == "http" and (plan["metoda"] in WYSYLAJACE or plan["tresc"] is not None)
    plan["zgoda"] = plan["wysyla"] or bool(plan["wykryte"])
    return plan


def do_dziennika(plan: dict) -> dict:
    """Dokładnie to, co wychodzi do sieci (z nagłówkami dodawanymi przez aplikację)."""
    tresc = plan.get("tresc")
    return {"metoda": plan["metoda"], "url": plan["url"], "naglowki": naglowki_wysylane(plan["naglowki"]),
            "tresc": tresc[:LIMIT_DZIENNIKA] + ("…" if len(tresc) > LIMIT_DZIENNIKA else "") if tresc else None}


def _tekst_strony(odp: dict) -> str:
    tekst = odp["tekst"]
    if "html" in odp["typ"].lower() or tekst.lstrip()[:15].lower().startswith(("<!doctype", "<html")):
        tytul, tekst = tekst_z_html(tekst)
        tekst = f"Tytuł: {tytul}\n\n{tekst}" if tytul else tekst
    return tekst


def _przeczytaj_pierwszy(wyniki: list[dict], limit: int, krok: dict) -> tuple[str, str] | None:
    """Czyta pierwszy (a gdy się nie uda - drugi) wynik wyszukiwania. Każda próba trafia do dziennika kroku."""
    for r in wyniki[:2]:
        if prywatne.wykryj(r["url"]):  # adres od wyszukiwarki, ale gdyby niósł dane prywatne - nie wysyłamy
            continue
        proba = {"metoda": "GET", "url": r["url"], "naglowki": naglowki_wysylane({}), "tresc": None}
        krok.setdefault("odczyty", []).append(proba)
        try:
            odp = zadanie("GET", r["url"])
        except BladNarzedzia as e:
            proba["blad"] = str(e)
            continue
        tekst = _tekst_strony(odp)
        if odp["status"] < 400 and len(tekst) >= 200:
            krok["opis"] += f" · czytam: {urllib.parse.urlsplit(r['url']).hostname}"
            return odp["url"], _przytnij(tekst, max(500, limit))
        proba["blad"] = f"status {odp['status']}" if odp["status"] >= 400 else "prawie pusta strona"
    return None


def wykonaj(plan: dict, limit: int) -> tuple[dict, str]:
    """Wykonuje przygotowany plan. Zwraca (krok dla interfejsu i dziennika, wynik dla modelu)."""
    if "blad" in plan:
        return {"opis": plan["opis"], "ok": False, "odpowiedz": f"Błąd: {plan['blad']}"}, f"Błąd: {plan['blad']}"
    krok = {"opis": plan["opis"], "ok": True, "zadanie": do_dziennika(plan)}
    if plan["narzedzie"] != "search":
        krok["url"] = plan["url"]
    try:
        if plan["narzedzie"] == "search":
            wyniki = szukaj(plan["zapytanie"])
            krok["wyniki"] = [{"tytul": r["tytul"], "url": r["url"]} for r in wyniki]  # D105: linki pod odpowiedzią
            lista = "\n\n".join(f"{i}. {r['tytul']}\n{r['url']}\n{r['opis']}" for i, r in enumerate(wyniki, 1))
            if not lista:
                wynik = "Brak wyników."
            else:
                lista = _przytnij(lista, limit // 3)
                # małe modele rzadko same otwierają stronę i zmyślają liczby z zajawek - czytamy pierwszy wynik za nie
                strona = _przeczytaj_pierwszy(wyniki, limit - len(lista), krok)
                if strona:
                    wynik = (f"{lista}\n\nTreść pierwszego wyniku, który udało się otworzyć ({strona[0]}):\n{strona[1]}\n\n"
                             "Odpowiedz na podstawie tej treści. Jeśli nie ma w niej potrzebnych danych, użyj fetch "
                             "dla innego adresu z listy. Nie podawaj liczb, których nie ma w wynikach.")
                else:
                    wynik = (f"{lista}\n\nFragmenty bywają nieaktualne. Jeśli pytanie dotyczy liczb, cen, dat albo "
                             "prognoz, teraz wywołaj fetch dla najlepszego adresu z listy.")
        else:
            odp = zadanie(plan["metoda"], plan["url"], plan["naglowki"], plan["tresc"])
            if plan["narzedzie"] == "fetch":
                wynik = _przytnij(f"Adres: {odp['url']}\nStatus: {odp['status']}\n\n{_tekst_strony(odp)}", limit)
            else:
                wynik = _przytnij(f"Status: {odp['status']}\nContent-Type: {odp['typ']}\n\n{odp['tekst']}", limit)
            krok["ok"] = odp["status"] < 400
    except BladNarzedzia as e:
        krok["ok"] = False
        wynik = f"Błąd: {e}"
    krok["odpowiedz"] = wynik[:LIMIT_DZIENNIKA] + ("…" if len(wynik) > LIMIT_DZIENNIKA else "")
    return krok, wynik


class Zgody:
    """Żądania czekające na decyzję użytkownika (okno zgody w czacie -> POST /api/czat/zgoda)."""

    def __init__(self):
        self._blokada = threading.Lock()
        self._czekajace: dict[str, list] = {}

    def zglos(self, nr: str) -> None:
        with self._blokada:  # przed wysłaniem pytania do przeglądarki - szybkie kliknięcie nie trafi w próżnię
            self._czekajace[nr] = [threading.Event(), False, None]

    def czekaj(self, nr: str, stop, limit: float = CZAS_ZGODY) -> bool | None:
        """True/False - decyzja; None - brak decyzji (Zatrzymaj, zamknięta karta, upłynął czas)."""
        return self.czekaj_z_nazwa(nr, stop, limit)[0]

    def czekaj_z_nazwa(self, nr: str, stop, limit: float = CZAS_ZGODY) -> tuple[bool | None, str | None]:
        """Decyzja i nazwa pliku poprawiona przez użytkownika w karcie zapisu (D74; None - bez zmiany)."""
        czekajace = self._czekajace[nr]
        koniec = time.monotonic() + limit
        try:
            while not czekajace[0].wait(0.2):
                if stop.is_set() or time.monotonic() > koniec:
                    return None, None
            return czekajace[1], czekajace[2]
        finally:
            with self._blokada:
                self._czekajace.pop(nr, None)

    def rozstrzygnij(self, nr: str, zezwol: bool, nazwa: str | None = None) -> bool:
        with self._blokada:
            czekajace = self._czekajace.get(nr)
            if czekajace is None:
                return False
            czekajace[1], czekajace[2] = bool(zezwol), nazwa
            czekajace[0].set()
            return True


def _parsuj(blok: str) -> dict:
    """Wywołanie jako płaski słownik z polami kanonicznymi (name, query, url, method, headers, body).

    Przyjmuje {"name", "arguments"} (Hermes), płaski JSON oraz pary XML <param name=… value=…/>
    i <parameter=…>…</parameter>, które małe modele piszą zamiast JSON-a.
    """
    tekst = re.sub(r"^```(?:json)?|```$", "", blok.strip()).strip()
    w = None
    try:  # pierwszy obiekt; tekst po nim (zamykające ```, urwany token) pomijamy
        w = json.JSONDecoder().raw_decode(tekst[tekst.index("{"):])[0]
    except (ValueError, json.JSONDecodeError):
        domkniety = tekst + "}" * max(0, tekst.count("{") - tekst.count("}"))  # urwany na końcu generowania
        for kandydat in (tekst, *re.findall(r"\{.*\}", tekst, re.S), domkniety[domkniety.find("{"):]):
            try:
                w = json.loads(kandydat)
                break
            except json.JSONDecodeError:
                continue
    if not isinstance(w, dict):
        pary = re.findall(r'<param\w*\s+name\s*=\s*"([^"]*)"\s+value\s*=\s*"([^"]*)"', tekst)
        pary += re.findall(r"<parameter=([^>]+)>(.*?)</parameter>", tekst, re.S)
        if nazwa := re.search(r"<function=([^>]+)>", tekst):
            pary.append(("name", nazwa.group(1)))
        w = dict(pary) if pary else None
    if not isinstance(w, dict):
        raise BladNarzedzia(f"Nie rozpoznano wywołania narzędzia. Użyj dokładnie formatu:\n{PRZYKLAD}")
    argumenty = w.get("arguments") or w.get("parameters") or w.get("args") or {}
    if isinstance(argumenty, str):
        try:
            argumenty = json.loads(argumenty)
        except json.JSONDecodeError:
            argumenty = {}
    wynik = {}
    for k, v in {**w, **(argumenty if isinstance(argumenty, dict) else {})}.items():
        if pole := POLA.get(re.sub(r"[\W_]", "", str(k).lower())):  # „za py tan ie” -> zapytanie
            wynik.setdefault(pole, v.strip() if isinstance(v, str) else v)
    if isinstance(wynik.get("url"), str):  # adres nie zawiera spacji; modele z rozjechanym tokenizerem je wstawiają
        wynik["url"] = re.sub(r"\s+", "", wynik["url"])
    return wynik


# --- pętla rozmowy ---

ODPOWIEDZ_NA_KONCU = re.compile(r"<tool_response>\s*$")  # Bielik 7B pisał go przed gołym JSON-em wywołania (D92)


def _zapas(tekst: str) -> int:
    """Ile znaków z końca może być początkiem znacznika <tool_call> albo całym <tool_response> (tych jeszcze nie pokazujemy)."""
    if m := ODPOWIEDZ_NA_KONCU.search(tekst):
        return len(tekst) - m.start()
    for znacznik in (OTWARCIE, "<tool_response>"):
        for k in range(min(len(znacznik) - 1, len(tekst)), 0, -1):
            if tekst.endswith(znacznik[:k]):
                return k
    return 0


# wywołanie zapisane gołym JSON-em, bez <tool_call> - małe modele często pomijają znaczniki (porównanie bez spacji)
_POCZATKI_JSON = tuple(f'{f}{{"{k}":' for f in ("", "```", "```json") for k in ("name", "nazwa"))


def _poczatek_json(tekst: str, od: int) -> tuple[int, bool]:
    """Pierwsze miejsce od `od`, gdzie może zaczynać się wywołanie jako JSON: (indeks, pewne) albo (-1, False)."""
    for i in range(od, len(tekst)):
        if tekst[i] in "{`":
            zwarty = re.sub(r"\s+", "", tekst[i:i + 40])
            if zwarty.startswith(_POCZATKI_JSON):
                return i, True
            if any(p.startswith(zwarty) for p in _POCZATKI_JSON):
                return i, False  # za mało tekstu, żeby rozstrzygnąć - wstrzymujemy pokazywanie
    return -1, False


def _wywolanie_json(tekst: str) -> tuple[int, bool] | None:
    """Kompletny obiekt JSON na początku tekstu: (koniec, czy to wywołanie znanego narzędzia); None - jeszcze niekompletny."""
    i = tekst.find("{")
    try:
        obiekt, dlugosc = json.JSONDecoder().raw_decode(tekst[i:])
    except json.JSONDecodeError:
        return None
    nazwa = obiekt.get("name", obiekt.get("nazwa")) if isinstance(obiekt, dict) else None
    return i + dlugosc, NAZWY.get(re.sub(r"[\W_]", "", str(nazwa).lower())) is not None


def _strumien(gen, stop, prefiks: str = ""):
    """Przekazuje tokeny dalej, ukrywając wywołanie narzędzia. Zwraca (tekst przed wywołaniem, blok|None, statystyki).

    Wywołanie to blok <tool_call>…</tool_call> albo goły obiekt JSON z nazwą znanego narzędzia.
    prefiks: początek odpowiedzi podany modelowi przez aplikację (wymuszone wyszukiwanie) - tylko do rozpoznania bloku.
    """
    calosc, wyslane, poczatek, znacznik, statystyki = prefiks, 0, -1, False, {}
    for typ, dane in gen:
        if typ == "koniec":
            statystyki = dane
            continue
        if typ == "mysl":  # 6.5a.6: tok myślenia idzie do interfejsu bez zmian, nie jest częścią odpowiedzi
            yield typ, dane
            continue
        calosc += dane
        if poczatek < 0:
            granica = len(calosc) - _zapas(calosc)
            if (t := calosc.find(OTWARCIE, wyslane)) >= 0:
                poczatek, znacznik, granica = t, True, t
            elif (j := _poczatek_json(calosc, wyslane))[0] >= 0:
                przed = ODPOWIEDZ_NA_KONCU.search(calosc[:j[0]])  # „<tool_response>” przed gołym JSON-em - też ukryty
                granica = min(granica, max(wyslane, przed.start()) if przed else j[0])
                if j[1] and (w := _wywolanie_json(calosc[j[0]:])) is not None:
                    if w[1]:
                        poczatek = j[0]
                        gen.zatrzymaj()  # obiekt kompletny - reszty nie potrzeba
                    else:
                        granica = j[0] + w[0]  # zwykły JSON w odpowiedzi - pokazujemy
            if granica > wyslane:
                yield "token", calosc[wyslane:granica]
                wyslane = granica
        if (znacznik and ZAMKNIECIE in calosc[poczatek:]) or stop.is_set():
            gen.zatrzymaj()  # wywołanie kompletne - reszty nie potrzeba
    if poczatek < 0:
        j = _poczatek_json(calosc, wyslane)
        if j[1]:  # urwany JSON wywołania: parser zgłosi modelowi błąd zamiast pokazać go użytkownikowi
            poczatek = j[0]
        else:
            if len(calosc) > wyslane:
                yield "token", calosc[wyslane:]
            return calosc, None, statystyki
    if znacznik:
        return calosc[:poczatek], calosc[poczatek + len(OTWARCIE):].split(ZAMKNIECIE)[0], statystyki
    return calosc[:poczatek], calosc[poczatek:], statystyki


def z_instrukcja(wiadomosci: list[dict], siec: bool = True, pliki_: bool = False, media=None,
                 kalkulator: bool = False) -> list[dict]:
    """Prompt systemowy z opisem narzędzi: internetu (siec), folderu roboczego (pliki_, D74), obrazu i muzyki (media, D92),
    kalkulatora (D112)."""
    # bez daty i godziny: są w ostatniej wiadomości (D67), a tu psułyby co minutę pamięć podręczną promptu (D112)
    # bez tematu w przykładzie: Bielik 7B przepisywał „kurs euro NBP” i potem mówił o NBP (2026-11-17)
    przyklad = ('{"name": "search", "arguments": {"query": "..."}}' if siec
                else '{"name": "read_file", "arguments": {"path": "notatki.md"}}' if pliki_
                else media.przyklad if media is not None
                else '{"name": "calculate", "arguments": {"expression": "..."}}' if kalkulator else PRZYKLAD.splitlines()[1])
    instrukcja = INSTRUKCJA.format(
        dostep=" ".join([*(["Masz dostęp do internetu."] if siec else []), *([pliki.DOSTEP] if pliki_ else []),
                         *([media.dostep] if media is not None else [])]),
        przyklad=przyklad,
        lista="\n".join([*([NARZEDZIA_SIECI] if siec else []), *([pliki.OPIS_NARZEDZI] if pliki_ else []),
                         *([media.opis_narzedzi] if media is not None else []), *([OPIS_KALKULATORA] if kalkulator else [])]),
        zasady=" ".join([ZASADY_SIECI if siec else ZASADY_PLIKOW, *([media.zasady] if media is not None else []),
                         *([ZASADY_KALKULATORA] if kalkulator else [])]))
    if wiadomosci and wiadomosci[0]["role"] == "system":
        systemowa = wiadomosci[0]["content"].strip()
        return [{"role": "system", "content": f"{systemowa}\n\n{instrukcja}" if systemowa else instrukcja},
                *wiadomosci[1:]]
    return [{"role": "system", "content": instrukcja}, *wiadomosci]


ODMOWA = ("Użytkownik nie zgodził się na wysłanie tego żądania. Nie ponawiaj go w innej formie; "
          "odpowiedz bez niego albo zapytaj użytkownika, czy i jakie dane możesz wysłać.")


def _zapytaj(plan: dict, zgody, stop):
    """Pokazuje plan w oknie zgody i czeka na decyzję. Zwraca (krok, wynik) przy odmowie albo None przy zgodzie.

    Zapis pliku (D74): karta z nazwą (do poprawienia) i treścią; poprawiona nazwa trafia do planu.
    """
    zapis = plan["narzedzie"] == "write_file"
    decyzja = nazwa = None
    if zgody is not None:
        nr = uuid.uuid4().hex
        zgody.zglos(nr)
        if plan.get("media"):  # M5 (D92): karta z opisem do poprawienia, modelem i szacowanym czasem
            yield "zgoda", {"id": nr, "rodzaj": "media", **plan["karta"]}
        elif zapis:
            yield "zgoda", {"id": nr, "rodzaj": "zapis", "opis": plan["opis"], "plik": plan["plik"],
                            "tresc": plan["tresc_pliku"], "istnieje": plan["istnieje"]}
        else:
            yield "zgoda", {"id": nr, "opis": plan["opis"], "wysyla": plan["wysyla"], "wykryte": plan["wykryte"],
                            "zapytanie": plan.get("zapytanie"), "po_plikach": plan.get("po_plikach", False),
                            **do_dziennika(plan)}
        decyzja, nazwa = zgody.czekaj_z_nazwa(nr, stop)
    powod = "odrzucone" if decyzja is False else "bez decyzji"
    if plan.get("media"):
        if decyzja:
            plan["edycja"] = nazwa if isinstance(nazwa, dict) else {}
            return None
        return {"opis": plan["opis"], "ok": False, "odrzucono": True, "powod": powod}, \
            "Użytkownik nie chce teraz tego tworzyć. Nie ponawiaj; odpowiedz krótko albo zapytaj, co zmienić."
    if zapis:
        if decyzja:
            # zastąpienie tylko pliku pokazanego w karcie; inna nazwa istniejącego pliku - zapis się nie uda
            plan["nadpisz"] = plan["istnieje"] and (nazwa is None or nazwa == plan["plik"])
            plan["plik"] = nazwa or plan["plik"]
            return None
        return {"opis": plan["opis"], "ok": False, "odrzucono": True, "plik": plan["plik"], "powod": powod}, pliki.ODMOWA
    if decyzja:
        return None
    krok = {"opis": plan["opis"], "ok": False, "odrzucono": True, "zadanie": do_dziennika(plan), "powod": powod}
    return krok, ODMOWA


def rozmowa(silnik, wiadomosci: list[dict], parametry: dict, stop, narzedzia=None, zgody=None, sekrety=(),
            siec: bool = True, folder=None, przeczytano: bool = False, polecenie: str = "", media=None,
            kalkulator: bool = False):
    """Generator zdarzeń ("start" | "token" | "zgoda" | "krok" | "koniec", dane) odpowiedzi z narzędziami.

    Pierwszy next() zgłasza błędy silnika (zajęty, brak modelu) - przed otwarciem strumienia.
    stop: threading.Event - przerwanie przez użytkownika (także między krokami i w oknie zgody).
    narzedzia: zamiennik wykonaj(plan, limit) dla internetu (testy). zgody: Zgody - bez nich żądania wymagające
    zgody są odrzucane. sekrety: dokładne wartości, których wysłanie trzeba zgłosić (np. token HF).
    siec: narzędzia internetu; folder: folder roboczy - narzędzia plików (D74); przeczytano: model ma już
    w rozmowie treść plików (fragmenty D73) - wtedy każde żądanie do internetu czeka na zgodę.
    polecenie: ostatnia wiadomość użytkownika bez dodatków - przypominana po każdym wyniku narzędzia plików.
    media: narzędzia obrazu i muzyki (D92) - obiekt z narzedzia, plan(), wykonaj(); udany wynik kończy odpowiedź
    (zdarzenie „media”), bo model czatu oddaje kartę i wraca w tle.
    """
    wiadomosci = z_instrukcja(wiadomosci, siec, folder is not None, media, kalkulator)
    planuj = lambda blok_: przygotuj(blok_, sekrety, folder, siec, media, kalkulator)  # noqa: E731
    poczatkowe = len(wiadomosci)
    limit = max(1500, int(silnik.kontekst * 0.6))  # znaków wyniku: ok. 1/5 kontekstu w tokenach
    start, tokeny, czas_gen, kroki = time.perf_counter(), 0, 0.0, 0
    znane = "\n".join(w["content"] for w in wiadomosci if isinstance(w.get("content"), str))  # adresy z rozmowy
    odpowiedz, linki = "", []
    wymus = siec and prosba_o_siec(polecenie)
    wymus_rachunek = kalkulator and not wymus and prosba_o_rachunek(polecenie)
    gguf = getattr(silnik, "silnik", None) == "llamacpp"  # gramatyki rozumie tylko llama-server (D106)
    nazwy = [*(SIEC if siec else ()), *(pliki.NARZEDZIA if folder is not None else ()),
             *(media.narzedzia if media is not None else ()), *((KALKULATOR,) if kalkulator else ())]
    for krok in range(MAKS_KROKOW + 1):
        if stop.is_set():
            break
        prefiks = (POCZATEK_SZUKANIA if wymus else POCZATEK_RACHUNKU if wymus_rachunek else "") if krok == 0 else ""
        gramatyka = GRAMATYKA_ZAPYTANIA if prefiks == POCZATEK_SZUKANIA else GRAMATYKA_RACHUNKU
        gen = (silnik.generuj(wiadomosci, {**parametry, **({"gramatyka": gramatyka} if gguf else {})}, prefiks)
               if prefiks else silnik.generuj(wiadomosci, parametry))
        if krok == 0:
            yield "start", gen.info
        tekst, blok, s = yield from _strumien(gen, stop, prefiks)
        odpowiedz += tekst
        tokeny += s.get("tokeny", 0)
        czas_gen += s.get("czas", 0)
        if blok is None or stop.is_set():
            break
        if krok == MAKS_KROKOW:
            yield "krok", {"opis": f"Przerwano: limit {MAKS_KROKOW} kroków", "ok": False}
            break
        plan = planuj(blok)
        if gguf and nazwy and str(plan.get("opis", "")).startswith(("Nieudane wywołanie", "Nieznane narzędzie")):
            # D106: zepsute wywołanie piszemy jeszcze raz, z gramatyką - prompt jest w pamięci podręcznej serwera
            ponowne = silnik.generuj(wiadomosci, {**parametry, "gramatyka": gramatyka_wywolania(nazwy)},
                                     f"{tekst}{OTWARCIE}\n")
            _, blok_g, s_g = yield from _strumien(ponowne, stop, f"{OTWARCIE}\n")
            tokeny += s_g.get("tokeny", 0)
            if blok_g is not None:
                blok, plan = blok_g, planuj(blok_g)
        if plan.get("narzedzie") == "search" and _kopia_przykladu(plan.get("zapytanie", ""), polecenie):
            if not wymus:  # model sięgnął po przykład, a użytkownik nie prosił o internet - nie szukamy
                wiadomosci = [*wiadomosci, {"role": "assistant", "content": f"{tekst}{OTWARCIE}\n{blok.strip()}\n{ZAMKNIECIE}"},
                              {"role": "user", "content": f"<tool_response>\n{BEZ_PRZYKLADU}\n</tool_response>"}]
                continue
            zastepcze = zapytanie_z_rozmowy(wiadomosci, polecenie)
            plan = planuj(json.dumps({"name": "search", "arguments": {"query": zastepcze}}))
        plikowe = plan.get("narzedzie") in pliki.NARZEDZIA
        if plan.get("narzedzie") == KALKULATOR and "blad" not in plan:  # D112: lokalnie, bez zgody i dziennika
            opis, wynik = kalkulator_.wykonaj(plan)
            kroki += 1
            yield "krok", opis
            if stop.is_set():
                break
            if tekst.strip():
                yield "token", "\n\n"
            wiadomosci = [*wiadomosci, {"role": "assistant", "content": f"{tekst}{OTWARCIE}\n{blok.strip()}\n{ZAMKNIECIE}"},
                          {"role": "user", "content": f"<tool_response>\n{wynik}\n</tool_response>"}]
            continue
        if przeczytano and not plikowe and "blad" not in plan:  # treść plików mogłaby wyjść w zapytaniu (D74)
            plan["zgoda"] = plan["po_plikach"] = True
        odmowa = (yield from _zapytaj(plan, zgody, stop)) if plan.get("zgoda") and "blad" not in plan else None
        if odmowa:
            opis, wynik = odmowa
        elif plan.get("media") and "blad" not in plan:
            opis, rezultat, wynik = yield from media.wykonaj(plan, stop)
            kroki += 1
            yield "krok", opis
            if rezultat:  # D92: wynik w odpowiedzi, model czatu wraca na kartę w tle - bez dalszego generowania
                yield "media", rezultat
                break
            if stop.is_set():
                break
            wiadomosci = [*wiadomosci, {"role": "assistant", "content": f"{tekst}{OTWARCIE}\n{blok.strip()}\n{ZAMKNIECIE}"},
                          {"role": "user", "content": f"<tool_response>\n{wynik}\n</tool_response>"}]
            continue
        else:
            opis, wynik = (pliki.wykonaj_narzedzie if plikowe else narzedzia or wykonaj)(plan, limit)
            if plan.get("zgoda"):
                opis["zatwierdzono"] = True
            przeczytano |= plikowe and plan["narzedzie"] != "write_file" and opis["ok"]
            linki += opis.get("wyniki") or []
        # za blokiem wyniku, z poleceniem użytkownika - tak mierzone (D74: bez polecenia Bielik 7B nie zapisywał)
        dopisek = ""
        if folder is not None and plan.get("narzedzie") != "write_file":  # po zapisie Gemma-4 zapisywała w kółko
            dopisek = (f"\nPolecenie użytkownika: „{polecenie[:500]}”" if polecenie else "") + f"\n{pliki.PRZYPOMNIENIE}"
        kroki += 1
        yield "krok", opis
        if stop.is_set():
            break
        if tekst.strip():
            yield "token", "\n\n"
        if krok == MAKS_KROKOW - 1:
            wynik += ("\n\nTo był ostatni dozwolony krok. Teraz odpowiedz bez narzędzi; czego nie udało się "
                      "sprawdzić, nazwij wprost zamiast zgadywać.")
        for w in wiadomosci[poczatkowe:]:  # starsze wyniki skracamy, żeby nie wypchnęły pytania z kontekstu
            if w["role"] == "user" and len(w["content"]) > 800:
                w["content"] = w["content"][:600] + "\n…(skrócono starszy wynik)\n</tool_response>"
        znane += f"\n{wynik}"
        wiadomosci = [*wiadomosci, {"role": "assistant", "content": f"{tekst}{OTWARCIE}\n{blok.strip()}\n{ZAMKNIECIE}"},
                      {"role": "user", "content": f"<tool_response>\n{wynik}\n</tool_response>{dopisek}"}]
    koniec = {"tokeny": tokeny, "czas": round(time.perf_counter() - start, 2),
              "tok_s": round(tokeny / czas_gen, 1) if czas_gen > 0 else 0,
              "przerwano": stop.is_set(), "kroki": kroki}
    if siec and (podejrzane := zmyslone_linki(odpowiedz, znane)):  # D104: ostrzeżenie pod odpowiedzią
        koniec["zmyslone_linki"] = podejrzane
    if linki and PROSBA_O_LINK.search(polecenie or ""):  # D105: prawdziwe adresy niezależnie od tego, co napisał model
        koniec["linki"] = linki_dla_prosby(polecenie, linki)
    yield "koniec", koniec
