"""Muzyka w Studio (etap M3, D90): ACE-Step 1.5 (piosenki, także po polsku) i Stable Audio 3 Small Music
(instrumentalne) w audio.cpp - tym samym programie co głos (D55), bez nowych zależności.

Pomiar 2026-11-07 (RTX 3050 4 GB, audio.cpp v0.9.4): Stable Audio na karcie - 30 s muzyki w 8,5 s, z modelem
w pamięci 20 s w 1,4 s; ACE-Step na karcie 4 GB się nie mieści (twórcy: szczyt ok. 12,6 GB), na procesorze
30 s w ok. 2 min (RTF ok. 4). Urządzenie wybieramy z profilu sprzętu (decyzja: katalog z wymaganiami, liczony
dla profilu - po ponownym wykryciu sprzętu od razu inny wynik). Backend audio.cpp jest wspólny dla procesu,
więc serwer muzyki to osobny proces z jednym modelem.
"""
import base64
import http.client
import json
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

import grafika
import llama_serwer
import modele
import mowa
import platforma

GB = 1024**3
PLIK_KATALOGU = Path(__file__).resolve().parent / "polecane.json"
MAKS_DLUGOSC_S = 240


def katalog() -> list[dict]:
    return json.loads(PLIK_KATALOGU.read_text(encoding="utf-8")).get("muzyka", [])


def wpis(id_: str) -> dict:
    w = next((m for m in katalog() if m["id"] == id_), None)
    if w is None:
        raise grafika.BladGrafiki(f"Nieznany model muzyki: {id_}")
    return w


def urzadzenie(w: dict, sprzet: dict) -> str | None:
    """„karta”, „procesor” albo None (za mało pamięci) - z wymagań modelu i profilu sprzętu."""
    if (sprzet.get("vram") or 0) >= w["karta_gb"] * GB:
        return "karta"
    if w.get("procesor") and (sprzet.get("ram") or 0) >= w["ram_gb"] * GB:
        return "procesor"
    return None


def ocena(w: dict, sprzet: dict) -> str:
    return {"karta": "ok", "procesor": "procesor"}.get(urzadzenie(w, sprzet), "za_duzy")


def szacowany_czas(w: dict, sprzet: dict, dlugosc_s: float) -> float | None:
    """Czas generowania z pomiaru (RTF na RTX 3050 4 GB albo i7-13620H) - na innym sprzęcie tylko orientacyjnie."""
    u = urzadzenie(w, sprzet)
    rtf = (w.get("rtf") or {}).get(u)  # D96: modele niesprawdzone - bez pomiaru, bez szacunku
    return round(dlugosc_s * rtf, 1) if u and rtf else None


# --- pliki (pamięć podręczna HF w <folder modeli>/muzyka, opisy w metadanych/muzyka) ---

def sciezka(folder: Path, w: dict) -> Path | None:
    return grafika.sciezka(folder, w["repo"], w["plik"])


def pliki(w: dict) -> list[str]:
    """Wszystkie pliki modelu: główny i reszta paczki (D96: YuE2, MiniMax - konfiguracja, tokenizer, składniki)."""
    return [w["plik"], *w.get("pliki", [])]


def zainstalowane(folder: Path) -> set[str]:
    return {w["id"] for w in katalog() if all(grafika.sciezka(folder, w["repo"], f) for f in pliki(w))}


def odinstaluj(folder: Path, id_: str) -> int:
    """Usuwa pliki modelu i ich bloby - nie całe repozytorium (kilka modeli bywa w jednym repozytorium)."""
    w = wpis(id_)
    return sum(_usun_plik(folder, w["repo"], f) for f in pliki(w))


def _usun_plik(folder: Path, repo_id: str, nazwa: str) -> int:
    plik = grafika.sciezka(folder, repo_id, nazwa)
    if plik is None:
        return 0
    repo = modele.folder_repo(folder, repo_id)
    blob = Path(os.path.realpath(plik))
    if blob == plik:  # dowiązanie twarde (Windows bez symlinków): blob w repozytorium albo we wspólnym blobs/ folderu (HF 2.x)
        blob = next((b for m in (repo / "blobs", Path(folder) / "blobs") if m.is_dir()
                     for b in m.rglob("*") if b.is_file() and os.path.samefile(b, plik)), plik)
    rozmiar = blob.stat().st_size if blob.exists() else 0
    plik.unlink()
    if blob != plik and blob.exists() and blob.stat().st_nlink <= 1:  # D95: inaczej 7,4 GB zostało po odinstalowaniu
        uzywane = {Path(os.path.realpath(p)) for p in (repo / "snapshots").rglob("*") if p.is_symlink()}
        if blob not in uzywane:
            blob.unlink()
    if not any(p.is_file() for p in (repo / "snapshots").rglob("*")):
        shutil.rmtree(repo, ignore_errors=True)
    return rozmiar


def plik_dla_audiocpp(plik: Path, folder_dowiazan: Path, cel: Path | None = None) -> Path:
    """Plik z rozszerzeniem .gguf w prawdziwej ścieżce (audio.cpp rozpoznaje format po końcówce - jak głos, D84).
    `cel`: inne miejsce dowiązania (pozostałe pliki paczki obok głównego, D96)."""
    blob = Path(os.path.realpath(plik))
    cel = cel or folder_dowiazan / plik.parent.name / plik.name
    if cel.exists() and cel.stat().st_size == blob.stat().st_size and os.path.samefile(cel, blob):
        return cel
    cel.parent.mkdir(parents=True, exist_ok=True)
    cel.unlink(missing_ok=True)
    try:
        os.link(blob, cel)
    except OSError:
        shutil.copyfile(blob, cel)
    return cel


def zapytanie(w: dict, p: dict) -> dict:
    """Zadanie /v1/tasks/run z pól Studio (opis, tekst, długość, ziarno) - pola różnią się między rodzinami (D96)."""
    tekst = (p.get("tekst") or "") if w.get("wokal") else ""
    if w.get("tekst_wymagany") and not tekst:
        raise grafika.BladGrafiki(f"{w['nazwa']} śpiewa tylko z tekstem - wpisz tekst piosenki.")
    opcje = {"seed": p["ziarno"]}
    if w["rodzina"] == "yue2":  # tekst piosenki w polu text, styl w opcji; długość jako limit klatek (25 na s) -
        # domyślne 9000 klatek (6 min) kończyło się brakiem pamięci karty po 10 min pracy (próba 2026-11-12)
        return {"text": tekst, "options": {**opcje, "style": p["opis"], "cot": "off", "semantic_max_tokens": int(p["dlugosc"] * 25)}}
    opcje["duration_sec"] = p["dlugosc"]
    if w.get("wokal"):
        opcje["lyrics"] = tekst
        if not tekst and w["rodzina"] == "ace_step":
            opcje["enable_thinking"] = False  # instrumentalne: bez planowania tekstu (szybciej)
    return {"text": p["opis"], "options": opcje}


def dopasuj(wynik: dict, sprzet: dict) -> dict:
    """Wynik wyszukiwarki (zadanie Muzyka) -> modele z katalogu, które go uruchamiają w audio.cpp: paczka GGUF albo
    oryginał (base_model paczki). Inne modele zostają „jeszcze nieobsługiwane” (D96)."""
    warianty = [w for w in katalog() if wynik["id"] in {*w.get("oryginaly", []), w["repo"]} - {WSPOLNE_REPO}]
    if not warianty:
        return wynik
    w = warianty[0]
    return {**wynik, "nieobslugiwany": None, "muzyka": [x["id"] for x in warianty], "biblioteka": "audio.cpp",
            "rozmiar": int(w["pamiec_gb"] * GB), "pamiec": int(w["pamiec_gb"] * GB), "dopasowanie": ocena(w, sprzet),
            "sprawdzone": w.get("sprawdzone", True)}


WSPOLNE_REPO = "audio-cpp/audio.cpp-gguf"  # wiele modeli (mowa, rozpoznawanie, muzyka) - nie wynik jednego modelu


# --- serwer muzyki ---

class SerwerMuzyki(mowa.SerwerMowy):
    """Jeden model muzyki w procesie audiocpp_server; zadanie w wątku (audio.cpp odpowiada dopiero po całości)."""
    PLIK_KONFIGURACJI = "muzyka.json"

    def __init__(self, folder_danych: Path, folder_modeli: Path):
        super().__init__(folder_danych, folder_modeli)
        self.model: str | None = None
        self.na_karcie = False
        self.zadanie: dict | None = None
        self.ostatnia_praca = time.monotonic()

    @property
    def _folder_dowiazan(self) -> Path:
        return self.folder_danych / llama_serwer.MOWA.katalog / "muzyka"

    def uruchom(self, w: dict, gdzie: str) -> None:
        with self._blokada:
            if self.dziala and self.model == w["id"] and self.na_karcie == (gdzie == "karta"):
                return
            self.zwolnij()
            exe = llama_serwer.sciezka_serwera(self.folder_danych, llama_serwer.MOWA)
            plik = sciezka(self.folder_modeli, w)
            if plik is None:
                raise grafika.BladGrafiki(f"Model {w['nazwa']} nie jest zainstalowany.")
            plik = plik_dla_audiocpp(plik, self._folder_dowiazan)
            baza = Path(w["plik"]).parent
            for f in w.get("pliki", []):  # paczka (D96): pozostałe pliki w tych samych względnych ścieżkach
                zrodlo = grafika.sciezka(self.folder_modeli, w["repo"], f)
                if zrodlo is None:
                    raise grafika.BladGrafiki(f"Brakuje pliku {f} modelu {w['nazwa']}. Zainstaluj go ponownie.")
                plik_dla_audiocpp(zrodlo, self._folder_dowiazan, plik.parent / Path(f).relative_to(baza))
            karta = mowa.karta_z_listy(self.lista_urzadzen(exe)) if gdzie == "karta" else None
            if gdzie == "karta" and karta is None:
                raise grafika.BladGrafiki("Nie znaleziono karty graficznej dla muzyki.")
            self._port = mowa._wolny_port()
            model = {"id": "muzyka", "family": w["rodzina"], "task": "gen", "mode": "offline",
                     "path": (plik.parent if w.get("folder") else plik).as_posix(), "session_options": w.get("opcje_sesji", {})}
            konfiguracja = {"host": "127.0.0.1", "port": self._port, "backend": "vulkan" if karta is not None else "cpu",
                            "device": karta or 0, "threads": max(2, (os.cpu_count() or 4) - 2), "lazy_load": False,
                            "max_loaded_models": 1, "ui": False, "ui_management": False, "models": [model]}
            plik_konf = exe.parent.parent / self.PLIK_KONFIGURACJI
            plik_konf.write_text(json.dumps(konfiguracja, ensure_ascii=False), encoding="utf-8")
            self._log.clear()
            self._proces = subprocess.Popen([str(exe), "--config", str(plik_konf)], cwd=exe.parent, env=self._zmienne(exe),
                                                 stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                                 stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                                                 creationflags=platforma.BEZ_OKNA)
            platforma.koncz_z_aplikacja(self._proces)
            threading.Thread(target=lambda p=self._proces: self._log.extend(l.rstrip() for l in p.stdout),
                             name="muzyka-log", daemon=True).start()
            self.model, self.na_karcie = w["id"], karta is not None
            koniec = time.monotonic() + mowa.LIMIT_STARTU_S
            while time.monotonic() < koniec:
                if self._proces.poll() is not None:
                    raise grafika.BladGrafiki(self.opis_bledu())
                try:
                    dane = json.loads(self._zapytanie("GET", "/v1/models", limit_s=2)[1])["data"]
                    if dane and dane[0].get("loaded"):
                        return
                except (OSError, ValueError, KeyError, http.client.HTTPException):
                    pass
                time.sleep(0.5)
            self.zwolnij()
            raise grafika.BladGrafiki("Silnik muzyki nie uruchomił się w ciągu 3 minut.")

    def opis_bledu(self) -> str:
        log = "\n".join(self._log)
        if "OutOfDeviceMemory" in log or "failed to allocate" in log:
            return "Za mało pamięci na ten model muzyki. Zamknij inne programy albo wybierz krótszy utwór."
        return "Silnik muzyki zakończył pracę: " + (self._log[-1][-300:] if self._log else "nieznany błąd")

    def generuj(self, w: dict, gdzie: str, parametry: dict, szacunek_s: float | None) -> dict:
        if self.zadanie and self.zadanie["status"] == "generating":
            raise grafika.BladGrafiki("Trwa tworzenie utworu. Poczekaj albo je anuluj.")
        self.zadanie = {"status": "generating", "start": time.time(), "szacunek_s": szacunek_s, "parametry": parametry,
                        "model": w, "gdzie": gdzie}
        threading.Thread(target=self._praca, args=(self.zadanie, w, gdzie, parametry), name="muzyka", daemon=True).start()
        return self.zadanie

    def _praca(self, z: dict, w: dict, gdzie: str, p: dict):
        try:
            self.uruchom(w, gdzie)
            dane = {"model": "muzyka", "request": zapytanie(w, p)}
            status, tresc = self._zapytanie("POST", "/v1/tasks/run", dane, limit_s=3600)
            if z is not self.zadanie or z["status"] == "cancelled":
                return
            if status != 200:
                raise grafika.BladGrafiki(f"Silnik muzyki odrzucił zadanie ({status}): {tresc[:200].decode(errors='replace')}")
            wav = base64.b64decode(json.loads(tresc)["audio"])
            z.update(status="completed", wav=wav, czas_s=round(time.time() - z["start"], 1))
        except Exception as e:  # noqa: BLE001 - komunikat trafia do użytkownika
            if z["status"] != "cancelled":
                z.update(status="failed", blad=str(e) if isinstance(e, grafika.BladGrafiki) else
                         (self.opis_bledu() if not self.dziala else f"Tworzenie utworu nie powiodło się: {e}"))
        finally:
            self.ostatnia_praca = time.monotonic()

    def anuluj(self) -> None:
        """audio.cpp nie przerywa zadania - kończymy proces (model wczyta się przy następnym utworze)."""
        if self.zadanie and self.zadanie["status"] == "generating":
            self.zadanie["status"] = "cancelled"
            self.zwolnij()

    def bezczynny(self) -> bool:
        trwa = self.zadanie and self.zadanie.get("status") == "generating"
        return self.dziala and not trwa and time.monotonic() - self.ostatnia_praca > 300

    def zwolnij(self):
        super().zwolnij()
        self.model, self.na_karcie = None, False
