"""Zabezpieczenia przed złośliwymi i podmienionymi modelami.

- podszywanie się pod oficjalne organizacje (typosquatting),
- analiza kodu Pythona dołączonego do modelu (trust_remote_code),
- weryfikacja plików wag: suma SHA-256 i poprawność nagłówka safetensors.

Pickle (.bin/.pt) nie jest tu skanowany: CzatAI nigdy takich plików nie pobiera.
"""
import ast
import hashlib
import json
import re
import struct
from pathlib import Path

# --- podszywanie się ---

# Organizacje publikujące modele bazowe (porównanie bez wielkości liter).
OFICJALNE = {
    "qwen", "meta-llama", "google", "mistralai", "microsoft", "deepseek-ai", "nvidia", "ibm-granite",
    "huggingfacetb", "allenai", "tiiuae", "liquidai", "openai", "apple", "zai-org", "thudm", "internlm",
    "baidu", "tencent", "moonshotai", "minimaxai", "01-ai", "stabilityai", "cohereforai", "coherelabs",
    "speakleash", "cyfragovpl", "utter-project", "bsc-lt", "swiss-ai",
    # sprawdzone na ok. 940 autorach z HF (2026-10-20): bez nich detektor dawał fałszywe alarmy
    "huggingface", "huggingfaceh4", "huggingfacem4", "open-r1", "xai-org", "facebook", "bigscience",
    "eleutherai", "databricks", "snowflake", "salesforce", "amazon", "alibaba-nlp", "upstage", "ai21labs",
    "nousresearch", "arcee-ai", "primeintellect", "inclusionai", "stepfun-ai", "kakaocorp", "lgai-exaone",
}
_PODOBNE_ZNAKI = str.maketrans({"0": "o", "1": "l", "3": "e", "4": "a", "5": "s", "7": "t", "i": "l", "|": "l"})


def _normalizuj(nazwa: str) -> str:
    return re.sub(r"[-_.\s]", "", nazwa.lower().translate(_PODOBNE_ZNAKI))


def _odleglosc(a: str, b: str) -> int:
    """Odległość edycyjna Damerau-Levenshteina (z zamianą sąsiednich znaków)."""
    d = [[i + j if i * j == 0 else 0 for j in range(len(b) + 1)] for i in range(len(a) + 1)]
    for i in range(1, len(a) + 1):
        for j in range(1, len(b) + 1):
            koszt = a[i - 1] != b[j - 1]
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + koszt)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                d[i][j] = min(d[i][j], d[i - 2][j - 2] + 1)
    return d[-1][-1]


def ocena_autora(autor: str | None) -> dict:
    """{"oficjalny": bool, "podobny_do": nazwa oficjalnej organizacji, jeśli autor się pod nią podszywa}."""
    if not autor:
        return {"oficjalny": False, "podobny_do": None}
    maly = autor.lower()
    if maly in OFICJALNE:
        return {"oficjalny": True, "podobny_do": None}
    norm = _normalizuj(autor)
    bez_separatorow = re.sub(r"[-_.\s]", "", maly)
    for oficjalny in sorted(OFICJALNE):
        wzor = _normalizuj(oficjalny)
        if len(wzor) < 4:
            continue
        # „Qwen” -> „Qwem”, „meta-l1ama”, „Mistral-AI”, „googIe” itp.
        prog = 1 if len(wzor) < 9 else 2
        if norm == wzor or _odleglosc(norm, wzor) <= prog:
            return {"oficjalny": False, "podobny_do": oficjalny}
        # „qwen-official”, „meta-llama-hf”: oficjalna nazwa z dopiskiem (dopisek bez zamiany znaków)
        podstawa = re.sub(r"[-_.\s]", "", oficjalny)
        if bez_separatorow.startswith(podstawa) and re.fullmatch(
                r"(official|oficjalny|hf|ai|team|org|inc|labs?|models?)", bez_separatorow[len(podstawa):] or "x"):
            return {"oficjalny": False, "podobny_do": oficjalny}
    return {"oficjalny": False, "podobny_do": None}


# --- analiza kodu Pythona ---

KATEGORIE = {
    "siec": "Połączenia sieciowe",
    "procesy": "Uruchamianie programów",
    "pliki": "Zapis i usuwanie plików",
    "ukrywanie": "Dynamiczne wykonywanie lub ukrywanie kodu",
    "system": "Dostęp do systemu Windows i pamięci",
}
_MODULY = {
    "siec": {"socket", "requests", "urllib", "urllib3", "http", "httpx", "aiohttp", "ftplib", "smtplib",
             "websocket", "websockets", "paramiko", "telnetlib", "huggingface_hub"},
    "procesy": {"subprocess", "pty", "multiprocessing"},
    "ukrywanie": {"marshal", "base64", "codecs", "zlib", "lzma", "bz2", "pickle", "dill", "importlib"},
    "system": {"ctypes", "winreg", "_winapi", "msvcrt", "cffi", "mmap"},
}
_WYWOLANIA = {
    ("os", "system"): "procesy", ("os", "popen"): "procesy", ("os", "startfile"): "procesy",
    ("os", "remove"): "pliki", ("os", "unlink"): "pliki", ("os", "rmdir"): "pliki", ("shutil", "rmtree"): "pliki",
    ("shutil", "move"): "pliki", ("os", "chmod"): "pliki", ("os", "environ"): "system",
}
_FUNKCJE = {"exec": "ukrywanie", "eval": "ukrywanie", "compile": "ukrywanie", "__import__": "ukrywanie",
            "getattr": None, "globals": "ukrywanie", "breakpoint": "ukrywanie"}


def analizuj_kod(zrodlo: str, nazwa: str = "") -> list[dict]:
    """Statyczna analiza jednego pliku .py: lista {kategoria, opis, plik, linia}.

    To podpowiedź do ręcznego przeglądu, a nie gwarancja: sprytnie zaciemniony
    kod może ominąć analizę statyczną.
    """
    wyniki = []

    def dodaj(kategoria, opis, linia):
        wyniki.append({"kategoria": kategoria, "opis": opis, "plik": nazwa, "linia": linia})

    try:
        drzewo = ast.parse(zrodlo)
    except SyntaxError as e:
        dodaj("ukrywanie", f"Plik nie jest poprawnym kodem Pythona ({e.msg})", e.lineno or 0)
        return wyniki

    for nr, linia in enumerate(zrodlo.splitlines(), 1):
        if len(linia) > 1000:
            dodaj("ukrywanie", f"Bardzo długa linia ({len(linia)} znaków) - możliwe zaciemnienie kodu", nr)

    for wezel in ast.walk(drzewo):
        if isinstance(wezel, (ast.Import, ast.ImportFrom)):
            moduly = [a.name for a in wezel.names] if isinstance(wezel, ast.Import) else [wezel.module or ""]
            for modul in moduly:
                glowny = modul.split(".")[0]
                for kategoria, zbior in _MODULY.items():
                    if glowny in zbior:
                        dodaj(kategoria, f"Import modułu {modul}", wezel.lineno)
        elif isinstance(wezel, ast.Call):
            f = wezel.func
            if isinstance(f, ast.Name) and _FUNKCJE.get(f.id):
                dodaj(_FUNKCJE[f.id], f"Wywołanie {f.id}()", wezel.lineno)
            elif isinstance(f, ast.Name) and f.id == "open" and _tryb_zapisu(wezel):
                dodaj("pliki", "Otwarcie pliku do zapisu", wezel.lineno)
            elif isinstance(f, ast.Attribute):
                baza = f.value.id if isinstance(f.value, ast.Name) else None
                kategoria = _WYWOLANIA.get((baza, f.attr))
                if kategoria:
                    dodaj(kategoria, f"Wywołanie {baza}.{f.attr}()", wezel.lineno)
                elif baza == "os" and f.attr.startswith(("exec", "spawn")):
                    dodaj("procesy", f"Wywołanie os.{f.attr}()", wezel.lineno)
                elif f.attr in ("write_text", "write_bytes", "unlink", "rmdir"):
                    dodaj("pliki", f"Wywołanie .{f.attr}()", wezel.lineno)
                elif f.attr in ("b64decode", "a85decode", "b85decode", "decompress", "loads") and baza in (
                        "base64", "zlib", "lzma", "bz2", "marshal", "pickle", "codecs"):
                    dodaj("ukrywanie", f"Wywołanie {baza}.{f.attr}()", wezel.lineno)
        elif isinstance(wezel, ast.Attribute) and isinstance(wezel.value, ast.Name):
            if (wezel.value.id, wezel.attr) == ("os", "environ"):
                dodaj("system", "Odczyt zmiennych środowiskowych (os.environ)", wezel.lineno)
    # jedna pozycja na (kategoria, opis, linia)
    unikalne = {(w["kategoria"], w["opis"], w["linia"]): w for w in wyniki}
    return sorted(unikalne.values(), key=lambda w: (w["linia"], w["kategoria"]))


def _tryb_zapisu(wywolanie: ast.Call) -> bool:
    argumenty = list(wywolanie.args[1:2]) + [k.value for k in wywolanie.keywords if k.arg == "mode"]
    return any(isinstance(a, ast.Constant) and isinstance(a.value, str) and set(a.value) & set("wax+")
               for a in argumenty)


def podsumuj_kod(pliki: dict[str, str]) -> dict:
    """Analiza wszystkich plików .py modelu: {pliki: [{nazwa, linie}], znaleziska: [...], kategorie: {...}}."""
    znaleziska = []
    for nazwa, zrodlo in sorted(pliki.items()):
        znaleziska += analizuj_kod(zrodlo, nazwa)
    kategorie = {k: sum(1 for z in znaleziska if z["kategoria"] == k) for k in KATEGORIE}
    return {
        "pliki": [{"nazwa": n, "linie": z.count("\n") + 1} for n, z in sorted(pliki.items())],
        "znaleziska": znaleziska,
        "kategorie": kategorie,
        "nazwy_kategorii": KATEGORIE,
    }


# --- weryfikacja plików wag ---

def sha256_pliku(sciezka: Path, postep=None, blok: int = 8 * 1024 * 1024) -> str:
    h = hashlib.sha256()
    with open(sciezka, "rb") as f:
        while dane := f.read(blok):
            h.update(dane)
            if postep:
                postep(len(dane))
    return h.hexdigest()


def nie_pickle(sciezka: Path) -> bool:
    """Plik .bin, który NIE jest pickle PyTorch (np. model.bin CTranslate2): pickle zaczyna się od 0x80,
    archiwum torch.save od „PK”. Pickle mógłby wykonać kod przy wczytaniu - takich plików nie dopuszczamy."""
    with open(sciezka, "rb") as f:
        poczatek = f.read(2)
    return not (poczatek[:1] == b"\x80" or poczatek == b"PK")


def sprawdz_safetensors(sciezka: Path) -> str | None:
    """Sprawdza, czy plik jest poprawnym safetensors; zwraca opis problemu albo None."""
    rozmiar = Path(sciezka).stat().st_size
    try:
        with open(sciezka, "rb") as f:
            dlugosc = struct.unpack("<Q", f.read(8))[0]
            if dlugosc > min(100 * 1024**2, rozmiar - 8):
                return "nieprawidłowa długość nagłówka"
            naglowek = json.loads(f.read(dlugosc))
    except (OSError, struct.error, ValueError):
        return "nagłówek nie jest poprawnym JSON"
    koniec_danych = 8 + dlugosc
    for nazwa, tensor in naglowek.items():
        if nazwa == "__metadata__":
            continue
        try:
            poczatek, koniec = tensor["data_offsets"]
        except (KeyError, TypeError, ValueError):
            return f"tensor {nazwa} bez poprawnych przesunięć danych"
        if not 0 <= poczatek <= koniec or koniec_danych + koniec > rozmiar:
            return f"tensor {nazwa} wychodzi poza plik"
    return None
