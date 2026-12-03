"""Instalacja programów z przypiętych wydań: llama-server (silnik GGUF, D39), audiocpp_server (mowa, D55)
i sd-server (grafika, D86).

Pobranie na kliknięcie, weryfikacja, odinstalowanie.

Warunki Rady: tylko przypięte wydanie z manifestu, SHA-256 archiwum i każdego pliku zapisane w kodzie,
bez automatycznych aktualizacji, rozpakowanie wyłącznie plików z listy (nie ma jak „wyjść” z folderu),
pliki sprawdzane ponownie przed każdym uruchomieniem.
"""
import hashlib
import platform
import shutil
import sys
import tempfile
import threading
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

import audio_manifest
import llama_manifest
import sdcpp_manifest


class BladLlama(Exception):
    """Błąd z komunikatem dla użytkownika."""


@dataclass(frozen=True)
class Program:
    manifest: object  # moduł z WYDANIE i WARIANTY
    katalog: str      # podfolder w dane/
    exe: str
    nazwa: str        # do komunikatów: „Silnik GGUF”
    projekt: str      # „llama.cpp”
    gdzie: str        # „Ustawieniach → Silnik GGUF”
    wariant_win: str = "win-vulkan-x64"  # Vulkan: pomiar P0 - CUDA tylko +2%, a Vulkan działa też na AMD/Intel


LLAMA = Program(llama_manifest, "llama", "llama-server.exe", "Silnik GGUF", "llama.cpp", "Ustawieniach → Silnik GGUF")
MOWA = Program(audio_manifest, "audiocpp", "audiocpp_server.exe", "Silnik mowy", "audio.cpp", "Ustawieniach → Głos")
# D86: CUDA 12 - na RTX 3050 z modelem w pamięci 1,2-3x szybciej niż Vulkan; Vulkan dla innych kart w sekcji 6.6
GRAFIKA = Program(sdcpp_manifest, "sdcpp", "sd-server.exe", "Silnik grafiki", "stable-diffusion.cpp",
                  "Studio (instaluje się razem z pierwszym modelem graficznym)", "win-cuda12-x64")


def wariant(program: Program = LLAMA) -> str | None:
    if sys.platform == "win32" and platform.machine().lower() in ("amd64", "x86_64"):
        return program.wariant_win
    return None  # shortcut: macOS (Metal) i Linux - do dopisania w manifeście


def archiwa(dane: dict) -> list[dict]:
    """Wariant z jednym archiwum (url, sha256, pliki) albo z listą „archiwa” (sd.cpp: program + biblioteki CUDA)."""
    return dane.get("archiwa", [dane])


def folder_wersji(folder_danych: Path, program: Program = LLAMA) -> Path:
    return Path(folder_danych) / program.katalog / f"{program.manifest.WYDANIE}-{wariant(program)}"


def _sha(plik: Path) -> str:
    h = hashlib.sha256()
    with open(plik, "rb") as f:
        while blok := f.read(1 << 20):
            h.update(blok)
    return h.hexdigest()


_sprawdzone: dict[Path, tuple] = {}  # folder -> (rozmiar, czas modyfikacji) plików po ostatniej weryfikacji


def sciezka_serwera(folder_danych: Path, program: Program = LLAMA) -> Path:
    """Ścieżka do programu po sprawdzeniu sum SHA-256 wszystkich plików; inaczej BladLlama."""
    nazwa = wariant(program)
    if nazwa is None:
        raise BladLlama(f"{program.nazwa} nie jest jeszcze dostępny na tym systemie.")
    folder = folder_wersji(folder_danych, program)
    pliki = {n: s for a in archiwa(program.manifest.WARIANTY[nazwa]) for n, s in a["pliki"].items()}
    if not (folder / program.exe).is_file():
        raise BladLlama(f"{program.nazwa} ({program.projekt}) nie jest zainstalowany. "
                        f"Zainstaluj go w {program.gdzie}.")
    try:
        odcisk = tuple((n, (folder / n).stat().st_size, (folder / n).stat().st_mtime_ns) for n in sorted(pliki))
    except OSError:
        raise BladLlama(f"Brakuje plików programu {program.projekt}. "
                        f"Zainstaluj go ponownie w {program.gdzie}.") from None
    if _sprawdzone.get(folder) != odcisk:
        for n, oczekiwana in pliki.items():
            if _sha(folder / n) != oczekiwana:
                raise BladLlama(f"Plik {n} programu {program.projekt} został zmieniony (inna suma SHA-256). "
                                f"Zainstaluj go ponownie w {program.gdzie}.")
        _sprawdzone[folder] = odcisk
    return folder / program.exe


class Instalator:
    """Jedna instalacja naraz, w tle; stan do pokazania w Ustawieniach."""

    def __init__(self, folder_danych: Path, program: Program = LLAMA):
        self.folder_danych = Path(folder_danych)
        self.program = program
        self._blokada = threading.Lock()
        self._stan = {"trwa": False, "pobrane": 0, "blad": None}

    def stan(self) -> dict:
        try:
            sciezka_serwera(self.folder_danych, self.program)
            zainstalowany, problem = True, None
        except BladLlama as e:
            zainstalowany, problem = False, str(e)
        nazwa, manifest = wariant(self.program), self.program.manifest
        dane = manifest.WARIANTY[nazwa] if nazwa else {}
        return {**self._stan, "zainstalowany": zainstalowany, "problem": problem, "wydanie": manifest.WYDANIE,
                "wariant": nazwa, "rozmiar": dane.get("rozmiar"), "adres": archiwa(dane)[0].get("url") if dane else None}

    def zainstaluj(self, plik: str | None = None) -> None:
        """`plik`: pełna ścieżka do archiwum pobranego ręcznie (instalacja bez internetu, D7); None = pobranie."""
        if wariant(self.program) is None:
            raise BladLlama(f"{self.program.nazwa} nie jest jeszcze dostępny na tym systemie.")
        if plik is not None and len(archiwa(self.program.manifest.WARIANTY[wariant(self.program)])) > 1:
            raise BladLlama(f"{self.program.nazwa} składa się z kilku archiwów - zainstaluj go przez internet.")
        if plik is not None:
            plik = plik.strip().strip('"')  # „Kopiuj jako ścieżkę” w Eksploratorze dodaje cudzysłowy
            if not Path(plik).is_absolute() or not Path(plik).is_file():
                raise BladLlama(f"Nie znaleziono pliku „{plik}”. Podaj pełną ścieżkę do archiwum zip.")
        with self._blokada:
            if self._stan["trwa"]:
                raise BladLlama("Instalacja silnika już trwa.")
            self._stan = {"trwa": True, "pobrane": 0, "blad": None}
        threading.Thread(target=self._praca, args=(plik,), name=f"instalacja-{self.program.katalog}", daemon=True).start()

    def _praca(self, plik=None):
        try:
            self._instaluj(plik)
            self._stan = {**self._stan, "trwa": False}
        except Exception as e:  # noqa: BLE001 - komunikat trafia do użytkownika
            tekst = str(e) if isinstance(e, BladLlama) else f"Instalacja silnika nie powiodła się: {e}"
            self._stan = {**self._stan, "trwa": False, "blad": tekst}

    def _instaluj(self, plik: str | None = None):
        cel = folder_wersji(self.folder_danych, self.program)
        cel.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=cel.parent) as tymczasowy:
            rozpakowane = Path(tymczasowy) / "pliki"
            rozpakowane.mkdir()
            for dane in archiwa(self.program.manifest.WARIANTY[wariant(self.program)]):
                # plik lokalny przechodzi tę samą drogę co pobranie: limit rozmiaru i obie kontrole SHA-256
                zrodlo, opis = (Path(plik).as_uri(), "Wskazany") if plik else (dane["url"], "Pobrany")
                archiwum = Path(tymczasowy) / "program.zip"
                h, pobrane = hashlib.sha256(), 0
                with urllib.request.urlopen(zrodlo, timeout=60) as odp, open(archiwum, "wb") as wyjscie:
                    while blok := odp.read(1 << 20):
                        wyjscie.write(blok)
                        h.update(blok)
                        pobrane += len(blok)
                        self._stan = {**self._stan, "pobrane": self._stan["pobrane"] + len(blok)}
                        if pobrane > 2 * dane["rozmiar"]:
                            raise BladLlama(f"{opis} plik jest większy niż oczekiwany - instalacja przerwana.")
                if h.hexdigest() != dane["sha256"]:
                    raise BladLlama(f"{opis} plik ma inną sumę SHA-256 niż w aplikacji - instalacja przerwana. "
                                    f"Potrzebny jest plik {dane['url'].rsplit('/', 1)[-1]}.")
                with zipfile.ZipFile(archiwum) as z:
                    for nazwa, oczekiwana in dane["pliki"].items():  # tylko pliki z listy (nazwy z kodu) - bez zip-slip
                        zawartosc = z.read(nazwa)
                        if hashlib.sha256(zawartosc).hexdigest() != oczekiwana:
                            raise BladLlama(f"Plik {nazwa} w archiwum ma inną sumę SHA-256 - instalacja przerwana.")
                        (rozpakowane / nazwa).parent.mkdir(parents=True, exist_ok=True)
                        (rozpakowane / nazwa).write_bytes(zawartosc)
                archiwum.unlink()
            if cel.exists():
                shutil.rmtree(cel)
            rozpakowane.rename(cel)
        _sprawdzone.pop(cel, None)

    def odinstaluj(self) -> None:
        if self._stan["trwa"]:
            raise BladLlama("Trwa instalacja silnika.")
        folder = folder_wersji(self.folder_danych, self.program)
        if folder.exists() and folder.resolve().parent == (self.folder_danych / self.program.katalog).resolve():
            shutil.rmtree(folder)
        _sprawdzone.pop(folder, None)


if __name__ == "__main__":  # instalator CzatAI (6.3.2): silnik GGUF od razu, tą samą drogą co w Ustawieniach
    try:
        if wariant() is None:
            raise BladLlama(f"{LLAMA.nazwa} nie jest jeszcze dostępny na tym systemie.")
        Instalator(Path(__file__).resolve().parent / "dane")._instaluj()
        print(f"{LLAMA.nazwa} ({LLAMA.projekt} {llama_manifest.WYDANIE}) zainstalowany i sprawdzony (SHA-256).")
    except Exception as e:  # noqa: BLE001 - komunikat dla instalatora
        print(f"Nie udało się zainstalować silnika GGUF: {e}")
        sys.exit(1)
