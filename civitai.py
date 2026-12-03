"""Civitai (D93, decyzja D-M6): drugie źródło modeli graficznych i LoRA obok Hugging Face.

Decyzje użytkownika: Civitai jako „Źródło” w wyszukiwarce (zadanie Grafika, same modele bazowe) i w oknie
„Dodaj LoRA” w Studio; miniatury bez rozmycia (także NSFW - aplikacja niczego nie ukrywa); opcjonalny klucz API
w Ustawieniach (wysyłany tylko do civitai.com); domyślnie najnowsza wersja modelu z wyborem wersji i pliku.

API (sprawdzone 2026-11-07): wyszukiwanie i szczegóły bez klucza (`nsfw=true` - wszystkie treści), pobranie
publicznego pliku bez klucza (307 na serwer plików, który obsługuje zakresy HTTP), każdy plik z SHA-256.
Pliki pickle odrzucamy jak wszędzie w aplikacji. Rodzinę modelu i tak ustala nagłówek pliku (grafika.rozpoznaj);
tabela BAZY służy tylko filtrowi „Rodzina” i zgodności LoRA. Pliki trafiają do tej samej pamięci podręcznej co
modele z HF (układ jak ModelScope, D64): repozytorium „civitai.com/<id modelu>”, wersja = identyfikator wersji.
"""
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import grafika
import lora
import modele

ADRES = "https://civitai.com"
API = ADRES + "/api/v1"
CZAS = 30  # s
PREFIKS = "civitai.com/"
MAKS_WERSJI = 20
MAKS_STRON = 4  # „Pokaż więcej” przy wyszukiwaniu: najwyżej tyle zapytań po 100 wyników
# rodzina z katalogu grafiki -> nazwy modeli bazowych na Civitai (pole baseModel; nieznane nazwy API pomija bez błędu)
BAZY = {
    "sd1": ["SD 1.4", "SD 1.5", "SD 1.5 LCM", "SD 1.5 Hyper"],
    "sd2": ["SD 2.0", "SD 2.0 768", "SD 2.1", "SD 2.1 768"],
    "sdxl": ["SDXL 0.9", "SDXL 1.0", "SDXL 1.0 LCM", "SDXL Lightning", "SDXL Hyper", "Pony", "Illustrious", "NoobAI"],
    "flux": ["Flux.1 D", "Flux.1 S", "Flux.1 Krea"],
    "flux2": ["Flux.2 D"], "flux2_klein_4b": ["Flux.2 Klein 4B"], "flux2_klein_9b": ["Flux.2 Klein 9B"],
    "chroma": ["Chroma"], "krea2": ["Krea 2", "Krea 2 Turbo"], "anima": ["Anima"], "moss_image": ["MOSS Image"],
    "qwen_image": ["Qwen"], "qwen_image_2_1": ["Qwen 2.1"], "z_image": ["ZImageTurbo", "ZImageBase"],
    "pixart": ["PixArt a", "PixArt E"],
}
RODZINA_BAZY = {b: r for r, bazy in BAZY.items() for b in bazy}
SORTOWANIE = {"pobrania": "Most Downloaded", "polubienia": "Highest Rated", "najnowsze": "Newest", "data": "Newest"}
FORMATY = {"SafeTensor": "safetensors", "GGUF": "gguf"}
TYPY_MODELU = {"Model", "Pruned Model", "Diffusion Model", "UNet"}  # pliki modelu (bez VAE, enkoderów, danych treningu)
TYPY_LORA = ["LORA", "LoCon", "DoRA"]
NAZWA_PLIKU = re.compile(r"[^<>:\"/\\|?*\x00-\x1f]{1,200}\.(safetensors|gguf)", re.I)


class BladCivitai(grafika.BladGrafiki):
    pass


def jest(repo: str) -> bool:
    return repo.startswith(PREFIKS)


def repo_id(model_id) -> str:
    return f"{PREFIKS}{int(model_id)}"


def id_modelu(repo: str) -> int:
    nr = repo[len(PREFIKS):] if jest(repo) else ""
    if not nr.isdigit():
        raise BladCivitai(f"Nieprawidłowy identyfikator modelu Civitai: {repo!r}")
    return int(nr)


def strona(model_id) -> str:
    return f"{ADRES}/models/{int(model_id)}"


# --- zapytania (klucz API tylko w nagłówku do civitai.com, nigdy po przekierowaniu na serwer plików) ---

def _zadanie(adres: str, klucz: str | None = None, naglowki: dict | None = None) -> urllib.request.Request:
    z = urllib.request.Request(adres, headers={"User-Agent": "CzatAI", **(naglowki or {})})
    if klucz:
        z.add_unredirected_header("Authorization", f"Bearer {klucz}")  # urllib nie przenosi go na inny adres
    return z


def _blad_http(e: urllib.error.HTTPError, klucz: str | None) -> BladCivitai:
    if e.code in (401, 403):
        return BladCivitai("Klucz API Civitai nie daje dostępu do tego modelu (wczesny dostęp albo prywatny)." if klucz else
                           "Ten model wymaga zalogowania na Civitai. Dodaj klucz API w Ustawieniach → Klucz API Civitai.")
    if e.code == 404:
        return BladCivitai("Nie znaleziono modelu na Civitai (mógł zostać usunięty).")
    return BladCivitai(f"Civitai odpowiedział błędem {e.code}. Spróbuj za chwilę.")


def _json(sciezka: str, parametry: dict | None = None, klucz: str | None = None):
    adres = sciezka if sciezka.startswith(API) else API + sciezka
    if parametry:
        adres += "?" + urllib.parse.urlencode(parametry, doseq=True)
    try:
        with urllib.request.urlopen(_zadanie(adres, klucz), timeout=CZAS) as odp:
            return json.load(odp)
    except urllib.error.HTTPError as e:
        raise _blad_http(e, klucz) from None


def konto(klucz: str) -> dict:
    """Konto, do którego należy klucz API (/api/v1/me) - przycisk „Sprawdź” w Ustawieniach."""
    return _json("/me", None, klucz)


class _Odpowiedz:
    def __init__(self, tresc: bytes):
        self.content = tresc

    def raise_for_status(self):
        return None


class Sesja:
    """To, czego grafika.tensory_z_hf potrzebuje od sesji HTTP (get z nagłówkiem Range), z kluczem Civitai."""

    def __init__(self, klucz: str | None = None):
        self.klucz = klucz

    def get(self, adres: str, headers: dict | None = None, timeout: float = CZAS):
        try:
            with urllib.request.urlopen(_zadanie(adres, self.klucz, headers), timeout=timeout) as odp:
                if not odp.geturl().startswith("https://"):
                    raise BladCivitai("Civitai przekierował pobieranie na niezabezpieczony adres.")
                zakres = re.fullmatch(r"bytes=(\d+)-(\d+)", (headers or {}).get("Range", ""))
                # serwer, który zignoruje Range, odesłałby cały plik (kilka GB) - czytamy tylko zamówione bajty
                return _Odpowiedz(odp.read(int(zakres[2]) - int(zakres[1]) + 1) if zakres else odp.read())
        except urllib.error.HTTPError as e:
            raise _blad_http(e, self.klucz) from None


# --- dane modeli ---

def _rozmiar(plik: dict) -> int:
    return round(float(plik.get("sizeKB") or 0) * 1024)


def _format(plik: dict) -> str | None:
    return FORMATY.get((plik.get("metadata") or {}).get("format"))


def pliki_modelu(wersja: dict) -> list[dict]:
    """Pliki wersji, które silnik grafiki uruchomi: safetensors/GGUF, typ „model”, bezpieczna nazwa."""
    return [p for p in wersja.get("files") or [] if _format(p) and p.get("type") in TYPY_MODELU
            and NAZWA_PLIKU.fullmatch(p.get("name") or "") and _rozmiar(p) >= grafika.MIN_ROZMIAR]


def pliki_lory(wersja: dict) -> list[dict]:
    return [p for p in wersja.get("files") or [] if _format(p) == "safetensors" and p.get("type") == "Model"
            and NAZWA_PLIKU.fullmatch(p.get("name") or "") and 0 < _rozmiar(p) <= lora.MAKS_ROZMIAR]


def miniatura(wersje: list[dict], szerokosc: int = 112) -> str | None:
    """Pierwszy obraz (nie film) z najnowszej wersji, pomniejszony po stronie Civitai."""
    for w in wersje:
        for o in w.get("images") or []:
            if o.get("type", "image") == "image" and str(o.get("url", "")).startswith("https://image.civitai.com/"):
                return re.sub(r"/(original=true|width=\d+)/", f"/width={szerokosc}/", o["url"])
    return None


def licencja(m: dict) -> dict:
    """Licencja Civitai: zgody autora na użytek komercyjny (pole allowCommercialUse)."""
    komercyjna = bool(m.get("allowCommercialUse"))
    return {"id": "civitai", "nazwa": "licencja Civitai" + ("" if komercyjna else " – bez użytku komercyjnego"),
            "wolna": komercyjna}


def nazwa_rodziny(rodzina: str | None) -> str | None:
    return next((r["nazwa"] for r in grafika.katalog()["rodziny"] if r["id"] == rodzina), None) if rodzina else None


NIEOBSLUGIWANE_BAZY = re.compile(r"video|wan |ltxv|svd|kontext|mochi|cogvideo", re.I)


def ocena_bazy(baza: str) -> tuple[str | None, str | None]:
    """(rodzina, powód nieobsługiwania); „Other” - rodzinę ustali dopiero nagłówek pliku."""
    rodzina = RODZINA_BAZY.get(baza)
    if rodzina:
        return rodzina, None
    if NIEOBSLUGIWANE_BAZY.search(baza or ""):
        return None, "wideo albo model z obrazem wejściowym"
    return None, None if baza == "Other" else "rodzina nieobsługiwana przez silnik grafiki"


def _wersje(m: dict, lory: bool) -> list[dict]:
    wybor = pliki_lory if lory else pliki_modelu
    return [w for w in (m.get("modelVersions") or [])[:MAKS_WERSJI] if wybor(w)]


def _opis_wersji(w: dict, lory: bool) -> dict:
    return {"id": w["id"], "nazwa": w.get("name") or str(w["id"]), "baza": w.get("baseModel"),
            "data": (w.get("publishedAt") or w.get("createdAt") or "")[:10] or None,
            "pliki": [[p["name"], _rozmiar(p)] for p in (pliki_lory if lory else pliki_modelu)(w)]}


def wynik(m: dict, sprzet: dict, zainstalowane: set) -> dict:
    """Wiersz wyników modelu bazowego w układzie wyszukiwarki (jak zadania.wynik_grafiki)."""
    wersje = _wersje(m, False)
    w = wersje[0] if wersje else (m.get("modelVersions") or [{}])[0]
    pliki = [(p["name"], _rozmiar(p)) for p in pliki_modelu(w)] if wersje else []
    plik = grafika.kolejnosc(grafika.kandydaci(pliki) or pliki)[0] if pliki else None
    rozmiar = dict(pliki).get(plik)
    rodzina, powod = ocena_bazy(w.get("baseModel") or "")
    if not wersje:
        powod = "brak pliku safetensors/GGUF"
    fmt = plik.rsplit(".", 1)[-1].lower() if plik else None
    statystyki = m.get("stats") or {}
    repo = repo_id(m["id"])
    return {
        "id": repo, "zrodlo": "civitai", "autor": (m.get("creator") or {}).get("username") or "?", "nazwa": m.get("name") or repo,
        "zadanie": "grafika", "biblioteka": None, "parametry": None, "rozmiar": rozmiar, "format": fmt,
        "skwantowany": fmt == "gguf", "bez_cenzury": bool(m.get("nsfw")), "polski": False, "licencja": licencja(m),
        "gated": False, "pobrania": statystyki.get("downloadCount") or 0, "polubienia": statystyki.get("thumbsUpCount") or 0,
        "zaktualizowano": w.get("publishedAt") or w.get("createdAt"), "utworzono": w.get("createdAt"),
        "nieobslugiwany": powod, "autor_ocena": None, "rodzina": nazwa_rodziny(rodzina) or w.get("baseModel"),
        "sprawdzone": bool(rodzina and next((r for r in grafika.katalog()["rodziny"] if r["id"] == rodzina), {}).get("sprawdzone")),
        "dopasowanie": grafika.ocena(rozmiar, sprzet), "pamiec": rozmiar, "miniatura": miniatura([w] if wersje else []),
        "strona": strona(m["id"]), "zainstalowany": repo in zainstalowane,
        "wymaga_logowania": w.get("availability") not in (None, "Public"),
    }


def wynik_lory(m: dict, rodzina: str, zainstalowane: set) -> dict:
    w = _wersje(m, True)[0]
    statystyki = m.get("stats") or {}
    repo = repo_id(m["id"])
    return {"id": repo, "zrodlo": "civitai", "autor": (m.get("creator") or {}).get("username") or "?",
            "nazwa": m.get("name") or repo, "pobrania": statystyki.get("downloadCount") or 0,
            "polubienia": statystyki.get("thumbsUpCount") or 0, "slowa": slowa(w), "licencja": licencja(m),
            "rodzina": rodzina, "zainstalowana": repo in zainstalowane, "miniatura": miniatura([w]), "strona": strona(m["id"])}


def slowa(wersja: dict) -> str | None:
    s = ", ".join(str(x).strip() for x in (wersja.get("trainedWords") or [])[:5] if str(x).strip())
    return s[:200] or None


def _szukaj(typy: list[str], fraza: str, sort: str, bazy: list[str] | None, limit: int, klucz: str | None):
    parametry = {"types": typy, "limit": 100, "sort": SORTOWANIE.get(sort, "Most Downloaded"), "nsfw": "true"}
    if fraza:
        parametry["query"] = fraza
    if bazy:
        parametry["baseModels"] = bazy
    zebrane, dalej, adres = [], False, "/models"
    for _ in range(MAKS_STRON):
        d = _json(adres, parametry, klucz)
        zebrane += d.get("items") or []
        adres, parametry = (d.get("metadata") or {}).get("nextPage"), None
        dalej = bool(adres)
        if not adres or len(zebrane) >= limit * 2:
            break
    return zebrane, dalej


def szukaj(fraza: str = "", sort: str = "pobrania", sprzet: dict | None = None, limit: int = 30, rodzina: str | None = None,
           tylko_wolne: bool = False, pokaz_nieobslugiwane: bool = False, pokaz_gguf: bool = True,
           tylko_skwantowane: bool = False, dopasowanie_maks: str = "wszystkie", zainstalowane: set | None = None,
           klucz: str | None = None) -> dict:
    """Modele bazowe (Checkpoint) z Civitai w układzie wyszukiwarki; `rodzina`: nazwa z katalogu grafiki."""
    id_rodziny = next((r["id"] for r in grafika.katalog()["rodziny"] if r["nazwa"] == rodzina), None) if rodzina else None
    if rodzina and id_rodziny not in BAZY:
        return {"wyniki": [], "wiecej": False, "polecane": []}
    modele_, dalej = _szukaj(["Checkpoint"], " ".join(fraza.split()), sort, BAZY.get(id_rodziny), limit, klucz)
    wyniki = [wynik(m, sprzet or {}, zainstalowane or set()) for m in modele_]
    warunki = [
        (not pokaz_nieobslugiwane, lambda w: not w["nieobslugiwany"]),
        (tylko_wolne, lambda w: w["licencja"]["wolna"]),
        (not pokaz_gguf, lambda w: w["format"] != "gguf"),
        (tylko_skwantowane, lambda w: w["skwantowany"]),
        (dopasowanie_maks == "bez_za_duzych", lambda w: w["dopasowanie"] != "za_duzy"),
        (dopasowanie_maks == "vram", lambda w: w["dopasowanie"] == "ok"),
    ]
    for wlaczony, warunek in warunki:
        if wlaczony:
            wyniki = [w for w in wyniki if warunek(w)]
    return {"wyniki": wyniki[:limit], "wiecej": dalej or len(wyniki) > limit, "polecane": []}


def szukaj_lory(rodzina: str, fraza: str = "", limit: int = 30, zainstalowane: set | None = None,
                klucz: str | None = None) -> list[dict]:
    if rodzina not in BAZY:
        return []
    modele_, _ = _szukaj(TYPY_LORA, " ".join(fraza.split()), "pobrania", BAZY[rodzina], limit, klucz)
    wyniki = [wynik_lory(m, rodzina, zainstalowane or set()) for m in modele_
              if (w := _wersje(m, True)) and RODZINA_BAZY.get(w[0].get("baseModel")) == rodzina]
    return wyniki[:limit]


# --- plan instalacji ---

def model(model_id: int, klucz: str | None = None) -> dict:
    return _json(f"/models/{int(model_id)}", {"nsfw": "true"}, klucz)


def _wybierz(m: dict, lory: bool, wersja: int | None, plik: str | None, budzet: int | None):
    wersje = _wersje(m, lory)
    if not wersje:
        raise BladCivitai("Ten model nie ma pliku .safetensors" + ("" if lory else " ani .gguf") + ", który da się "
                          "uruchomić (np. tylko format pickle, który mógłby wykonać kod).")
    w = next((x for x in wersje if x["id"] == wersja), None) if wersja is not None else wersje[0]
    if w is None:
        raise BladCivitai("Tej wersji modelu nie ma już na Civitai albo nie ma pliku do uruchomienia.")
    pliki = {p["name"]: p for p in (pliki_lory if lory else pliki_modelu)(w)}
    lista = sorted(((n, _rozmiar(p)) for n, p in pliki.items()), key=lambda x: x[1])
    if plik is None:
        plik = lora.domyslny_plik(m.get("name") or "", lista) if lory else grafika.kolejnosc(grafika.kandydaci(lista) or lista, budzet)[0]
    if plik not in pliki:
        raise BladCivitai(f"Plik {plik} nie jest plikiem, który da się uruchomić, w tej wersji modelu.")
    return wersje, w, pliki[plik], lista


def _wspolne(m: dict, wersje: list, w: dict, p: dict, lista: list, lory: bool) -> dict:
    sha = str((p.get("hashes") or {}).get("SHA256") or "").lower()
    if not re.fullmatch(r"[0-9a-f]{64}", sha):
        raise BladCivitai("Civitai nie podaje sumy SHA-256 tego pliku - bez niej nie sprawdzimy, czy plik nie jest podmieniony.")
    return {"repo": repo_id(m["id"]), "rewizja": str(w["id"]), "plik": p["name"], "rozmiar": _rozmiar(p), "kandydaci": lista,
            "zrodlo": "civitai", "nazwa": m.get("name"), "wersja": w["id"], "nazwa_wersji": w.get("name"),
            "wersje": [_opis_wersji(x, lory) for x in wersje], "sha256": sha, "strona": strona(m["id"]),
            "miniatura": miniatura([w]), "licencja": licencja(m)}


def plan(api, model_id: int, sprzet: dict, wersja: int | None = None, plik: str | None = None, klucz: str | None = None) -> dict:
    """Jak grafika.plan dla modelu z Civitai: plik, rodzina z nagłówka, brakujące składniki (z HF), ustawienia."""
    m = model(model_id, klucz)
    if m.get("type") != "Checkpoint":
        raise BladCivitai("To nie jest model bazowy (checkpoint)" + (" - LoRA dodasz w Studio, w oknie „Dodaj LoRA”." if m.get("type") in TYPY_LORA else "."))
    budzet = (sprzet.get("vram") or 0) + (sprzet.get("ram") or 0) // 2
    wersje, w, p, lista = _wybierz(m, False, wersja, plik, budzet)
    fmt = _format(p)
    tensory = grafika.tensory_z_hf(Sesja(klucz), p["downloadUrl"], _rozmiar(p), gguf=fmt == "gguf")
    nazwa = f"{m.get('name')}/{p['name']}"
    rodzina = grafika.rozpoznaj(tensory, nazwa)
    if rodzina is None:
        raise BladCivitai("Nie rozpoznano rodzaju modelu - silnik grafiki go nie uruchomi albo to dodatek "
                          "(LoRA, VAE, enkoder), a nie cały model.")
    if rodzina.get("z_repozytorium"):
        raise BladCivitai(f"Model {rodzina['nazwa']} potrzebuje drugiego pliku z tego samego repozytorium - z Civitai go nie zainstalujemy.")
    ustawienia, skladniki = grafika.ustawienia_i_skladniki(rodzina, tensory, nazwa)
    for s in skladniki:
        s["rozmiar"] = grafika.rozmiar_pliku(api, s["repo"], s["plik"])
    calkowity = _rozmiar(p) + sum(s["rozmiar"] or 0 for s in skladniki)
    return {**_wspolne(m, wersje, w, p, lista, False), "rodzina": rodzina["id"], "nazwa_rodziny": rodzina["nazwa"],
            "sprawdzone": bool(rodzina.get("sprawdzone")), "flaga": grafika.flaga_pliku(rodzina, tensory),
            "opcje": rodzina.get("opcje", []), "ustawienia": ustawienia, "skladniki": skladniki,
            "rozmiar_calkowity": calkowity, "dopasowanie": grafika.ocena(calkowity, sprzet)}


def plan_lory(model_id: int, rodzina_modelu: str, wersja: int | None = None, plik: str | None = None,
              klucz: str | None = None) -> dict:
    """Jak lora.plan: LoRA zgodna z rodziną modelu (baseModel wersji) i będąca LoRA (nagłówek)."""
    m = model(model_id, klucz)
    if m.get("type") not in TYPY_LORA:
        raise BladCivitai("To nie jest LoRA" + (" - model bazowy zainstalujesz w Modele → Szukaj → Grafika." if m.get("type") == "Checkpoint" else "."))
    wersje, w, p, lista = _wybierz(m, True, wersja, plik, None)
    rodzina = RODZINA_BAZY.get(w.get("baseModel"))
    if rodzina != rodzina_modelu:
        raise BladCivitai(f"Ta LoRA jest do innego rodzaju modelu ({nazwa_rodziny(rodzina) or w.get('baseModel')}) "
                          f"niż wybrany ({nazwa_rodziny(rodzina_modelu) or rodzina_modelu}).")
    tensory = grafika.tensory_z_hf(Sesja(klucz), p["downloadUrl"], _rozmiar(p), gguf=False)
    if not any(lora.ZNACZNIKI_LORA.search(n) for n in tensory):
        raise BladCivitai("To nie jest plik LoRA (brak warstw adaptera w nagłówku) - może cały model.")
    return {**_wspolne(m, wersje, w, p, lista, True), "rodzina": rodzina, "nazwa_rodziny": nazwa_rodziny(rodzina),
            "slowa": slowa(w), "skladniki": [], "lora": True}


# --- pobieranie (w procesie pobierania, pobieranie.py) ---

def info_wersji(wersja: int, repo: str, plik: str, klucz: str | None = None) -> tuple[SimpleNamespace, str]:
    """Wersja w kształcie HfApi.ModelInfo (siblings z sha256), żeby pobieranie.zweryfikuj działało bez zmian;
    zwraca też adres pobrania pliku."""
    w = _json(f"/model-versions/{int(wersja)}", None, klucz)
    if int(w.get("modelId") or -1) != id_modelu(repo):
        raise BladCivitai("Ta wersja należy do innego modelu Civitai.")
    p = next((x for x in pliki_modelu(w) + pliki_lory(w) if x["name"] == plik), None)
    if p is None:
        raise BladCivitai(f"W tej wersji modelu nie ma pliku {plik}.")
    sha = str((p.get("hashes") or {}).get("SHA256") or "").lower()
    if not re.fullmatch(r"[0-9a-f]{64}", sha):
        raise BladCivitai("Civitai nie podaje sumy SHA-256 tego pliku.")
    plik_ = SimpleNamespace(rfilename=plik, size=_rozmiar(p), lfs=SimpleNamespace(sha256=sha, size=_rozmiar(p)))
    return SimpleNamespace(id=repo, sha=str(wersja), siblings=[plik_]), p["downloadUrl"]


def pobierz(adres: str, cel: Path, rozmiar: int, postep, klucz: str | None = None) -> None:
    """Pobiera plik ze wznawianiem (*.incomplete) - jak modelscope.pobierz; sumę SHA-256 sprawdza pobieranie.zweryfikuj."""
    cel = Path(cel)
    if cel.exists() and cel.stat().st_size == rozmiar:
        postep(rozmiar)
        return
    cel.parent.mkdir(parents=True, exist_ok=True)
    czesc = cel.with_name(cel.name + ".incomplete")
    mam = czesc.stat().st_size if czesc.exists() else 0
    if mam > rozmiar:
        czesc.unlink()
        mam = 0
    postep(mam)
    try:
        odp = urllib.request.urlopen(_zadanie(adres, klucz, {"Range": f"bytes={mam}-"} if mam else None), timeout=CZAS)
    except urllib.error.HTTPError as e:
        raise _blad_http(e, klucz) from None
    with odp:
        if not odp.geturl().startswith("https://"):
            raise BladCivitai("Civitai przekierował pobieranie na niezabezpieczony adres.")
        if mam and odp.status != 206:  # serwer zignorował zakres - od początku
            postep(-mam)
            mam = 0
        with open(czesc, "ab" if mam else "wb") as f:
            while blok := odp.read(1 << 20):
                mam += len(blok)
                if mam > rozmiar:
                    raise BladCivitai(f"Plik {cel.name} jest większy niż podaje Civitai - przerwano.")
                f.write(blok)
                postep(len(blok))
    czesc.replace(cel)
