"""Wyszukiwanie w plikach folderu roboczego po znaczeniu (plan 6.5a.10, D109).

Model bge-m3 (GGUF Q8, ggml-org, MIT) w osobnym procesie llama-server z `--embeddings`, na procesorze - karta zostaje
dla modelu czatu. Pomiar 2026-11-17 (i7-13620H, 8 wątków, 345 fragmentów z 340 zakłócającymi): 18 fragmentów na
sekundę; parafrazy trafione na 1. miejscu 19/19 (po słowach 11/19), dokładne nazwy i numery 6/6. Qwen3-Embedding-0.6B:
15/19 i 5/6; karta Intel kilka razy wolniejsza od procesora.

Indeks w `dane/wektory.db`: wektor na treść fragmentu (SHA-256 tekstu), więc zmiana jednego pliku liczy tylko jego
nowe fragmenty, a ten sam tekst w dwóch folderach liczy się raz.
"""
import hashlib
import http.client
import json
import os
import secrets
import socket
import sqlite3
import subprocess
import threading
import time
from pathlib import Path

import numpy as np

import grafika
import llama_serwer
import platforma

REPO = "ggml-org/bge-m3-Q8_0-GGUF"
PLIK = "bge-m3-q8_0.gguf"
ROZMIAR = 634_553_760
WAGA_SLOW = 0.05     # pomiar: 0,03-0,1 nie psuje trafności wektorów, a podbija dokładne nazwy i numery
PACZKA = 16          # fragmentów na jedno żądanie do serwera
BEZCZYNNOSC_S = 600  # serwer kończy pracę po 10 min bez użycia (ok. 0,7 GB RAM)
LIMIT_STARTU_S = 60
PRZERWA_PO_BLEDZIE_S = 60


class BladWektorow(Exception):
    """Błąd z komunikatem dla użytkownika."""


def folder_modelu(folder_modeli: Path) -> Path:
    return Path(folder_modeli) / "wektory"


def sciezka_modelu(folder_modeli: Path) -> Path | None:
    return grafika.sciezka(folder_modelu(folder_modeli), REPO, PLIK)


def klucz(tekst: str) -> str:
    return hashlib.sha256(tekst.encode("utf-8")).hexdigest()


class Indeks:
    """Wektory fragmentów na dysku (SQLite), znormalizowane do długości 1 - iloczyn skalarny to podobieństwo."""

    def __init__(self, plik: Path):
        self.plik = Path(plik)  # baza otwierana przy pierwszym użyciu - opcja --dane może jeszcze zmienić ścieżkę
        self._polaczenie: sqlite3.Connection | None = None
        self._blokada = threading.Lock()

    @property
    def _db(self) -> sqlite3.Connection:
        if self._polaczenie is None:
            self.plik.parent.mkdir(parents=True, exist_ok=True)
            self._polaczenie = sqlite3.connect(str(self.plik), check_same_thread=False)
            with self._polaczenie:
                self._polaczenie.execute("CREATE TABLE IF NOT EXISTS wektory (klucz TEXT PRIMARY KEY, wektor BLOB NOT NULL)")
        return self._polaczenie

    def brakujace(self, klucze: list[str]) -> list[str]:
        znane = set()
        with self._blokada:
            for i in range(0, len(klucze), 500):
                czesc = klucze[i:i + 500]
                znane |= {w[0] for w in self._db.execute(
                    f"SELECT klucz FROM wektory WHERE klucz IN ({','.join('?' * len(czesc))})", czesc)}
        return [k for k in dict.fromkeys(klucze) if k not in znane]

    def zapisz(self, pary: list[tuple[str, np.ndarray]]) -> None:
        with self._blokada, self._db:
            self._db.executemany("INSERT OR REPLACE INTO wektory VALUES (?, ?)",
                                 [(k, v.astype(np.float32).tobytes()) for k, v in pary])

    def wektory(self, klucze: list[str]) -> np.ndarray | None:
        """Macierz w kolejności kluczy; None, gdy któregoś brakuje (indeks jeszcze się buduje)."""
        znalezione = {}
        with self._blokada:
            for i in range(0, len(klucze), 500):
                czesc = list(dict.fromkeys(klucze[i:i + 500]))
                znalezione.update(self._db.execute(
                    f"SELECT klucz, wektor FROM wektory WHERE klucz IN ({','.join('?' * len(czesc))})", czesc))
        if any(k not in znalezione for k in klucze):
            return None
        return np.stack([np.frombuffer(znalezione[k], dtype=np.float32) for k in klucze]) if klucze else None

    def zamknij(self):
        with self._blokada:
            if self._polaczenie is not None:
                self._polaczenie.close()
                self._polaczenie = None


def _wolny_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class SerwerWektorow:
    """llama-server z modelem bge-m3 na procesorze; startuje przy pierwszym użyciu, kończy po bezczynności."""

    def __init__(self, folder_danych: Path, folder_modeli: Path):
        self.folder_danych, self.folder_modeli = Path(folder_danych), Path(folder_modeli)
        self._proces: subprocess.Popen | None = None
        self._port, self._klucz = 0, ""
        self._blokada = threading.Lock()
        self._ostatnio = 0.0
        threading.Thread(target=self._pilnuj_bezczynnosci, name="wektory-bezczynnosc", daemon=True).start()

    @property
    def dziala(self) -> bool:
        return self._proces is not None and self._proces.poll() is None

    def _uruchom(self):
        model = sciezka_modelu(self.folder_modeli)
        if model is None:
            raise BladWektorow("Model wyszukiwania po znaczeniu nie jest zainstalowany (panel Pliki rozmowy).")
        exe = llama_serwer.sciezka_serwera(self.folder_danych)
        self._port, self._klucz = _wolny_port(), secrets.token_urlsafe(32)
        polecenie = [str(exe), "-m", str(model), "--embeddings", "--host", "127.0.0.1", "--port", str(self._port),
                     "-c", "8192", "-b", "4096", "-ub", "4096", "-ngl", "0", "-t", str(min(8, os.cpu_count() or 4)),
                     "--no-webui"]
        # czyste środowisko jak przy silniku czatu: bez PATH użytkownika, klucz tylko w zmiennej
        zmienne = {k: v for k, v in os.environ.items()
                   if k.upper() in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LOCALAPPDATA", "USERPROFILE",
                                    "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE")}
        system32 = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32"
        zmienne.update(PATH=f"{exe.parent}{os.pathsep}{system32}", LLAMA_API_KEY=self._klucz)
        self._proces = subprocess.Popen(polecenie, cwd=exe.parent, env=zmienne, stdin=subprocess.DEVNULL,
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                        creationflags=platforma.BEZ_OKNA)
        platforma.koncz_z_aplikacja(self._proces)
        koniec = time.monotonic() + LIMIT_STARTU_S
        while time.monotonic() < koniec:
            if self._proces.poll() is not None:
                raise BladWektorow("Serwer wyszukiwania po znaczeniu zakończył pracę przy starcie.")
            try:
                if self._zapytanie("GET", "/health", limit_s=2).get("status") == "ok":
                    return
            except (OSError, ValueError, http.client.HTTPException, BladWektorow):
                pass  # jeszcze nie słucha albo odpowiada 503 „Loading model”
            time.sleep(0.3)
        raise BladWektorow("Serwer wyszukiwania po znaczeniu nie uruchomił się w ciągu minuty.")

    def _zapytanie(self, metoda: str, sciezka: str, dane=None, limit_s: float = 300) -> dict:
        polaczenie = http.client.HTTPConnection("127.0.0.1", self._port, timeout=limit_s)
        try:
            polaczenie.request(metoda, sciezka, body=json.dumps(dane) if dane is not None else None,
                               headers={"Authorization": f"Bearer {self._klucz}", "Content-Type": "application/json"})
            odp = polaczenie.getresponse()
            tresc = odp.read()
            if odp.status != 200:
                raise BladWektorow(f"Serwer wyszukiwania po znaczeniu zwrócił błąd {odp.status}.")
            return json.loads(tresc)
        finally:
            polaczenie.close()

    def osadz(self, teksty: list[str]) -> np.ndarray:
        """Wektory tekstów (znormalizowane)."""
        with self._blokada:
            if not self.dziala:
                try:
                    self._uruchom()
                except BaseException:
                    self.zwolnij()
                    raise
            self._ostatnio = time.monotonic()
            try:
                dane = self._zapytanie("POST", "/v1/embeddings", {"input": teksty})["data"]
            except (OSError, http.client.HTTPException) as e:
                self.zwolnij()
                raise BladWektorow("Serwer wyszukiwania po znaczeniu przestał działać.") from e
            self._ostatnio = time.monotonic()
        v = np.array([d["embedding"] for d in sorted(dane, key=lambda d: d["index"])], dtype=np.float32)
        return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)

    def zwolnij(self):
        proces, self._proces = self._proces, None
        if proces is not None and proces.poll() is None:
            platforma.zakoncz_drzewo(proces.pid)

    def _pilnuj_bezczynnosci(self):
        while True:
            time.sleep(30)
            if self.dziala and time.monotonic() - self._ostatnio > BEZCZYNNOSC_S and self._blokada.acquire(blocking=False):
                try:
                    self.zwolnij()
                finally:
                    self._blokada.release()


class Wyszukiwanie:
    """Indeksowanie folderów w tle i ocena fragmentów dla pytania."""

    def __init__(self, serwer: SerwerWektorow, indeks: Indeks):
        self.serwer, self.indeks = serwer, indeks
        self._stan: dict[str, dict] = {}  # folder -> {"gotowe", "wszystkie", "trwa", "blad"}
        self._blokada = threading.Lock()

    @property
    def zainstalowany(self) -> bool:
        return sciezka_modelu(self.serwer.folder_modeli) is not None

    def stan(self, folder: Path, teksty: list[str]) -> dict:
        """Stan indeksu folderu dla panelu; brakujące fragmenty zaczyna liczyć w tle."""
        if not self.zainstalowany:
            return {"zainstalowany": False}
        brakujace = self.indeks.brakujace([klucz(t) for t in teksty])
        with self._blokada:
            s = self._stan.get(str(folder))
            # po błędzie (np. serwer nie wstał) nowa próba dopiero po minucie - panel odświeża się co 2 s
            ponowic = not s or (not s["trwa"] and not (s["blad"] and time.monotonic() - s["czas"] < PRZERWA_PO_BLEDZIE_S))
            if brakujace and ponowic:
                teksty_ = {klucz(t): t for t in teksty}
                s = self._stan[str(folder)] = {"gotowe": len(teksty_) - len(brakujace), "wszystkie": len(teksty_),
                                               "trwa": True, "blad": None, "czas": time.monotonic()}
                threading.Thread(target=self._indeksuj, args=(s, [teksty_[k] for k in brakujace]),
                                 name="wektory-indeks", daemon=True).start()
            elif not brakujace:
                s = {"gotowe": len(set(teksty)), "wszystkie": len(set(teksty)), "trwa": False, "blad": None}
        return {"zainstalowany": True, **{k: v for k, v in s.items() if k != "czas"}}

    def _indeksuj(self, s: dict, teksty: list[str]):
        try:
            for i in range(0, len(teksty), PACZKA):
                czesc = teksty[i:i + PACZKA]
                self.indeks.zapisz(list(zip(map(klucz, czesc), self.serwer.osadz(czesc))))
                s["gotowe"] += len(czesc)
        except Exception as e:  # noqa: BLE001 - błąd zostaje w stanie; pytania idą wtedy po słowach
            s["blad"] = str(e)
        finally:
            s["czas"], s["trwa"] = time.monotonic(), False

    def oceny(self, pytanie: str, teksty: list[str]) -> np.ndarray | None:
        """Podobieństwo pytania do każdego fragmentu; None bez modelu albo gdy indeks folderu nie jest gotowy."""
        if not self.zainstalowany or not teksty:
            return None
        macierz = self.indeks.wektory([klucz(t) for t in teksty])
        if macierz is None:
            return None
        try:
            return macierz @ self.serwer.osadz([pytanie])[0]
        except BladWektorow:
            return None
