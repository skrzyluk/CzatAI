"""Zadania cykliczne (plan 6.5a.13, D114): polecenie dla modelu o stałej porze, wynik jako nowa rozmowa.

Działa tylko przy uruchomionej aplikacji i bieżącym (załadowanym) modelu - sam niczego nie ładuje. Dzisiejsze
uruchomienie przegapione przy zamkniętej aplikacji wykonuje się raz po starcie; starszych dni nie nadrabia.
"""
import threading
import time
from datetime import datetime

GRUPA = "Zadania"  # folder na liście rozmów (6.5a.5)
SPRAWDZAJ_S = 20


def teraz_iso(teraz: datetime | None = None) -> str:
    return (teraz or datetime.now()).isoformat(timespec="seconds")


def nalezne(z: dict, ostatnio: str, teraz: datetime) -> bool:
    """Dzisiejszy termin minął, a zadania nie wykonano po nim ani nie ustawiono po nim (`od`, zmiana terminu).
    Porównanie napisów ISO: „2026-11-18T08:00” < „2026-11-18T08:00:05”."""
    if not z.get("wlaczone") or teraz.weekday() not in z["dni"]:
        return False
    termin = f"{teraz:%Y-%m-%d}T{z['godzina']}"
    return teraz_iso(teraz) >= termin > max(ostatnio, z.get("od", ""))


class Harmonogram:
    """zadania(): lista zadań; stan(): {id: {"ostatnio", "rozmowa", "blad"}} zapisany po każdym wykonaniu przez
    zapisz_stan(stan); gotowy(): czy model jest załadowany i wolny; wykonaj(zadanie) -> id rozmowy z wynikiem."""

    def __init__(self, zadania, stan, zapisz_stan, gotowy, wykonaj, teraz=datetime.now):
        self.zadania, self.stan, self.zapisz_stan = zadania, stan, zapisz_stan
        self.gotowy, self.wykonaj, self.teraz = gotowy, wykonaj, teraz
        self.kolejka: list[str] = []  # „Uruchom teraz” - przed terminami
        self.trwa: str | None = None  # nazwa wykonywanego zadania (pasek stanu)
        self.wykonano = 0  # licznik dla przeglądarki: zmiana = odśwież listę rozmów
        self._blokada = threading.Lock()

    def uruchom_teraz(self, id_: str) -> None:
        with self._blokada:
            if id_ not in self.kolejka:
                self.kolejka.append(id_)

    def czekajace(self) -> list[str]:
        """Id zadań do wykonania: najpierw kolejka, potem należne terminy."""
        teraz, stan = self.teraz(), self.stan()
        with self._blokada:
            kolejka = list(self.kolejka)
        znane = {z["id"] for z in self.zadania()}
        return [*(i for i in kolejka if i in znane),
                *(z["id"] for z in self.zadania()
                  if z["id"] not in kolejka and nalezne(z, stan.get(z["id"], {}).get("ostatnio", ""), teraz))]

    def krok(self) -> bool:
        """Wykonuje jedno czekające zadanie, gdy model jest gotowy. Zwraca True, jeśli coś wykonano."""
        czekajace = self.czekajace()
        if not czekajace or not self.gotowy():
            return False
        id_ = czekajace[0]
        z = next(z for z in self.zadania() if z["id"] == id_)
        self.trwa = z["nazwa"]
        wpis = {"ostatnio": teraz_iso(self.teraz())}  # także po błędzie: bez ponawiania w kółko co 20 s
        try:
            wpis["rozmowa"] = self.wykonaj(z)
        except Exception as e:  # noqa: BLE001 - błąd zadania nie może zatrzymać harmonogramu
            if type(e).__name__ == "Zajety":  # użytkownik zaczął pisać w tej samej chwili - spróbujemy później
                return False
            wpis["blad"] = str(e) or type(e).__name__
        finally:
            self.trwa = None
        with self._blokada:
            if id_ in self.kolejka:
                self.kolejka.remove(id_)
        self.zapisz_stan({**self.stan(), id_: wpis})
        self.wykonano += 1
        return True

    def petla(self) -> None:
        while True:
            try:
                self.krok()
            except Exception as e:  # noqa: BLE001
                print(f"Zadania cykliczne: {e}")
            time.sleep(SPRAWDZAJ_S)

    def start(self) -> None:
        threading.Thread(target=self.petla, name="zadania-cykliczne", daemon=True).start()
