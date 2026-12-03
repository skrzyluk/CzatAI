"""Czytanie odpowiedzi (D55, D103): wybrany model mowy (Chatterbox, Supertonic, Audio8) w zarządzanym procesie
audiocpp_server (audio.cpp, GGUF). Opis modeli i pomiary: glos.MODELE_MOWY.

Pomiar 2026-10-30 (RTX 3050 4 GB): po rozgrzaniu około 4,5 s na zdanie (szybciej niż czas mówienia),
2,7–2,8 GB pamięci karty; na procesorze około 30× wolniej niż czas mówienia, więc tylko karta.

Bezpieczeństwo jak przy llama-server (D39): przypięta, zweryfikowana binarka; tylko 127.0.0.1 na losowym
porcie; bez interfejsu WWW; czyste środowisko; proces kończy się razem z aplikacją. audio.cpp nie ma klucza
API - ryzyko przyjęte w D55 (inny program na tym komputerze mógłby zamówić syntezę mowy).
"""
import http.client
import json
import os
import re
import shutil
import socket
import subprocess
import threading
import time
import uuid
from collections import deque
from pathlib import Path

import glos
import llama_serwer
import platforma

LIMIT_STARTU_S = 180
VRAM_MOWY = int(2.9 * 1024**3)  # pomiar: szczyt 2,9 GB przy kawałkach po DLUGOSC_KAWALKA znaków
# Pomiar 2026-10-30: pamięć syntezy rośnie z długością tekstu (99 znaków - 3,5 GB, 223 - brak pamięci na 4 GB,
# „failed to allocate backend tensors”). Serwer tnie tekst na kawałki: 60 znaków - 2,9 GB, 90 - 3,3 GB.
DLUGOSC_KAWALKA = 60


def _wolny_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def ustawienia_syntezy(emocje: float) -> dict:
    """Opcje Chatterboxa dla poziomu emocji; mocne emocje z niższym CFG, jak w zaakceptowanych próbkach."""
    emocje = max(0.25, min(2.0, float(emocje)))
    mocne = emocje >= 0.8
    return {"exaggeration": emocje, "guidance_scale": 0.3 if mocne else 0.5, "temperature": 0.9 if mocne else 0.8,
            "text_chunk_size": DLUGOSC_KAWALKA}


def karta_z_listy(wynik: str, rodzaj: str = "GPU") -> int | None:
    """Numer pierwszej karty z `--list-devices`: osobnej („GPU”; 0 bywa zintegrowanym Intelem - za mało pamięci
    na głos) albo zintegrowanej („IGPU” - D84: rozpoznawanie mowy, karta osobna zostaje dla modelu czatu)."""
    znalezione = re.search(rf"^Vulkan:(\d+) .*\[{rodzaj}\]\s*$", wynik, re.M)
    return int(znalezione.group(1)) if znalezione else None


def nazwa_karty(wynik: str, numer: int) -> str | None:
    znalezione = re.search(rf'^Vulkan:{numer} "([^"]+)"', wynik, re.M)
    return znalezione.group(1) if znalezione else None


class SerwerMowy:
    MODEL = glos.DOMYSLNY_MODEL_CZYTANIA  # klucz w glos.MODELE_MOWY; D103: zmienia go wybór modelu w Ustawieniach
    PLIK_KONFIGURACJI = "serwer.json"

    def __init__(self, folder_danych: Path, folder_modeli: Path):
        self.folder_danych = Path(folder_danych)
        self.folder_modeli = Path(folder_modeli)
        self._proces: subprocess.Popen | None = None
        self._port = 0
        self._log: deque = deque(maxlen=100)
        self._blokada = threading.Lock()

    @property
    def dziala(self) -> bool:
        return self._proces is not None and self._proces.poll() is None

    def _zmienne(self, exe: Path) -> dict:
        # czyste środowisko: bez PATH użytkownika (podmiana bibliotek DLL); TEMP - audio.cpp rozpakowuje tam GGUF
        zmienne = {k: v for k, v in os.environ.items()
                   if k.upper() in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LOCALAPPDATA", "USERPROFILE",
                                    "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE")}
        system32 = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32"
        return {**zmienne, "PATH": f"{exe.parent}{os.pathsep}{system32}"}

    @property
    def _folder_dowiazan(self) -> Path:
        return self.folder_danych / llama_serwer.MOWA.katalog / "modele"

    def _plik_modelu(self, model: Path) -> Path:
        """GGUF z rozszerzeniem w rzeczywistej ścieżce.

        W pamięci podręcznej HF plik z snapshots/ to dowiązanie do bloba bez rozszerzenia, a audio.cpp idzie
        za dowiązaniem i rozpoznaje format po końcówce („unsupported tensor source format”). Twarde dowiązanie
        do zweryfikowanego bloba nie zajmuje miejsca; na innym dysku - kopia.
        """
        blob = Path(os.path.realpath(model))
        if blob.suffix == ".gguf":
            return model
        cel = self._folder_dowiazan / model.name
        if cel.exists() and cel.stat().st_size == blob.stat().st_size and os.path.samefile(cel, blob):
            return cel
        self._folder_dowiazan.mkdir(parents=True, exist_ok=True)
        cel.unlink(missing_ok=True)
        try:
            os.link(blob, cel)
        except OSError:
            shutil.copyfile(blob, cel)  # shortcut: kopia (2,1 GB) zostaje do odinstalowania modelu
        return cel

    def zapomnij_model(self):
        """Przed odinstalowaniem modelu lub zmianą folderu: serwer stop i usunięcie dowiązania (inaczej plik zostaje)."""
        self.zwolnij()
        shutil.rmtree(self._folder_dowiazan, ignore_errors=True)

    def lista_urzadzen(self, exe: Path) -> str:
        lista = subprocess.run([str(exe), "--backend", "vulkan", "--list-devices"], cwd=exe.parent,
                               env=self._zmienne(exe), capture_output=True, text=True, errors="replace",
                               timeout=60, creationflags=platforma.BEZ_OKNA)
        return lista.stdout + lista.stderr

    def _konfiguracja(self, exe: Path, model: Path) -> dict:
        info = glos.MODELE_MOWY[self.MODEL]
        opis = {"id": self.MODEL, "family": info["rodzina"], "path": model.as_posix(), "task": info["zadanie"],
                "mode": "offline"}
        if info["rodzina"] == "chatterbox":
            opis["session_options"] = {"conditionals_cache_slots": len(glos.GLOSY_PROBEK)}
        wspolne = {"threads": 6, "voice_dir": glos.FOLDER_GLOSOW.as_posix(), "models": [opis]}
        if info["urzadzenie"] == "procesor":  # D103: Supertonic liczy na procesorze szybciej niż czas mowy
            return {"backend": "cpu", **wspolne}
        karta = karta_z_listy(self.lista_urzadzen(exe))
        if karta is None:
            raise glos.BladGlosu(f"{info['nazwa']} czyta tylko na karcie graficznej - na procesorze jest wolniejszy "
                                 "niż mowa. Wybierz Supertonic w Ustawieniach → Głos.")
        return {"backend": "vulkan", "device": karta, **wspolne}

    def _uruchom(self):
        exe = llama_serwer.sciezka_serwera(self.folder_danych, llama_serwer.MOWA)
        model = glos.sciezka_mowy(self.folder_modeli, self.MODEL)
        if model is None:
            raise glos.BladGlosu(f"Model {glos.MODELE_MOWY[self.MODEL]['opis']} nie jest zainstalowany (Ustawienia → Głos).")
        model = self._plik_modelu(model)
        self._port = _wolny_port()
        konfiguracja = {"host": "127.0.0.1", "port": self._port, "lazy_load": False, "max_loaded_models": 1,
                        "ui": False, "ui_management": False, **self._konfiguracja(exe, model)}
        plik = exe.parent.parent / self.PLIK_KONFIGURACJI
        plik.write_text(json.dumps(konfiguracja, ensure_ascii=False), encoding="utf-8")
        self._log.clear()
        self._proces = subprocess.Popen([str(exe), "--config", str(plik)], cwd=exe.parent, env=self._zmienne(exe),
                                        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                        text=True, encoding="utf-8", errors="replace",
                                        creationflags=platforma.BEZ_OKNA)
        platforma.koncz_z_aplikacja(self._proces)  # osierocony serwer trzymałby pamięć karty
        threading.Thread(target=lambda p=self._proces: self._log.extend(linia.rstrip() for linia in p.stdout),
                         name="mowa-log", daemon=True).start()
        koniec = time.monotonic() + LIMIT_STARTU_S
        while time.monotonic() < koniec:
            if self._proces.poll() is not None:
                time.sleep(0.3)
                raise glos.BladGlosu(self._opis_bledu())
            try:
                modele = json.loads(self._zapytanie("GET", "/v1/models", limit_s=2)[1])["data"]
                if modele and modele[0].get("loaded"):
                    return
            except (OSError, ValueError, KeyError, http.client.HTTPException):
                pass
            time.sleep(0.5)
        raise glos.BladGlosu("Silnik mowy nie uruchomił się w ciągu 3 minut.")

    def _opis_bledu(self) -> str:
        log = "\n".join(self._log)
        if re.search(r"out of memory|failed to allocate|OutOfDeviceMemory|mem_buffer != NULL", log, re.I):
            gb = str(glos.MODELE_MOWY.get(self.MODEL, {}).get("karta_gb", 2.9)).replace(".", ",")
            return f"Za mało pamięci karty na głos (potrzeba około {gb} GB). Zamknij programy zajmujące kartę."
        return "Silnik mowy zakończył pracę przy starcie: " + (self._log[-1][-300:] if self._log else "nieznany błąd")

    def _zapytanie(self, metoda: str, sciezka: str, dane: dict | None = None, limit_s: float = 120,
                   tresc: bytes | None = None, typ: str = "application/json"):
        polaczenie = http.client.HTTPConnection("127.0.0.1", self._port, timeout=limit_s)
        try:
            polaczenie.request(metoda, sciezka, headers={"Content-Type": typ},
                               body=tresc if tresc is not None else json.dumps(dane).encode("utf-8") if dane is not None else None)
            odp = polaczenie.getresponse()
            return odp.status, odp.read()
        finally:
            polaczenie.close()

    def syntezuj(self, tekst: str, glos_: str, emocje: float, wolny_vram=None, model: str | None = None) -> bytes:
        """Tekst → WAV wybranym modelem (`model`, D103) i głosem `glos_`; BladGlosu z wyjaśnieniem, gdy się nie da.

        wolny_vram(): wolna pamięć karty albo None (nieznana - wtedy próbujemy uruchomić)."""
        tekst = tekst.strip()
        if not tekst:
            raise glos.BladGlosu("Brak tekstu do przeczytania.")
        model = model or self.MODEL
        info = glos.modele_czytania().get(model)
        if info is None:
            raise glos.BladGlosu(f"Nieznany model głosu: {model}")
        if glos_ not in info["glosy"]:
            raise glos.BladGlosu(f"Nieznany głos: {glos_}")
        with self._blokada:
            if model != self.MODEL:  # inny model niż uruchomiony: serwer z jednym modelem startuje od nowa
                self.zwolnij()
                self.MODEL = model
            if not self.dziala:
                potrzeba = int(info.get("karta_gb", 0) * 1024**3)
                if (info["urzadzenie"] == "karta" and wolny_vram is not None and (wolny := wolny_vram()) is not None
                        and wolny < potrzeba):
                    gb = str(info["karta_gb"]).replace(".", ",")
                    raise glos.BladGlosu(f"Karta jest zajęta, a {info['nazwa']} potrzebuje około {gb} GB. "
                                         "Zamknij programy zajmujące kartę i spróbuj ponownie.")
                try:
                    self._uruchom()
                except BaseException:
                    self.zwolnij()
                    raise
            dane = {"model": model, "input": tekst, "voice": glos_, "language": "pl"}
            if info["emocje"]:
                dane["options"] = ustawienia_syntezy(emocje)
            elif info.get("tekst_probki"):
                dane["options"] = {"reference_text": glos.tekst_probki(glos_)}
            for proba in range(2):  # pomiar: synteza czasem kończy się bez dźwięku - druga próba zwykle udana
                try:
                    status, tresc = self._zapytanie("POST", "/v1/audio/speech", dane)
                except (OSError, http.client.HTTPException) as e:
                    if not self.dziala:
                        self.zwolnij()
                        raise glos.BladGlosu("Silnik mowy przestał działać. Spróbuj ponownie.") from e
                    status, tresc = 0, b""
                if status == 200 and tresc[:4] == b"RIFF":
                    return tresc
            opis = tresc[:200].decode(errors="replace")
            if "failed to allocate" in opis or "out of memory" in opis.lower():
                raise glos.BladGlosu("Zabrakło pamięci karty na syntezę głosu. Zamknij programy zajmujące kartę "
                                     "albo wyładuj model czatu i spróbuj ponownie.")
            raise glos.BladGlosu(f"Synteza głosu ({info['nazwa']}) nie powiodła się ({status}): {opis}")

    def zwolnij(self):
        proces, self._proces = self._proces, None
        if proces is not None and proces.poll() is None:
            platforma.zakoncz_drzewo(proces.pid)  # pamięć karty wraca w całości razem z procesem


class SerwerRozpoznawania(SerwerMowy):
    """D84: rozpoznawanie mowy - Parakeet TDT v3 w osobnym procesie audio.cpp, na karcie zintegrowanej
    (pomiar: 0,36 s na 5 s mowy, 0 MB pamięci karty osobnej), a bez niej na procesorze (2,7 s).
    Karta osobna zostaje w całości dla modelu czatu i głosu z emocjami."""
    MODEL = "parakeet"
    PLIK_KONFIGURACJI = "rozpoznawanie.json"

    def __init__(self, folder_danych: Path, folder_modeli: Path):
        super().__init__(folder_danych, folder_modeli)
        self._urzadzenie: str | None = None  # opis dla Ustawień, ustalony przy pierwszym sprawdzeniu

    def urzadzenie(self) -> str | None:
        """„zintegrowana karta (Intel(R) UHD Graphics)” albo „procesor”; None - silnik mowy niezainstalowany."""
        if self._urzadzenie is None:
            try:
                exe = llama_serwer.sciezka_serwera(self.folder_danych, llama_serwer.MOWA)
            except llama_serwer.BladLlama:
                return None
            lista = self.lista_urzadzen(exe)
            numer = karta_z_listy(lista, "IGPU")
            self._urzadzenie = "procesor" if numer is None else f"zintegrowana karta ({nazwa_karty(lista, numer) or 'Vulkan'})"
        return self._urzadzenie

    def _konfiguracja(self, exe: Path, model: Path) -> dict:
        lista = self.lista_urzadzen(exe)
        numer = karta_z_listy(lista, "IGPU")
        self._urzadzenie = "procesor" if numer is None else f"zintegrowana karta ({nazwa_karty(lista, numer) or 'Vulkan'})"
        sprzet = {"backend": "cpu"} if numer is None else {"backend": "vulkan", "device": numer}
        return {**sprzet, "models": [{"id": "parakeet", "family": "parakeet_tdt", "path": model.as_posix(),
                                      "task": "asr", "mode": "offline"}]}

    def rozpoznaj(self, audio: bytes, jezyk: str | None = "pl") -> dict:
        wav, sekundy = glos.nagranie_16k(audio)
        if sekundy < 0.1:
            return {"tekst": "", "czas": 0, "urzadzenie": None, "uwaga": "Nagranie jest puste."}
        granica = uuid.uuid4().hex
        pola = {"model": "parakeet", **({"language": jezyk} if jezyk else {})}
        tresc = b"".join(f'--{granica}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
                         for k, v in pola.items())
        tresc += (f'--{granica}\r\nContent-Disposition: form-data; name="file"; filename="nagranie.wav"\r\n'
                  'Content-Type: audio/wav\r\n\r\n').encode() + wav + f"\r\n--{granica}--\r\n".encode()
        with self._blokada:
            if not self.dziala:
                try:
                    self._uruchom()
                except BaseException:
                    self.zwolnij()
                    raise
            t = time.perf_counter()
            try:
                status, odp = self._zapytanie("POST", "/v1/audio/transcriptions", tresc=tresc, limit_s=300,
                                              typ=f"multipart/form-data; boundary={granica}")
            except (OSError, http.client.HTTPException) as e:
                self.zwolnij()
                raise glos.BladGlosu("Silnik rozpoznawania mowy przestał działać. Spróbuj ponownie.") from e
        if status != 200:
            raise glos.BladGlosu(f"Rozpoznawanie mowy nie powiodło się ({status}): {odp[:200].decode(errors='replace')}")
        return {"tekst": json.loads(odp).get("text", "").strip(), "czas": round(time.perf_counter() - t, 2),
                "urzadzenie": self._urzadzenie, "uwaga": None}
