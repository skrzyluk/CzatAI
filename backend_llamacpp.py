"""Backend llama.cpp: modele GGUF przez zarządzany proces llama-server (D39, pomiar P0).

Dlaczego osobny proces: część warstw zostaje w RAM (`--fit`), a cache KV jest skwantowany - dla
Bielika 7,5 B na karcie 4 GB to 11,7 tok/s przy 4096 tokenach zamiast 0,9 tok/s w transformers.
Zamknięcie procesu zwalnia całą pamięć karty, a awaria silnika nie zabija aplikacji.

Bezpieczeństwo (warunki Rady): przypięta, zweryfikowana binarka; tylko 127.0.0.1 na losowym porcie;
losowy klucz API przekazany w zmiennej środowiskowej (nie w linii poleceń); bez interfejsu WWW,
slotów, narzędzi agentów i RPC; szablon czatu renderowany w Pythonie w piaskownicy Jinja.
"""
import http.client
import json
import os
import re
import secrets
import socket
import subprocess
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path

from jinja2 import nodes
from jinja2.exceptions import TemplateError
from jinja2.ext import Extension
from jinja2.sandbox import ImmutableSandboxedEnvironment

import llama_serwer
import platforma
import plik_gguf
import sprzet
from backend_transformers import BladBackendu

FOLDER_DANYCH = Path(__file__).resolve().parent / "dane"
MARGINES_KARTY_MIB = 384  # pomiar P0: domyślny margines --fit (1 GB) zostawiał kartę w 60% pustą, -40% tempa
LIMIT_STARTU_S = 300


class _Generowanie(Extension):
    """Znacznik HF {% generation %}…{% endgeneration %} (maska tokenów do treningu) - w rozmowie przepuszcza treść."""
    tags = {"generation"}

    def parse(self, parser):
        lineno = next(parser.stream).lineno
        return nodes.Scope(parser.parse_statements(("name:endgeneration",), drop_needle=True)).set_lineno(lineno)


def _szablon(tekst: str):
    """Szablon czatu z pliku modelu w piaskownicy Jinja (bez dostępu do Pythona), z konwencjami HF."""
    srodowisko = ImmutableSandboxedEnvironment(trim_blocks=True, lstrip_blocks=True, extensions=[_Generowanie])

    def raise_exception(komunikat):
        raise TemplateError(komunikat)

    srodowisko.globals.update(raise_exception=raise_exception,
                              strftime_now=lambda fmt: datetime.now().strftime(fmt))
    srodowisko.filters["tojson"] = lambda x, indent=None: json.dumps(x, ensure_ascii=False, indent=indent)
    return srodowisko.from_string(tekst)


# D76: szacunek tokenów obrazu z zapasem - serwer dostaje --image-max-tokens 1024 (pomiar: 173-1118 tok. na obraz)
TOKENY_OBRAZU = 1040
MAKS_TOKENOW_OBRAZU = 1024


# D94: pomiar Gemma-4 E2B (koder gemma4a): ok. 25 tokenów na sekundę nagrania (54 s - ok. 1360 tokenów)
TOKENY_SEKUNDY = 26
BAJTY_SEKUNDY = 32000  # WAV 16 kHz mono 16 bit - jedyny format nagrań przyjmowany przez API


def tokeny_nagrania(nagranie: str) -> int:
    """Szacunek z długości WAV (data URL albo base64): ok. 26 tokenów na sekundę i zapas."""
    return int(len(_base64(nagranie)) * 3 / 4 / BAJTY_SEKUNDY * TOKENY_SEKUNDY) + 16


class PromptZObrazami(list):
    """Tokeny promptu z obrazami i nagraniami (D76, D94): długość to szacunek (tekst + TOKENY_OBRAZU na obraz +
    długość nagrań), a do serwera idzie tekst ze znacznikami i same dane - gotowych tokenów z obrazem nie da się wysłać.
    `obrazy`: base64 wszystkich mediów w kolejności znaczników."""

    def __init__(self, tokeny_tekstu: list[int], tekst: str, obrazy: list[str], tokeny_nagran: int = 0, nagran: int = 0):
        super().__init__(tokeny_tekstu + [-1] * (TOKENY_OBRAZU * (len(obrazy) - nagran) + tokeny_nagran))
        self.tekst, self.obrazy = tekst, obrazy


def _base64(obraz: str) -> str:
    """„data:image/jpeg;base64,…” -> sam base64 (format sprawdza API)."""
    return obraz.split(",", 1)[1] if obraz.startswith("data:") else obraz


def _wolny_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class BackendLlamaCpp:
    myslenie = False  # 6.5a.6: ustawiane przez silnik przed każdym generowaniem (parametr rozmowy)

    nazwa = "llamacpp"

    def __init__(self, folder_danych: Path = FOLDER_DANYCH, na_procesorze: bool = False, rezerwa_mib: int = 0):
        self.folder_danych = Path(folder_danych)
        self.na_procesorze = na_procesorze  # D56: karta dla głosu - pomiar: Bielik 7B 8,6 tok/s, szybciej niż mowa
        # pomiar P0 część D: --fit (Vulkan) nie widzi pamięci zajętej przez Whispera (CUDA) - margines trzeba dodać
        self.rezerwa_mib = rezerwa_mib
        self._proces: subprocess.Popen | None = None
        self._port = 0
        self._klucz = ""
        self._log: deque = deque(maxlen=200)
        self._szablon = None
        self._meta: dict = {}
        self.kontekst = 0
        self.warstwy: list[int] | None = None  # [na karcie, wszystkie] z logu llama-server (6.2.3)
        self.znacznik: str | None = None  # D76: znacznik obrazu z /props (losowy przy każdym starcie); None - bez obrazów
        self.widzi = self.slyszy = False  # D94: projektor z koderem obrazu / dźwięku (modalities z /props)

    # --- ładowanie ---

    def zaladuj(self, folder: Path, kwantyzacja: str, max_kontekst: int, zaufaj_kodowi: bool) -> dict:
        pliki = sorted(p for p in Path(folder).glob("*.gguf") if not plik_gguf.projektor_obrazu(p.name))
        if len(pliki) != 1:
            raise BladBackendu("Folder modelu GGUF powinien zawierać dokładnie jeden plik .gguf.")
        plik = pliki[0]
        mmproj = next((p for p in sorted(Path(folder).glob("*.gguf")) if plik_gguf.projektor_obrazu(p.name)), None)
        if mmproj is not None and (problem := plik_gguf.sprawdz(mmproj)):
            raise BladBackendu(f"Projektor obrazu {mmproj.name} nie przeszedł kontroli ({problem}).")
        try:
            self._meta = plik_gguf.czytaj(plik)
        except (plik_gguf.BladGGUF, OSError) as e:
            raise BladBackendu(f"Plik modelu GGUF nie przeszedł kontroli i nie zostanie uruchomiony ({e}).") from e
        if not self._meta.get("szablon"):
            raise BladBackendu("Model GGUF nie zawiera szablonu czatu - nie wiadomo, jak z nim rozmawiać.")
        try:
            self._szablon = _szablon(self._meta["szablon"])
            self.prompt([{"role": "system", "content": ""}, {"role": "user", "content": "test"}])
        except Exception as e:  # noqa: BLE001 - błąd w szablonie z pliku
            raise BladBackendu(f"Szablon czatu w pliku modelu jest niepoprawny ({e}).") from e
        try:
            exe = llama_serwer.sciezka_serwera(self.folder_danych)
        except llama_serwer.BladLlama as e:
            raise BladBackendu(str(e)) from e

        self.kontekst = min(max_kontekst, self._meta.get("kontekst") or max_kontekst)
        try:
            self._uruchom(exe, plik, mmproj)
        except BaseException:
            self.zwolnij()
            raise
        kwant = re.search(r"(IQ\d\w*|Q\d(?:_K)?(?:_[SML0-9])?|F16|BF16|F32)", plik.name, re.IGNORECASE)
        return {"kwantyzacja": kwant.group(1).upper() if kwant else "GGUF", "offload": 0.0,
                "kontekst": self.kontekst, "kontekst_ograniczony": False, "ostrzezenie": None,
                "warstwy": self.warstwy, "obrazy": self.widzi, "dzwiek": self.slyszy}

    def _uruchom(self, exe: Path, plik: Path, mmproj: Path | None = None):
        self._port, self._klucz = _wolny_port(), secrets.token_urlsafe(32)
        polecenie = [str(exe), "-m", str(plik), "--host", "127.0.0.1", "--port", str(self._port),
                     "-c", str(self.kontekst), "-np", "1",
                     *(["-ngl", "0"] if self.na_procesorze else ["--fit", "on", "-fitt", str(MARGINES_KARTY_MIB + self.rezerwa_mib)]),
                     "-ctk", "q8_0", "-ctv", "q8_0", "-fa", "on",  # skwantowany cache V wymaga flash-attn
                     "-t", str(sprzet.rdzenie_wydajne()), "-tb", str(os.cpu_count() or 4),
                     "--cache-reuse", "256", "--timeout", "600",
                     "-lv", "4",  # „offloaded N/M layers to GPU” jest dopiero na poziomie 4 (trace)
                     "--no-webui", "--no-slots", "--no-agent", "--no-jinja",
                     # szablon składamy sami (piaskownica Jinja), ale bez tego serwer odmawia startu, gdy nie zna
                     # szablonu modelu (Gemma-4: „this custom template is not supported”)
                     "--chat-template", "chatml"]
        if mmproj is not None:  # D76: projektor obrazu; z kartą dla głosu (D56) także on na procesorze
            polecenie += ["--mmproj", str(mmproj), "--image-max-tokens", str(MAKS_TOKENOW_OBRAZU),
                          *(["--no-mmproj-offload"] if self.na_procesorze else [])]
        # czyste środowisko: bez PATH użytkownika (podmiana bibliotek DLL), klucz tylko w zmiennej
        zmienne = {k: v for k, v in os.environ.items()
                   if k.upper() in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LOCALAPPDATA", "USERPROFILE",
                                    "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE")}
        system32 = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32"
        zmienne.update(PATH=f"{exe.parent}{os.pathsep}{system32}", LLAMA_API_KEY=self._klucz)
        self._log.clear()
        self.warstwy = self.znacznik = None
        self.widzi = self.slyszy = False
        self._proces = subprocess.Popen(polecenie, cwd=exe.parent, env=zmienne, stdin=subprocess.DEVNULL,
                                        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
                                        encoding="utf-8", errors="replace", creationflags=platforma.BEZ_OKNA)
        platforma.koncz_z_aplikacja(self._proces)  # osierocony serwer trzymałby całą pamięć karty
        threading.Thread(target=self._czytaj_log, args=(self._proces,), name="llama-log", daemon=True).start()

        koniec = time.monotonic() + LIMIT_STARTU_S
        while time.monotonic() < koniec:
            if self._proces.poll() is not None:
                time.sleep(0.3)  # dokończenie odczytu logu
                raise BladBackendu(self._opis_bledu_startu())
            try:
                if self._zapytanie("GET", "/health", limit_s=2).get("status") == "ok":
                    if mmproj is not None:
                        props = self._zapytanie("GET", "/props", limit_s=10)
                        modalnosci = props.get("modalities") or {}
                        self.widzi, self.slyszy = bool(modalnosci.get("vision")), bool(modalnosci.get("audio"))
                        if self.widzi or self.slyszy:
                            self.znacznik = props.get("media_marker") or None
                    return
            except (OSError, ValueError, http.client.HTTPException, BladBackendu):
                pass  # jeszcze nie słucha albo odpowiada 503 „Loading model”
            time.sleep(0.5)
        raise BladBackendu("Silnik GGUF nie uruchomił się w ciągu 5 minut.")

    def _czytaj_log(self, proces):
        for linia in proces.stderr:
            linia = re.sub(r"\x1b\[[0-9;]*m", "", linia.rstrip())
            self._log.append(linia)
            # zapis od razu: przy -lv 4 log ma ponad 200 linii, a bufor tylko tyle
            if warstwy := re.search(r"offloaded (\d+)/(\d+) layers to GPU", linia):
                self.warstwy = [int(warstwy[1]), int(warstwy[2])]

    def _opis_bledu_startu(self) -> str:
        log = "\n".join(self._log)
        if re.search(r"out of memory|failed to allocate|ErrorOutOfDeviceMemory", log, re.IGNORECASE):
            return ("Za mało pamięci, żeby uruchomić ten model GGUF. Zamknij programy zajmujące kartę graficzną "
                    "albo zmniejsz maksymalny kontekst w Ustawieniach.")
        if "unknown model architecture" in log:
            return "Silnik llama.cpp nie obsługuje architektury tego modelu."
        bledy = [linia for linia in self._log if " E " in linia or "error" in linia.lower()]
        return "Silnik GGUF zakończył pracę przy starcie: " + (bledy[-1][-300:] if bledy else "nieznany błąd")

    def _zapytanie(self, metoda: str, sciezka: str, dane: dict | None = None, limit_s: float = 120) -> dict:
        polaczenie = http.client.HTTPConnection("127.0.0.1", self._port, timeout=limit_s)
        try:
            polaczenie.request(metoda, sciezka, body=json.dumps(dane) if dane is not None else None,
                               headers={"Authorization": f"Bearer {self._klucz}", "Content-Type": "application/json"})
            odp = polaczenie.getresponse()
            tresc = odp.read()
            if odp.status != 200:
                raise BladBackendu(f"Silnik GGUF zwrócił błąd {odp.status}: {tresc[:200].decode(errors='replace')}")
            return json.loads(tresc)
        finally:
            polaczenie.close()

    def zwolnij(self):
        proces, self._proces = self._proces, None
        if proces is not None and proces.poll() is None:
            platforma.zakoncz_drzewo(proces.pid)  # pamięć karty wraca w całości razem z procesem

    # --- tokeny i szablon rozmowy ---

    def _ze_znacznikami(self, wiadomosci: list[dict]) -> list[dict]:
        """Znacznik serwera w miejscu każdego obrazu i nagrania (przed tekstem wiadomości); bez obsługi - bez zmian."""
        if not self.znacznik:
            return wiadomosci
        ile = lambda w: len(w.get("obrazy") or []) + len(w.get("nagrania") or [])  # noqa: E731
        return [{**w, "content": f"{self.znacznik}\n" * ile(w) + w["content"]} if ile(w) else w for w in wiadomosci]

    def prompt(self, wiadomosci: list[dict]) -> str:
        wiadomosci = self._ze_znacznikami(wiadomosci)
        zmienne = {"add_generation_prompt": True, "bos_token": self._meta.get("bos", ""),
                   "eos_token": self._meta.get("eos", ""),
                   "enable_thinking": self.myslenie}  # bez myślenia modele z tym trybem (Qwen3, LFM3) odpowiadają od razu
        try:
            return self._szablon.render(messages=wiadomosci, **zmienne)
        except TemplateError:
            # szablony bez roli "system" (np. Gemma): prompt systemowy do pierwszej wiadomości użytkownika
            system, reszta = wiadomosci[0]["content"], [dict(w) for w in wiadomosci[1:]]
            if system and reszta and reszta[0]["role"] == "user":
                reszta[0]["content"] = f"{system}\n\n{reszta[0]['content']}"
            return self._szablon.render(messages=reszta, **zmienne)

    def tokeny(self, wiadomosci: list[dict], do_liczenia: bool = False, dopisek: str = "") -> list[int]:
        """dopisek: początek odpowiedzi modelu, którą ma kontynuować (D70) - po otwarciu jego wiadomości."""
        # szablon sam wstawia token BOS jako tekst - parse_special zamienia go na token, bez dokładania drugiego
        tekst = self.prompt(wiadomosci) + dopisek
        # kolejność danych = kolejność znaczników: w każdej wiadomości najpierw obrazy, potem nagrania (D94)
        obrazy = [o for w in wiadomosci for o in (w.get("obrazy") or []) + (w.get("nagrania") or [])] if self.znacznik else []
        nagrania = [n for w in wiadomosci for n in w.get("nagrania") or []] if self.znacznik else []
        tokeny = self._zapytanie("POST", "/tokenize", {"content": tekst.replace(self.znacznik, "") if obrazy else tekst,
                                                       "add_special": False, "parse_special": True})["tokens"]
        return PromptZObrazami(tokeny, tekst, [_base64(o) for o in obrazy], sum(map(tokeny_nagrania, nagrania)),
                               len(nagrania)) if obrazy else tokeny

    # --- generowanie (w wątku fasady) ---

    def generuj(self, ids: list[int], p: dict, max_nowych: int, stop: threading.Event, wyslij) -> int:
        prompt = {"prompt_string": ids.tekst, "multimodal_data": ids.obrazy} if isinstance(ids, PromptZObrazami) else ids
        dane = {"prompt": prompt, "n_predict": max_nowych, "stream": True, "cache_prompt": True,
                "temperature": float(p["temperature"]), "top_p": float(p["top_p"]), "top_k": int(p["top_k"]),
                "repeat_penalty": float(p["repetition_penalty"])}
        if p.get("gramatyka"):  # D106: GBNF - wywołanie narzędzia zawsze poprawne składniowo
            dane["grammar"] = p["gramatyka"]
        polaczenie = http.client.HTTPConnection("127.0.0.1", self._port, timeout=600)
        wygenerowane = 0
        try:
            polaczenie.request("POST", "/completion", body=json.dumps(dane),
                               headers={"Authorization": f"Bearer {self._klucz}", "Content-Type": "application/json"})
            odp = polaczenie.getresponse()
            if odp.status != 200:
                raise BladBackendu(f"Silnik GGUF zwrócił błąd {odp.status}: {odp.read()[:200].decode(errors='replace')}")
            for linia in odp:
                if stop.is_set():
                    break  # zamknięcie połączenia przerywa generowanie w llama-server
                if not linia.startswith(b"data: "):
                    continue
                zdarzenie = json.loads(linia[6:])
                if tekst := zdarzenie.get("content"):
                    wyslij(tekst)
                    wygenerowane += 1
                if zdarzenie.get("stop"):
                    wygenerowane = zdarzenie.get("tokens_predicted", wygenerowane)
                    break
        except (OSError, http.client.HTTPException) as e:
            if self._proces is None or self._proces.poll() is not None:
                raise BladBackendu("Silnik GGUF przestał działać w trakcie odpowiedzi. Załaduj model ponownie.") from e
            raise BladBackendu(f"Błąd połączenia z silnikiem GGUF: {e}") from e
        finally:
            polaczenie.close()
        return wygenerowane
