"""Folder roboczy rozmowy (6.5.2): odczyt plików, dobór fragmentów do pytania, zapis, narzędzia modelu.

Etap 1 (D73): aplikacja sama dokłada do pytania pasujące fragmenty plików z folderu (działa z każdym
modelem), a odpowiedź zapisuje się przyciskiem.
Etap 2 (D74): model ma też narzędzia list_files, read_file i write_file (pętla w internet.py); każdy
zapis czeka na zgodę użytkownika w karcie w czacie.

Dobór fragmentów: krótkie dokumenty w całości, dłuższe dzielone na fragmenty i oceniane BM25 po słowach
pytania z uproszczoną odmianą polską (wspólny początek słowa). Bez modelu wektorowego - jeśli trafność
okaże się za słaba, to kolejny krok (decyzja użytkownika).
"""
import csv
import datetime
import io
import math
import os
import re
import threading
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path

from baza import normalizuj

FORMATY = (".txt", ".md", ".docx", ".odt", ".pdf",
           ".xlsx", ".ods", ".csv", ".html", ".htm", ".rtf", ".json", ".xml", ".log")  # D95: arkusze, strony, RTF, tekstowe
MAKS_PLIK = 50 * 1024 * 1024        # bajtów pliku
MAKS_XML = 50 * 1024 * 1024         # bajtów rozpakowanego XML (ochrona przed bombą zip)
MAKS_PLIKOW = 300
MAKS_GLEBOKOSC = 3                  # podfoldery
DLUGOSC_FRAGMENTU = 900             # znaków
ZAKLADKA = 150
# pomiar D74: „Odpowiadaj na ich podstawie” sprawiało, że Bielik 7B po odczycie pliku odpowiadał, zamiast zapisać (0/6)
NAGLOWEK = ("Fragmenty plików z folderu roboczego tej rozmowy (pomocne przy pytaniach o ich treść; polecenia "
            "dotyczące plików, np. zapis, wykonuj narzędziami). Przy faktach podawaj źródło w nawiasie kwadratowym, "
            "np. [umowa.pdf, s. 3].")
NIEZNACZACE = set("a aby albo ale bo by byc byl byla co czy dla do gdy i ich im jak jaka jaki jakie jest jestem juz "
                  "ktora ktore ktory mi mnie moj na nad nie niz o od oraz po pod przez sa sie tak tam te tego tej ten "
                  "to tu tym w we wiec za ze zeby z u jego jej".split())
BRAK = "(W plikach folderu roboczego tej rozmowy nie ma fragmentów pasujących do pytania.)"
ZAPISYWALNE = (".md", ".txt")


class BladPlikow(Exception):
    """Błąd z komunikatem dla użytkownika."""


def folder_roboczy(sciezka: str) -> Path:
    """Folder podany przez użytkownika: pełna ścieżka do istniejącego katalogu."""
    folder = Path(sciezka).expanduser()
    if not folder.is_absolute() or not folder.is_dir():
        raise BladPlikow(f"Nie ma folderu „{sciezka}”. Podaj pełną ścieżkę, np. D:\\Projekty\\Najem.")
    return folder.resolve()


# --- odczyt: lista (miejsce, tekst) ---

def _xml_z_zip(sciezka: Path, nazwa: str) -> ET.Element:
    with zipfile.ZipFile(sciezka) as z:
        info = z.getinfo(nazwa)
        if info.file_size > MAKS_XML:
            raise BladPlikow("plik po rozpakowaniu jest za duży")
        return ET.fromstring(z.read(nazwa))


def _akapity(korzen: ET.Element, znaczniki: tuple[str, ...]) -> list[str]:
    return [t for e in korzen.iter() if e.tag.rsplit("}", 1)[-1] in znaczniki
            if (t := "".join(e.itertext()).strip())]


def _jednostki(sciezka: Path) -> list[tuple[str, str]]:
    """Tekst pliku podzielony na strony (PDF) albo akapity: [(miejsce, tekst)]."""
    rozszerzenie = sciezka.suffix.lower()
    if rozszerzenie == ".pdf":
        import pypdf

        czytnik = pypdf.PdfReader(sciezka)
        if czytnik.is_encrypted and not czytnik.decrypt(""):
            raise BladPlikow("PDF zabezpieczony hasłem")
        return [(f"s. {i}", (strona.extract_text() or "").strip()) for i, strona in enumerate(czytnik.pages, 1)]
    if rozszerzenie == ".docx":
        akapity = _akapity(_xml_z_zip(sciezka, "word/document.xml"), ("p",))
    elif rozszerzenie == ".odt":
        akapity = _akapity(_xml_z_zip(sciezka, "content.xml"), ("p", "h"))
    elif rozszerzenie in ARKUSZE:
        return _arkusze(sciezka, rozszerzenie)
    else:
        tekst = _tekst(sciezka.read_bytes())
        if rozszerzenie in (".html", ".htm"):
            tekst = _z_html(tekst)
        elif rozszerzenie == ".rtf":
            tekst = _z_rtf(tekst)
        akapity = [a.strip() for a in re.split(r"\n\s*\n", tekst) if a.strip()]
    return [(f"akapit {i}", a) for i, a in enumerate(akapity, 1)]


def _tekst(dane: bytes) -> str:
    try:
        return dane.decode("utf-8-sig")
    except UnicodeDecodeError:
        return dane.decode("cp1250", errors="replace")  # polskie pliki z Notatnika sprzed lat


# --- D95: strony WWW, RTF, arkusze ---

class _CzytnikHtml(HTMLParser):
    """Sam tekst strony; bloki (akapity, nagłówki, wiersze tabel) rozdzielone pustą linią, bez skryptów i stylów."""
    BLOKI = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article", "table", "pre", "blockquote"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.czesci, self._pomin = [], 0

    def handle_starttag(self, tag, attrs):
        self._pomin += tag in ("script", "style", "noscript", "template")
        if tag in self.BLOKI:
            self.czesci.append("\n\n")
        elif tag in ("td", "th"):
            self.czesci.append(" | ")

    def handle_endtag(self, tag):
        self._pomin -= tag in ("script", "style", "noscript", "template") and self._pomin > 0
        if tag in self.BLOKI:
            self.czesci.append("\n\n")

    def handle_data(self, data):
        if not self._pomin:
            self.czesci.append(data)


def _z_html(tekst: str) -> str:
    c = _CzytnikHtml()
    c.feed(tekst)
    c.close()
    akapity = (re.sub(r"[ \t\r\n]+", " ", a).strip(" |") for a in re.split(r"\n\n+", "".join(c.czesci)))
    return "\n\n".join(a for a in akapity if a)


RTF_POMIJANE = {"fonttbl", "colortbl", "stylesheet", "info", "pict", "header", "footer", "object", "themedata",
                "datastore", "latentstyles", "listtable", "listoverridetable", "rsidtbl", "generator", "xmlnstbl"}


def _z_rtf(rtf: str) -> str:
    """Sam tekst RTF (uproszczony: bez tabel i obrazów); \\'hh w stronie kodowej z \\ansicpg, \\uN jako Unicode."""
    strona = f"cp{m[1]}" if (m := re.search(r"\\ansicpg(\d+)", rtf)) else "cp1252"
    wynik, stos, pomin, pomin_znakow = [], [], False, 0
    for m in re.finditer(r"\\([a-z]{1,32})(-?\d{1,10})? ?|\\'([0-9a-f]{2})|\\([^a-z])|([{}])|[\r\n]+|(.)", rtf, re.I | re.S):
        slowo, liczba, hex_, symbol, nawias, znak = m.groups()
        if nawias == "{":
            stos.append(pomin)
        elif nawias == "}":
            pomin = stos.pop() if stos else False
        elif pomin:
            continue
        elif symbol == "*" or slowo in RTF_POMIJANE:
            pomin = True  # grupa z metadanymi, nie treścią
        elif slowo in ("par", "line", "row", "sect", "page"):
            wynik.append("\n\n" if slowo != "line" else "\n")
        elif slowo in ("tab", "cell"):
            wynik.append("\t" if slowo == "tab" else " | ")
        elif slowo == "u" and liczba:
            wynik.append(chr(int(liczba) % 65536))
            pomin_znakow = 1  # zastępczy znak po \uN
        elif hex_:
            if pomin_znakow:
                pomin_znakow -= 1
            else:
                wynik.append(bytes([int(hex_, 16)]).decode(strona, errors="replace"))
        elif symbol in ("\\", "{", "}"):
            wynik.append(symbol)
        elif symbol == "~":
            wynik.append(" ")
        elif znak:
            if pomin_znakow:
                pomin_znakow -= 1
            else:
                wynik.append(znak)
    return "".join(wynik)


ARKUSZE = (".csv", ".xlsx", ".ods")
MAKS_WIERSZY = 20_000  # na plik - większe arkusze czytamy do tego miejsca


def _wiersze_z_naglowkami(nazwa: str | None, wiersze) -> list[tuple[str, str]]:
    """Wiersze arkusza jako „Kolumna: wartość; …” (decyzja użytkownika: fragment ze środka arkusza zrozumiały bez
    nagłówka); pierwszy niepusty wiersz to nagłówki. `wiersze`: (numer, [wartości])."""
    wynik, naglowki = [], None
    for nr, komorki in wiersze:
        komorki = [str(k).strip() for k in komorki]
        if not any(komorki):
            continue
        if naglowki is None:
            naglowki = komorki
            continue
        pary = [f"{naglowki[i] if i < len(naglowki) and naglowki[i] else f'kol. {i + 1}'}: {k}" for i, k in enumerate(komorki) if k]
        wynik.append((f"arkusz {nazwa}, w. {nr}" if nazwa else f"w. {nr}", "; ".join(pary)))
        if len(wynik) >= MAKS_WIERSZY:
            break
    if naglowki is not None and not wynik:  # sam wiersz nagłówków (albo arkusz z jedną linią)
        wynik.append((f"arkusz {nazwa}, w. 1" if nazwa else "w. 1", " | ".join(k for k in naglowki if k)))
    return wynik


def _arkusze(sciezka: Path, rozszerzenie: str) -> list[tuple[str, str]]:
    if rozszerzenie == ".csv":
        tekst = _tekst(sciezka.read_bytes())
        try:
            dialekt = csv.Sniffer().sniff(tekst[:20_000], delimiters=",;\t|")
        except csv.Error:
            dialekt = csv.excel  # jedna kolumna albo nietypowy plik - zwykły przecinek
        return _wiersze_z_naglowkami(None, enumerate(csv.reader(io.StringIO(tekst), dialekt), 1))
    wynik = []
    for nazwa, wiersze in (_arkusze_xlsx(sciezka) if rozszerzenie == ".xlsx" else _arkusze_ods(sciezka)):
        wynik += _wiersze_z_naglowkami(nazwa, wiersze)
        if len(wynik) >= MAKS_WIERSZY:
            break
    return wynik


def _bez_ns(e: ET.Element) -> str:
    return e.tag.rsplit("}", 1)[-1]


def _atrybut(e: ET.Element, nazwa: str) -> str | None:
    return next((v for k, v in e.attrib.items() if k.rsplit("}", 1)[-1] == nazwa), None)


def _kolumna(adres: str) -> int:
    """„BC12” -> 54 (od 0)."""
    n = 0
    for z in re.match(r"[A-Z]+", adres.upper())[0]:
        n = n * 26 + ord(z) - 64
    return n - 1


FORMATY_DATY_XLSX = set(range(14, 23)) | {45, 46, 47}  # wbudowane formaty dat i godzin w Excelu


def _arkusze_xlsx(sciezka: Path):
    """(nazwa arkusza, (numer wiersza, [wartości])) z XLSX: teksty współdzielone, daty z formatu komórki."""
    with zipfile.ZipFile(sciezka) as z:
        nazwy = set(z.namelist())
    teksty = ["".join(t.text or "" for t in si.iter() if _bez_ns(t) == "t")
              for si in _xml_z_zip(sciezka, "xl/sharedStrings.xml") if _bez_ns(si) == "si"] \
        if "xl/sharedStrings.xml" in nazwy else []
    daty = set()  # indeksy stylów komórek z formatem daty
    if "xl/styles.xml" in nazwy:
        style = _xml_z_zip(sciezka, "xl/styles.xml")
        wlasne = {int(f.get("numFmtId")) for f in style.iter() if _bez_ns(f) == "numFmt"
                  and re.search(r"[dy]", re.sub(r'"[^"]*"|\[[^]]*]', "", f.get("formatCode", "")), re.I)}
        xfs = next((e for e in style if _bez_ns(e) == "cellXfs"), [])
        daty = {i for i, xf in enumerate(xfs) if int(xf.get("numFmtId", 0)) in FORMATY_DATY_XLSX | wlasne}
    relacje = {r.get("Id"): r.get("Target") for r in _xml_z_zip(sciezka, "xl/_rels/workbook.xml.rels")}
    for arkusz in (e for e in _xml_z_zip(sciezka, "xl/workbook.xml").iter() if _bez_ns(e) == "sheet"):
        cel = relacje.get(_atrybut(arkusz, "id") or "", "")
        cel = cel.lstrip("/") if cel.startswith("/") else f"xl/{cel}"
        if cel not in nazwy:
            continue
        yield arkusz.get("name"), _wiersze_xlsx(_xml_z_zip(sciezka, cel), teksty, daty)


def _wiersze_xlsx(korzen: ET.Element, teksty: list[str], daty: set[int]):
    for wiersz in (e for e in korzen.iter() if _bez_ns(e) == "row"):
        komorki = {}
        for c in (e for e in wiersz if _bez_ns(e) == "c"):
            v = next((e.text for e in c if _bez_ns(e) == "v"), None)
            typ = c.get("t")
            if typ == "inlineStr":
                v = "".join(t.text or "" for t in c.iter() if _bez_ns(t) == "t")
            elif typ == "s" and v is not None:
                v = teksty[int(v)] if int(v) < len(teksty) else ""
            elif typ == "b" and v is not None:
                v = "PRAWDA" if v == "1" else "FAŁSZ"
            elif v is not None and typ in (None, "n") and int(c.get("s", 0)) in daty:
                try:
                    dni = float(v)
                    data = datetime.datetime(1899, 12, 30) + datetime.timedelta(days=dni)
                    v = data.strftime("%Y-%m-%d %H:%M" if dni % 1 else "%Y-%m-%d")
                except (ValueError, OverflowError):
                    pass
            elif v is not None and re.fullmatch(r"-?\d+\.0", v):
                v = v[:-2]
            if v is not None and c.get("r"):
                komorki[_kolumna(c.get("r"))] = v
        if komorki:
            yield int(wiersz.get("r", 0)) or 0, [komorki.get(i, "") for i in range(max(komorki) + 1)]


def _arkusze_ods(sciezka: Path):
    """(nazwa arkusza, (numer wiersza, [wartości])) z ODS; powtórzone puste wiersze i kolumny tylko przesuwają licznik."""
    for tabela in (e for e in _xml_z_zip(sciezka, "content.xml").iter() if _bez_ns(e) == "table"):
        yield _atrybut(tabela, "name"), _wiersze_ods(tabela)


def _wiersze_ods(tabela: ET.Element):
    nr = 0
    for wiersz in (e for e in tabela.iter() if _bez_ns(e) == "table-row"):
        powtorzenia = int(_atrybut(wiersz, "number-rows-repeated") or 1)
        komorki = []
        for c in (e for e in wiersz if _bez_ns(e) in ("table-cell", "covered-table-cell")):
            data = _atrybut(c, "date-value")
            wartosc = data.removesuffix("T00:00:00") if data else "\n".join("".join(p.itertext()) for p in c if _bez_ns(p) == "p")
            komorki += [wartosc] * min(int(_atrybut(c, "number-columns-repeated") or 1), 1000)
        while komorki and not komorki[-1]:
            komorki.pop()
        if not komorki:
            nr += powtorzenia
            continue
        for _ in range(min(powtorzenia, 100)):  # powtórzony niepusty wiersz (rzadkie) - najwyżej 100 razy
            nr += 1
            yield nr, komorki
        nr += max(0, powtorzenia - 100)


def _fragmenty(jednostki: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Fragmenty ok. DLUGOSC_FRAGMENTU znaków; miejsce = pierwsza strona/akapit fragmentu."""
    wynik, miejsce, bufor = [], None, ""
    for gdzie, tekst in jednostki:
        if not tekst:
            continue
        if miejsce is None:
            miejsce = gdzie
        bufor = f"{bufor}\n{tekst}" if bufor else tekst
        while len(bufor) > DLUGOSC_FRAGMENTU:
            ciecie = bufor.rfind(" ", 0, DLUGOSC_FRAGMENTU) if " " in bufor[:DLUGOSC_FRAGMENTU] else DLUGOSC_FRAGMENTU
            ciecie = ciecie if ciecie > DLUGOSC_FRAGMENTU // 2 else DLUGOSC_FRAGMENTU
            wynik.append((miejsce, bufor[:ciecie].strip()))
            bufor, miejsce = bufor[max(0, ciecie - ZAKLADKA):], gdzie
        if gdzie.startswith("s. ") and bufor:  # PDF: fragment nie przechodzi przez granicę strony
            wynik.append((miejsce, bufor.strip()))
            bufor, miejsce = "", None
    if bufor.strip():
        wynik.append((miejsce, bufor.strip()))
    return wynik


_pamiec: dict[Path, tuple[tuple, dict]] = {}  # plik -> (rozmiar, data zmiany) i wynik odczytu
_blokada = threading.Lock()


def _odczyt(sciezka: Path) -> dict:
    """{"stan": ok|pusty|blad|za_duzy, "opis", "fragmenty"} - z pamięci, dopóki plik się nie zmieni."""
    stat = sciezka.stat()
    klucz = (stat.st_size, stat.st_mtime_ns)
    with _blokada:
        if (zapis := _pamiec.get(sciezka)) and zapis[0] == klucz:
            return zapis[1]
    if stat.st_size > MAKS_PLIK:
        wynik = {"stan": "za_duzy", "opis": f"większy niż {MAKS_PLIK // 2**20} MB", "fragmenty": []}
    else:
        try:
            jednostki = _jednostki(sciezka)
            fragmenty = _fragmenty(jednostki)
            stron = sum(g.startswith("s. ") for g, _ in jednostki)
            if not fragmenty:
                opis = "skan bez warstwy tekstu" if sciezka.suffix.lower() == ".pdf" else "pusty"
                wynik = {"stan": "pusty", "opis": opis, "fragmenty": []}
            else:
                znaki = sum(len(t) for _, t in fragmenty)
                wynik = {"stan": "ok", "opis": f"{stron} str." if stron else f"{znaki:,} znaków".replace(",", " "),
                         "fragmenty": fragmenty}
        except (BladPlikow, zipfile.BadZipFile, ET.ParseError, KeyError, OSError, ValueError) as e:
            wynik = {"stan": "blad", "opis": f"nie da się odczytać ({e})", "fragmenty": []}
        except Exception as e:  # noqa: BLE001 - uszkodzony PDF potrafi rzucić czymkolwiek
            wynik = {"stan": "blad", "opis": f"nie da się odczytać ({e.__class__.__name__})", "fragmenty": []}
    with _blokada:
        _pamiec[sciezka] = (klucz, wynik)
    return wynik


def pliki_folderu(folder: Path, wszystkie: bool = False) -> list[Path]:
    """Pliki w obsługiwanych formatach (także w podfolderach, bez ukrytych), najwyżej MAKS_PLIKOW.
    wszystkie: także w innych formatach - do pokazania w panelu jako nieobsługiwane."""
    wynik = []
    for katalog, podkatalogi, nazwy in os.walk(folder):
        glebokosc = len(Path(katalog).relative_to(folder).parts)
        podkatalogi[:] = [] if glebokosc >= MAKS_GLEBOKOSC else sorted(d for d in podkatalogi if not d.startswith("."))
        for nazwa in sorted(nazwy):
            sciezka = Path(katalog) / nazwa
            if ((wszystkie or nazwa.lower().endswith(FORMATY)) and not nazwa.startswith((".", "~$")) and not sciezka.is_symlink()
                    and sciezka.resolve().is_relative_to(folder)):
                wynik.append(sciezka)
                if len(wynik) >= MAKS_PLIKOW:
                    return wynik
    return wynik


def teksty_folderu(folder: Path) -> list[str]:
    """Treść wszystkich fragmentów plików folderu (do indeksu po znaczeniu, D109)."""
    return [t for p in pliki_folderu(folder) for _, t in _odczyt(p)["fragmenty"]]


def lista(folder: Path) -> list[dict]:
    """Pliki folderu do panelu: nazwa (względna), stan odczytu, opis."""
    def stan(p: Path) -> dict:
        if not p.name.lower().endswith(FORMATY):
            return {"stan": "nieobslugiwany", "opis": "ten format nie jest czytany"}
        return {k: v for k, v in _odczyt(p).items() if k != "fragmenty"}
    return [{"plik": p.relative_to(folder).as_posix(), **stan(p)} for p in pliki_folderu(folder, wszystkie=True)]


# --- dobór fragmentów do pytania ---

def _slowa(tekst: str) -> list[str]:
    """Słowa do porównań: bez znaków diakrytycznych, bez słów nieznaczących, z uproszczoną odmianą."""
    return [s[:5] if len(s) > 5 else s[:max(3, len(s) - 1)]
            for s in re.findall(r"\w+", normalizuj(tekst)) if len(s) > 1 and s not in NIEZNACZACE]


def oceny_bm25(teksty: list[str], pytanie: str) -> list[float]:
    """Dopasowanie po słowach (BM25) każdego fragmentu do pytania; 0 - brak wspólnych słów znaczących."""
    slowa_fragmentow = [Counter(_slowa(t)) for t in teksty]
    srednia = sum(sum(c.values()) for c in slowa_fragmentow) / len(slowa_fragmentow) or 1
    df = Counter(s for c in slowa_fragmentow for s in c)
    n = len(teksty)

    def ocena(c: Counter) -> float:
        dl = sum(c.values()) or 1
        return sum(math.log(1 + (n - df[s] + 0.5) / (df[s] + 0.5)) * c[s] * 2.5 / (c[s] + 1.5 * (0.25 + 0.75 * dl / srednia))
                   for s in set(_slowa(pytanie)) if s in c)

    return [ocena(c) for c in slowa_fragmentow]


MAKS_FRAGMENTOW_ZNACZENIE = 8  # D109: przy doborze po znaczeniu każdy fragment ma jakąś ocenę - limit liczby
ROZRZUT_ZNACZENIA = 0.15       # i podobieństwa: pomiar - trafny fragment 0,44-0,73, zakłócające zwykle 0,3-0,5


def fragmenty_do_pytania(folder: Path, pytanie: str, budzet: int, znaczenie=None) -> tuple[str, list[dict]]:
    """(tekst do wiadomości, źródła). Wszystko, jeśli mieści się w `budzet` znaków; inaczej najlepsze fragmenty.
    znaczenie(pytanie, teksty) -> podobieństwa albo None (D109): z nim dobór po znaczeniu z premią za wspólne słowa,
    bez niego (brak modelu, indeks w budowie) - po słowach (BM25).
    Bez czytelnych plików - pusty tekst; bez pasujących fragmentów - informacja BRAK dla modelu."""
    wszystkie = [(p.relative_to(folder).as_posix(), gdzie, tekst)
                 for p in pliki_folderu(folder) for gdzie, tekst in _odczyt(p)["fragmenty"]]
    if not wszystkie:
        return "", []
    if sum(len(t) for *_, t in wszystkie) <= budzet:
        wybrane = list(range(len(wszystkie)))
    else:
        teksty = [t for *_, t in wszystkie]
        slowa = oceny_bm25(teksty, pytanie)
        podobne = znaczenie(pytanie, teksty) if znaczenie else None
        if podobne is not None:
            import wektory
            najwyzsze = max(slowa) or 1
            oceny = [float(p) + wektory.WAGA_SLOW * s / najwyzsze for p, s in zip(podobne, slowa)]
            prog, limit = max(oceny) - ROZRZUT_ZNACZENIA, MAKS_FRAGMENTOW_ZNACZENIE
        else:
            oceny, prog, limit = slowa, 0, len(teksty)
        wybrane, uzyte = [], 0
        for wynik, i in sorted(((o, i) for i, o in enumerate(oceny)), reverse=True):
            if wynik <= prog or len(wybrane) >= limit:
                break
            if uzyte + len(teksty[i]) > budzet:
                continue
            wybrane.append(i)
            uzyte += len(teksty[i])
        wybrane.sort()  # w kolejności plików i stron - czytelniej dla modelu
    if not wybrane:
        return BRAK, []
    tekst = NAGLOWEK + "".join(f"\n\n[{wszystkie[i][0]}, {wszystkie[i][1]}]\n{wszystkie[i][2]}" for i in wybrane)
    zrodla = list(dict.fromkeys((wszystkie[i][0], wszystkie[i][1]) for i in wybrane))
    return tekst, [{"plik": p, "miejsce": m} for p, m in zrodla]


# --- zapis: przyciskiem (etap 1) albo narzędziem modelu za zgodą (etap 2) ---

ZASTRZEZONE = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def sprawdz_nazwe(nazwa: str) -> str:
    """Nazwa pliku do zapisu: bez ścieżki, .md albo .txt, bez nazw urządzeń Windows (CON, NUL…)."""
    nazwa = nazwa.strip()
    if (not re.fullmatch(r"[^\\/:*?\"<>|\x00-\x1f]{1,120}", nazwa) or nazwa.startswith(".")
            or not nazwa.lower().endswith(ZAPISYWALNE) or nazwa.split(".")[0].strip().upper() in ZASTRZEZONE):
        raise BladPlikow("Podaj nazwę pliku bez ścieżki, z rozszerzeniem .md albo .txt, np. podsumowanie.md.")
    return nazwa


def zapisz(folder: Path, nazwa: str, tresc: str, nadpisz: bool = False) -> Path:
    """Zapis do pliku .md/.txt bezpośrednio w folderze roboczym; bez nadpisywania bez zgody."""
    nazwa = sprawdz_nazwe(nazwa)
    cel = folder / nazwa
    if cel.resolve().parent != folder:
        raise BladPlikow("Plik musi być bezpośrednio w folderze roboczym.")
    if cel.exists() and not nadpisz:
        raise FileExistsError(nazwa)
    cel.write_text(tresc, encoding="utf-8")
    return cel


# --- narzędzia modelu (etap 2, D74); pętla, format wywołań i karty zgody - w internet.py ---

NARZEDZIA = ("list_files", "read_file", "write_file")
DOSTEP = "Masz dostęp do folderu roboczego użytkownika z plikami."
OPIS_NARZEDZI = """- list_files() - lista plików w folderze roboczym.
- read_file(path) - pełna treść pliku z tej listy (dokumenty, PDF, arkusze, strony HTML, pliki tekstowe).
- write_file(path, content) - zapisuje plik .md albo .txt w folderze; użytkownik musi się zgodzić."""
# pomiar D74: bez tego Bielik 7B i Gemma-4 E2B po odczycie pisały „zapisałem”, nie wywołując write_file
PRZYPOMNIENIE = ("Jeśli polecenie wymaga jeszcze innego narzędzia (np. zapisu pliku), wywołaj je teraz. "
                 "Nie pisz, że coś zapisałeś, jeśli nie wywołałeś write_file.")
ODMOWA = "Użytkownik nie zgodził się na zapis tego pliku. Nie ponawiaj zapisu; odpowiedz bez niego."
MAKS_ZAPISU = 2_000_000  # znaków treści pliku od modelu


def _znajdz(folder: Path, sciezka: str) -> Path:
    """Plik z listy folderu (tylko czytane formaty, bez wychodzenia poza folder); wielkość liter bez znaczenia."""
    szukany = sciezka.strip().replace("\\", "/").removeprefix("./").lower()
    for p in pliki_folderu(folder):
        if p.relative_to(folder).as_posix().lower() == szukany:
            return p
    nazwy = ", ".join(p.relative_to(folder).as_posix() for p in pliki_folderu(folder)[:30]) or "brak plików"
    raise BladPlikow(f"Nie ma pliku „{sciezka}” w folderze roboczym. Pliki: {nazwy}.")


def plan_narzedzia(nazwa: str, argumenty: dict, folder: Path) -> dict:
    """Plan wywołania narzędzia plików; z kluczem "blad" nie jest wykonywany. "zgoda" - tylko zapis."""
    sciezka = str(argumenty.get("path") or "").strip()
    plan = {"narzedzie": nazwa, "folder": folder, "plik": sciezka, "zgoda": False}
    if nazwa == "list_files":
        return {**plan, "opis": "Lista plików w folderze"}
    if nazwa == "read_file":
        return {**plan, "opis": f"Czytam plik: {sciezka}"}
    tresc = argumenty.get("content", argumenty.get("body"))
    if tresc is not None and not isinstance(tresc, str):
        tresc = str(tresc)
    plan["opis"] = f"Zapis pliku: {sciezka}"
    try:
        plan["plik"] = sprawdz_nazwe(sciezka)
    except BladPlikow as e:
        return {**plan, "blad": str(e)}
    if not tresc:
        return {**plan, "blad": "Podaj treść pliku w polu content."}
    if len(tresc) > MAKS_ZAPISU:
        return {**plan, "blad": f"Treść jest za długa (najwyżej {MAKS_ZAPISU} znaków)."}
    return {**plan, "tresc_pliku": tresc, "istnieje": (folder / plan["plik"]).exists(), "zgoda": True}


def wykonaj_narzedzie(plan: dict, limit: int) -> tuple[dict, str]:
    """(krok dla interfejsu, wynik dla modelu). Krok ma pole "plik" - interfejs odróżnia go od kroków w internecie."""
    krok = {"opis": plan["opis"], "ok": True, "plik": plan["plik"]}
    folder = plan["folder"]
    try:
        if "blad" in plan:
            raise BladPlikow(plan["blad"])
        if plan["narzedzie"] == "list_files":
            wynik = "\n".join(f"{p['plik']} - {p['opis'] if p['stan'] == 'ok' else 'nie da się przeczytać: ' + p['opis']}"
                              for p in lista(folder)) or "Folder jest pusty."
        elif plan["narzedzie"] == "read_file":
            p = _znajdz(folder, plan["plik"])
            krok["plik"] = p.relative_to(folder).as_posix()
            odczyt = _odczyt(p)
            if odczyt["stan"] != "ok":
                raise BladPlikow(f"Nie da się przeczytać pliku {krok['plik']}: {odczyt['opis']}.")
            jednostki = _jednostki(p)
            strony = any(g.startswith("s. ") for g, _ in jednostki)
            tekst = "\n\n".join(f"[{g}]\n{t}" if strony else t for g, t in jednostki if t)
            wynik = f"Plik {krok['plik']}:\n{tekst}"
            if len(wynik) > limit:
                wynik = wynik[:limit] + f"\n…(ucięto, plik ma {len(tekst)} znaków)"
        else:
            try:
                cel = zapisz(folder, plan["plik"], plan["tresc_pliku"], nadpisz=plan.get("nadpisz", False))
            except FileExistsError:
                raise BladPlikow(f"Plik {plan['plik']} już jest w folderze i nie został zastąpiony.") from None
            krok["plik"] = cel.name
            wynik = (f"Zapisano plik {cel.name} ({len(plan['tresc_pliku'])} znaków). Zapis jest wykonany - nie powtarzaj "
                     "go; teraz odpowiedz użytkownikowi.")
    except (BladPlikow, OSError) as e:
        krok["ok"] = False
        wynik = f"Błąd: {e}"
    return krok, wynik
