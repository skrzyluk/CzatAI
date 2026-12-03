"""Modele graficzne (etap M1, D86): rozpoznawanie rodziny po nagłówku pliku, składniki i ustawienia.

Silnik to stable-diffusion.cpp (sd-server). Rodzinę modelu rozpoznajemy po nazwach tensorów z nagłówka
pliku (safetensors albo GGUF) - tak jak robi to sd.cpp - zanim cokolwiek pobierzemy, bo od rodziny zależą
brakujące składniki (enkoder tekstu, VAE) i ustawienia (kroki, CFG, sampler). Katalog rodzin: rodziny_grafiki.json.
"""
import io
import json
import re
import struct
import threading
import time
from pathlib import Path

import modele
import plik_gguf

PLIK_RODZIN = Path(__file__).resolve().parent / "rodziny_grafiki.json"
MAKS_NAGLOWKA = 64 << 20  # nagłówek safetensors / GGUF dłuższy niż 64 MB = podejrzany


class BladGrafiki(Exception):
    """Błąd z komunikatem dla użytkownika."""


# --- nagłówek pliku ---

def tensory_safetensors(poczatek: bytes) -> dict[str, list[int]]:
    """{nazwa: kształt} z nagłówka safetensors (8 bajtów długości + JSON)."""
    if len(poczatek) < 8:
        raise BladGrafiki("plik safetensors jest uszkodzony")
    dlugosc = struct.unpack("<Q", poczatek[:8])[0]
    if dlugosc > MAKS_NAGLOWKA or len(poczatek) < 8 + dlugosc:
        raise BladGrafiki("nagłówek safetensors jest za długi albo niepełny")
    naglowek = json.loads(poczatek[8:8 + dlugosc])
    return {n: list(t.get("shape", [])) for n, t in naglowek.items() if n != "__metadata__" and isinstance(t, dict)}


def tensory_gguf(poczatek: bytes, rozmiar_pliku: int) -> dict[str, list[int]]:
    tensory: dict[str, list[int]] = {}
    plik_gguf.czytaj_z(io.BytesIO(poczatek), rozmiar_pliku, tensory)
    return tensory


def tensory_z_hf(sesja, adres: str, rozmiar_pliku: int, naglowki: dict | None = None,
                 gguf: bool | None = None) -> dict[str, list[int]]:
    """Nazwy i kształty tensorów pliku na HF bez pobierania całości (zapytania Range).

    `sesja`: requests.Session (z huggingface_hub.get_session); `adres`: hf_hub_url pliku.
    `gguf`: format, gdy adres go nie zdradza (Civitai, D93); domyślnie po rozszerzeniu w adresie.
    """
    def zakres(od: int, do: int) -> bytes:
        odp = sesja.get(adres, headers={**(naglowki or {}), "Range": f"bytes={od}-{do}"}, timeout=30)
        odp.raise_for_status()
        return odp.content

    if adres.split("?")[0].endswith(".gguf") if gguf is None else gguf:
        for ile in (4 << 20, 16 << 20, MAKS_NAGLOWKA):  # modele obrazu: zwykle kilkaset kB
            poczatek = zakres(0, min(ile, rozmiar_pliku) - 1)
            if b"tokenizer.ggml." in poczatek[:4 << 20]:
                # słownik tokenów ma tylko model językowy (np. enkoder „uncensored” do Qwen-Image) - bez czytania
                # wielu MB nagłówka; modele obrazu w GGUF nie mają tokenizera
                raise BladGrafiki("to plik GGUF modelu językowego (enkodera tekstu), a nie modelu obrazu")
            try:
                return tensory_gguf(poczatek, rozmiar_pliku)
            except (plik_gguf.BladGGUF, struct.error) as e:  # struct.error: nagłówek dłuższy niż pobrany początek
                if (isinstance(e, plik_gguf.BladGGUF) and "wychodzi poza plik" not in str(e)) or ile == MAKS_NAGLOWKA:
                    raise BladGrafiki(f"nagłówek GGUF: {e}") from e
    poczatek = zakres(0, 7)
    dlugosc = struct.unpack("<Q", poczatek[:8])[0]
    if dlugosc > MAKS_NAGLOWKA:
        raise BladGrafiki("nagłówek safetensors jest za długi")
    return tensory_safetensors(poczatek + zakres(8, 8 + dlugosc - 1))


# --- katalog rodzin ---

_katalog: dict | None = None


def katalog() -> dict:
    global _katalog
    if _katalog is None:
        _katalog = json.loads(PLIK_RODZIN.read_text(encoding="utf-8"))
    return _katalog


def _ma(tensory: dict, fragment: str) -> bool:
    return any(fragment in n for n in tensory)


def _wymiar(tensory: dict, warunek: list) -> bool:
    fragment, os_, wartosc = warunek
    for nazwa, ksztalt in tensory.items():
        if fragment in nazwa:
            return len(ksztalt) >= abs(os_) and ksztalt[os_] == wartosc
    return False


def pasuje(rodzina: dict, tensory: dict, nazwa: str) -> bool:
    nazwa = nazwa.lower()
    return (all(_ma(tensory, f) for f in rodzina.get("jest", []))
            and (not rodzina.get("jest_ktorys") or any(_ma(tensory, f) for f in rodzina["jest_ktorys"]))
            and not any(_ma(tensory, f) for f in rodzina.get("brak", []))
            and ("wymiar" not in rodzina or _wymiar(tensory, rodzina["wymiar"]))
            and ("wymiar_nie" not in rodzina or not _wymiar(tensory, rodzina["wymiar_nie"]))
            and (not rodzina.get("nazwa_zawiera") or any(s in nazwa for s in rodzina["nazwa_zawiera"])))


def rozpoznaj(tensory: dict, nazwa: str = "") -> dict | None:
    """Rodzina z katalogu (pierwsza pasująca, kolejność jak w sd.cpp) albo None."""
    return next((r for r in katalog()["rodziny"] if pasuje(r, tensory, nazwa)), None)


def ustawienia_i_skladniki(rodzina: dict, tensory: dict, nazwa: str) -> tuple[dict, list[dict]]:
    """Ustawienia generowania i brakujące składniki [{flaga, repo, plik, opis}] - z wariantami (turbo, base...)."""
    ustawienia, skladniki = dict(rodzina["ustawienia"]), list(rodzina["skladniki"])
    for w in rodzina.get("warianty", []):
        if any(s in nazwa.lower() for s in w.get("nazwa", [])) or ("jest" in w and _ma(tensory, w["jest"])):
            ustawienia.update(w.get("ustawienia", {}))
            skladniki = w.get("skladniki", skladniki)
    wynik = []
    for s in skladniki:
        s = {"id": s} if isinstance(s, str) else s
        dane = katalog()["skladniki"][s["id"]]
        if (s.get("jesli_brak") and _ma(tensory, s["jesli_brak"])) or zawiera(tensory, dane["flaga"]):
            continue  # ten składnik jest już w pliku głównym (np. checkpoint ComfyUI z enkoderami i VAE)
        wynik.append({"id": s["id"], **dane})
    return ustawienia, wynik


# składniki, które pliki „wszystko w jednym” (ComfyUI, checkpointy SD) mają w środku
W_PLIKU = {"--vae": ("first_stage_model.", "vae.decoder."), "--clip_l": ("text_encoders.clip_l.",),
           "--clip_g": ("text_encoders.clip_g.",), "--t5xxl": ("text_encoders.t5xxl.",)}


def zawiera(tensory: dict, flaga: str) -> bool:
    return any(_ma(tensory, f) for f in W_PLIKU.get(flaga, ()))


def flaga_pliku(rodzina: dict, tensory: dict) -> str:
    """`-m` dla pliku z VAE w środku (sd.cpp czyta wtedy wszystkie części), inaczej flaga rodziny."""
    return "-m" if zawiera(tensory, "--vae") else rodzina["flaga"]


# --- wybór pliku głównego w repozytorium ---

# katalogi i nazwy składników, dodatków i formatów innych silników - to nie są pliki modelu głównego
POMIJANE = re.compile(r"(^|/)(vae|text_encoders?|tokenizers?|clip|loras?|controlnets?|model_patches|embeddings|upscale\w*|"
                      r"scheduler|feature_extractor|safety_checker|image_encoder|unet|mllm|unconditional_transformer)/"
                      r"|mmproj|lora|uncond|controlnet|(^|[/_-])(vae|ae|clip_[lg]|t5xxl|text_encoder)[._-]", re.I)
CZESC = re.compile(r"-\d{5}-of-\d{5}")
MIN_ROZMIAR = 50 << 20  # mniejsze pliki to dodatki (embeddingi, LoRA)
MAKS_PROB = 4  # tyle nagłówków najwyżej czytamy, szukając rozpoznawalnego pliku w repozytorium


def kandydaci(pliki: list[tuple[str, int]]) -> list[tuple[str, int]]:
    """Pliki, które mogą być modelem głównym: .safetensors/.gguf w całości (bez części), bez składników."""
    return sorted(((n, r or 0) for n, r in pliki
                   if n.lower().endswith((".safetensors", ".gguf")) and not POMIJANE.search(n)
                   and not CZESC.search(n) and (r or 0) >= MIN_ROZMIAR), key=lambda p: p[1])


SPECJALNE = re.compile(r"edit|inpaint|depth|canny|fill|kontext|redux|layered|i2i", re.I)  # potrzebują obrazu wejściowego


def kolejnosc(kandydaci_: list[tuple[str, int]], budzet: int | None = None) -> list[str]:
    """Pliki od najlepszego domyślnego: najpierw zwykłe (tekst → obraz), potem warianty z obrazem wejściowym."""
    zwykle = [k for k in kandydaci_ if not SPECJALNE.search(k[0])] or kandydaci_
    pierwszy = domyslny_plik(zwykle, budzet)
    reszta = sorted((n for n, _ in kandydaci_ if n != pierwszy), key=lambda n: (bool(SPECJALNE.search(n)), n))
    return [pierwszy, *reszta]


def domyslny_plik(kandydaci_: list[tuple[str, int]], budzet: int | None = None) -> str:
    """GGUF w preferowanej kwantyzacji, która się mieści (jak w czacie); inaczej najmniejszy z dużych plików."""
    ggufy = [(n, r) for n, r in kandydaci_ if n.lower().endswith(".gguf")]
    if ggufy:
        for kwant in modele.PREFERENCJE_GGUF:
            pasujace = [(n, r) for n, r in ggufy if modele.kwantyzacja_gguf(n.rsplit("/", 1)[-1]) == kwant]
            if pasujace and (not budzet or min(r for _, r in pasujace) <= budzet):
                return min(pasujace, key=lambda p: p[1])[0]
        return ggufy[0][0]
    najwiekszy = max(r for _, r in kandydaci_)
    return next(n for n, r in kandydaci_ if r >= najwiekszy / 4)  # fp16/fp8 zamiast fp32, bez małych dodatków


# --- ocena i plan instalacji ---

NARZUT = 1 << 30  # bufory obliczeń sd.cpp (pomiar D86: szczyt karty 2,1-3,1 GB przy wagach w RAM)


def ocena(rozmiar: int | None, sprzet: dict) -> str:
    """sd.cpp sam trzyma część wag w RAM i doładowuje je na kartę (pomiar: FLUX 9,3 GB na karcie 4 GB - 6 s)."""
    if not rozmiar:
        return "nieznane"
    vram, ram = sprzet.get("vram") or 0, sprzet.get("ram") or 0
    if rozmiar + NARZUT <= vram:
        return "ok"
    return "czesciowo" if rozmiar + NARZUT <= vram + ram * 0.75 else "za_duzy"


_rozmiary_skladnikow: dict[tuple[str, str], int] = {}


def rozmiar_pliku(api, repo: str, plik: str, token=False) -> int:
    if (repo, plik) not in _rozmiary_skladnikow:
        info = api.get_paths_info(repo, [plik], token=token)
        if not info:
            raise BladGrafiki(f"Nie znaleziono składnika {plik} w {repo}.")
        _rozmiary_skladnikow[(repo, plik)] = info[0].size or 0
    return _rozmiary_skladnikow[(repo, plik)]


def plan(api, sesja, repo: str, sprzet: dict, plik: str | None = None, token=False, info=None) -> dict:
    """Co zainstalować i jak uruchomić model graficzny `repo`: plik główny, rodzina, składniki, ustawienia."""
    from huggingface_hub import hf_hub_url

    info = info or api.model_info(repo, files_metadata=True, token=token)
    if "mlx" in (getattr(info, "tags", None) or []):
        raise BladGrafiki("To wagi w formacie MLX (komputery Apple) - silnik grafiki ich nie uruchomi.")
    pliki = dict((s.rfilename, s.size or 0) for s in info.siblings or [])
    lista = kandydaci(list(pliki.items()))
    if not lista:
        raise BladGrafiki("To repozytorium nie ma pojedynczego pliku modelu (.safetensors albo .gguf), który "
                          "uruchomi silnik grafiki - jest np. tylko w formacie diffusers (wiele plików).")
    if plik is not None and plik not in dict(lista):
        raise BladGrafiki(f"Plik {plik} nie jest modelem, który da się uruchomić.")
    budzet = (sprzet.get("vram") or 0) + (sprzet.get("ram") or 0) // 2
    naglowki = {"authorization": f"Bearer {token}"} if token else None
    # bez wskazanego pliku: kolejne kandydaty, aż któryś da się rozpoznać (np. wariant „depth” obok zwykłego modelu)
    for plik in [plik] if plik else kolejnosc(lista, budzet)[:MAKS_PROB]:
        tensory = tensory_z_hf(sesja, hf_hub_url(repo, plik, revision=info.sha), pliki[plik], naglowki)
        nazwa = f"{repo}/{plik}"
        if (rodzina := rozpoznaj(tensory, nazwa)) is not None:
            break
    else:
        raise BladGrafiki("Nie rozpoznano rodzaju modelu - silnik grafiki go nie uruchomi albo to dodatek "
                          "(LoRA, VAE, enkoder), a nie cały model.")
    ustawienia, skladniki = ustawienia_i_skladniki(rodzina, tensory, nazwa)
    kwant = modele.kwantyzacja_gguf(plik.rsplit("/", 1)[-1])
    for z in rodzina.get("z_repozytorium", []):  # np. model bezwarunkowy Ideogram - z tego samego repozytorium
        dodatek = next((n for n in pliki if z["nazwa"] in n.lower() and n.endswith(plik.rsplit(".", 1)[-1])
                        and modele.kwantyzacja_gguf(n.rsplit("/", 1)[-1]) == kwant), None)
        if dodatek is None:
            raise BladGrafiki(f"W repozytorium brakuje pliku: {z['opis']}.")
        skladniki.append({"id": z["nazwa"], "flaga": z["flaga"], "repo": repo, "plik": dodatek, "opis": z["opis"]})
    for s in skladniki:
        s["rozmiar"] = pliki.get(s["plik"]) if s["repo"] == repo else rozmiar_pliku(api, s["repo"], s["plik"])
    calkowity = pliki[plik] + sum(s["rozmiar"] or 0 for s in skladniki)
    return {"repo": repo, "rewizja": info.sha, "plik": plik, "rozmiar": pliki[plik], "kandydaci": lista,
            "rodzina": rodzina["id"], "nazwa_rodziny": rodzina["nazwa"], "sprawdzone": bool(rodzina.get("sprawdzone")),
            "flaga": flaga_pliku(rodzina, tensory), "opcje": rodzina.get("opcje", []), "ustawienia": ustawienia,
            "skladniki": skladniki, "rozmiar_calkowity": calkowity, "dopasowanie": ocena(calkowity, sprzet)}


# --- zainstalowane modele graficzne (pliki w dane/modele/grafika, opis w metadanych/grafika) ---

def sciezka(folder: Path, repo: str, plik: str) -> Path | None:
    """Pobrany plik w pamięci podręcznej HF (najnowsza wersja, która go ma) albo None."""
    snapshoty = modele.folder_repo(folder, repo) / "snapshots"
    for s in sorted(snapshoty.glob("*"), key=lambda p: p.stat().st_mtime, reverse=True):
        if (s / plik).is_file():
            return s / plik
    return None


def zainstalowane(folder: Path, folder_opisow: Path) -> list[dict]:
    """Opisy modeli graficznych z kompletem plików (głównym i wszystkimi składnikami)."""
    wynik = []
    for p in sorted(Path(folder_opisow).glob("*.json")):
        try:
            opis = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        pliki = [(opis["repo"], opis["plik"])] + [(s["repo"], s["plik"]) for s in opis.get("skladniki", [])]
        opis["kompletny"] = all(sciezka(folder, r, f) for r, f in pliki)
        wynik.append(opis)
    return wynik


def odinstaluj(folder: Path, folder_opisow: Path, repo: str) -> int:
    """Usuwa model i składniki, których nie używa żaden inny zainstalowany model graficzny; zwraca zwolnione bajty.

    Wagi leżą we wspólnym magazynie blobs/ pamięci HF - usuwamy je tak jak modele czatu (modele.usun), inaczej
    po odinstalowaniu zostałyby na dysku.
    """
    opis = modele.wczytaj_metadane(folder_opisow, repo)
    modele.plik_metadanych(folder_opisow, repo).unlink(missing_ok=True)
    potrzebne = {r for o in zainstalowane(folder, folder_opisow) for r in [o["repo"], *(s["repo"] for s in o["skladniki"])]}
    zwolnione = 0
    for r in {repo} | {s["repo"] for s in opis.get("skladniki", [])}:
        if r not in potrzebne and modele.folder_repo(folder, r).is_dir():
            zwolnione += modele.usun(folder, None, r)
    return zwolnione


# D120: powiększanie obrazów w Studio - ESRGAN w sd-server (POST /sdcpp/v1/upscale, --hires-upscalers-dir)
POWIEKSZANIE = {"repo": "Comfy-Org/Real-ESRGAN", "plik": "RealESRGAN_x4plus.safetensors", "rozmiar": 66_857_836,
                "nazwa": "Real-ESRGAN ×4", "skala": 4, "licencja": "BSD-3-Clause"}
MAKS_POWIEKSZENIA = 8192  # limits.max_upscale_width/height w /sdcpp/v1/capabilities

POLA_PLANU_BEZ_ZAPISU = {"kandydaci", "do_pobrania", "silnik_zainstalowany", "rozmiar_silnika", "dopasowanie", "wersje"}


class Instalacja:
    """Instalacja modelu graficznego krok po kroku: silnik (przy pierwszym modelu), plik główny, składniki.

    Każdy plik pobiera istniejący MenedzerPobierania (proces, postęp, weryfikacja SHA-256, anulowanie).
    """

    def __init__(self, menedzer, instalator_silnika, folder: Path, folder_opisow: Path):
        self.menedzer, self.silnik = menedzer, instalator_silnika
        self.folder, self.folder_opisow = Path(folder), Path(folder_opisow)
        self._stan = {"trwa": False}
        self._anulowano = False

    def stan(self) -> dict:
        return dict(self._stan)

    def start(self, plan_: dict, token: str | None = None, folder_opisow: Path | None = None,
              klucz_civitai: str | None = None) -> None:
        """`folder_opisow`: inny folder na opis (LoRA, M1b) - opis to cały plan bez danych tylko do wyświetlenia.
        Plik główny z Civitai (D93) pobiera ten sam proces w trybie Civitai; składniki zawsze z HF."""
        if self._stan.get("trwa") or self.menedzer.aktywne:
            raise BladGrafiki("Trwa inna instalacja. Poczekaj albo ją anuluj.")
        kroki = []
        if not self.silnik.stan()["zainstalowany"]:
            program = getattr(self.silnik, "program", None)
            kroki.append({"rodzaj": "silnik", "opis": f"{program.nazwa.lower()} ({program.projekt})" if program else "silnik"})
        civitai = plan_["rewizja"] if plan_.get("zrodlo") == "civitai" else None
        for repo, plik, opis, wersja, wzorce in [
                (plan_["repo"], plan_["plik"], "LoRA" if plan_.get("lora") else "model", civitai, plan_.get("wzorce") or [plan_["plik"]]),
                *((s["repo"], s["plik"], s["opis"], None, [s["plik"]]) for s in plan_["skladniki"])]:
            # D96: paczka muzyki - wszystkie jej pliki; Civitai - plik dokładnie tej wersji (nazwa bywa wspólna dla wersji)
            if any(not (modele.folder_repo(self.folder, repo) / "snapshots" / wersja / f).is_file() if wersja
                   else sciezka(self.folder, repo, f) is None for f in wzorce):
                kroki.append({"rodzaj": "plik", "repo": repo, "plik": plik, "opis": opis, "civitai": wersja, "wzorce": wzorce})
        self._anulowano = False
        self._stan = {"trwa": True, "repo": plan_["repo"], "krok": 0, "krokow": len(kroki), "opis": "", "blad": None}
        threading.Thread(target=self._praca, args=(plan_, kroki, token, Path(folder_opisow or self.folder_opisow), klucz_civitai),
                         name="instalacja-grafiki", daemon=True).start()

    def anuluj(self) -> None:
        self._anulowano = True
        if self.menedzer.aktywne:
            self.menedzer.anuluj()

    def _praca(self, plan_: dict, kroki: list, token, folder_opisow: Path, klucz_civitai=None):
        try:
            for i, k in enumerate(kroki, 1):
                if self._anulowano:
                    raise BladGrafiki("Instalacja anulowana.")
                self._stan = {**self._stan, "krok": i, "opis": k["opis"]}
                if k["rodzaj"] == "silnik":
                    self.silnik.zainstaluj()
                    while (s := self.silnik.stan())["trwa"]:
                        time.sleep(0.5)
                    if s["blad"]:
                        raise BladGrafiki(s["blad"])
                    continue
                civitai = k.get("civitai")
                self.menedzer.start(k["repo"], token=klucz_civitai if civitai else token, glos={
                    "rodzaj": "grafika", "nazwa": f"{plan_.get('nazwa') or plan_['repo']}: {k['opis']} ({i}/{len(kroki)})",
                    "folder": str(self.folder), "wzorce": k.get("wzorce") or [k["plik"]]}, civitai_=bool(civitai), rewizja=civitai)
                while self.menedzer.aktywne:
                    time.sleep(0.5)
                wynik = self.menedzer.stan()
                if wynik["stan"] != "zakonczone":
                    raise BladGrafiki(wynik.get("blad") or "Instalacja anulowana.")
            opis = {k: v for k, v in plan_.items() if k not in POLA_PLANU_BEZ_ZAPISU}
            opis["zainstalowano"] = time.strftime("%Y-%m-%dT%H:%M:%S")
            modele.zapisz_metadane(folder_opisow, plan_.get("opis_id", plan_["repo"]), opis)
            self._stan = {**self._stan, "trwa": False, "zakonczono": True}
        except Exception as e:  # noqa: BLE001 - komunikat trafia do użytkownika
            self._stan = {**self._stan, "trwa": False, "blad": str(e) if isinstance(e, BladGrafiki) else f"Instalacja nie powiodła się: {e}"}
