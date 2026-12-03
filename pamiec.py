"""Szacowanie pamięci modeli (bez torch - używane przez silnik i wyszukiwarkę)."""
import json
import struct
from pathlib import Path

GB = 1024**3
NARZUT_CUDA = int(0.5 * GB)    # kontekst CUDA i bufory tymczasowe przy generowaniu
# Cache KV rośnie w trakcie rozmowy; plakietki liczymy dla typowej rozmowy, nie pełnego kontekstu.
KONTEKST_SZACUNKU = 4096

BAJTY_TYPU = {
    "F64": 8, "F32": 4, "BF16": 2, "F16": 2, "F8_E4M3": 1, "F8_E5M2": 1,
    "I64": 8, "I32": 4, "U32": 4, "I16": 2, "I8": 1, "U8": 1, "BOOL": 1,
}
PELNA_PRECYZJA = {"F32", "BF16", "F16"}


def policz_parametry(folder: Path) -> int:
    """Liczba parametrów z nagłówków plików safetensors, bez wczytywania wag."""
    suma = 0
    for plik in Path(folder).glob("*.safetensors"):
        try:
            with open(plik, "rb") as f:
                dlugosc = struct.unpack("<Q", f.read(8))[0]
                if dlugosc > min(100 * 1024**2, plik.stat().st_size):
                    continue  # uszkodzony albo niepełny plik - nie wczytujemy absurdalnego nagłówka
                naglowek = json.loads(f.read(dlugosc))
        except (OSError, struct.error, ValueError):
            continue
        for nazwa, tensor in naglowek.items():
            if nazwa == "__metadata__":
                continue
            liczba = 1
            for wymiar in tensor["shape"]:
                liczba *= wymiar
            suma += liczba
    return suma


def _cfg(config: dict | None) -> dict:
    config = config or {}
    return config.get("text_config") or config


def pamiec_kontekstu(config: dict, tokeny: int, bajty: int = 2) -> int:
    """Szacowany rozmiar cache KV (klucze + wartości) dla podanej liczby tokenów."""
    cfg = _cfg(config)
    warstwy = cfg.get("num_hidden_layers") or 0
    glowy = cfg.get("num_attention_heads") or 1
    glowy_kv = cfg.get("num_key_value_heads") or glowy
    wymiar_glowy = cfg.get("head_dim") or (cfg.get("hidden_size") or 0) // glowy
    return 2 * warstwy * glowy_kv * wymiar_glowy * tokeny * bajty


def maks_kontekst_modelu(config: dict) -> int | None:
    return _cfg(config).get("max_position_embeddings")


def parametry_osadzen(config: dict) -> int:
    """Parametry warstw osadzeń (i lm_head, gdy nie są współdzielone) - bitsandbytes ich nie kwantyzuje."""
    cfg = _cfg(config)
    osadzenia = (cfg.get("vocab_size") or 0) * (cfg.get("hidden_size") or 0)
    wspoldzielone = (config or {}).get("tie_word_embeddings", cfg.get("tie_word_embeddings", True))
    return osadzenia if wspoldzielone else 2 * osadzenia


def opis_wag(typy: dict[str, int]) -> dict:
    """Z liczby parametrów wg typów (metadane safetensors z HF) wylicza rozmiar i rodzaj wag."""
    razem = sum(typy.values())
    rozmiar = sum(n * BAJTY_TYPU.get(t, 2) for t, n in typy.items())
    poza_pelna = sum(n for t, n in typy.items() if t not in PELNA_PRECYZJA)
    return {
        "parametry": razem,
        "rozmiar": rozmiar,
        # np. NVFP4, GPTQ, MLX 4-bit: wagi już skwantowane, liczba parametrów jest myląca
        "skwantowany": razem > 0 and poza_pelna / razem > 0.05,
    }


def szacunki_pamieci(parametry: int, config: dict | None, kontekst: int = KONTEKST_SZACUNKU) -> dict:
    """Pamięć potrzebna do uruchomienia (wagi + cache KV + narzut) w każdym trybie kwantyzacji."""
    kv = pamiec_kontekstu(config or {}, kontekst) if config else 0
    osadzenia = min(parametry_osadzen(config), parametry) if config else 0
    reszta = parametry - osadzenia
    wagi = {
        "brak": parametry * 2,
        "8bit": osadzenia * 2 + int(reszta * 1.06),
        "4bit": osadzenia * 2 + int(reszta * 0.56),
    }
    return {tryb: w + kv + NARZUT_CUDA for tryb, w in wagi.items()}


# Ile razy więcej RAM zajmuje część modelu przeniesiona z karty (pomiar 2026-10-20, transformers 5.20,
# bitsandbytes 0.50): bf16 bez zmian; 8-bit trzyma przeniesione warstwy w fp32 (4 / 1,06 B na parametr);
# 4-bit NIE obsługuje przenoszenia - model „ładuje się”, ale generowanie kończy się błędem meta tensor.
MNOZNIK_OFFLOADU = {"brak": 1.0, "8bit": 4 / 1.06, "4bit": None, "jak w pliku": None}


def ram_offloadu(potrzeba: int, vram: int, tryb: str = "brak") -> int | None:
    """RAM potrzebny na część modelu, która nie zmieści się w VRAM; None = ten tryb nie pozwala przenosić."""
    nadmiar = max(0, potrzeba - vram)
    if not nadmiar:
        return 0
    mnoznik = MNOZNIK_OFFLOADU.get(tryb, 1.0)
    return None if mnoznik is None else int(nadmiar * mnoznik)


def dopasowanie(potrzeba: int | None, budzet: dict, tryb: str = "brak") -> str:
    """ok - mieści się w VRAM; offload - część w RAM (wolniej); za_duzy; nieznane.

    `budzet`: pamięć dostępna dla modelu z profilu sprzętu (sprzet.budzet), już bez części
    zajętej przez system: {"vram": bajty, "ram": bajty}. `tryb` decyduje o kosztach przeniesienia do RAM.
    """
    if not potrzeba:
        return "nieznane"
    vram = budzet.get("vram") or 0
    if vram and potrzeba <= vram:
        return "ok"
    ram_potrzebny = ram_offloadu(potrzeba, vram, tryb)
    if ram_potrzebny is not None and ram_potrzebny <= (budzet.get("ram") or 0) * 0.75:
        return "offload"  # część budżetu RAM zostaje na pracę systemu w trakcie rozmowy
    return "za_duzy"


def najlepsza_ocena(szacunki: dict, budzet: dict) -> tuple[str, str, int]:
    """Najlepszy osiągalny tryb dla plakietki: (tryb, ocena, pamięć). Kolejność jak w trybie automatycznym."""
    oceny = {tryb: dopasowanie(p, budzet, tryb) for tryb, p in szacunki.items()}
    for tryb in ("brak", "4bit", "8bit", "jak w pliku"):
        if oceny.get(tryb) == "ok":
            return tryb, "ok", szacunki[tryb]
    for tryb in ("brak", "8bit"):
        if oceny.get(tryb) == "offload":
            return tryb, "offload", szacunki[tryb]
    tryb = "4bit" if "4bit" in szacunki else next(iter(szacunki))
    return tryb, oceny[tryb], szacunki[tryb]


def wybierz_kwantyzacje(parametry: int, config: dict, kontekst: int, wolny_vram: int) -> str:
    """Tryb automatyczny: pełna precyzja, gdy model mieści się w wolnym VRAM; potem 4-bit, gdy mieści się
    w VRAM; w pozostałych przypadkach pełna precyzja z częścią w RAM (4-bit nie pozwala przenosić warstw)."""
    szac = szacunki_pamieci(parametry, config, kontekst)
    if szac["brak"] <= wolny_vram:
        return "brak"
    if szac["4bit"] <= wolny_vram:
        return "4bit"
    return "brak"
