"""Silnik CzatAI: fasada nad backendami (transformers, llama.cpp) - stan, blokady, szablon rozmowy.

W pamięci jest zawsze najwyżej jeden model i trwa najwyżej jedno generowanie. Stan zmienia się
wyłącznie tutaj (D37); backendy tylko ładują, liczą tokeny i generują.

Kontrakt backendu:
    nazwa: str
    zaladuj(folder, kwantyzacja, max_kontekst, zaufaj_kodowi) -> dict   # kwantyzacja, offload, kontekst, ...
    tokeny(wiadomosci, do_liczenia=False) -> list[int]                  # do_liczenia: wołane z innego wątku
    generuj(ids, parametry, max_nowych, stop: Event, wyslij(tekst)) -> liczba wygenerowanych tokenów
    zwolnij()
Błędy dla użytkownika backend zgłasza wyjątkiem z komunikatem (BladBackendu).
"""
import queue
import threading
import time
from pathlib import Path

import psutil

import sprzet
from pamiec import (  # noqa: F401 - część re-eksportowana dla testów
    GB,
    NARZUT_CUDA,
    maks_kontekst_modelu,
    pamiec_kontekstu,
    policz_parametry,
    szacunki_pamieci,
    wybierz_kwantyzacje,
)

DOMYSLNY_KONTEKST = 8192
KWANTYZACJE = ("auto", "4bit", "8bit", "brak")
DOMYSLNE_PARAMETRY = {
    "temperature": 0.7,
    "top_p": 0.9,
    "top_k": 40,
    "max_new_tokens": 1024,
    "repetition_penalty": 1.1,
    "myslenie": False,  # 6.5a.6: model najpierw myśli (enable_thinking), tok myślenia idzie osobnym zdarzeniem
}
POCZATEK_MYSLI, KONIEC_MYSLI = "<think>", "</think>"
# znaczniki toku myślenia (początek, koniec): Qwen3 / LFM / DeepSeek oraz Gemma-4 (próba 2026-11-14, E2B Q4_K_M)
ZNACZNIKI_MYSLI = ((POCZATEK_MYSLI, KONIEC_MYSLI), ("<|channel>thought", "<channel|>"))


class BladSilnika(Exception):
    """Błąd z komunikatem, który można pokazać użytkownikowi."""


class Zajety(BladSilnika):
    """Silnik wykonuje już inną operację (ładowanie lub generowanie)."""


# --- funkcje pomocnicze (bez stanu, łatwe do testowania) ---

def czesc_na_cpu(tensory, cuda: bool) -> float:  # re-eksport dla testów (żyje w backend_transformers)
    from backend_transformers import czesc_na_cpu as f

    return f(tensory, cuda)


def z_promptem_systemowym(wiadomosci: list[dict]) -> list[dict]:
    """P10: zawsze wysyłamy prompt systemowy (w razie braku pusty).

    Bez niego szablony niektórych modeli doklejają własny, np. Qwen2.5:
    „You are Qwen, created by Alibaba Cloud…”. Model ma dostać tylko to, co ustawi użytkownik (D6).
    """
    if wiadomosci and wiadomosci[0]["role"] == "system":
        return wiadomosci
    return [{"role": "system", "content": ""}, *wiadomosci]


def przytnij(wiadomosci: list[dict], policz, limit: int) -> tuple[list[dict], int]:
    """Usuwa najstarsze wiadomości (prompt systemowy zostaje), aż prompt zmieści się w limicie.

    Zwraca (wiadomości, liczba usuniętych). Ostatnia wiadomość nigdy nie jest usuwana.
    """
    systemowe = [w for w in wiadomosci[:1] if w["role"] == "system"]
    reszta = list(wiadomosci[len(systemowe):])
    # Możliwe początki po przycięciu: rozmowa nie powinna zaczynać się od odpowiedzi modelu
    # (wyjątek: ostatnia wiadomość). Liczba tokenów maleje wraz z przesuwaniem początku, więc
    # szukamy binarnie - szablon renderujemy O(log n) razy zamiast raz na każdą usuniętą wiadomość.
    poczatki = [0] + [i for i in range(1, len(reszta))
                      if reszta[i]["role"] != "assistant" or i == len(reszta) - 1]
    lewy, prawy = 0, len(poczatki) - 1
    while lewy < prawy:
        srodek = (lewy + prawy) // 2
        if policz(systemowe + reszta[poczatki[srodek]:]) <= limit:
            prawy = srodek
        else:
            lewy = srodek + 1
    usuniete = poczatki[lewy]
    return systemowe + reszta[usuniete:], usuniete


ZNACZNIK_OBRAZU = "[obraz]"
ZNACZNIK_NAGRANIA = "[nagranie]"  # D94
MEDIA = (("nagrania", ZNACZNIK_NAGRANIA), ("obrazy", ZNACZNIK_OBRAZU))  # znaczniki obrazów przed nagraniami


def bez_obrazow(wiadomosci: list[dict], do: int | None = None, klucze=("obrazy", "nagrania")) -> list[dict]:
    """D76: obrazy (i nagrania, D94) z wiadomości przed indeksem `do` (None - ze wszystkich) jako znacznik tekstowy -
    dla modelu bez ich obsługi albo gdy najstarsze nie mieszczą się w kontekście."""
    wynik = []
    for i, w in enumerate(wiadomosci):
        if do is None or i < do:
            for klucz, znak in MEDIA:
                if klucz in klucze and w.get(klucz):
                    w = {**{k: v for k, v in w.items() if k != klucz}, "content": f"{znak}\n" * len(w[klucz]) + w["content"]}
        wynik.append(w)
    return wynik


def dla_backendu(backend, wiadomosci: list[dict]) -> list[dict]:
    """Obrazy i nagrania, których załadowany model nie obsłuży, jako znacznik tekstowy (D76, D94)."""
    if not getattr(backend, "znacznik", None):
        return bez_obrazow(wiadomosci)
    nie = tuple(k for k, atrybut in (("obrazy", "widzi"), ("nagrania", "slyszy")) if not getattr(backend, atrybut, k == "obrazy"))
    return bez_obrazow(wiadomosci, klucze=nie) if nie else wiadomosci


def bez_starych_obrazow(wiadomosci: list[dict], policz, limit: int) -> tuple[list[dict], int]:
    """Najstarsze obrazy i nagrania zamienia na znacznik, aż rozmowa się zmieści - zanim przycinanie usunie całe
    wiadomości. Ostatniej wiadomości nie rusza. Zwraca (wiadomości, liczba pominiętych obrazów i nagrań)."""
    z_mediami = [i for i, w in enumerate(wiadomosci[:-1]) if w.get("obrazy") or w.get("nagrania")]
    pominiete = 0
    for i in z_mediami:
        if policz(wiadomosci) <= limit:
            break
        pominiete += len(wiadomosci[i].get("obrazy") or []) + len(wiadomosci[i].get("nagrania") or [])
        wiadomosci = bez_obrazow(wiadomosci, i + 1)
    return wiadomosci, pominiete


def backend_dla(folder: Path) -> str:
    """Który backend uruchomi model z tego folderu: GGUF -> llama.cpp, safetensors -> transformers."""
    return "llamacpp" if any(Path(folder).glob("*.gguf")) else "transformers"


class Generowanie:
    """Trwające generowanie: iteracja zwraca zdarzenia ("token", tekst), a na końcu ("koniec", statystyki)."""

    def __init__(self, info, flaga_stop, mysli: bool = False, max_nowych: int | None = None,
                 pokaz_mysli: bool = False):
        self._pokaz_mysli = pokaz_mysli  # 6.5a.6: tok myślenia jako zdarzenia ("mysl", tekst) zamiast wycinania
        self.info = info
        self._max_nowych = max_nowych  # D70: odpowiedź, która wyczerpała limit, jest ucięta („Kontynuuj”)
        self._kolejka: queue.Queue = queue.Queue()
        self._flaga_stop = flaga_stop
        self._mysli = mysli  # prompt kończy się otwartym <think> (np. LFM2.5) - odpowiedź zaczyna się od myślenia
        self._start = time.perf_counter()
        self.wygenerowane = 0
        self.blad: Exception | None = None

    def zatrzymaj(self) -> None:
        """Przerywa właśnie to generowanie (nie wpływa na późniejsze)."""
        self._flaga_stop.set()

    def __iter__(self):
        # tok myślenia (<think>…</think>) nie trafia do odpowiedzi: początek wstrzymujemy, aż się rozstrzygnie
        bufor, rozstrzygniete, po_mysleniu, mysli, wyslane = "", False, False, False, 0
        poczatek, koniec = ZNACZNIKI_MYSLI[0]  # zmienia się, gdy odpowiedź zacznie się innym znacznikiem
        while (fragment := self._kolejka.get()) is not None:
            if rozstrzygniete:
                yield "token", fragment
                continue
            bufor += fragment
            tekst = bufor.lstrip()
            if not mysli and not po_mysleniu:
                poczatek, koniec = next((z for z in ZNACZNIKI_MYSLI if tekst.startswith(z[0])), (poczatek, koniec))
            mysli = not po_mysleniu and (self._mysli or tekst.startswith(poczatek))
            if po_mysleniu:
                bufor = tekst  # odstęp między </think> a odpowiedzią
                rozstrzygniete = bool(bufor)
            elif mysli:
                if not wyslane and tekst.startswith(poczatek):
                    wyslane = bufor.find(poczatek) + len(poczatek)
                k = bufor.find(koniec)
                # bez znacznika końca końcówka zostaje w buforze: może być jego początkiem
                granica = k if k >= 0 else len(bufor) - len(koniec) + 1
                if self._pokaz_mysli and granica > wyslane:
                    yield "mysl", bufor[wyslane:granica]
                    wyslane = granica
                if k >= 0:
                    po_mysleniu, bufor = True, bufor[k + len(koniec):].lstrip()
                    rozstrzygniete = bool(bufor)
            elif not any(z[0].startswith(tekst[:len(z[0])]) for z in ZNACZNIKI_MYSLI):
                rozstrzygniete = True
            if rozstrzygniete:
                yield "token", bufor
        if not rozstrzygniete and bufor:
            if self._pokaz_mysli and mysli:
                yield "mysl", bufor[wyslane:]  # myślenie urwane (Stop, limit tokenów): odpowiedzi nie ma
            else:
                yield "token", bufor  # brak </think> (przerwane, limit tokenów) - lepiej pokazać niż zgubić
        if self.blad is not None:
            raise self.blad
        czas = time.perf_counter() - self._start
        yield "koniec", {
            "tokeny": self.wygenerowane,
            "czas": round(czas, 2),
            "tok_s": round(self.wygenerowane / czas, 1) if czas > 0 else 0,
            "przerwano": self._flaga_stop.is_set(),
            "ucieto": bool(self._max_nowych) and not self._flaga_stop.is_set() and self.wygenerowane >= self._max_nowych,
        }


class Silnik:
    def __init__(self):
        try:
            import torch

            self.cuda = torch.cuda.is_available()  # nie tworzy kontekstu CUDA (to robi dopiero backend)
            self.gpu = torch.cuda.get_device_name(0) if self.cuda else None
        except Exception:  # noqa: BLE001 - brak torch/CUDA: praca na CPU
            self.cuda, self.gpu = False, None
        self.stan = "brak"  # brak | laduje | gotowy | generuje | blad
        self.blad: str | None = None
        self.model_id: str | None = None
        self.silnik: str | None = None  # nazwa backendu załadowanego modelu
        self._info: dict = {}  # wynik backend.zaladuj (kwantyzacja, offload, kontekst, ...)
        self.kontekst = DOMYSLNY_KONTEKST
        self.na_procesorze = False  # D56: model czatu oddał kartę głosowi z emocjami
        self.ostatnie_ladowanie: dict | None = None  # argumenty ostatniego ładowania - przeniesienie karta ↔ procesor (D56), arbiter karty (D123)
        self._backend = None
        self.rezerwa_karty = lambda: 0  # bajty karty zajęte poza llama.cpp (Whisper); ustawia app.py (6.2.5)
        self._blokada_modelu = threading.Lock()
        self._blokada_gen = threading.Lock()
        # Sprawdzenie i zajęcie silnika muszą być atomowe - inaczej ładowanie mogło ruszyć w chwili,
        # gdy generowanie już sprawdziło, że model jest gotowy (i na odwrót).
        self._blokada_stanu = threading.Lock()
        self._stop = threading.Event()

    @property
    def kwantyzacja(self):
        return self._info.get("kwantyzacja")

    def _nowy_backend(self, rodzaj: str, na_procesorze: bool = False):
        if rodzaj == "llamacpp":
            from backend_llamacpp import BackendLlamaCpp

            return BackendLlamaCpp(na_procesorze=na_procesorze, rezerwa_mib=self.rezerwa_karty() // 2**20)
        from backend_transformers import BackendTransformers

        return BackendTransformers(self.cuda and not na_procesorze)

    # --- ładowanie ---

    def zaladuj_w_tle(self, model_id: str, folder: Path, kwantyzacja: str = "auto",
                      max_kontekst: int = DOMYSLNY_KONTEKST, zaufaj_kodowi: bool = False,
                      na_procesorze: bool = False) -> None:
        """Rozpoczyna ładowanie w osobnym wątku; stan można śledzić przez status().

        zaufaj_kodowi: zgoda użytkownika na wykonanie kodu Pythona dołączonego do modelu
        (trust_remote_code). Domyślnie wyłączone. na_procesorze: karta zostaje dla głosu (D56).
        """
        if kwantyzacja not in KWANTYZACJE:
            raise BladSilnika(f"Nieznana kwantyzacja: {kwantyzacja}")
        with self._blokada_stanu:
            if self._blokada_gen.locked():
                raise Zajety("Model generuje odpowiedź. Zatrzymaj ją przed zmianą modelu.")
            if not self._blokada_modelu.acquire(blocking=False):
                raise Zajety("Trwa ładowanie modelu.")
            self.stan = "laduje"
            self.blad = None
            self.model_id = model_id
            self._info = {}
            self.na_procesorze = na_procesorze
            self.ostatnie_ladowanie = {"model_id": model_id, "folder": folder, "kwantyzacja": kwantyzacja,
                                       "max_kontekst": max_kontekst, "zaufaj_kodowi": zaufaj_kodowi}

        def praca():
            try:
                self._zaladuj(model_id, Path(folder), kwantyzacja, max_kontekst, zaufaj_kodowi, na_procesorze)
            finally:
                self._blokada_modelu.release()

        threading.Thread(target=praca, name="ladowanie-modelu", daemon=True).start()

    def _zaladuj(self, model_id, folder, kwantyzacja, max_kontekst, zaufaj_kodowi=False, na_procesorze=False):
        self._zwolnij()
        self.stan = "laduje"
        self.model_id = model_id
        self.na_procesorze = na_procesorze
        rodzaj = backend_dla(folder)
        try:
            backend = self._nowy_backend(rodzaj, na_procesorze)
            info = backend.zaladuj(folder, kwantyzacja, max_kontekst, zaufaj_kodowi)
        except Exception as e:  # noqa: BLE001 - BladBackendu i nieprzewidziane błędy trafiają do użytkownika
            self._ustaw_blad(str(e) or e.__class__.__name__)
            return
        self._backend, self._info, self.silnik = backend, info, rodzaj
        self.kontekst = info["kontekst"]
        self.stan = "gotowy"

    def przenies(self, na_procesorze: bool) -> bool:
        """Ten sam model na procesor albo z powrotem na kartę (D56); False, gdy nie ma czego przenosić."""
        if self.stan != "gotowy" or self.ostatnie_ladowanie is None or self.na_procesorze == na_procesorze:
            return False
        self.zaladuj_w_tle(**self.ostatnie_ladowanie, na_procesorze=na_procesorze)
        return True

    def _ustaw_blad(self, komunikat: str):
        self.stan = "blad"
        self.blad = komunikat
        self.model_id = None
        self._info = {}

    def wyladuj(self) -> None:
        with self._blokada_stanu:
            if self._blokada_gen.locked():
                raise Zajety("Model generuje odpowiedź. Zatrzymaj ją przed wyładowaniem.")
            if not self._blokada_modelu.acquire(blocking=False):
                raise Zajety("Trwa ładowanie modelu.")
            self.stan = "brak"  # od tej chwili generuj() odmówi, choć model jeszcze jest w pamięci
        try:
            self._zwolnij()
        finally:
            self._blokada_modelu.release()

    def _zwolnij(self):
        if self._backend is not None:
            self._backend.zwolnij()
        self._backend = None
        self.silnik = None
        self.stan = "brak"
        self.blad = None
        self.model_id = None
        self._info = {}

    # --- status ---

    def status(self) -> dict:
        s = {
            "stan": self.stan,
            "model_id": self.model_id,
            "silnik": self.silnik,
            "kwantyzacja": self._info.get("kwantyzacja"),
            "offload": round(self._info.get("offload", 0.0), 2),
            "kontekst": self.kontekst,
            "kontekst_ograniczony": self._info.get("kontekst_ograniczony", False),
            "ostrzezenie": self._info.get("ostrzezenie"),
            "warstwy": self._info.get("warstwy"),  # llama.cpp: [na karcie, wszystkie]
            "obrazy": bool(self._info.get("obrazy")),  # D76: model widzi obrazy (projektor załadowany)
            "dzwiek": bool(self._info.get("dzwiek")),  # D94: model słyszy nagrania (projektor z koderem dźwięku)
            "blad": self.blad,
            "na_procesorze": self.na_procesorze and self.model_id is not None,
            "cuda": self.cuda,
            "gpu": self.gpu,
        }
        karta = sprzet.pamiec_karty()  # NVML: bez kontekstu CUDA w procesie aplikacji
        if karta:
            wolny, calkowity = karta
            s["vram"] = {"uzyte": calkowity - wolny, "calkowite": calkowity}
        pamiec = psutil.virtual_memory()
        s["ram"] = {"uzyte": pamiec.total - pamiec.available, "calkowite": pamiec.total}
        return s

    # --- tokeny i szablon rozmowy ---

    def _prompt(self, wiadomosci: list[dict]) -> str:  # dla testów GPU (backend transformers)
        return self._backend.prompt(z_promptem_systemowym(wiadomosci))

    def policz_tokeny(self, wiadomosci: list[dict]) -> int | None:
        """Liczba tokenów promptu dla rozmowy albo None, gdy żaden model nie jest gotowy."""
        backend = self._backend
        if self.stan not in ("gotowy", "generuje") or backend is None:
            return None
        wiadomosci = dla_backendu(backend, wiadomosci)
        return len(backend.tokeny(z_promptem_systemowym(wiadomosci), do_liczenia=True))

    def limit_promptu(self, parametry: dict | None = None) -> int:
        """Ile tokenów może mieć prompt: kontekst minus miejsce na odpowiedź (najwyżej połowa kontekstu)."""
        p = {**DOMYSLNE_PARAMETRY, **(parametry or {})}
        return self.kontekst - max(1, min(int(p["max_new_tokens"]), self.kontekst // 2))

    # --- generowanie ---

    def generuj(self, wiadomosci: list[dict], parametry: dict | None = None, kontynuacja: str = "") -> Generowanie:
        """kontynuacja: tekst uciętej odpowiedzi - model pisze jej ciąg dalszy zamiast nowej odpowiedzi (D70)."""
        if not wiadomosci:
            raise BladSilnika("Brak wiadomości do wysłania.")
        with self._blokada_stanu:
            if not self._blokada_gen.acquire(blocking=False):
                raise Zajety("Model już generuje odpowiedź.")
            if self.stan != "gotowy":
                self._blokada_gen.release()
                raise BladSilnika("Najpierw załaduj model.")
            self.stan = "generuje"  # zajęte od razu, żeby ładowanie i wyładowanie nie weszły w trakcie
        try:
            backend = self._backend
            p = {**DOMYSLNE_PARAMETRY, **(parametry or {})}
            limit = self.limit_promptu(p)
            max_nowych = self.kontekst - limit
            wiadomosci = z_promptem_systemowym(wiadomosci)
            backend.myslenie = bool(p.get("myslenie"))  # 6.5a.6: szablon rozmowy z włączonym myśleniem
            policz = lambda w: len(backend.tokeny(w, dopisek=kontynuacja))  # noqa: E731
            pominiete_obrazy = 0
            wiadomosci = dla_backendu(backend, wiadomosci)  # model bez obsługi obrazów albo dźwięku (D76, D94)
            if getattr(backend, "znacznik", None):
                wiadomosci, pominiete_obrazy = bez_starych_obrazow(wiadomosci, policz, limit)
            wiadomosci, usuniete = przytnij(wiadomosci, policz, limit)
            ids = backend.tokeny(wiadomosci, dopisek=kontynuacja)
            if len(ids) > limit:
                raise BladSilnika("Wiadomość jest za długa i nie mieści się w kontekście modelu.")
            self._stop = threading.Event()  # osobna flaga dla każdego generowania
            gen = Generowanie({"tokeny_promptu": len(ids), "kontekst": self.kontekst, "usuniete": usuniete,
                               "pominiete_obrazy": pominiete_obrazy},
                              self._stop, (backend.prompt(wiadomosci) + kontynuacja).rstrip().endswith(POCZATEK_MYSLI),
                              max_nowych, pokaz_mysli=backend.myslenie)
            threading.Thread(target=self._praca_generowania, args=(backend, ids, p, max_nowych, gen),
                             name="generowanie", daemon=True).start()
            return gen
        except BaseException:
            self._koniec_generowania()
            raise

    def _praca_generowania(self, backend, ids, p, max_nowych, gen: Generowanie):
        try:
            gen.wygenerowane = backend.generuj(ids, p, max_nowych, gen._flaga_stop, gen._kolejka.put)
        except Exception as e:  # noqa: BLE001 - komunikat backendu trafia do użytkownika
            gen.blad = e if isinstance(e, BladSilnika) else BladSilnika(str(e))
        finally:
            # najpierw zwolnienie silnika, potem koniec strumienia - pętla narzędzi (internet.py)
            # zaraz po końcu strumienia rusza z kolejnym generowaniem
            self._koniec_generowania()
            gen._kolejka.put(None)

    def _koniec_generowania(self):
        with self._blokada_stanu:
            if self.stan == "generuje":  # nie nadpisujemy stanu ustawionego w międzyczasie
                self.stan = "gotowy" if self._backend is not None else "brak"
            self._blokada_gen.release()

    def stop(self) -> None:
        """Prosi o przerwanie bieżącego generowania (działa po najbliższym tokenie)."""
        self._stop.set()
