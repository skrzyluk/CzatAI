"""ModelScope (D24, D64): drugie źródło modeli obok Hugging Face.

Po co: na HF część modeli stoi za bramką licencji (konto i token - np. Bielik v2.6/v3.0, Llama, Gemma),
a część publikują tylko na ModelScope autorzy z Chin, gdzie HF jest zablokowany od 2023 r. Lustra na
ModelScope pobiera się bez konta. Licencja autora obowiązuje tak samo jak przy pobraniu z HF.

API bez konta (sprawdzone 2026-11-02): wyszukiwanie przez PUT /api/v1/dolphin/models (punkt końcowy strony
WWW, nieopisany w dokumentacji - może się zmienić), metadane i lista plików z SHA-256 każdego pliku,
pobieranie z zakresami HTTP (wznawianie). Dane zamieniamy na obiekty o kształcie HfApi.ModelInfo, więc
wyszukiwarka, plakietki i weryfikacja plików działają tą samą drogą co dla HF.

Konta na ModelScope to nie konta autorów z HF: np. „speakleash” jest lustrem społecznościowym założonym
przez ModelScope. Dlatego wyniki nigdy nie mają plakietki „oficjalny”, a zgodność z oryginałem
sprawdzamy sumami SHA-256 plików na HF (HF podaje je także dla modeli z bramką, bez tokenu).
"""
import ast
import hashlib
import json
import math
import re
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path, PurePosixPath
from types import SimpleNamespace

ADRES = "https://www.modelscope.cn"
CZAS = 30  # s
SORTOWANIE = {"downloads": "DownloadsCount", "likes": "StarsCount", "last_modified": "GmtModified",
              "created_at": "GmtModified"}  # sortowania po dacie utworzenia API nie ma
FILTRY = {"safetensors": ("libraries", "safetensors"), "gguf": ("libraries", "gguf"), "pl": ("language", "pl")}


class BladModelScope(Exception):
    """Błąd z komunikatem dla użytkownika."""


def _zapytanie(metoda: str, sciezka: str, dane: dict | None = None) -> dict:
    zadanie = urllib.request.Request(f"{ADRES}{sciezka}", method=metoda,
                                     data=json.dumps(dane).encode() if dane is not None else None,
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(zadanie, timeout=CZAS) as odp:
        wynik = json.load(odp)
    if wynik.get("Code") != 200:
        raise BladModelScope(f"ModelScope zwrócił błąd: {wynik.get('Message') or wynik.get('Code')}")
    return wynik["Data"]


def _id(repo_id: str) -> str:
    return urllib.parse.quote(repo_id, safe="/")


def _lista(tekst) -> list[str]:
    """ModelScope podaje część list jako tekst w zapisie Pythona, np. "['BF16']"."""
    return tekst if isinstance(tekst, list) else re.findall(r"[A-Za-z0-9_]+", tekst or "")


def _czas(sekundy) -> datetime | None:
    return datetime.fromtimestamp(sekundy, timezone.utc) if sekundy and sekundy > 0 else None


def model_info(d: dict, pliki: list[dict] | None = None) -> SimpleNamespace:
    """Dane modelu z ModelScope w kształcie HfApi.ModelInfo (pliki: z repo/files, z SHA-256)."""
    formaty = d.get("ModelInfos") or {}
    st, gg = formaty.get("safetensor") or {}, formaty.get("gguf") or {}
    typy = None
    if st.get("model_size"):
        typy = SimpleNamespace(parameters={(_lista(st.get("tensor_type")) or ["BF16"])[0]: int(st["model_size"])})
    gguf = None
    if gg.get("model_size"):
        # model_size na górze bywa z pliku imatrix (np. 1,9 mln) - największa wartość z listy plików
        try:
            lista = gg.get("gguf_file_list") or []
            lista = ast.literal_eval(lista) if isinstance(lista, str) else lista
            parametry = max([int(gg["model_size"])] + [int(f.get("model_size") or 0)
                                                        for e in lista for f in e.get("file_info") or []])
        except (ValueError, SyntaxError, TypeError, AttributeError):
            parametry = int(gg["model_size"])
        gguf = {"total": parametry, "architecture": gg.get("architecture"),
                "chat_template": gg.get("chat_template")}
    jezyki = list(d.get("Language") or [])
    # tag „gguf” ModelScope nadaje też repozytoriom safetensors (MLX, FP8) - liczy się tylko ModelInfos.gguf;
    # Libraries („mlx”, „lora”, „onnx”) pozwalają rozpoznać formaty, których CzatAI nie uruchomi
    tagi = [t for t in [*(d.get("Tags") or []), *(d.get("Libraries") or [])] if t != "gguf"]
    config = {"architectures": d.get("Architectures") or [], "model_type": (d.get("ModelType") or [None])[0],
              "tokenizer_config": {"chat_template": st.get("chat_template") or gg.get("chat_template")}}
    if not gguf and any(t.startswith("F8") for t in _lista(st.get("tensor_type"))):
        config["quantization_config"] = {"quant_method": "fp8"}  # w wynikach wyszukiwania nie ma config.json
    return SimpleNamespace(
        id=f"{d['Path']}/{d['Name']}", author=d["Path"],
        tags=list(dict.fromkeys([*tagi, *jezyki, *(["gguf"] if gguf else [])])),
        card_data={"license": d.get("License"), "language": jezyki, "base_model": d.get("BaseModel") or None},
        config=config,
        safetensors=typy, gguf=gguf, gated=False,
        downloads=d.get("Downloads") or 0, likes=d.get("Stars") or 0,
        last_modified=_czas(d.get("LastUpdatedTime")), created_at=_czas(d.get("CreatedTime")),
        siblings=[SimpleNamespace(rfilename=p["Path"], size=p["Size"],
                                  lfs=SimpleNamespace(sha256=p["Sha256"], size=p["Size"]))
                  for p in pliki or [] if p.get("Type") == "blob"],
        # rewizja = odcisk listy plików i ich sum: stała nazwa folderu, zmienia się z każdą zmianą plików
        sha=hashlib.sha1(json.dumps(sorted((p["Path"], p["Sha256"]) for p in pliki or [])).encode()).hexdigest(),
    )


class ApiModelScope:
    """Zamiennik HfApi dla modele.szukaj: ta sama metoda list_models, wyniki w kształcie HF."""

    def list_models(self, search=None, limit=30, filter=None, pipeline_tag=None, sort="downloads",
                    num_parameters=None, **_):
        kryteria = [{"category": k, "predicate": "contains", "values": [w]}
                    for k, w in (FILTRY[f] for f in filter or [] if f in FILTRY)]
        if pipeline_tag:
            kryteria.append({"category": "tasks", "predicate": "contains", "values": [pipeline_tag]})
        maks = float(num_parameters.removeprefix("max:").removesuffix("B")) * 1e9 if num_parameters else None
        wyniki = []
        for strona in range(1, math.ceil(limit / 100) + 1):
            dane = _zapytanie("PUT", "/api/v1/dolphin/models", {
                "PageSize": min(100, limit), "PageNumber": strona, "SortBy": SORTOWANIE.get(sort, "DownloadsCount"),
                "Target": "", "Criterion": kryteria, "SingleCriterion": [], "Name": search or ""})["Model"]
            wyniki += [model_info(d) for d in dane["Models"]]
            if len(dane["Models"]) < 100:
                break
        if maks:  # jak num_parameters na HF: bez liczby parametrów model odpada
            wyniki = [m for m in wyniki if (m.safetensors and sum(m.safetensors.parameters.values()) <= maks)
                      or (m.gguf and m.gguf["total"] <= maks)]
        return wyniki[:limit]


def info(repo_id: str) -> SimpleNamespace:
    """Pełne dane modelu z listą plików (do szczegółów i instalacji)."""
    d = _zapytanie("GET", f"/api/v1/models/{_id(repo_id)}")
    pliki = _zapytanie("GET", f"/api/v1/models/{_id(repo_id)}/repo/files?Revision=master&Recursive=true")["Files"]
    wynik = model_info(d, pliki)
    wynik.readme = d.get("ReadMeContent") or None
    return wynik


def adres_pliku(repo_id: str, sciezka: str) -> str:
    return (f"{ADRES}/api/v1/models/{_id(repo_id)}/repo?Revision=master&"
            f"FilePath={urllib.parse.quote(sciezka, safe='/')}")


def plik_tekstowy(repo_id: str, sciezka: str, limit: int = 2_000_000) -> str | None:
    try:
        with urllib.request.urlopen(adres_pliku(repo_id, sciezka), timeout=CZAS) as odp:
            return odp.read(limit).decode("utf-8", errors="replace")
    except Exception:  # noqa: BLE001 - brak pliku albo błąd sieci
        return None


@lru_cache(maxsize=512)
def kontekst(repo_id: str) -> int | None:
    """Maks. kontekst z config.json (dla filtra „min. kontekst”, jak kontekst_z_hf)."""
    from pamiec import maks_kontekst_modelu

    try:
        return maks_kontekst_modelu(json.loads(plik_tekstowy(repo_id, "config.json") or ""))
    except (ValueError, TypeError):
        return None


def oryginal_na_hf(api_hf, m: SimpleNamespace) -> dict:
    """Czy pliki wag lustra są identyczne z oryginałem na HF (SHA-256)? Kandydaci: to samo id,
    potem repozytoria HF o tej samej nazwie. {"stan": "zgodny"|"rozny"|"brak", "repo", "gated"}."""
    wagi = {s.rfilename: s.lfs.sha256 for s in m.siblings if s.rfilename.endswith((".safetensors", ".gguf"))}
    if not wagi:
        return {"stan": "brak"}
    kandydaci = [m.id]
    try:
        kandydaci += [x.id for x in api_hf.list_models(search=m.id.split("/")[-1], limit=5, token=False)
                      if x.id != m.id]
    except Exception:  # noqa: BLE001 - bez wyszukiwania sprawdzamy samo id
        pass
    rozny = None
    for repo in kandydaci:
        try:
            hf = api_hf.model_info(repo, files_metadata=True, token=False)
        except Exception:  # noqa: BLE001 - brak repozytorium na HF
            continue
        sumy = {s.rfilename: s.lfs.sha256 for s in hf.siblings or [] if s.lfs is not None}
        wspolne = [n for n in wagi if n in sumy]
        if wspolne and all(wagi[n] == sumy[n] for n in wspolne):
            return {"stan": "zgodny", "repo": repo, "gated": bool(hf.gated)}
        if repo == m.id and wspolne:
            rozny = {"stan": "rozny", "repo": repo, "gated": bool(hf.gated)}
    return rozny or {"stan": "brak"}


NIEOBSLUGIWANY_KOD = "model wymaga własnego kodu Pythona - z ModelScope nieobsługiwany"


def oznacz_wynik(w: dict) -> dict:
    """Wynik wyszukiwania z ModelScope: źródło, bez plakietki „oficjalny”, bez modeli z własnym kodem."""
    w.update(zrodlo="modelscope", autor_ocena={**w["autor_ocena"], "oficjalny": False})
    if w["wymaga_kodu"] and not w["nieobslugiwany"]:
        w["nieobslugiwany"] = NIEOBSLUGIWANY_KOD
    return w


def szczegoly(repo_id: str, sprzet: dict, api_hf) -> dict:
    """Okno „Więcej” dla modelu z ModelScope: jak z HF, plus porównanie z oryginałem na HF."""
    import modele

    m = info(repo_id)
    meta = {**modele.metadane_z_info(m), "zrodlo": "modelscope"}
    try:
        config = json.loads(plik_tekstowy(repo_id, "config.json") or "{}")
    except ValueError:
        config = {}
    d = modele._szczegoly(repo_id, config if isinstance(config, dict) else {}, meta["typy_wag"], meta["pliki"],
                          m.readme, meta["tagi"], meta["karta"], meta, sprzet, None)
    d["oryginal_hf"] = oryginal_na_hf(api_hf, m)
    if d["wymaga_kodu"] and not d["nieobslugiwany"]:
        d["nieobslugiwany"] = NIEOBSLUGIWANY_KOD
    return d


def bezpieczna_sciezka(nazwa: str) -> PurePosixPath:
    """Nazwa pliku z API ModelScope (dane z zewnątrz) - tylko ścieżka względna wewnątrz repozytorium."""
    p = PurePosixPath(nazwa)
    if not nazwa or "\\" in nazwa or ":" in nazwa or p.is_absolute() or any(c in ("..", ".", "") for c in p.parts):
        raise BladModelScope(f"Nieprawidłowa nazwa pliku w repozytorium: {nazwa!r}")
    return p


def pobierz(repo_id: str, pliki: list[tuple[str, int]], snapshot: Path, postep) -> None:
    """Pobiera pliki do folderu snapshotu; przerwane pobranie (*.incomplete) jest wznawiane od miejsca przerwania.

    `postep(n)` dostaje liczbę nowych bajtów. Sumy SHA-256 sprawdza potem pobieranie.zweryfikuj.
    """
    snapshot = Path(snapshot)
    for nazwa, rozmiar in pliki:
        cel = snapshot / bezpieczna_sciezka(nazwa)
        if not cel.resolve().is_relative_to(snapshot.resolve()):
            raise BladModelScope(f"Nieprawidłowa nazwa pliku w repozytorium: {nazwa!r}")
        if cel.exists() and cel.stat().st_size == rozmiar:
            postep(rozmiar)
            continue
        cel.parent.mkdir(parents=True, exist_ok=True)
        czesc = cel.with_name(cel.name + ".incomplete")
        mam = czesc.stat().st_size if czesc.exists() else 0
        if mam > rozmiar:
            czesc.unlink()
            mam = 0
        postep(mam)
        zadanie = urllib.request.Request(adres_pliku(repo_id, nazwa), headers={"Range": f"bytes={mam}-"} if mam else {})
        with urllib.request.urlopen(zadanie, timeout=CZAS) as odp:
            if not odp.geturl().startswith("https://"):
                raise BladModelScope("ModelScope przekierował pobieranie na niezabezpieczony adres.")
            if mam and odp.status != 206:  # serwer zignorował zakres - od początku
                mam = 0
                postep(-czesc.stat().st_size)
            with open(czesc, "ab" if mam else "wb") as f:
                while blok := odp.read(1 << 20):
                    mam += len(blok)
                    if mam > rozmiar:
                        raise BladModelScope(f"Plik {nazwa} jest większy niż podaje ModelScope - przerwano.")
                    f.write(blok)
                    postep(len(blok))
        czesc.replace(cel)
