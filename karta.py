"""Arbiter karty graficznej (D123): kto ją teraz ma i co oddać modelowi czatu, gdy ją zwolni.

Zastępuje dwie flagi z app.py: D49 (obraz i muzyka wyładowują czat, który wraca po wyjściu ze Studio)
i D56 (głos przenosi czat na procesor i oddaje mu kartę, gdy czytanie nie jest już potrzebne).
Zasada konfliktu: karta nie jest odbierana pracy w toku - kto ją chce, dostaje KartaZajeta (409) i ponawia.
Bez wątków i FastAPI: pod blokadą tylko decyzja i zapis stanu; ładowanie, zatrzymywanie procesów i NVML - poza nią.
"""
import threading
import time
from typing import Callable

from pamiec import NARZUT_CUDA
from sprzet import REZERWA_RAM_MIN

GLOS = "glos"
KARENCJA_S = 60  # D92: po obrazie lub utworze z rozmowy czat wraca po minucie albo od razu po wysłaniu wiadomości
PRACA = {"grafika": "Studio tworzy teraz obraz", "muzyka": "Studio tworzy teraz utwór", GLOS: "Trwa czytanie na głos"}
ZAJMUJE = {"grafika": "Karta graficzna jest zajęta przez Studio.", "muzyka": "Karta graficzna jest zajęta przez Studio.",
           GLOS: "Karta graficzna jest zajęta przez głos z emocjami.", None: "Model czatu wraca na kartę."}


class KartaZajeta(Exception):
    """Karty nie da się teraz oddać; app.py zamienia to na 409 {"kod": "karta_zajeta", "czeka_na"}."""

    def __init__(self, komunikat: str, czeka_na: str):
        super().__init__(komunikat)
        self.czeka_na = czeka_na


def decyzja(kto: str, vram_b: int | None, ram_b: int, czat_na_karcie: bool, ram_czatu: int, wolny_ram: int) -> str:
    """D124: co zrobić z modelem czatu, gdy kartę bierze `kto` - "nic", "cpu" (na procesor) albo "wyladuj".

    vram_b: ile karty potrzebuje silnik (None - nieznane, 0 - nie potrzebuje: Supertonic, muzyka na procesorze);
    ram_b, ram_czatu, wolny_ram: bieżące liczby (psutil) - czat na procesorze nie może zostawić mniej niż 2 GB RAM."""
    if not czat_na_karcie or vram_b == 0:
        return "nic"  # D123: czat na procesorze zostaje także w czasie pracy Studio
    if kto != GLOS:
        return "wyladuj"  # D49; decyzja użytkownika (D123): na procesor czat idzie tylko dla głosu
    if ram_b + ram_czatu > wolny_ram - REZERWA_RAM_MIN:
        return "wyladuj"  # stronicowanie pliku GGUF spowalnia czat poniżej 1 tok/s - gorsze niż wyładowanie
    return "cpu"  # D56


def karta_wolna(wolna_b: int | None, potrzeba_b: int) -> bool:
    """Sterownik oddaje pamięć chwilę po końcu procesu; None - nieznana (np. karta AMD), nie czekamy."""
    return wolna_b is None or wolna_b >= potrzeba_b


def _pracuje(u) -> bool:
    return bool(getattr(u, "pracuje", False))  # start, generowanie, powiększanie


class Karta:
    CZEKANIE_S = 10  # dłużej pamięć może trzymać inny program (np. przeglądarka) - czat ładuje się mimo to

    def __init__(self, czat: Callable, uczestnicy: Callable[[], dict], zaladuj_czat: Callable[[dict], bool],
                 wolny_vram: Callable[[], int | None], potrzeba_czatu: Callable[[], int] = lambda: 0,
                 wolny_ram: Callable[[], int] = lambda: 0, ram_czatu: Callable[[], int] = lambda: 0):
        """czat() - Silnik; uczestnicy() - {"grafika", "muzyka", "glos"}: serwery z zwolnij(), opcjonalnie pracuje,
        bezczynny() i na_karcie; zaladuj_czat(wraca) - jak „Załaduj”, False, gdy się nie da (model zniknął);
        potrzeba_czatu() - ile pamięci karty musi być wolne, zanim czat na nią wróci; wolny_ram(), ram_czatu() - D124."""
        self._czat, self._uczestnicy, self.zaladuj_czat = czat, uczestnicy, zaladuj_czat
        self.wolny_vram, self.potrzeba_czatu = wolny_vram, potrzeba_czatu
        self.wolny_ram, self.ram_czatu = wolny_ram, ram_czatu
        self._blokada = threading.Lock()
        self.wlasciciel: str | None = None
        # co oddać czatowi: {"model_id", "kwantyzacja", "na_procesorze" (miejsce sprzed zabrania), "jak": "cpu"|"wyladuj"}
        self.czat: dict | None = None
        self.termin: float | None = None  # kiedy właściciel oddaje kartę: koniec karencji D92 albo wyjście ze Studio
        self.blad: str | None = None  # ostatni nieudany powrót czatu (/api/silnik/status)
        self.ostatnia_decyzja: dict | None = None  # liczby, na których oparto ostatnią zmianę miejsca czatu (D124)

    def zajmij(self, kto: str, vram_b: int | None = None, ram_b: int = NARZUT_CUDA) -> None:
        """`kto` bierze kartę: bezczynni inni ją zwalniają, a czat idzie na procesor albo zostaje wyładowany."""
        uczestnicy = self._uczestnicy()
        wolny_ram, ram_czatu = (self.wolny_ram(), self.ram_czatu()) if kto == GLOS else (0, 0)  # pomiary poza blokadą
        with self._blokada:
            s, w = self._czat(), self.wlasciciel
            if w not in (None, kto) and _pracuje(uczestnicy[w]):
                raise KartaZajeta(f"{PRACA[w]}. Poczekaj, aż skończy.", w)
            if kto != GLOS and s.stan in ("generuje", "laduje"):
                raise KartaZajeta("Czekam, aż model czatu " + ("skończy odpowiedź." if s.stan == "generuje"
                                                               else "się załaduje."), "czat")
            na_karcie = s.stan == "gotowy" and bool(s.model_id) and not s.na_procesorze
            co = decyzja(kto, vram_b, ram_b, na_karcie, ram_czatu, wolny_ram)
            if co != "nic":
                self.ostatnia_decyzja = {"kto": kto, "co": co, "ram_silnika": ram_b, "ram_czatu": ram_czatu,
                                         "wolny_ram": wolny_ram}
                byl = self.czat if self.czat and self.czat["model_id"] == s.model_id else None
                self.czat = {"model_id": s.model_id,
                             "kwantyzacja": (s.ostatnie_ladowanie or {}).get("kwantyzacja", "auto"),
                             "na_procesorze": byl["na_procesorze"] if byl else s.na_procesorze, "jak": co}
            self.wlasciciel, self.termin = kto, None
        for nazwa, inny in uczestnicy.items():
            if nazwa != kto and getattr(inny, "na_karcie", True):
                inny.zwolnij()
        if co != "nic":
            print(f"Karta dla: {kto}, model czatu: {co}" + (f" (RAM: silnik {ram_b / 2**30:.1f} GB + czat {ram_czatu / 2**30:.1f}"
                  f" GB, wolne {wolny_ram / 2**30:.1f} GB, rezerwa {REZERWA_RAM_MIN / 2**30:.0f} GB)" if kto == GLOS else ""),
                  flush=True)
        if co == "wyladuj":
            s.wyladuj()
        elif co == "cpu":
            s.przenies(True)

    def oddaj(self, kto: str, po_s: float = 0) -> dict | None:
        """`kto` kończy pracę: zwalnia proces, a gdy miał kartę - czat wraca (dokładnie raz). Zwraca, co wróciło.

        po_s > 0 albo praca w toku: karta zostaje u `kto` do terminu i końca pracy (oddaje ją sprzataj)."""
        u = self._uczestnicy()[kto]
        with self._blokada:
            if self.wlasciciel == kto and (po_s or _pracuje(u)):
                self.termin = time.monotonic() + po_s
                return None
        if po_s or _pracuje(u):
            return None  # nie ma karty, a pracuje (np. muzyka na procesorze) - zwolni ją bezczynność
        u.zwolnij()
        with self._blokada:
            if self.wlasciciel != kto:
                return None
            self.wlasciciel, self.termin, wraca, self.czat = None, None, self.czat, None
        return self._przywroc(wraca)

    def _przywroc(self, wraca: dict | None) -> dict | None:
        s = self._czat()
        if wraca is None or (wraca["jak"] == "wyladuj" and s.stan not in ("brak", "blad")):
            return None  # użytkownik załadował już coś innego
        try:
            if not wraca["na_procesorze"]:
                koniec = time.monotonic() + self.CZEKANIE_S
                while not karta_wolna(self.wolny_vram(), self.potrzeba_czatu()) and time.monotonic() < koniec:
                    time.sleep(0.25)
            if wraca["jak"] == "cpu":
                s.przenies(False)
            elif not self.zaladuj_czat(wraca):
                return None  # model zniknął (odinstalowany) - zostaje bez modelu
        except Exception as e:  # noqa: BLE001 - np. Zajety: rejestr zostaje, spróbuje następna wiadomość
            with self._blokada:
                self.blad, self.czat = str(e), self.czat or wraca
            return None
        self.blad = None
        return wraca

    def czat_recznie(self, laduje: bool = False, na_procesorze: bool = False) -> None:
        """„Załaduj” (laduje) albo „Wyładuj” użytkownika: jego wybór wygrywa - czat nie wraca sam.

        Załaduj bierze kartę od bezczynnego Studio, ale nie przerywa pracy (KartaZajeta). na_procesorze: interfejs
        ładuje czat na procesor dla głosu (D56) - po czytaniu czat wróci na kartę."""
        uczestnicy = self._uczestnicy()
        with self._blokada:
            w = self.wlasciciel
            if laduje and not na_procesorze and w not in (None, GLOS):
                if _pracuje(uczestnicy[w]):
                    raise KartaZajeta(f"{PRACA[w]}. Model czatu załaduje się sam, gdy skończy.", w)
                self.wlasciciel = None
            self.czat, self.termin = None, None
            if na_procesorze and w in (None, GLOS):
                self.wlasciciel, self.czat = GLOS, {"model_id": None, "kwantyzacja": "auto", "na_procesorze": False,
                                                    "jak": "cpu"}
        if self.wlasciciel is None and w not in (None, GLOS):
            uczestnicy[w].zwolnij()

    def czat_potrzebny(self) -> None:
        """Użytkownik wysyła wiadomość: koniec karencji (D92), a czat zabrany przez arbitra wraca.

        KartaZajeta - z powodem zamiast „Najpierw załaduj model”; przeglądarka ponawia (D123)."""
        with self._blokada:
            w, wraca = self.wlasciciel, self.czat
        if wraca is None or (w == GLOS and wraca["jak"] == "cpu"):
            return  # czat działa (także na procesorze obok głosu)
        if w is not None:  # głos albo Studio bez pracy w toku oddaje kartę (czat wyładowany, np. brak RAM obok głosu)
            if _pracuje(self._uczestnicy()[w]):
                raise KartaZajeta(f"{PRACA[w]}. Model czatu wróci, gdy skończy.", w)
            self.oddaj(w)
        else:
            with self._blokada:
                wraca, self.czat = self.czat, None
            self._przywroc(wraca)
        if self._czat().stan == "laduje":
            raise KartaZajeta("Przywracam model czatu…", "czat")

    def sprzataj(self) -> None:
        """Jeden przebieg pilnowania: bezczynny serwer (5 min bez pracy) zwalnia kartę i pamięć, a właściciel
        po terminie (karencja, wyjście ze Studio) - gdy już nie pracuje."""
        uczestnicy = self._uczestnicy()
        for kto, u in uczestnicy.items():
            if hasattr(u, "bezczynny") and u.bezczynny():
                self.oddaj(kto)
        w, termin = self.wlasciciel, self.termin
        if w and termin is not None and time.monotonic() >= termin and not _pracuje(uczestnicy[w]):
            with self._blokada:
                self.termin = None
            self.oddaj(w)

    def stan(self) -> dict:
        """Dla /api/silnik/status i 503 w /v1; pracuje - właściciel w trakcie pracy (czat wróci po jej końcu)."""
        uczestnicy = self._uczestnicy()
        with self._blokada:
            w = self.wlasciciel
            powod = ZAJMUJE[w] if self.czat and self.czat["jak"] == "wyladuj" else None
            return {"wlasciciel": w, "czat": dict(self.czat) if self.czat else None, "powod": powod,
                    "pracuje": bool(w) and _pracuje(uczestnicy[w]), "blad": self.blad, "decyzja": self.ostatnia_decyzja}
