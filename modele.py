"""Modele: wyszukiwanie na Hugging Face, szczegóły, lista zainstalowanych, odinstalowanie.

Pliki modeli leżą w strukturze pamięci podręcznej HF (models--autor--nazwa/...).
Pobieranie działa w osobnym procesie - patrz pobieranie.py.
"""
import dataclasses
import fnmatch
import json
import re
import shutil
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

import plik_gguf
from bezpieczenstwo import ocena_autora
from pamiec import (
    KONTEKST_SZACUNKU,
    NARZUT_CUDA,
    dopasowanie,
    najlepsza_ocena,
    ram_offloadu,
    maks_kontekst_modelu,
    opis_wag,
    pamiec_kontekstu,
    policz_parametry,
    szacunki_pamieci,
)

PREFIKS = "models--"

# P1: tylko pliki potrzebne do uruchomienia; nigdy .bin (pickle), .onnx. GGUF: jeden plik kwantyzacji (D39)
WZORCE = ["*.safetensors", "*.json", "tokenizer*", "merges.txt", "vocab.txt",
          "*.model", "*.tiktoken", "*.jinja", "README.md", "LICENSE*"]  # *.jinja: szablon czatu (np. Qwen3)
WZORCE_KODU = ["*.py"]  # tylko po zgodzie na własny kod modelu
WZORCE_GGUF = ["README.md", "LICENSE*"]  # + wybrany plik .gguf (wybierz_plik_gguf)
# Kolejność wyboru kwantyzacji GGUF: Q4_K_M to najlepszy kompromis jakość/szybkość dla małych kart (pomiar P0);
# większe tylko gdy mniejszych nie ma, mniejsze tylko gdy nic innego się nie mieści.
# _XL: dynamiczne kwantyzacje Unsloth („UD-Q4_K_XL”) - bez nich wybór w takim repozytorium spadał na najmniejszy plik
PREFERENCJE_GGUF = ["Q4_K_M", "Q4_K_XL", "Q4_K_S", "IQ4_XS", "IQ4_NL", "Q4_0", "Q5_K_M", "Q5_K_XL", "Q5_K_S", "Q6_K",
                    "Q6_K_XL", "Q8_0", "Q8_K_XL", "IQ3_M", "Q3_K_L", "Q3_K_XL", "Q3_K_M", "IQ3_XS", "Q3_K_S", "Q2_K", "Q2_K_XL"]
NARZUT_GGUF = int(0.6 * 1024**3)  # cache KV q8_0 dla 4096 tokenów + bufory obliczeń (pomiar P0: ~0,5-0,7 GB)
# D47: gotowe wagi skwantowane (quant_method z config.json); bitsandbytes jest w requirements.txt, reszta nie
OBSLUGIWANE_KWANTYZACJE = {"bitsandbytes"}
POWODY_KWANTYZACJI = {
    "gptq": "kwantyzacja GPTQ (biblioteka gptqmodel nie ma wersji dla Windows)",
    "awq": "kwantyzacja AWQ (biblioteka gptqmodel nie ma wersji dla Windows)",
    "nvfp4": "kwantyzacja NVFP4 (wymaga karty RTX 50xx)",
}

# D9: heurystyka „bez cenzury” - słowa w nazwie lub tagach
SLOWA_BEZ_CENZURY = ["abliterated", "uncensored", "heretic", "unfiltered"]

# D20: rodziny modeli tworzonych dla języka polskiego
RODZINY_POLSKIE = ["bielik", "pllum"]

# D8: licencje bez ograniczeń użycia
WOLNE_LICENCJE = {
    "apache-2.0", "mit", "bsd-2-clause", "bsd-3-clause", "bsd", "isc", "unlicense", "cc0-1.0",
    "cc-by-4.0", "cc-by-sa-4.0", "mpl-2.0", "bsl-1.0", "artistic-2.0", "afl-3.0", "ecl-2.0", "zlib",
    "gpl-2.0", "gpl-3.0", "lgpl-2.1", "lgpl-3.0", "agpl-3.0",  # copyleft, ale bez ograniczeń użycia
}
NAZWY_LICENCJI = {
    "apache-2.0": "Apache 2.0", "mit": "MIT", "llama3": "Llama 3", "llama3.1": "Llama 3.1",
    "llama3.2": "Llama 3.2", "llama3.3": "Llama 3.3", "llama4": "Llama 4", "gemma": "Gemma",
    "other": "inna", "cc-by-nc-4.0": "CC BY-NC 4.0", "cc-by-4.0": "CC BY 4.0", "bsd-3-clause": "BSD-3",
}

ROZSZERZENIA = ["author", "safetensors", "downloads", "likes", "lastModified", "createdAt",
                "gated", "cardData", "tags", "config", "gguf"]
# Zadania HF inne niż rozmowa: zapytania GGUF idą bez pipeline_tag (D39), więc w wynikach czatu lądowały np.
# Qwen-Image (text-to-image, enkoder tekstu z szablonem czatu) i Qwen3-ASR (sprawdzenie wyszukiwarki 2026-11-19)
INNE_ZADANIA = {"text-to-image", "image-to-image", "text-to-video", "image-to-video", "text-to-speech", "text-to-audio",
                "automatic-speech-recognition", "audio-to-audio", "feature-extraction", "sentence-similarity",
                "text-ranking", "text-encoder"}  # text-encoder: enkoder modelu obrazów (ComfyUI), nie czat
# puste modele testowe bibliotek (np. trl-internal-testing/tiny-Qwen3ForCausalLM: kilka mln parametrów, wysoko po
# pobraniach z testów CI); najmniejsze prawdziwe modele czatu mają ponad 100 mln (SmolLM2-135M, gpt2 124M)
MIN_PARAMETROW = 50_000_000
SORTOWANIE = {"pobrania": "downloads", "polubienia": "likes", "data": "last_modified", "najnowsze": "created_at"}
MAKS_WYNIKOW = 300  # „Pokaż więcej” doładowuje po 30, najwyżej do tylu

# Rodziny modeli: rozpoznawane po model_type z config.json (Bielik i PLLuM po nazwie)
RODZINY = {
    "Qwen": ("qwen",), "Llama": ("llama",), "Gemma": ("gemma",), "Mistral": ("mistral", "mixtral", "ministral"),
    "Phi": ("phi",), "DeepSeek": ("deepseek",), "Granite": ("granite",), "SmolLM": ("smollm",),
    "LFM": ("lfm",), "Falcon": ("falcon",), "Bielik": (), "PLLuM": (),
}


def jest_gguf(snapshot: Path) -> bool:
    return any(Path(snapshot).glob("*.gguf"))


def kwantyzacja_gguf(nazwa: str) -> str | None:
    """'model.Q4_K_M.gguf' -> 'Q4_K_M'."""
    m = re.search(r"(?<![A-Za-z0-9])(IQ\d_[A-Z]+|Q\d_K_(?:XL|[SML])|Q\d_K|Q\d_[01]|F16|BF16|F32)(?![A-Za-z0-9])",
                  nazwa, re.I)
    return m.group(1).upper() if m else None


def kandydaci_gguf(pliki: list) -> dict[str, tuple[str, int]]:
    """Pliki GGUF, które CzatAI potrafi uruchomić: {kwantyzacja: (nazwa, rozmiar)}.

    Pomija projektory obrazu (mmproj), pliki imatrix, małe modele pomocnicze do dekodowania spekulatywnego
    („dflash-…”, „…-draft-…”: Nemotron-3.5-Bolt w unsloth) i modele podzielone na części (jeszcze nieobsługiwane).
    """
    kandydaci = {}
    for nazwa, rozmiar in pliki:
        podstawa = nazwa.lower()
        if ("/" in nazwa or not podstawa.endswith(".gguf") or "mmproj" in podstawa or "imatrix" in podstawa
                or re.search(r"-\d{5}-of-\d{5}", podstawa) or re.search(r"(^|[-_.])(dflash|draft)([-_.]|$)", podstawa)):
            continue
        kwant = kwantyzacja_gguf(nazwa)
        if kwant and kwant not in kandydaci:
            kandydaci[kwant] = (nazwa, rozmiar or 0)
    return kandydaci


PREFERENCJE_MMPROJ = ("f16", "bf16", "q8_0", "f32")  # projektor jest mały, a niższa precyzja psuje rozpoznawanie


@lru_cache(maxsize=64)
def _projektor_slyszy(sciezka: str, rozmiar: int) -> bool:
    """D94: projektor z koderem dźwięku (np. Gemma-4); `rozmiar` w kluczu pamięci podręcznej - inny plik, nowy odczyt."""
    try:
        return plik_gguf.czytaj(Path(sciezka))["dzwiek"]
    except (plik_gguf.BladGGUF, OSError):
        return False


def wybierz_mmproj(pliki: list) -> tuple[str, int] | None:
    """D76: projektor obrazu (mmproj) z katalogu głównego repozytorium GGUF: (nazwa, rozmiar) albo None."""
    projektory = [(n, r) for n, r in pliki if "/" not in n and n.lower().endswith(".gguf") and plik_gguf.projektor_obrazu(n)]

    def kolejnosc(p):
        nazwa = p[0].lower()  # cały człon nazwy: „f16” nie może pasować do „bf16”
        return next((i for i, k in enumerate(PREFERENCJE_MMPROJ) if re.search(rf"(?<![a-z0-9]){k}(?![a-z0-9])", nazwa)),
                    len(PREFERENCJE_MMPROJ))
    return min(projektory, key=kolejnosc) if projektory else None


def wybierz_plik_gguf(pliki: list, budzet: int | None) -> str | None:
    """Plik GGUF do instalacji: preferowana kwantyzacja, która mieści się w budżecie pamięci (karta + RAM)."""
    kandydaci = kandydaci_gguf(pliki)
    if not kandydaci:
        return None
    for kwant in PREFERENCJE_GGUF:
        if kwant in kandydaci and (not budzet or kandydaci[kwant][1] + NARZUT_GGUF <= budzet):
            return kandydaci[kwant][0]
    return min(kandydaci.values(), key=lambda p: p[1])[0]  # nic się nie mieści - najmniejszy (plakietka ostrzeże)


UDZIAL_RAM_SZYBKI = 0.5  # szacunek: do połowy modelu w RAM llama.cpp działa płynnie (pomiar P0: ~20% w RAM - 11,7 tok/s)


def ocena_gguf(rozmiar: int | None, sprzet: dict) -> tuple[str, int | None]:
    """(ocena, potrzebna pamięć) dla pliku GGUF: llama.cpp sam dzieli warstwy między kartę i RAM.

    „czesciowo” - część w RAM, ale nadal płynnie (w odróżnieniu od transformers, gdzie offload to ułamek tok/s).
    """
    if not rozmiar:
        return "nieznane", None
    potrzeba = rozmiar + NARZUT_GGUF
    ocena = dopasowanie(potrzeba, sprzet, "brak")
    vram = sprzet.get("vram") or 0
    if ocena == "offload" and vram and (potrzeba - vram) / potrzeba <= UDZIAL_RAM_SZYBKI:
        ocena = "czesciowo"
    return ocena, potrzeba


class BladModeli(Exception):
    """Błąd z komunikatem dla użytkownika."""


# --- ścieżki w pamięci podręcznej HF ---

def repo_id_z_folderu(nazwa: str) -> str:
    """'models--Qwen--Qwen2.5-0.5B-Instruct' -> 'Qwen/Qwen2.5-0.5B-Instruct'."""
    return nazwa[len(PREFIKS):].replace("--", "/", 1)


WZORZEC_REPO = re.compile(r"[A-Za-z0-9_.-]{1,96}/[A-Za-z0-9_.-]{1,96}")


def sprawdz_repo_id(repo_id: str) -> str:
    """Jedyna brama nazw repozytoriów do ścieżek: bez „\\”, „..” i innych sztuczek (path traversal)."""
    if not WZORZEC_REPO.fullmatch(repo_id) or any(s in (".", "..") for s in repo_id.split("/")):
        raise BladModeli(f"Nieprawidłowa nazwa modelu: {repo_id!r}")
    return repo_id


def folder_repo(folder_modeli: Path, repo_id: str) -> Path:
    return Path(folder_modeli) / (PREFIKS + sprawdz_repo_id(repo_id).replace("/", "--"))


def sciezka_snapshotu(folder_repo_: Path) -> Path | None:
    """Folder z plikami modelu dla gałęzi main.

    Nie używamy snapshot_download: huggingface-hub 2.x w trybie offline uznaje
    snapshot pobrany z filtrem plików za niekompletny.
    """
    ref = folder_repo_ / "refs" / "main"
    if ref.is_file():
        snapshot = folder_repo_ / "snapshots" / ref.read_text(encoding="utf-8").strip()
        if snapshot.is_dir():
            return snapshot
    snapshoty = sorted((folder_repo_ / "snapshots").glob("*"), key=lambda p: p.stat().st_mtime)
    return snapshoty[-1] if snapshoty else None


def _rozmiar(snapshot: Path) -> int:
    """Rozmiar plików modelu na dysku.

    W huggingface-hub 2.x pliki snapshotu są dowiązaniami do blobs/, a te z kolei
    mogą prowadzić do wspólnego magazynu modele/blobs/ - dlatego idziemy za
    dowiązaniami i liczymy każdy plik fizyczny raz (po numerze inode).
    """
    widziane = set()
    suma = 0
    for p in snapshot.rglob("*"):
        try:
            s = p.stat()  # podąża za dowiązaniami
        except OSError:
            continue  # zerwane dowiązanie
        if not p.is_file() or (s.st_dev, s.st_ino) in widziane:
            continue
        widziane.add((s.st_dev, s.st_ino))
        suma += s.st_size
    return suma


def brakujace_pliki(snapshot: Path) -> list[str]:
    """Pliki wag wymienione w indeksie, których nie ma na dysku (przerwana instalacja)."""
    if jest_gguf(snapshot):
        return []  # jeden plik GGUF; dowiązanie w snapshots/ powstaje dopiero po pełnym pobraniu
    indeksy = list(snapshot.glob("*.safetensors.index.json"))
    if not indeksy:
        return [] if any(snapshot.glob("*.safetensors")) else ["*.safetensors"]
    try:
        mapa = json.loads(indeksy[0].read_text(encoding="utf-8")).get("weight_map", {})
    except (OSError, json.JSONDecodeError):
        return [indeksy[0].name]
    return sorted({plik for plik in mapa.values() if not (snapshot / plik).exists()})


# --- metadane zapisywane przy instalacji (D12: szczegóły działają offline) ---

def plik_metadanych(folder_metadanych: Path, repo_id: str) -> Path:
    return Path(folder_metadanych) / (sprawdz_repo_id(repo_id).replace("/", "--") + ".json")


def wczytaj_metadane(folder_metadanych: Path, repo_id: str) -> dict:
    plik = plik_metadanych(folder_metadanych, repo_id)
    try:
        return json.loads(plik.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def zapisz_metadane(folder_metadanych: Path, repo_id: str, metadane: dict) -> None:
    plik = plik_metadanych(folder_metadanych, repo_id)
    plik.parent.mkdir(parents=True, exist_ok=True)
    plik.write_text(json.dumps(metadane, ensure_ascii=False, indent=1), encoding="utf-8")


# --- ikona modelu: logo twórcy modelu bazowego, pobierane przy instalacji (potem offline) ---

ROZSZERZENIA_IKON = {".png": "image/png", ".jpg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp"}
MAKS_IKONA = 512 * 1024


def rozszerzenie_obrazu(dane: bytes) -> str | None:
    """Tylko obrazy rastrowe po sygnaturze; SVG (domyślne awatary HF, mogą zawierać skrypty) odrzucamy."""
    if dane.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if dane.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if dane.startswith((b"GIF87a", b"GIF89a")):
        return ".gif"
    if dane[:4] == b"RIFF" and dane[8:12] == b"WEBP":
        return ".webp"
    return None


def _model_bazowy(karta: dict) -> str | None:
    baza = karta.get("base_model")
    if isinstance(baza, list):
        baza = baza[0] if baza else None
    return baza if isinstance(baza, str) and WZORZEC_REPO.fullmatch(baza) else None


def tworca_bazowy(api, repo_id: str, karta: dict, glebokosc: int = 5) -> str:
    """Konto twórcy pierwotnego modelu: łańcuch base_model (kwantyzacja → dostrojenie → baza)."""
    biezacy, baza = repo_id, _model_bazowy(karta)
    for _ in range(glebokosc):
        if not baza or baza == biezacy:
            break
        biezacy = baza
        try:
            baza = _model_bazowy(_karta(api.model_info(baza, token=False).card_data))
        except Exception:  # noqa: BLE001 - usunięty/prywatny model bazowy: zostaje ostatni znany
            break
    return biezacy.split("/")[0]


def pobierz_awatar(konto: str, sesja) -> bytes | None:
    """Awatar organizacji albo użytkownika z HF (anonimowo); None, gdy brak lub nie jest obrazem rastrowym."""
    for rodzaj in ("organizations", "users"):
        odp = sesja.get(f"https://huggingface.co/api/{rodzaj}/{konto}/avatar", timeout=10)
        if odp.status_code != 200:
            continue
        adres = urlsplit(str(odp.json().get("avatarUrl") or ""))
        if adres.scheme != "https" or adres.hostname not in ("cdn-avatars.huggingface.co", "huggingface.co"):
            return None
        odp = sesja.get(adres.geturl(), timeout=15, follow_redirects=True)
        dane = odp.content
        if odp.status_code == 200 and len(dane) <= MAKS_IKONA and rozszerzenie_obrazu(dane):
            return dane
        return None
    return None


def _pliki_ikony(folder_metadanych: Path, repo_id: str) -> list[Path]:
    nazwa = sprawdz_repo_id(repo_id).replace("/", "--")
    return [Path(folder_metadanych) / f"{nazwa}.ikona{r}" for r in ROZSZERZENIA_IKON]


def plik_ikony(folder_metadanych: Path, repo_id: str) -> Path | None:
    return next((p for p in _pliki_ikony(folder_metadanych, repo_id) if p.is_file()), None)


def zapisz_ikone(folder_metadanych: Path, repo_id: str, dane: bytes) -> None:
    rozszerzenie = rozszerzenie_obrazu(dane)
    if rozszerzenie is None or len(dane) > MAKS_IKONA:
        return
    usun_ikone(folder_metadanych, repo_id)
    plik = Path(folder_metadanych) / f"{sprawdz_repo_id(repo_id).replace('/', '--')}.ikona{rozszerzenie}"
    plik.parent.mkdir(parents=True, exist_ok=True)
    plik.write_bytes(dane)


def usun_ikone(folder_metadanych: Path, repo_id: str) -> None:
    for plik in _pliki_ikony(folder_metadanych, repo_id):
        plik.unlink(missing_ok=True)


# --- oceny i plakietki ---

def ocena_licencji(licencja) -> dict:
    if isinstance(licencja, list):
        licencja = licencja[0] if licencja else None
    if not licencja:
        return {"id": None, "nazwa": "nieznana", "wolna": None}
    lic = str(licencja).lower()
    return {"id": lic, "nazwa": NAZWY_LICENCJI.get(lic, lic), "wolna": lic in WOLNE_LICENCJE}


def bez_cenzury(repo_id: str, tagi: list[str] | None) -> bool:
    tekst = (repo_id + " " + " ".join(tagi or [])).lower()
    return any(slowo in tekst for slowo in SLOWA_BEZ_CENZURY)


def polski(repo_id: str, tagi: list[str] | None, jezyki=None) -> bool:
    """D20: model deklaruje polski (tag/karta) albo jest z polskiej rodziny (Bielik, PLLuM).

    Wiele modeli wielojęzycznych (Qwen, Gemma) pisze po polsku, ale tego nie deklaruje.
    """
    if isinstance(jezyki, str):
        jezyki = [jezyki]
    if "pl" in (tagi or []) or "pl" in [str(j).lower() for j in (jezyki or [])]:
        return True
    return any(rodzina in repo_id.lower() for rodzina in RODZINY_POLSKIE)


def rodzina(repo_id: str, config: dict | None) -> str | None:
    """Rodzina modelu: Bielik/PLLuM po nazwie, pozostałe po model_type, w ostateczności po nazwie."""
    nazwa = repo_id.lower()
    for polska in ("Bielik", "PLLuM"):
        if polska.lower() in nazwa:
            return polska
    typ = str((config or {}).get("model_type") or "").lower()
    for nazwa_rodziny, prefiksy in RODZINY.items():
        if typ and any(typ.startswith(p) for p in prefiksy):
            return nazwa_rodziny
    for nazwa_rodziny, prefiksy in RODZINY.items():
        if any(p in nazwa.split("/")[-1] for p in prefiksy):
            return nazwa_rodziny
    return None


def czatowy(repo_id: str, tagi: list[str] | None, config: dict | None) -> bool:
    """Model do rozmowy (instruct/chat), a nie bazowy, który tylko dopisuje ciąg dalszy tekstu.

    Najpierw nazwa: oficjalny Qwen3-4B-Base ma szablon czatu i tag „conversational”, więc same
    metadane nie wystarczą. Potem szablon czatu w tokenizer_config i tag HF.
    """
    nazwa = repo_id.split("/")[-1].lower()
    if re.search(r"(^|[-_.])base($|[-_.])", nazwa):
        return False
    if re.search(r"instruct|chat|(^|[-_.])it($|[-_.])|assistant", nazwa):
        return True
    szablon = ((config or {}).get("tokenizer_config") or {}).get("chat_template")
    return bool(szablon) or "conversational" in (tagi or [])


def nieobslugiwany(tagi: list[str] | None, config: dict | None, ma_safetensors: bool) -> str | None:
    """Powód, dla którego silnik CzatAI nie uruchomi modelu, albo None."""
    tagi = set(tagi or [])
    if "peft" in tagi or "lora" in tagi or "peft" in (config or {}):
        return "adapter LoRA (to nie samodzielny model)"
    if "gguf" in tagi:
        return None  # D39: silnik llama.cpp
    if "mlx" in tagi:
        return "format MLX (komputery Apple)"
    if "onnx" in tagi and not ma_safetensors:
        return "format ONNX"
    metoda = ((config or {}).get("quantization_config") or {}).get("quant_method")
    if metoda and metoda not in OBSLUGIWANE_KWANTYZACJE:
        return POWODY_KWANTYZACJI.get(metoda, f"kwantyzacja {metoda} (CzatAI jej nie obsługuje)")
    if not ma_safetensors:
        return "brak plików safetensors"
    return None


def wymaga_kodu(config: dict | None, tagi: list[str] | None) -> bool:
    return bool((config or {}).get("auto_map")) or "custom_code" in (tagi or [])


def pochodzenie(tagi: list[str] | None, base_model=None) -> list[dict]:
    """Model bazowy i rodzaj pochodnej z tagów HF (base_model:finetune:X itp.)."""
    relacje = {"finetune": "dostrojenie", "quantized": "kwantyzacja", "merge": "połączenie",
               "adapter": "adapter"}
    wynik = {}
    for tag in tagi or []:
        czesci = tag.split(":")
        if czesci[0] != "base_model" or len(czesci) < 2:
            continue
        if len(czesci) >= 3 and czesci[1] in relacje:
            wynik[":".join(czesci[2:])] = relacje[czesci[1]]
        else:
            wynik.setdefault(":".join(czesci[1:]), "pochodna")
    for repo in ([base_model] if isinstance(base_model, str) else base_model or []):
        wynik.setdefault(repo, "pochodna")
    return [{"repo": r, "relacja": rel} for r, rel in wynik.items()]


def _data(wartosc) -> str | None:
    if wartosc is None:
        return None
    if isinstance(wartosc, datetime):
        return wartosc.isoformat()
    return str(wartosc)


def _karta(card_data) -> dict:
    if card_data is None:
        return {}
    return card_data.to_dict() if hasattr(card_data, "to_dict") else dict(card_data)


# D71: parametry próbkowania, które autor modelu zaleca w generation_config.json, w granicach suwaków aplikacji
GRANICE_ZALECEN = {"temperature": (0.0, 2.0, float), "top_p": (0.01, 1.0, float), "top_k": (0, 1000, int),
                   "repetition_penalty": (1.0, 2.0, float)}


def zalecane_parametry(cfg) -> dict:
    """{temperature, top_p, top_k, repetition_penalty} zalecane przez autora; {} gdy ich nie podał (np. Bielik)."""
    if not isinstance(cfg, dict) or cfg.get("do_sample") is False:
        return {}
    return {k: typ(cfg[k]) for k, (od, do, typ) in GRANICE_ZALECEN.items()
            if isinstance(cfg.get(k), (int, float)) and not isinstance(cfg[k], bool) and od <= cfg[k] <= do}


def parametry_z_nazwy(repo_id: str) -> int | None:
    """„Qwen3.8-27B-…” -> 27 mld; MoE „30B-A3B” -> 30 mld (całość); None, gdy nazwa nie podaje rozmiaru."""
    m = re.search(r"(?<![A-Za-z0-9.])(\d+(?:\.\d+)?)[Bb](?![A-Za-z0-9])", repo_id.split("/")[-1])
    return int(float(m[1]) * 1e9) if m else None


def parametry_gguf(repo_id: str, gguf: dict) -> int | None:
    """Liczba parametrów modelu GGUF. HF opisuje tylko jeden plik repozytorium - czasem pomocniczy (np. głowicę
    MTP 1,9 B w repozytorium modelu 27B), więc rozmiar z nazwy repozytorium jest dolną granicą."""
    return max(gguf.get("total") or 0, parametry_z_nazwy(repo_id) or 0) or None


def wynik_wyszukiwania(m, sprzet: dict) -> dict:
    """Karta modelu z wyników HF: plakietki i ocena dopasowania do sprzętu."""
    tagi = list(m.tags or [])
    karta = _karta(m.card_data)
    config = m.config or {}
    typy = dict(m.safetensors.parameters) if m.safetensors else {}
    wagi = opis_wag(typy) if typy else None
    gguf = getattr(m, "gguf", None) if not typy else None
    if gguf:
        # GGUF: parametry i szablon z metadanych HF; rozmiar szacujemy dla Q4_K_M (~4,85 bita na wagę)
        config = {"model_type": gguf.get("architecture"),
                  "tokenizer_config": {"chat_template": gguf.get("chat_template")}}
        if parametry := parametry_gguf(m.id, gguf):
            wagi = {"parametry": parametry, "rozmiar": int(parametry * 0.61), "skwantowany": True}
    powod = nieobslugiwany(tagi, config, bool(typy))

    potrzeba, ocena = None, "nieznane"
    if gguf and wagi:
        ocena, potrzeba = ocena_gguf(wagi["rozmiar"], sprzet)
    elif wagi:
        if wagi["skwantowany"]:  # wagi już skwantowane - ładowane tak, jak są
            szac = {"jak w pliku": wagi["rozmiar"] + NARZUT_CUDA}
        else:
            szac = szacunki_pamieci(wagi["parametry"], config or None)
        _, ocena, potrzeba = najlepsza_ocena(szac, sprzet)
    return {
        "id": m.id,
        "autor": m.author or m.id.split("/")[0],
        "nazwa": m.id.split("/")[-1],
        "parametry": wagi["parametry"] if wagi else None,
        "rozmiar": wagi["rozmiar"] if wagi else None,
        "skwantowany": bool(wagi and wagi["skwantowany"]),
        "licencja": ocena_licencji(karta.get("license")),
        "gated": bool(m.gated),
        "pobrania": m.downloads or 0,
        "polubienia": m.likes or 0,
        "zaktualizowano": _data(m.last_modified),
        "utworzono": _data(getattr(m, "created_at", None)),
        "bez_cenzury": bez_cenzury(m.id, tagi),
        "polski": polski(m.id, tagi, karta.get("language")),
        "safetensors": powod is None,
        "format": "gguf" if gguf or "gguf" in tagi else "safetensors",
        "nieobslugiwany": powod,
        "czatowy": czatowy(m.id, tagi, config),
        "rodzina": rodzina(m.id, config),
        "autor_ocena": ocena_autora(m.author or m.id.split("/")[0]),
        "wymaga_kodu": wymaga_kodu(config, tagi),
        "dopasowanie": ocena,
        "pamiec": potrzeba,
    }


# --- wyszukiwanie ---

KONCOWKI_CZATU = ("-instruct", "-chat", "-it")


def _z_koncowka(repo_id: str, koncowka: str) -> str:
    """„a/foo” -> „a/foo-instruct”; repozytoria GGUF: „a/foo-gguf” -> „a/foo-instruct-gguf”."""
    rdzen, gguf = (repo_id[:-5], repo_id[-5:]) if repo_id.lower().endswith("-gguf") else (repo_id, "")
    return f"{rdzen}{koncowka}{gguf}"


def ma_wersje_czatu(api, repo_id: str) -> bool:
    """Okno „Więcej” (D115): model bazowy rozpoznany po wersji -Instruct/-Chat/-it u tego samego autora na HF."""
    if re.search(r"instruct|chat|-it", repo_id.lower()):  # sam jest wersją do rozmowy - bez zapytań do HF
        return False
    for k in KONCOWKI_CZATU:
        try:
            if api.repo_exists(_z_koncowka(repo_id, k), token=False):  # HF przyjmuje nazwy bez względu na wielkość liter
                return True
        except Exception:  # noqa: BLE001 - bez sieci okno pokazuje ocenę z samego modelu
            return False
    return False


def _fraza(*czesci) -> str | None:
    tekst = " ".join(c for c in czesci if c).strip()
    return tekst or None


def config_z_hf(repo_id: str, folder_kart: Path, token=False) -> dict | None:
    """config.json z HF (lista wyników zawiera tylko architekturę); pliki trafiają do pamięci podręcznej."""
    from huggingface_hub import hf_hub_download

    try:
        sciezka = hf_hub_download(repo_id, "config.json", cache_dir=folder_kart, token=token)
        return json.loads(Path(sciezka).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 - brak configu, model gated, błąd sieci: nieznany
        return None


def kontekst_z_hf(repo_id: str, folder_kart: Path, token=False) -> int | None:
    """Maks. kontekst z config.json na HF (lista wyników go nie zawiera)."""
    config = config_z_hf(repo_id, folder_kart, token)
    return maks_kontekst_modelu(config) if config else None


def _bez_rozmiarow_warstw(m) -> bool:
    """Wagi safetensors, ale config z listy HF nie ma wymiarów (cache KV i osadzeń nie da się policzyć)."""
    cfg = (m.config or {}).get("text_config") or m.config or {}
    return bool(m.safetensors and not cfg.get("hidden_size") and not getattr(m, "gguf", None))


def szukaj(api, fraza: str = "", sort: str = "pobrania", max_parametrow: float | None = 8,
           tylko_bez_cenzury: bool = True, tylko_wolne: bool = False, pokaz_gated: bool = False,
           pokaz_bez_safetensors: bool = False, sprzet: dict | None = None, limit: int = 30,
           token=False, tylko_polski: bool = False, ukryj_bazowe: bool = True,
           dopasowanie_maks: str = "wszystkie", rodzina_modelu: str | None = None,
           min_kontekst: int | None = None, kontekst_modelu=None, pokaz_gguf: bool = True,
           tylko_skwantowane: bool = False, config_modelu=None) -> dict:
    """Wyszukuje modele text-generation; zwraca {"wyniki": [...], "wiecej": czy są kolejne}.

    `api` to HfApi, a `kontekst_modelu(repo_id)` dostarcza maks. kontekst (oba podawane
    z zewnątrz, żeby dało się testować bez sieci). `config_modelu(repo_id)` dostarcza config.json modeli,
    których lista nie opisuje (ocena „za duży na ten komputer” musi być taka sama jak w oknie „Więcej”).
    """
    fraza = " ".join(fraza.split())
    limit = max(1, min(limit, MAKS_WYNIKOW))
    na_zapytanie = min(1000, limit * 2)
    opcje = {
        "pipeline_tag": "text-generation",
        "sort": SORTOWANIE.get(sort, "downloads"),
        "expand": ROZSZERZENIA,
        "token": token,
    }
    if max_parametrow:
        opcje["num_parameters"] = f"max:{max_parametrow:g}B"
    if not pokaz_gated:
        opcje["gated"] = False
    filtr = [] if pokaz_bez_safetensors else ["safetensors"]
    slowo_rodziny = rodzina_modelu.lower() if rodzina_modelu else None

    # D9: HF łączy słowa zapytania warunkiem „wszystkie”, więc dla filtra
    # „bez cenzury” robimy osobne zapytanie dla każdego słowa i łączymy wyniki.
    slowa = SLOWA_BEZ_CENZURY if tylko_bez_cenzury else [None]
    bazowe = [_fraza(fraza, slowo_rodziny, s) for s in slowa]
    filtry = [filtr] + ([["gguf"]] if pokaz_gguf and filtr else [])  # D39: także modele GGUF (osobne zapytania)
    zapytania = [(q, f) for f in filtry for q in bazowe]
    if tylko_polski:
        # D20: polskie modele mają mało pobrań i nie trafiają do ogólnych wyników,
        # więc pytamy wprost o tag języka „pl” oraz o rodziny Bielik i PLLuM.
        zapytania = [(q, f + ["pl"]) for f in filtry for q in bazowe]
        for polska in RODZINY_POLSKIE:
            if slowo_rodziny in (None, polska):
                zapytania += [(_fraza(fraza, polska, s), f) for f in filtry for s in slowa]

    def zapytaj(zapytanie):
        tekst, filtry = zapytanie
        o = dict(opcje)
        if "gguf" in filtry:
            # repozytoria GGUF często nie mają znacznika text-generation; modele bez szablonu czatu
            # (np. embeddingi) i tak odpadają na filtrze „ukryj bazowe”
            o.pop("pipeline_tag")
        return list(api.list_models(search=tekst, limit=na_zapytanie, filter=filtry or None, **o))

    zebrane = {}
    pelna_strona = False  # HF ma więcej wyników, niż pobraliśmy
    with ThreadPoolExecutor(max_workers=12) as pula:
        for wynik in pula.map(zapytaj, zapytania):
            pelna_strona |= len(wynik) >= na_zapytanie
            for m in wynik:
                if not INNE_ZADANIA & set(m.tags or []):
                    zebrane.setdefault(m.id, m)

    if config_modelu:
        # Lista HF nie zawiera wymiarów warstw, więc bez config.json ocena pomija cache KV i osadzenia
        # (PLLuM-4B: lista „mieści się”, okno „Więcej” „za duży”). Pliki są w pamięci podręcznej na dysku.
        niepelne = [m for m in zebrane.values() if _bez_rozmiarow_warstw(m)]
        with ThreadPoolExecutor(max_workers=12) as pula:
            for m, config in zip(niepelne, pula.map(lambda m: config_modelu(m.id), niepelne)):
                if config:
                    m.config = {**m.config, **config}
    wyniki = [wynik_wyszukiwania(m, sprzet or {}) for m in zebrane.values()]
    # Qwen/Qwen2.5-0.5B: bazowy, choć ma szablon czatu i tag „conversational” jak wersja Instruct - wydaje go dopiero
    # rodzeństwo z dokładnie tą nazwą i końcówką (Qwen3-4B obok Qwen3-4B-Instruct-2507 to model czatu, zostaje)
    nazwy = {i.lower() for i in zebrane}
    for w in wyniki:
        if w["czatowy"] and any(_z_koncowka(w["id"].lower(), k) in nazwy for k in KONCOWKI_CZATU):
            w["czatowy"] = False
    warunki = [
        (tylko_bez_cenzury, lambda w: w["bez_cenzury"]),
        (tylko_wolne, lambda w: w["licencja"]["wolna"]),
        (tylko_polski, lambda w: w["polski"]),
        (not pokaz_bez_safetensors, lambda w: w["safetensors"]),
        (not pokaz_gguf, lambda w: w["format"] != "gguf"),
        (tylko_skwantowane, lambda w: w["skwantowany"] or w["format"] == "gguf"),  # GGUF i gotowe wagi 4/8-bit (bnb, AWQ, GPTQ...)
        (ukryj_bazowe, lambda w: w["czatowy"]),
        (bool(rodzina_modelu), lambda w: w["rodzina"] == rodzina_modelu),
        (dopasowanie_maks == "bez_za_duzych", lambda w: w["dopasowanie"] != "za_duzy"),
        (dopasowanie_maks == "vram", lambda w: w["dopasowanie"] in ("ok", "czesciowo")),  # „działające płynnie”
        # HF filtruje rozmiar po metadanych jednego pliku GGUF - poprawiona liczba parametrów może być większa
        (bool(max_parametrow), lambda w: not w["parametry"] or w["parametry"] <= max_parametrow * 1e9),
        (True, lambda w: not w["parametry"] or w["parametry"] >= MIN_PARAMETROW),
    ]
    for wlaczony, warunek in warunki:
        if wlaczony:
            wyniki = [w for w in wyniki if warunek(w)]

    klucz = {"pobrania": "pobrania", "polubienia": "polubienia", "najnowsze": "utworzono"}.get(sort, "zaktualizowano")
    wyniki.sort(key=lambda w: w[klucz] or (0 if klucz in ("pobrania", "polubienia") else ""), reverse=True)

    if min_kontekst and kontekst_modelu:
        # Kontekstu nie ma w wynikach listy: sprawdzamy config.json kandydatów (równolegle, z pamięcią podręczną).
        kandydaci = wyniki[:min(200, limit * 2)]
        with ThreadPoolExecutor(max_workers=8) as pula:
            for w, kontekst in zip(kandydaci, pula.map(lambda w: kontekst_modelu(w["id"]), kandydaci)):
                w["kontekst"] = kontekst
        pelna_strona |= len(wyniki) > len(kandydaci)
        wyniki = [w for w in kandydaci if (w["kontekst"] or 0) >= min_kontekst]

    return {"wyniki": wyniki[:limit], "wiecej": pelna_strona or len(wyniki) > limit}


# --- szczegóły (okno „Więcej”, D12) ---

def bez_naglowka_yaml(tekst: str) -> str:
    """Usuwa nagłówek YAML (--- ... ---) z karty modelu."""
    return re.sub(r"\A---\s*\n.*?\n---\s*\n", "", tekst, count=1, flags=re.S).strip()


def licencja_z_readme(tekst: str) -> str | None:
    dopasowanie_ = re.search(r"\A---\s*\n.*?^license:\s*([^\s#]+)", tekst, flags=re.S | re.M)
    return dopasowanie_.group(1).strip("\"'") if dopasowanie_ else None


def pobierany_gguf(nazwa: str) -> bool:
    """Pliki dodatkowe repozytorium GGUF (poza samym plikiem modelu)."""
    return "/" not in nazwa and any(fnmatch.fnmatch(nazwa, w) for w in WZORCE_GGUF)


def pobierany(nazwa: str, z_kodem: bool = False) -> bool:
    wzorce = WZORCE + (WZORCE_KODU if z_kodem else [])
    podstawa = nazwa.split("/")[-1]
    return any(fnmatch.fnmatch(podstawa, w) for w in wzorce) and "/" not in nazwa


def _szczegoly(repo_id, config, typy, pliki, readme, tagi, karta, meta, sprzet, zainstalowany):
    tagi = tagi or []
    if typy and not any(n.endswith(".safetensors") and "/" not in n for n, _ in pliki):
        typy = {}  # wagi tylko w podfolderze (np. qad/ w repozytorium GGUF) - aplikacja ich nie pobierze
    gguf = meta.get("gguf") if not typy else None
    plik_gguf = meta.get("plik_gguf") or (wybierz_plik_gguf(pliki, (sprzet.get("vram") or 0) + (sprzet.get("ram") or 0))
                                          if gguf else None)
    if gguf and not config:
        config = {"model_type": gguf.get("architecture"), "max_position_embeddings": gguf.get("context_length"),
                  "tokenizer_config": {"chat_template": gguf.get("chat_template")}}
    wagi = opis_wag(typy) if typy else None
    if wagi is None and zainstalowany is not None:
        n = policz_parametry(zainstalowany)
        wagi = {"parametry": n, "rozmiar": n * 2, "skwantowany": False} if n else None
    cfg = config.get("text_config") or config
    pamiec = []
    if plik_gguf:
        rozmiar = dict((n, r) for n, r in pliki).get(plik_gguf)
        ocena, potrzeba = ocena_gguf(rozmiar, sprzet)
        if gguf and (parametry := parametry_gguf(repo_id, gguf)):
            wagi = {"parametry": parametry, "rozmiar": rozmiar or 0, "skwantowany": True}
        if potrzeba:
            pamiec.append({"tryb": kwantyzacja_gguf(plik_gguf) or "GGUF", "potrzeba": potrzeba,
                           "ram": max(0, potrzeba - (sprzet.get("vram") or 0)), "ocena": ocena})
    elif wagi:
        kv = pamiec_kontekstu(config, KONTEKST_SZACUNKU) if config else 0
        if wagi["skwantowany"]:
            szac = {"jak w pliku": wagi["rozmiar"] + kv + NARZUT_CUDA}
        else:
            szac = szacunki_pamieci(wagi["parametry"], config or None)
        vram = sprzet.get("vram") or 0  # budżet z profilu sprzętu (już bez rezerwy systemu)
        for tryb, potrzeba in szac.items():
            pamiec.append({
                "tryb": tryb,
                "potrzeba": potrzeba,
                "ram": ram_offloadu(potrzeba, vram, tryb),  # None = ten tryb nie pozwala przenieść części do RAM
                "ocena": dopasowanie(potrzeba, sprzet, tryb),
            })
    licencja = ocena_licencji(karta.get("license") or licencja_z_readme(readme or ""))
    z_kodem = wymaga_kodu(config, tagi)
    mmproj = wybierz_mmproj(pliki) if plik_gguf else None
    if zainstalowany is not None and meta.get("mmproj"):  # zainstalowany projektor, nawet gdy w repo jest inny
        mmproj = (meta["mmproj"], dict((n, r) for n, r in pliki).get(meta["mmproj"]))
    return {
        "id": repo_id,
        "autor": meta.get("autor") or repo_id.split("/")[0],
        "nazwa": repo_id.split("/")[-1],
        "zainstalowany": zainstalowany is not None,
        "techniczne": {
            "parametry": wagi["parametry"] if wagi else None,
            "skwantowany": bool(wagi and wagi["skwantowany"]),
            "typy_wag": sorted(typy) if typy else [],
            "format": "gguf" if plik_gguf else "safetensors",
            "plik_gguf": plik_gguf,
            "architektura": (config.get("architectures") or [None])[0],
            "typ_modelu": config.get("model_type"),
            "kontekst": maks_kontekst_modelu(config) if config else None,
            "warstwy": cfg.get("num_hidden_layers"),
            "licencja": licencja,
            "utworzono": meta.get("utworzono"),
            "zaktualizowano": meta.get("zaktualizowano"),
            "pobrania": meta.get("pobrania"),
            "polubienia": meta.get("polubienia"),
            "jezyki": karta.get("language") or [],
            "tagi": [t for t in tagi if ":" not in t][:30],
        },
        "bez_cenzury": bez_cenzury(repo_id, tagi),
        "polski": polski(repo_id, tagi, karta.get("language")),
        "czatowy": czatowy(repo_id, tagi, config),
        "rodzina": rodzina(repo_id, config),
        "nieobslugiwany": None if zainstalowany is not None else nieobslugiwany(
            tagi, config, any(n.endswith(".safetensors") for n, _ in pliki)),
        "bezpieczenstwo": {
            # konta na ModelScope to nie konta autorów z HF (np. „speakleash” to lustro) - nigdy „oficjalny”
            "autor": {**ocena_autora(meta.get("autor") or repo_id.split("/")[0]),
                      **({"oficjalny": False} if meta.get("zrodlo") == "modelscope" else {})},
            "skan": meta.get("skan") or {"wykonany": False, "problemy": []},
            "weryfikacja": meta.get("weryfikacja"),  # tylko dla zainstalowanych (SHA-256 po instalacji)
        },
        "gated": bool(meta.get("gated")),
        "wymaga_kodu": z_kodem,
        "pamiec": pamiec,
        # do wyboru w oknie „Więcej” przed instalacją (6.2.2); plik_gguf powyżej = wybór automatyczny
        "kwantyzacje": [{"plik": n, "kwantyzacja": k, "rozmiar": r, "ocena": ocena_gguf(r, sprzet)[0]}
                        for k, (n, r) in sorted(kandydaci_gguf(pliki).items(), key=lambda x: x[1][1])]
                       if gguf and zainstalowany is None else [],
        "kontekst_szacunku": KONTEKST_SZACUNKU,
        # D76: projektor obrazu - pole „Obsługa obrazów” przed instalacją, „Dodaj obsługę obrazów” po niej
        "obrazy": {"plik": mmproj[0], "rozmiar": mmproj[1],
                   "zainstalowany": zainstalowany is not None and (Path(zainstalowany) / mmproj[0]).exists()}
                  if mmproj else None,
        "opis": bez_naglowka_yaml(readme)[:200_000] if readme else None,
        "pochodzenie": pochodzenie(tagi, karta.get("base_model")),
        "pliki": [{"nazwa": n, "rozmiar": r, "pobierany": (n == plik_gguf or pobierany_gguf(n)) if plik_gguf
                   else pobierany(n, z_kodem)} for n, r in pliki],
        "zrodlo": meta.get("zrodlo") or "hf",
        "link": (f"https://www.modelscope.cn/models/{repo_id}" if meta.get("zrodlo") == "modelscope"
                 else f"https://huggingface.co/{repo_id}"),
    }


def skan_hf(info) -> dict:
    """Wynik skanu bezpieczeństwa Hugging Face (malware, pickle, sekrety) z model_info(securityStatus=True)."""
    status = getattr(info, "security_repo_status", None)
    if not isinstance(status, dict):
        return {"wykonany": False, "problemy": []}
    problemy = []
    for p in status.get("filesWithIssues") or []:
        if isinstance(p, dict):
            sciezka = p.get("path") or p.get("rfilename") or p.get("file") or "?"
            poziom = p.get("level") or p.get("severity") or ""
            problemy.append({"plik": sciezka, "poziom": str(poziom), "pobierany": pobierany(sciezka)})
        else:
            problemy.append({"plik": str(p), "poziom": "", "pobierany": pobierany(str(p))})
    return {"wykonany": bool(status.get("scansDone")), "problemy": problemy}


def metadane_z_info(info) -> dict:
    """Dane z HfApi.model_info zapisywane przy instalacji (szczegóły działają potem offline)."""
    return {
        "skan": skan_hf(info),
        "id": info.id,
        "autor": info.author,
        "tagi": list(info.tags or []),
        "karta": _karta(info.card_data),
        "typy_wag": dict(info.safetensors.parameters) if info.safetensors else {},
        "gguf": getattr(info, "gguf", None),
        "pliki": [[s.rfilename, s.size] for s in (info.siblings or [])],
        "gated": bool(info.gated),
        "pobrania": info.downloads,
        "polubienia": info.likes,
        "utworzono": _data(info.created_at),
        "zaktualizowano": _data(info.last_modified),
    }


def szczegoly_hf(api, repo_id: str, folder_kart: Path, sprzet: dict, token_gated: str | None = None) -> dict:
    """Szczegóły modelu z Hugging Face (wymaga internetu).

    Zapytania są anonimowe; `token_gated` trafia do HF tylko po to, by przy modelu gated
    pobrać jego config.json i README (zgodnie z wyborem użytkownika).
    """
    from huggingface_hub import hf_hub_download
    from huggingface_hub.errors import EntryNotFoundError, GatedRepoError

    info = api.model_info(repo_id, files_metadata=True, securityStatus=True, token=False)
    token = token_gated if (info.gated and token_gated) else False
    meta = metadane_z_info(info)
    config, readme = {}, None
    for nazwa in ("config.json", "README.md"):
        try:
            sciezka = hf_hub_download(repo_id, nazwa, cache_dir=folder_kart, token=token)
            tekst = Path(sciezka).read_text(encoding="utf-8", errors="replace")
        except (EntryNotFoundError, GatedRepoError):
            # model gated: pliki dostępne dopiero po akceptacji licencji i z tokenem;
            # okno pokaże to, co publiczne (metadane z model_info)
            continue
        if nazwa == "config.json":
            config = json.loads(tekst)
        else:
            readme = tekst
    wynik = _szczegoly(repo_id, config, meta["typy_wag"], meta["pliki"], readme, meta["tagi"],
                       meta["karta"], meta, sprzet, None)
    if wynik["czatowy"] and ma_wersje_czatu(api, repo_id):  # jak lista wyników (D115)
        wynik["czatowy"] = False
    return wynik


def szczegoly_lokalne(folder_modeli: Path, folder_metadanych: Path, repo_id: str, sprzet: dict) -> dict:
    """Szczegóły zainstalowanego modelu (offline: metadane z instalacji + pliki na dysku)."""
    snapshot = znajdz(folder_modeli, repo_id, tylko_kompletne=False)
    if snapshot is None:
        raise BladModeli(f"Model {repo_id} nie jest zainstalowany.")
    meta = wczytaj_metadane(folder_metadanych, repo_id)

    def czytaj(nazwa):
        try:
            return (snapshot / nazwa).read_text(encoding="utf-8", errors="replace")
        except OSError:
            return None

    config = json.loads(czytaj("config.json") or "{}")
    pliki = meta.get("pliki") or [
        [p.name, p.stat().st_size] for p in sorted(snapshot.iterdir()) if p.is_file()
    ]
    return _szczegoly(repo_id, config, meta.get("typy_wag") or {}, pliki, czytaj("README.md"),
                      meta.get("tagi") or [], meta.get("karta") or {}, meta, sprzet, snapshot)


def kod_hf(api, repo_id: str, folder_kart: Path, token=False) -> dict:
    """Analiza plików .py modelu z HF - przed zgodą na jego uruchomienie."""
    from huggingface_hub import hf_hub_download

    from bezpieczenstwo import podsumuj_kod

    info = api.model_info(repo_id, token=token)
    pliki = {}
    for s in info.siblings or []:
        if s.rfilename.endswith(".py") and "/" not in s.rfilename:
            sciezka = hf_hub_download(repo_id, s.rfilename, cache_dir=folder_kart, token=token)
            pliki[s.rfilename] = Path(sciezka).read_text(encoding="utf-8", errors="replace")
    return podsumuj_kod(pliki)


def kod_lokalny(folder_modeli: Path, repo_id: str) -> dict:
    """Analiza plików .py zainstalowanego modelu."""
    from bezpieczenstwo import podsumuj_kod

    snapshot = znajdz(folder_modeli, repo_id, tylko_kompletne=False)
    if snapshot is None:
        raise BladModeli(f"Model {repo_id} nie jest zainstalowany.")
    return podsumuj_kod({p.name: p.read_text(encoding="utf-8", errors="replace") for p in snapshot.glob("*.py")})


# --- zainstalowane modele ---

def _zalecane_lokalne(snapshot: Path) -> dict:
    try:
        return zalecane_parametry(json.loads((snapshot / "generation_config.json").read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return {}


def lista_lokalnych(folder_modeli: Path, folder_metadanych: Path | None = None,
                    pomin: set[str] | None = None) -> list[dict]:
    """Zainstalowane modele (z config.json i wagami safetensors), z flagą kompletności."""
    folder_modeli = Path(folder_modeli)
    if not folder_modeli.is_dir():
        return []
    wynik = []
    for folder in sorted(folder_modeli.glob(PREFIKS + "*")):
        repo_id = repo_id_z_folderu(folder.name)
        if pomin and repo_id in pomin:
            continue
        snapshot = sciezka_snapshotu(folder)
        if snapshot is None or not ((snapshot / "config.json").is_file() or jest_gguf(snapshot)):
            continue
        brakuje = brakujace_pliki(snapshot)
        if brakuje == ["*.safetensors"]:
            continue  # brak jakichkolwiek wag safetensors - nie nasz model
        meta = wczytaj_metadane(folder_metadanych, repo_id) if folder_metadanych else {}
        readme = ""
        if not meta.get("karta", {}).get("license") and (snapshot / "README.md").is_file():
            readme = (snapshot / "README.md").read_text(encoding="utf-8", errors="replace")[:4000]
        try:
            config = json.loads((snapshot / "config.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            config = {}
        typy = meta.get("typy_wag") or {}
        gguf = jest_gguf(snapshot)
        if gguf:
            parametry = (meta.get("gguf") or {}).get("total")
        else:
            parametry = opis_wag(typy)["parametry"] if typy else (policz_parametry(snapshot) if not brakuje else None)
        zainstalowano = meta.get("zainstalowano") or datetime.fromtimestamp(snapshot.stat().st_mtime).isoformat()
        projektor = next((p for p in snapshot.glob("*.gguf") if plik_gguf.projektor_obrazu(p.name)), None) if gguf else None
        obrazy = projektor is not None
        wynik.append({
            "id": repo_id,
            "sciezka": str(snapshot),
            "rozmiar": _rozmiar(snapshot),
            "parametry": parametry,
            "format": "gguf" if gguf else "safetensors",
            "kwantyzacja_pliku": kwantyzacja_gguf(next(p for p in snapshot.glob("*.gguf")
                                                       if not plik_gguf.projektor_obrazu(p.name)).name) if gguf else None,
            "licencja": ocena_licencji(meta.get("karta", {}).get("license") or licencja_z_readme(readme)),
            "bez_cenzury": bez_cenzury(repo_id, meta.get("tagi")),
            "polski": polski(repo_id, meta.get("tagi"), meta.get("karta", {}).get("language")),
            "wymaga_kodu": wymaga_kodu(config, meta.get("tagi")),
            "zgoda_na_kod": bool(meta.get("zgoda_na_kod")),
            "zweryfikowano": (meta.get("weryfikacja") or {}).get("data"),  # SHA-256 sprawdzone przy instalacji
            "zainstalowano": zainstalowano,
            "kompletny": not brakuje,
            "obrazy": obrazy,  # D76: zainstalowany projektor obrazu
            "dzwiek": bool(projektor and _projektor_slyszy(str(projektor), projektor.stat().st_size)),  # D94
            # D71: z instalacji; modele safetensors sprzed D71 - z ich generation_config.json
            "zalecane": meta.get("zalecane") or _zalecane_lokalne(snapshot),
            "zalecane_z": meta.get("zalecane_z") or repo_id,
            "brakuje": brakuje,
        })
    return wynik


def znajdz(folder_modeli: Path, repo_id: str, tylko_kompletne: bool = True) -> Path | None:
    """Ścieżka do plików zainstalowanego modelu albo None."""
    snapshot = sciezka_snapshotu(folder_repo(folder_modeli, repo_id))
    if snapshot is None or not ((snapshot / "config.json").is_file() or jest_gguf(snapshot)):
        return None
    if tylko_kompletne and brakujace_pliki(snapshot):
        return None
    return snapshot


def zajete_miejsce(folder_modeli: Path) -> int:
    """Miejsce zajęte przez wszystkie modele (z deduplikacją wspólnego magazynu)."""
    from huggingface_hub import scan_cache_dir

    if not Path(folder_modeli).is_dir():
        return 0
    try:
        return scan_cache_dir(folder_modeli).size_on_disk
    except Exception:  # noqa: BLE001 - uszkodzony folder nie może blokować listy
        return sum(m["rozmiar"] for m in lista_lokalnych(folder_modeli))


def usun(folder_modeli: Path, folder_metadanych: Path | None, repo_id: str) -> int:
    """Odinstalowuje model (D11); zwraca liczbę zwolnionych bajtów."""
    from huggingface_hub import scan_cache_dir

    folder = folder_repo(folder_modeli, repo_id)
    if not folder.is_dir():
        raise BladModeli(f"Model {repo_id} nie jest zainstalowany.")
    zwolnione = 0
    try:
        cache = scan_cache_dir(folder_modeli)
        repozytoria = frozenset(r for r in cache.repos if r.repo_id == repo_id and r.repo_type == "model")
        # delete_revisions szuka commitów we WSZYSTKICH repozytoriach - kopia modelu z tą samą
        # historią zostałaby usunięta razem z nim. Dlatego liczymy strategię tylko dla tego repo.
        # Wspólny magazyn blobs/ jest bezpieczny: plik znika dopiero, gdy nikt się do niego nie odwołuje.
        cache = dataclasses.replace(cache, repos=repozytoria)
        rewizje = [r.commit_hash for repo in repozytoria for r in repo.revisions]
        if rewizje:
            strategia = cache.delete_revisions(*rewizje)
            zwolnione = strategia.expected_freed_size
            strategia.execute()
    finally:
        # druga linia obrony przed path traversal: kasujemy tylko wewnątrz własnych folderów
        if folder.exists() and folder.resolve().parent == Path(folder_modeli).resolve():
            shutil.rmtree(folder, ignore_errors=True)  # resztki: refs, .no_exist, niepełne pliki
        if folder_metadanych is not None:
            plik = plik_metadanych(folder_metadanych, repo_id)
            if plik.exists() and plik.resolve().parent == Path(folder_metadanych).resolve():
                plik.unlink()
            usun_ikone(folder_metadanych, repo_id)
    return zwolnione


def usun_stare_rewizje(folder_modeli: Path, repo_id: str) -> int:
    """D75: po aktualizacji usuwa wersje inne niż refs/main; wspólne pliki zostają. Zwraca zwolnione bajty."""
    from huggingface_hub import scan_cache_dir

    folder = folder_repo(folder_modeli, repo_id)
    biezaca = sciezka_snapshotu(folder)
    if biezaca is None:
        return 0
    zwolnione = 0
    try:
        cache = scan_cache_dir(folder_modeli)
        repozytoria = frozenset(r for r in cache.repos if r.repo_id == repo_id and r.repo_type == "model")
        cache = dataclasses.replace(cache, repos=repozytoria)  # jak w usun(): tylko to repo
        stare = [r.commit_hash for repo in repozytoria for r in repo.revisions if r.commit_hash != biezaca.name]
        if stare:
            strategia = cache.delete_revisions(*stare)
            zwolnione = strategia.expected_freed_size
            strategia.execute()
    except Exception:  # noqa: BLE001 - snapshoty ModelScope (zwykłe pliki) usuwamy niżej
        pass
    for snapshot in (folder / "snapshots").glob("*"):
        if snapshot.name != biezaca.name and snapshot.is_dir() and snapshot.resolve().parent == (folder / "snapshots").resolve():
            zwolnione += sum(p.stat().st_size for p in snapshot.rglob("*") if p.is_file() and not p.is_symlink())
            shutil.rmtree(snapshot, ignore_errors=True)
    return zwolnione


def sprzataj_niepelne(folder_modeli: Path, starsze_niz_s: float = 0) -> int:
    """Usuwa osierocone pliki *.incomplete po przerwanych pobraniach (D17); zwraca zwolnione bajty."""
    granica = time.time() - starsze_niz_s
    zwolnione = 0
    for plik in Path(folder_modeli).rglob("*.incomplete"):
        try:
            # bez progu wieku nie porównujemy czasu: znaczniki plików na Windows bywają
            # minimalnie „z przyszłości” względem time.time()
            if not starsze_niz_s or plik.stat().st_mtime <= granica:
                zwolnione += plik.stat().st_size
                plik.unlink()
        except OSError:
            pass  # plik w użyciu - spróbujemy następnym razem
    return zwolnione
