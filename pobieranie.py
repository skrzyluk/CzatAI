"""Instalacja modeli w osobnym procesie (P3).

Proces potomny (python -m pobieranie <repo_id> <folder>) wypisuje postęp jako linie JSON
na stdout. Proces główny czyta je w wątku (MenedzerPobierania). Anulowanie kończy proces;
ukończone pliki zostają, przerwany zaczyna się od nowa (D17).
"""
import base64
import fnmatch
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path

import modele
import modelscope
import platforma

KATALOG = Path(__file__).resolve().parent


# --- proces potomny ---

def _wypisz(typ: str, **dane):
    sys.stdout.write(json.dumps({"typ": typ, **dane}, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _komunikat_bledu(e: Exception) -> str:
    from huggingface_hub.errors import GatedRepoError, HfHubHTTPError, RepositoryNotFoundError

    if isinstance(e, GatedRepoError):
        return ("Ten model wymaga akceptacji licencji na stronie Hugging Face i tokenu dostępu. "
                "Zaakceptuj warunki na stronie modelu i dodaj token w Ustawieniach.")
    if isinstance(e, RepositoryNotFoundError):
        return "Nie znaleziono modelu na Hugging Face (mógł zostać usunięty albo jest prywatny)."
    if isinstance(e, OSError) and "space" in str(e).lower():
        return "Za mało miejsca na dysku, żeby zainstalować ten model."
    if isinstance(e, HfHubHTTPError):
        return f"Błąd Hugging Face: {e}"
    if e.__class__.__name__ in ("ConnectError", "ConnectTimeout", "ReadTimeout", "LocalEntryNotFoundError"):
        return "Brak połączenia z Hugging Face. Sprawdź internet i spróbuj ponownie."
    return f"Instalacja nie powiodła się: {e}"


def _ikona(api, repo_id: str, info) -> dict:
    """Logo twórcy modelu bazowego; jego brak nie przerywa instalacji (czat pokaże monogram)."""
    from huggingface_hub.utils import get_session

    try:
        tworca = modele.tworca_bazowy(api, repo_id, modele._karta(info.card_data))
        obraz = modele.pobierz_awatar(tworca, get_session())
    except Exception:  # noqa: BLE001
        return {"tworca": None, "obraz": None}
    return {"tworca": tworca, "obraz": base64.b64encode(obraz).decode() if obraz else None}


def _generation_config(repo: str) -> dict | None:
    """generation_config.json z HF (anonimowo), a gdy model ma tam bramkę - z lustra na ModelScope."""
    from huggingface_hub.utils import get_session

    try:
        odp = get_session().get(f"https://huggingface.co/{repo}/resolve/main/generation_config.json",
                                timeout=15, follow_redirects=True)
        if odp.status_code == 200:
            return odp.json()
    except Exception:  # noqa: BLE001
        pass
    tekst = modelscope.plik_tekstowy(repo, "generation_config.json")
    try:
        return json.loads(tekst) if tekst else None
    except ValueError:
        return None


def _zalecane(api, info, snapshot: Path, repo_id: str) -> dict:
    """D71: parametry zalecane przez autora - z generation_config.json modelu, a gdy go nie ma albo jest bez
    zaleceń (GGUF, kwantyzacje) - z modelu bazowego (łańcuch base_model jak przy ikonie twórcy)."""
    try:
        if parametry := modele._zalecane_lokalne(snapshot):
            return {"parametry": parametry, "zrodlo": repo_id}
        baza, biezacy = modele._model_bazowy(modele._karta(info.card_data)), repo_id
        for _ in range(3):
            if not baza or baza == biezacy:
                break
            if parametry := modele.zalecane_parametry(_generation_config(baza)):
                return {"parametry": parametry, "zrodlo": baza}
            biezacy, baza = baza, modele._model_bazowy(modele._karta(api.model_info(baza, token=False).card_data))
    except Exception:  # noqa: BLE001 - brak zaleceń nie przerywa instalacji
        pass
    return {"parametry": {}, "zrodlo": None}


def proces_pobierania(repo_id: str, folder: str, z_kodem: bool, wzorce: list[str] | None = None,
                      budzet_gguf: int | None = None, wybrany_gguf: str | None = None,
                      modelscope_: bool = False, obrazy: bool = False, rewizja: str | None = None) -> int:
    """Pobiera model; `wzorce` (modele głosowe) zastępują listę plików P1 i dopuszczają podfoldery repo.

    Repozytorium GGUF (D39): pobieramy jeden plik kwantyzacji dobrany do `budzet_gguf` (karta + RAM)
    albo `wybrany_gguf` z okna „Więcej” - tylko jeśli jest wśród plików, które CzatAI uruchomi.
    `modelscope_` (D64): źródłem jest ModelScope - te same filtry plików i weryfikacja (SHA-256 każdego pliku).
    `obrazy` (D76): także projektor obrazu (mmproj), jeśli repozytorium GGUF go ma.
    `rewizja`: konkretna wersja zamiast najnowszej (doinstalowanie projektora do zainstalowanego modelu).
    """
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    os.environ.pop("HF_HUB_OFFLINE", None)
    from huggingface_hub import HfApi, snapshot_download
    from tqdm.auto import tqdm

    token_uzytkownika = os.environ.pop("CZATAI_HF_TOKEN", None)
    wlasne_wzorce = wzorce is not None
    if not wlasne_wzorce:
        wzorce = modele.WZORCE + (modele.WZORCE_KODU if z_kodem else [])

    def pobierany(nazwa: str) -> bool:
        if wlasne_wzorce:
            return any(fnmatch.fnmatch(nazwa, w) for w in wzorce)
        if plik_gguf:
            return nazwa in (plik_gguf, plik_mmproj) or modele.pobierany_gguf(nazwa)
        return modele.pobierany(nazwa, z_kodem)

    try:
        if modelscope_:
            if z_kodem:
                _wypisz("blad", komunikat="Modeli z własnym kodem Pythona nie instalujemy z ModelScope.")
                return 1
            info, token = modelscope.info(repo_id), False
            if rewizja and info.sha != rewizja:
                _wypisz("blad", komunikat="Na ModelScope jest już nowsza wersja tego modelu. Zaktualizuj go w Modele → "
                                          "Zainstalowane, a projektor obrazu pobierze się razem z nią.")
                return 1
        else:
            # najpierw anonimowo; token tylko dla modeli gated (wybór użytkownika)
            info = HfApi().model_info(repo_id, files_metadata=True, securityStatus=True, token=False, revision=rewizja)
            token = token_uzytkownika if (info.gated and token_uzytkownika) else False
        nazwy = [s.rfilename for s in info.siblings or []]
        plik_gguf = plik_mmproj = None
        # format po plikach z katalogu głównego: LFM2.5-2.6B-GGUF ma GGUF w głównym i safetensors w qad/ -
        # pobrało się 10 GB z podfolderu, a modelu nie dało się uruchomić (2026-11-02)
        if not wlasne_wzorce and not any(n.endswith(".safetensors") and "/" not in n for n in nazwy):
            pliki = [(s.rfilename, s.size) for s in info.siblings or []]
            plik_gguf = modele.wybierz_plik_gguf(pliki, budzet_gguf)
            if wybrany_gguf:
                if wybrany_gguf not in {n for n, _ in modele.kandydaci_gguf(pliki).values()}:
                    _wypisz("blad", komunikat=f"W repozytorium nie ma pliku {wybrany_gguf}, który CzatAI potrafi "
                                              "uruchomić. Odśwież okno „Więcej” i wybierz kwantyzację ponownie.")
                    return 1
                plik_gguf = wybrany_gguf
            if plik_gguf is None and any(n.endswith(".gguf") for n in nazwy):
                _wypisz("blad", komunikat="W tym repozytorium nie ma pliku GGUF, który CzatAI potrafi uruchomić "
                                          "(np. tylko model podzielony na części).")
                return 1
            if plik_gguf and obrazy and (mm := modele.wybierz_mmproj(pliki)):
                plik_mmproj = mm[0]
            if plik_gguf:
                wzorce = [plik_gguf, *([plik_mmproj] if plik_mmproj else []), *modele.WZORCE_GGUF]
        # Skan HF: blokujemy, jeśli niebezpieczny jest plik, który faktycznie trafiłby na dysk.
        grozne = [p["plik"] for p in modele.skan_hf(info)["problemy"] if pobierany(p["plik"])]
        if grozne:
            _wypisz("blad", komunikat="Hugging Face oznaczył pliki tego modelu jako niebezpieczne "
                                      f"({', '.join(grozne[:5])}). Instalacja została zablokowana.")
            return 1
        # Przypinamy rewizję (commit) z chwili sprawdzenia - sumy SHA-256 dotyczą właśnie jej.
        rewizja = info.sha
        if modelscope_:
            plan_ms = [(s.rfilename, s.size) for s in info.siblings if pobierany(s.rfilename)]
            calkowite, na_dysku = sum(r for _, r in plan_ms), 0
        else:
            # wzorce HF („*.safetensors”) pasują też do podfolderów; aplikacja używa tylko katalogu głównego
            pomijane = None if wlasne_wzorce else ["*/*"]
            plan = snapshot_download(repo_id, cache_dir=folder, allow_patterns=wzorce, ignore_patterns=pomijane,
                                     token=token, revision=rewizja, dry_run=True)
            calkowite = sum(p.file_size for p in plan)
            na_dysku = sum(p.file_size for p in plan if not p.will_download)
        metadane = {**modele.metadane_z_info(info), "rewizja": rewizja}
        if modelscope_:
            metadane["zrodlo"] = "modelscope"
        if plik_gguf:
            metadane["plik_gguf"] = plik_gguf
        if plik_mmproj:
            metadane["mmproj"] = plik_mmproj
        _wypisz("start", calkowite=calkowite, na_dysku=na_dysku, metadane=metadane)

        ostatnio = [0.0]
        if modelscope_:
            snapshot = modele.folder_repo(Path(folder), repo_id) / "snapshots" / rewizja
            pobrane = [0]

            def postep(n):
                pobrane[0] += n
                if time.monotonic() - ostatnio[0] > 0.25:
                    ostatnio[0] = time.monotonic()
                    _wypisz("postep", pobrane=pobrane[0])

            modelscope.pobierz(repo_id, plan_ms, snapshot, postep)
        else:
            null = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115 - żyje do końca procesu
            bajty = {}  # pasek -> bajty; HF ma osobne paski na bajty z sieci i zapisane na dysk

            class Pasek(tqdm):
                def __init__(self, *a, **k):
                    k["file"] = null
                    k["disable"] = False  # przy disable tqdm nie liczy postępu
                    super().__init__(*a, **k)

                def update(self, n=1):
                    wynik = super().update(n)
                    if self.unit == "B":
                        bajty[id(self)] = self.n
                        teraz = time.monotonic()
                        if teraz - ostatnio[0] > 0.25:
                            ostatnio[0] = teraz
                            _wypisz("postep", pobrane=na_dysku + max(bajty.values()))
                    return wynik

            snapshot = snapshot_download(repo_id, cache_dir=folder, allow_patterns=wzorce, ignore_patterns=pomijane,
                                         token=token, revision=rewizja, tqdm_class=Pasek)
        weryfikacja = zweryfikuj(info, Path(snapshot), z_kodem, pobierany)
        if weryfikacja.get("problem"):
            # podmienionego/uszkodzonego modelu nie zostawiamy (głosy dzielą repo - usuwamy tylko ich pliki)
            if wlasne_wzorce:
                _usun_pliki(Path(snapshot), pobierany)
            else:
                modele.usun(Path(folder), None, repo_id)
            _wypisz("blad", komunikat=f"Weryfikacja plików nie powiodła się: {weryfikacja['problem']}. "
                                      "Model został usunięty. Spróbuj zainstalować go ponownie; jeśli błąd się "
                                      "powtórzy, plik na serwerze może być podmieniony.")
            return 1
        # przy pobieraniu po commicie HF nie zapisuje refs/main, z którego korzysta lista modeli
        ref = modele.folder_repo(Path(folder), repo_id) / "refs" / "main"
        ref.parent.mkdir(parents=True, exist_ok=True)
        ref.write_text(rewizja, encoding="utf-8")
        if not wlasne_wzorce:  # modele głosowe nie mają ikony
            _wypisz("zalecane", **_zalecane(HfApi(), info, Path(snapshot), repo_id))
            _wypisz("ikona", **_ikona(HfApi(), repo_id, info))
        _wypisz("koniec", weryfikacja=weryfikacja)
        return 0
    except Exception as e:  # noqa: BLE001 - każdy błąd trafia do użytkownika
        _wypisz("blad", komunikat=_komunikat_bledu(e))
        return 1


def proces_civitai(repo_id: str, folder: str, plik: str, wersja: str) -> int:
    """D93: jeden plik wersji modelu z Civitai do pamięci podręcznej (układ jak ModelScope), z weryfikacją SHA-256."""
    import civitai

    klucz = os.environ.pop("CZATAI_CIVITAI_KLUCZ", None)
    try:
        modele.sprawdz_repo_id(repo_id)
        info, adres = civitai.info_wersji(int(wersja), repo_id, plik, klucz)
        rozmiar = info.siblings[0].size
        snapshot = modele.folder_repo(Path(folder), repo_id) / "snapshots" / info.sha
        cel = snapshot / plik
        na_dysku = rozmiar if cel.exists() and cel.stat().st_size == rozmiar else 0
        _wypisz("start", calkowite=rozmiar, na_dysku=na_dysku, metadane={"zrodlo": "civitai", "rewizja": info.sha})
        pobrane, ostatnio = [0], [0.0]

        def postep(n):
            pobrane[0] += n
            if time.monotonic() - ostatnio[0] > 0.25:
                ostatnio[0] = time.monotonic()
                _wypisz("postep", pobrane=pobrane[0])

        civitai.pobierz(adres, cel, rozmiar, postep, klucz)
        weryfikacja = zweryfikuj(info, snapshot, False, lambda n: n == plik)
        if weryfikacja.get("problem"):
            cel.unlink(missing_ok=True)
            _wypisz("blad", komunikat=f"Weryfikacja pliku nie powiodła się: {weryfikacja['problem']}. Plik został usunięty. "
                                      "Spróbuj ponownie; jeśli błąd się powtórzy, plik na serwerze może być podmieniony.")
            return 1
        ref = modele.folder_repo(Path(folder), repo_id) / "refs" / "main"
        ref.parent.mkdir(parents=True, exist_ok=True)
        ref.write_text(info.sha, encoding="utf-8")
        for inna in snapshot.parent.iterdir():  # jedna wersja modelu na dysku - inaczej Studio mogłoby wziąć starszą
            if inna != snapshot:
                shutil.rmtree(inna, ignore_errors=True)
        _wypisz("koniec", weryfikacja=weryfikacja)
        return 0
    except Exception as e:  # noqa: BLE001 - każdy błąd trafia do użytkownika
        _wypisz("blad", komunikat=str(e) if isinstance(e, civitai.BladCivitai) else f"Pobieranie z Civitai nie powiodło się: {e}")
        return 1


def _usun_pliki(snapshot: Path, pobierany) -> None:
    for plik in [p for p in snapshot.rglob("*") if p.is_file() and pobierany(p.relative_to(snapshot).as_posix())]:
        cel = Path(os.path.realpath(plik))
        plik.unlink(missing_ok=True)
        if cel != plik and cel.exists():
            cel.unlink()


def zweryfikuj(info, snapshot: Path, z_kodem: bool, pobierany=None) -> dict:
    """Sprawdza SHA-256 plików LFS (wagi, duże tokenizery) z wartościami z HF, nagłówki safetensors
    i to, że ewentualne pliki .bin (model.bin CTranslate2 dla Whispera) nie są pickle."""
    import plik_gguf
    from bezpieczenstwo import nie_pickle, sha256_pliku, sprawdz_safetensors

    pobierany = pobierany or (lambda nazwa: modele.pobierany(nazwa, z_kodem))

    do_sprawdzenia = [
        (s.rfilename, s.lfs.sha256, s.lfs.size) for s in info.siblings or []
        if s.lfs is not None and getattr(s.lfs, "sha256", None) and pobierany(s.rfilename)
    ]
    calkowite = sum(rozmiar for _, _, rozmiar in do_sprawdzenia)
    sprawdzone = [0]
    ostatnio = [0.0]

    def postep(n):
        sprawdzone[0] += n
        if time.monotonic() - ostatnio[0] > 0.25:
            ostatnio[0] = time.monotonic()
            _wypisz("weryfikacja", sprawdzone=sprawdzone[0], calkowite=calkowite)

    _wypisz("weryfikacja", sprawdzone=0, calkowite=calkowite)
    for nazwa, oczekiwana, _ in do_sprawdzenia:
        sciezka = snapshot / nazwa
        if not sciezka.exists():
            return {"problem": f"brak pliku {nazwa}"}
        if sha256_pliku(sciezka, postep) != oczekiwana:
            return {"problem": f"plik {nazwa} ma inną sumę kontrolną SHA-256 niż podana przez serwis z modelem"}
    for plik in snapshot.glob("*.safetensors"):
        if problem := sprawdz_safetensors(plik):
            return {"problem": f"plik {plik.name} nie jest poprawnym plikiem safetensors ({problem})"}
    for plik in snapshot.glob("*.gguf"):  # nagłówek sprawdzony w Pythonie, zanim zobaczy go parser C++
        if problem := plik_gguf.sprawdz(plik):
            return {"problem": f"plik {plik.name} nie jest poprawnym plikiem GGUF ({problem})"}
    for plik in snapshot.rglob("*.bin"):
        if not nie_pickle(plik):
            return {"problem": f"plik {plik.name} ma format pickle, który mógłby wykonać kod"}
    return {"pliki": len(do_sprawdzenia), "bajty": calkowite, "data": datetime.now().isoformat(timespec="seconds")}


# --- proces główny ---

class Zajete(Exception):
    pass


class MenedzerPobierania:
    """Jedno pobieranie naraz; stan do pokazania w UI (strumień SSE /api/modele/postep)."""

    def __init__(self, folder_modeli: Path, folder_metadanych: Path, po_zakonczeniu=None):
        self.folder_modeli = Path(folder_modeli)
        self.folder_metadanych = Path(folder_metadanych)
        self.po_zakonczeniu = po_zakonczeniu
        self._blokada = threading.Lock()
        self._proces: subprocess.Popen | None = None
        self._anulowane = False
        self._probki: deque = deque(maxlen=20)
        self.wersja = 0
        self._stan = {"stan": "brak"}
        self._glos = None
        self._folder = self.folder_modeli

    @property
    def aktywne(self) -> str | None:
        s = self._stan
        return s.get("repo_id") if s["stan"] in ("przygotowanie", "pobiera", "weryfikacja") else None

    def stan(self) -> dict:
        return dict(self._stan)

    def _ustaw(self, **zmiany):
        self._stan = {**self._stan, **zmiany}
        self.wersja += 1

    def start(self, repo_id: str, z_kodem: bool = False, token: str | None = None,
              glos: dict | None = None, budzet_gguf: int | None = None, plik_gguf: str | None = None,
              modelscope_: bool = False, obrazy: bool = False, rewizja: str | None = None, civitai_: bool = False) -> None:
        """glos: {"rodzaj", "nazwa", "folder", "wzorce"} dla modeli głosowych (bez metadanych w dane/modele).
        `civitai_` (D93): jeden plik wersji `rewizja` z Civitai; `token` to wtedy klucz API Civitai."""
        with self._blokada:
            if self.aktywne:
                raise Zajete(f"Trwa instalacja modelu {self.aktywne}. Poczekaj albo ją anuluj.")
            self._anulowane = False
            self._probki.clear()
            self._glos = glos
            self._folder = Path(glos["folder"]) if glos else self.folder_modeli
            self._stan = {"stan": "przygotowanie", "repo_id": repo_id, "pobrane": 0, "calkowite": 0,
                          "na_dysku": 0, "predkosc": 0, "pozostalo_s": None, "blad": None,
                          "rodzaj": glos["rodzaj"] if glos else "model", "nazwa": glos["nazwa"] if glos else repo_id}
            self.wersja += 1
            env = {**os.environ, "PYTHONIOENCODING": "utf-8", "HF_HUB_DISABLE_TELEMETRY": "1"}
            env.pop("HF_HUB_OFFLINE", None)
            env["CZATAI_RODZIC_PID"] = str(os.getpid())  # proces pobierania kończy się razem z aplikacją
            if token:  # przez zmienną środowiskową, nie w linii poleceń
                env["CZATAI_CIVITAI_KLUCZ" if civitai_ else "CZATAI_HF_TOKEN"] = token
            polecenie = [sys.executable, "-m", "pobieranie", repo_id, str(self._folder)]
            if z_kodem:
                polecenie.append("--kod")
            if glos:
                polecenie += ["--wzorce", json.dumps(glos["wzorce"])]
            if budzet_gguf:
                polecenie += ["--budzet-gguf", str(int(budzet_gguf))]
            if plik_gguf:
                polecenie += ["--plik-gguf", plik_gguf]
            if modelscope_:
                polecenie.append("--modelscope")
            if civitai_:
                polecenie.append("--civitai")
            if obrazy:
                polecenie.append("--obrazy")
            if rewizja:
                polecenie += ["--rewizja", rewizja]
            self._proces = subprocess.Popen(
                polecenie, cwd=KATALOG, env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL, text=True, encoding="utf-8",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            threading.Thread(target=self._czytaj, args=(self._proces, repo_id, z_kodem),
                             name="pobieranie", daemon=True).start()

    def _czytaj(self, proces: subprocess.Popen, repo_id: str, z_kodem: bool):
        metadane = None
        ikona, zalecane = {}, {}
        zakonczone = False
        for linia in proces.stdout:
            try:
                zdarzenie = json.loads(linia)
            except json.JSONDecodeError:
                continue
            typ = zdarzenie.get("typ")
            if typ == "start":
                metadane = zdarzenie["metadane"]
                self._ustaw(stan="pobiera", calkowite=zdarzenie["calkowite"],
                            na_dysku=zdarzenie["na_dysku"], pobrane=zdarzenie["na_dysku"])
            elif typ == "postep":
                self._postep(zdarzenie["pobrane"])
            elif typ == "weryfikacja":
                self._ustaw(stan="weryfikacja", sprawdzone=zdarzenie["sprawdzone"],
                            do_sprawdzenia=zdarzenie["calkowite"], predkosc=0, pozostalo_s=None)
            elif typ == "zalecane":
                zalecane = zdarzenie
            elif typ == "ikona":
                ikona = zdarzenie
            elif typ == "koniec":
                if not self._glos:  # modele głosowe nie trafiają na listę modeli czatu
                    metadane = {**(metadane or {}), "zainstalowano": datetime.now().isoformat(timespec="seconds"),
                                "zgoda_na_kod": z_kodem, "weryfikacja": zdarzenie.get("weryfikacja"),
                                "tworca": ikona.get("tworca"), "zalecane": zalecane.get("parametry") or {},
                                "zalecane_z": zalecane.get("zrodlo")}
                    modele.zapisz_metadane(self.folder_metadanych, repo_id, metadane)
                    modele.usun_ikone(self.folder_metadanych, repo_id)  # reinstalacja: bez starego logo
                    if ikona.get("obraz"):
                        modele.zapisz_ikone(self.folder_metadanych, repo_id, base64.b64decode(ikona["obraz"]))
                self._ustaw(stan="zakonczone", pobrane=self._stan.get("calkowite", 0), pozostalo_s=0)
                zakonczone = True
            elif typ == "blad":
                self._ustaw(stan="blad", blad=zdarzenie.get("komunikat"))
                zakonczone = True
        proces.wait()
        if self._anulowane:
            self._ustaw(stan="anulowano")
        elif not zakonczone:
            self._ustaw(stan="blad", blad="Proces instalacji zakończył się nieoczekiwanie.")
        if self._stan["stan"] != "zakonczone":
            time.sleep(0.5)  # system zwalnia uchwyty plików zabitego procesu
            modele.sprzataj_niepelne(self._folder)
        if self.po_zakonczeniu:
            self.po_zakonczeniu(self.stan())

    def _postep(self, pobrane: int):
        teraz = time.monotonic()
        self._probki.append((teraz, pobrane))
        while len(self._probki) > 2 and teraz - self._probki[0][0] > 5:
            self._probki.popleft()
        predkosc = 0.0
        if len(self._probki) >= 2:
            (t0, b0), (t1, b1) = self._probki[0], self._probki[-1]
            if t1 > t0:
                predkosc = max(0.0, (b1 - b0) / (t1 - t0))
        calkowite = self._stan.get("calkowite") or 0
        pozostalo = (calkowite - pobrane) / predkosc if predkosc > 0 and calkowite else None
        self._ustaw(pobrane=min(pobrane, calkowite or pobrane), predkosc=int(predkosc),
                    pozostalo_s=int(pozostalo) if pozostalo is not None else None)

    def anuluj(self) -> None:
        proces = self._proces
        if not self.aktywne or proces is None:
            return
        self._anulowane = True
        platforma.zakoncz_drzewo(proces.pid)


def pilnuj_rodzica(pid: int, co_ile_s: float = 2.0) -> None:
    """Kończy proces pobierania, gdy aplikacja zniknie (zamknięcie okna, awaria).

    Sprawdzamy PID aplikacji przekazany w zmiennej środowiskowej, a nie os.getppid(): Python z venv
    na Windows uruchamia właściwy interpreter przez pośredni proces, który przeżyłby aplikację.
    """
    import psutil

    try:
        rodzic = psutil.Process(pid)
    except psutil.Error:
        os._exit(1)

    def petla():
        while rodzic.is_running():  # is_running porównuje też czas startu - odporne na ponowne użycie PID
            time.sleep(co_ile_s)
        os._exit(1)

    threading.Thread(target=petla, name="pilnuj-rodzica", daemon=True).start()


if __name__ == "__main__":
    if os.environ.get("CZATAI_RODZIC_PID"):
        pilnuj_rodzica(int(os.environ["CZATAI_RODZIC_PID"]))
    argumenty = sys.argv[1:]
    wzorce = json.loads(argumenty[argumenty.index("--wzorce") + 1]) if "--wzorce" in argumenty else None
    budzet = int(argumenty[argumenty.index("--budzet-gguf") + 1]) if "--budzet-gguf" in argumenty else None
    wybrany = argumenty[argumenty.index("--plik-gguf") + 1] if "--plik-gguf" in argumenty else None
    rewizja = argumenty[argumenty.index("--rewizja") + 1] if "--rewizja" in argumenty else None
    if "--civitai" in argumenty:
        sys.exit(proces_civitai(argumenty[0], argumenty[1], wzorce[0], rewizja))
    sys.exit(proces_pobierania(argumenty[0], argumenty[1], "--kod" in argumenty, wzorce, budzet, wybrany,
                               "--modelscope" in argumenty, "--obrazy" in argumenty, rewizja))
