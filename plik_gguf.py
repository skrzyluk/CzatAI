"""Odczyt i kontrola nagłówka plików GGUF, zanim plik trafi do parsera C++ w llama.cpp (warunek Rady, D39).

Parser llama.cpp miał luki przy spreparowanych nagłówkach (zawyżone liczniki, długości napisów,
przesunięcia poza plikiem). Tu czytamy nagłówek z kontrolą każdej długości względem rozmiaru pliku
i rozsądnych limitów - plik, który ich nie spełnia, nie zostanie zainstalowany ani uruchomiony.
"""
import struct
from pathlib import Path

MAKS_TENSOROW = 100_000
MAKS_KLUCZY = 100_000
MAKS_NAPISU = 16 << 20         # pojedynczy napis w nagłówku
MAKS_SZABLONU = 64 << 10       # szablon czatu (warunek Sceptyka: ≤ 64 KB)
MAKS_ELEMENTOW = 10_000_000    # elementy tablicy (słownik tokenów)
MAKS_WYMIAROW = 8

# typ wartości -> (format struct, rozmiar); 8 = napis, 9 = tablica
_PROSTE = {0: ("<B", 1), 1: ("<b", 1), 2: ("<H", 2), 3: ("<h", 2), 4: ("<I", 4), 5: ("<i", 4),
           6: ("<f", 4), 7: ("<?", 1), 10: ("<Q", 8), 11: ("<q", 8), 12: ("<d", 8)}
POTRZEBNE = ("general.architecture", "general.name", "tokenizer.chat_template", "tokenizer.ggml.bos_token_id",
             "tokenizer.ggml.eos_token_id", "tokenizer.ggml.add_bos_token",
             "clip.has_audio_encoder")  # D94: projektor (mmproj) z koderem dźwięku


class BladGGUF(Exception):
    pass


class _Czytnik:
    def __init__(self, f, rozmiar: int):
        self.f, self.rozmiar = f, rozmiar

    def bajty(self, n: int) -> bytes:
        if n < 0 or self.f.tell() + n > self.rozmiar:
            raise BladGGUF("nagłówek wychodzi poza plik")
        return self.f.read(n)

    def liczba(self, fmt: str, n: int):
        return struct.unpack(fmt, self.bajty(n))[0]

    def napis(self, limit: int = MAKS_NAPISU) -> str:
        dlugosc = self.liczba("<Q", 8)
        if dlugosc > limit:
            raise BladGGUF(f"za długi napis w nagłówku ({dlugosc} B)")
        return self.bajty(dlugosc).decode("utf-8", errors="replace")

    def pomin_napis(self):
        dlugosc = self.liczba("<Q", 8)
        if dlugosc > MAKS_NAPISU:
            raise BladGGUF(f"za długi napis w nagłówku ({dlugosc} B)")
        self.bajty(dlugosc) if dlugosc < 4096 else self._przewin(dlugosc)

    def _przewin(self, n: int):
        if self.f.tell() + n > self.rozmiar:
            raise BladGGUF("nagłówek wychodzi poza plik")
        self.f.seek(n, 1)

    def wartosc(self, typ: int, zachowaj: bool, klucz: str = ""):
        if typ in _PROSTE:
            return self.liczba(*_PROSTE[typ])
        if typ == 8:
            if zachowaj:
                return self.napis(MAKS_SZABLONU if klucz == "tokenizer.chat_template" else MAKS_NAPISU)
            return self.pomin_napis()
        if typ == 9:
            typ_el, n = self.liczba("<I", 4), self.liczba("<Q", 8)
            if n > MAKS_ELEMENTOW:
                raise BladGGUF(f"za duża tablica w nagłówku ({n})")
            if typ_el == 8:
                if zachowaj:
                    return [self.napis() for _ in range(n)]
                for _ in range(n):
                    self.pomin_napis()
                return None
            if typ_el not in _PROSTE:
                raise BladGGUF(f"nieznany typ elementów tablicy ({typ_el})")
            self._przewin(n * _PROSTE[typ_el][1])
            return None
        raise BladGGUF(f"nieznany typ wartości ({typ})")


def projektor_obrazu(nazwa: str) -> bool:
    """Plik mmproj: projektor obrazu modelu multimodalnego (6.5.3), nie sam model."""
    return "mmproj" in nazwa.lower()


def czytaj(sciezka: Path) -> dict:
    """Metadane potrzebne aplikacji (architektura, szablon czatu, tokeny BOS/EOS, kontekst, warstwy).

    Rzuca BladGGUF, gdy nagłówek jest niepoprawny albo podejrzany.
    """
    sciezka = Path(sciezka)
    with open(sciezka, "rb") as f:
        return czytaj_z(f, sciezka.stat().st_size)


def czytaj_z(f, rozmiar: int, tensory: dict | None = None) -> dict:
    """Jak `czytaj`, z otwartego pliku (także początku pliku pobranego z HF: `rozmiar` = cały plik).

    `tensory`: słownik do wypełnienia {nazwa: kształt} - rozpoznawanie rodziny modelu graficznego (D86).
    """
    c = _Czytnik(f, rozmiar)
    if c.bajty(4) != b"GGUF":
        raise BladGGUF("to nie jest plik GGUF")
    wersja = c.liczba("<I", 4)
    if wersja not in (2, 3):
        raise BladGGUF(f"nieobsługiwana wersja GGUF ({wersja})")
    n_tensorow, n_kluczy = c.liczba("<Q", 8), c.liczba("<Q", 8)
    if n_tensorow > MAKS_TENSOROW or n_kluczy > MAKS_KLUCZY:
        raise BladGGUF("podejrzanie duża liczba tensorów albo kluczy w nagłówku")
    meta, tokeny = {}, None
    for _ in range(n_kluczy):
        klucz = c.napis(1024)
        typ = c.liczba("<I", 4)
        potrzebny = klucz in POTRZEBNE or klucz.endswith((".context_length", ".block_count"))
        if klucz == "tokenizer.ggml.tokens":
            tokeny = c.wartosc(typ, zachowaj=True)
        else:
            wartosc = c.wartosc(typ, zachowaj=potrzebny, klucz=klucz)
            if potrzebny:
                meta[klucz] = wartosc
    for _ in range(n_tensorow):  # opisy tensorów: przesunięcia muszą mieścić się w pliku
        nazwa = c.napis(1024)
        wymiary = c.liczba("<I", 4)
        if wymiary > MAKS_WYMIAROW:
            raise BladGGUF("podejrzana liczba wymiarów tensora")
        ksztalt = struct.unpack(f"<{wymiary}Q", c.bajty(8 * wymiary))
        c.bajty(4)  # typ
        if tensory is not None:
            tensory[nazwa] = list(reversed(ksztalt))  # GGUF: najpierw najszybszy wymiar; jak w safetensors
        if c.liczba("<Q", 8) >= rozmiar:
            raise BladGGUF("przesunięcie tensora poza plikiem")
    arch = meta.get("general.architecture") or ""

    def token(klucz):
        nr = meta.get(klucz)
        return tokeny[nr] if isinstance(nr, int) and tokeny and 0 <= nr < len(tokeny) else ""

    return {
        "wersja": wersja, "architektura": arch, "nazwa": meta.get("general.name"),
        "szablon": meta.get("tokenizer.chat_template"),
        "bos": token("tokenizer.ggml.bos_token_id"), "eos": token("tokenizer.ggml.eos_token_id"),
        "dodaj_bos": meta.get("tokenizer.ggml.add_bos_token"),
        "kontekst": meta.get(f"{arch}.context_length"), "warstwy": meta.get(f"{arch}.block_count"),
        "dzwiek": bool(meta.get("clip.has_audio_encoder")),
    }


def sprawdz(sciezka: Path) -> str | None:
    """Opis problemu albo None - używane przy weryfikacji po pobraniu (jak sprawdz_safetensors)."""
    try:
        czytaj(sciezka)
        return None
    except BladGGUF as e:
        return str(e)
    except (OSError, struct.error) as e:
        return f"nie da się odczytać nagłówka ({e})"
