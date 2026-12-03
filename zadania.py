"""Wyszukiwanie modeli według zadania (etap M0 planu multimediów): grafika, mowa, muzyka, wideo.

Modele innych zadań niż czat nie mają jeszcze silnika w CzatAI, więc są tylko do obejrzenia
(plakietka „jeszcze nieobsługiwane”, bez przycisku Zainstaluj). Dopasowanie do komputera liczymy
z rozmiaru plików, bo HF podaje liczbę parametrów tylko dla ok. 1/3 takich modeli.
"""
import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import grafika
import modele
from pamiec import NARZUT_CUDA, dopasowanie

ZADANIA = {
    "grafika": ["text-to-image", "image-to-image"],
    "mowa": ["text-to-speech"],
    "muzyka": ["text-to-audio"],
    "wideo": ["text-to-video", "image-to-video"],
}
NIEOBSLUGIWANE = "jeszcze nieobsługiwane"
ROZSZERZENIA = ["author", "safetensors", "downloads", "likes", "lastModified", "createdAt",
                "gated", "cardData", "tags", "library_name"]
PLIK_POLECANYCH = Path(__file__).resolve().parent / "polecane.json"

WAGI = (".safetensors", ".bin", ".ckpt", ".pt", ".pth", ".gguf")
# dodatki i formaty dla innych silników - nie są potrzebne do uruchomienia modelu
POMIJANE = re.compile(r"lora|controlnet|model_patches|onnx|openvino|flax_model|tf_model", re.I)
CZESC = re.compile(r"-\d{5}-of-\d{5}")
MAKS_SKLADNIKOW = 12  # więcej katalogów z wagami = zbiór modeli, nie jeden model


def rozmiar_z_plikow(pliki: list[tuple[str, int]]) -> int | None:
    """Szacunek rozmiaru wag z listy plików repozytorium [(ścieżka, bajty)].

    Każdy katalog to składnik modelu (diffusers: unet, text_encoder, vae; ComfyUI: diffusion_models,
    text_encoders...). W katalogu jest zwykle kilka wersji tych samych wag (fp32/fp16, .bin/.safetensors),
    więc bierzemy najmniejszą z dużych; dla GGUF - preferowaną kwantyzację jak w czacie.
    shortcut: kilka różnych modeli w jednym katalogu (np. Chatterbox) zaniża wynik, a kopie w katalogu
    głównym obok split_files (ComfyUI) go zawyżają; poprawić po pomiarach w krokach 0 etapów M1-M4.
    """
    nazwy = {p for p, _ in pliki}
    diffusers = "model_index.json" in nazwy
    katalogi: dict[str, dict[str, int]] = {}
    for sciezka, rozmiar in pliki:
        if not sciezka.lower().endswith(WAGI) or POMIJANE.search(sciezka) or "mmproj" in sciezka.lower():
            continue
        katalog, _, plik = sciezka.rpartition("/")
        if diffusers and not katalog:
            continue  # pliki w katalogu głównym to kopie jednoplikowe całego modelu
        grupa = katalogi.setdefault(katalog, {})
        klucz = CZESC.sub("", plik)  # części jednego pliku sumujemy
        grupa[klucz] = grupa.get(klucz, 0) + (rozmiar or 0)
    if len(katalogi) > MAKS_SKLADNIKOW:
        return None  # zbiór wielu modeli (np. audio-cpp/audio.cpp-gguf) - suma nic nie mówi
    suma = 0
    for grupa in katalogi.values():
        ggufy = {k: r for k, r in grupa.items() if k.lower().endswith(".gguf")}
        if ggufy:
            kwanty = {}
            for k, r in ggufy.items():
                kwant = modele.kwantyzacja_gguf(k)
                kwanty[kwant] = max(kwanty.get(kwant, 0), r)
            wybrana = next((kwanty[q] for q in modele.PREFERENCJE_GGUF if q in kwanty), min(ggufy.values()))
            reszta = [r for k, r in grupa.items() if k not in ggufy]
            suma += wybrana + (min(reszta) if reszta else 0)
        elif grupa:
            najwiekszy = max(grupa.values())
            suma += min(r for r in grupa.values() if r >= najwiekszy / 4)
    return suma or None


def wynik_zadania(m, zadanie: str, rozmiar: int | None, sprzet: dict) -> dict:
    """Wiersz wyników w tym samym układzie co dla czatu (modele.wynik_wyszukiwania)."""
    karta = modele._karta(m.card_data)
    typy = dict(m.safetensors.parameters) if m.safetensors else {}
    autor = m.author or m.id.split("/")[0]
    tagi = list(m.tags or [])
    return {
        "id": m.id,
        "autor": autor,
        "nazwa": m.id.split("/")[-1],
        "zadanie": zadanie,
        "biblioteka": getattr(m, "library_name", None),
        "parametry": sum(typy.values()) or None,
        "rozmiar": rozmiar,
        "format": format_repo(m),
        "skwantowany": skwantowany(m),
        "bez_cenzury": modele.bez_cenzury(m.id, tagi),
        "polski": modele.polski(m.id, tagi, karta.get("language")),
        "licencja": modele.ocena_licencji(karta.get("license")),
        "gated": bool(m.gated),
        "pobrania": m.downloads or 0,
        "polubienia": m.likes or 0,
        "zaktualizowano": modele._data(m.last_modified),
        "utworzono": modele._data(getattr(m, "created_at", None)),
        "nieobslugiwany": NIEOBSLUGIWANE,
        "autor_ocena": modele.ocena_autora(autor),
        "dopasowanie": dopasowanie(rozmiar + NARZUT_CUDA, sprzet) if rozmiar else "nieznane",
        "pamiec": rozmiar + NARZUT_CUDA if rozmiar else None,
    }


KWANTYZACJA = re.compile(r"gguf|fp8|int8|nf4|w4a8|[_-]q[2-8](_|$)|awq|gptq|bnb|4bit|8bit", re.I)


def format_repo(m) -> str | None:
    """Format wag po tagach HF: „gguf”, „safetensors” albo None (np. tylko .bin/.pth/.onnx - jak „bez safetensors” w czacie)."""
    tagi = set(m.tags or [])
    if "mlx" in tagi:
        return None  # wagi MLX (komputery Apple) - żaden silnik CzatAI ich nie uruchomi
    return "gguf" if "gguf" in tagi or getattr(m, "library_name", None) in ("gguf", "ggml") else \
        "safetensors" if "safetensors" in tagi else None


def skwantowany(m) -> bool:
    return format_repo(m) == "gguf" or bool(KWANTYZACJA.search(m.id))


_rozmiary: dict[tuple[str, str | None], int | None] = {}  # (repo, data zmiany) -> rozmiar; zmiana repo = nowy wpis


def rozmiar_repo(api, m, token=False) -> int | None:
    klucz = (m.id, modele._data(m.last_modified))
    if klucz not in _rozmiary:
        try:
            info = api.model_info(m.id, files_metadata=True, token=token)
            _rozmiary[klucz] = rozmiar_z_plikow([(s.rfilename, s.size or 0) for s in info.siblings or []])
        except Exception:  # noqa: BLE001 - błąd sieci albo repozytorium gated: rozmiar nieznany
            return None
    return _rozmiary[klucz]


_grafika: dict[tuple[str, str | None], dict] = {}  # (repo, data zmiany) -> plan skrócony albo powód odrzucenia


def ocena_grafiki(api, m, sprzet: dict, token=False) -> dict | None:
    """D86: rodzina i rozmiar z kompletem składników (nagłówek pliku, bez pobierania); None - błąd sieci."""
    from huggingface_hub import get_session

    klucz = (m.id, modele._data(m.last_modified))
    if klucz not in _grafika:
        try:
            p = grafika.plan(api, get_session(), m.id, sprzet, token=token)
            _grafika[klucz] = {"nazwa_rodziny": p["nazwa_rodziny"], "sprawdzone": p["sprawdzone"],
                               "rozmiar": p["rozmiar_calkowity"], "plik": p["plik"]}
        except grafika.BladGrafiki as e:
            _grafika[klucz] = {"nieobslugiwany": "format MLX" if "MLX" in str(e) else "brak pliku modelu" if "diffusers" in str(e) else "nierozpoznany model"}
        except Exception:  # noqa: BLE001 - błąd sieci albo repozytorium gated: spróbujemy przy następnym wyszukiwaniu
            return None
    return _grafika[klucz]


def wynik_grafiki(m, ocena_: dict | None, sprzet: dict) -> dict:
    w = wynik_zadania(m, "grafika", (ocena_ or {}).get("rozmiar"), sprzet)
    w.update(nieobslugiwany=(ocena_ or {}).get("nieobslugiwany"), rodzina=(ocena_ or {}).get("nazwa_rodziny"),
             sprawdzone=(ocena_ or {}).get("sprawdzone"), dopasowanie=grafika.ocena(w["rozmiar"], sprzet),
             pamiec=w["rozmiar"])
    return w


def rodziny(zadanie: str) -> list[str]:
    """Wartości filtra „Rodzina” dla zadania (grafika: rodziny z katalogu sd.cpp; inne zadania - brak)."""
    return sorted({r["nazwa"] for r in grafika.katalog()["rodziny"]}) if zadanie == "grafika" else []


def szukaj(api, zadanie: str, fraza: str = "", sort: str = "pobrania", tylko_wolne: bool = False,
           pokaz_gated: bool = False, sprzet: dict | None = None, limit: int = 30, token=False,
           dopasowanie_maks: str = "wszystkie", tylko_bez_cenzury: bool = False, tylko_polski: bool = False,
           pokaz_bez_safetensors: bool = False, pokaz_gguf: bool = True, tylko_skwantowane: bool = False,
           max_parametrow: float | None = None, rodzina: str | None = None) -> dict:
    """Jak modele.szukaj dla zadań innych niż czat - te same filtry, dopasowane do zadania (decyzja 2026-11-06).

    Kontekst i „ukryj bazowe” dotyczą tylko czatu; rozmiar odrzuca tylko modele o znanej, za dużej liczbie
    parametrów (HF podaje ją dla ok. 1/3 takich modeli); rodzina - rodziny z katalogu grafiki.
    """
    fraza = " ".join(fraza.split()) or None
    limit = max(1, min(limit, modele.MAKS_WYNIKOW))
    opcje = {"sort": modele.SORTOWANIE.get(sort, "downloads"), "expand": ROZSZERZENIA, "token": token,
             "limit": min(1000, limit * 2)}
    if not pokaz_gated:
        opcje["gated"] = False
    # jak w czacie (D9, D20): HF łączy słowa warunkiem „wszystkie” - osobne zapytanie dla każdego słowa
    slowa = modele.SLOWA_BEZ_CENZURY if tylko_bez_cenzury else [None]
    zapytania = [(tag, modele._fraza(fraza, s)) for tag in ZADANIA[zadanie] for s in slowa]
    filtr = ["pl"] if tylko_polski else None

    with ThreadPoolExecutor(max_workers=8) as pula:
        listy = list(pula.map(lambda z: list(api.list_models(search=z[1], pipeline_tag=z[0], filter=filtr, **opcje)), zapytania))
    pelna_strona = any(len(lista) >= opcje["limit"] for lista in listy)
    zebrane = {}
    for lista in listy:
        for m in lista:
            zebrane.setdefault(m.id, m)
    klucz = {"pobrania": "downloads", "polubienia": "likes", "najnowsze": "created_at"}.get(sort, "last_modified")
    kandydaci = sorted(zebrane.values(), key=lambda m: getattr(m, klucz, None) or (0 if klucz in ("downloads", "likes") else ""),
                       reverse=True)
    karta = lambda m: modele._karta(m.card_data)  # noqa: E731
    warunki = [
        (tylko_wolne, lambda m: modele.ocena_licencji(karta(m).get("license"))["wolna"]),
        (tylko_bez_cenzury, lambda m: modele.bez_cenzury(m.id, list(m.tags or []))),
        (tylko_polski, lambda m: modele.polski(m.id, list(m.tags or []), karta(m).get("language"))),
        (not pokaz_bez_safetensors, lambda m: format_repo(m) is not None),
        (not pokaz_gguf, lambda m: format_repo(m) != "gguf"),
        (tylko_skwantowane, skwantowany),
        (bool(max_parametrow), lambda m: not m.safetensors or sum(m.safetensors.parameters.values()) <= max_parametrow * 1e9),
    ]
    for wlaczony, warunek in warunki:
        if wlaczony:
            kandydaci = [m for m in kandydaci if warunek(m)]
    # rozmiary tylko dla tego, co pokażemy (z zapasem na filtry po ocenie): jedno zapytanie na model
    dalsze = dopasowanie_maks != "wszystkie" or rodzina or (zadanie == "grafika" and not pokaz_bez_safetensors)
    przed = len(kandydaci)
    kandydaci = kandydaci[:limit * (2 if dalsze else 1)]
    with ThreadPoolExecutor(max_workers=8) as pula:
        if zadanie == "grafika":  # D86: grafikę CzatAI już uruchamia - rodzina i komplet składników
            oceny = list(pula.map(lambda m: ocena_grafiki(api, m, sprzet or {}, token), kandydaci))
            wyniki = [wynik_grafiki(m, o, sprzet or {}) for m, o in zip(kandydaci, oceny)]
        else:
            rozmiary = list(pula.map(lambda m: rozmiar_repo(api, m, token), kandydaci))
            wyniki = [wynik_zadania(m, zadanie, r, sprzet or {}) for m, r in zip(kandydaci, rozmiary)]
    if zadanie == "muzyka":  # D96: modele z katalogu muzyki (paczka GGUF albo jej oryginał) da się zainstalować
        import muzyka
        wyniki = [muzyka.dopasuj(w, sprzet or {}) for w in wyniki]
    if zadanie == "mowa":  # D103: modele czytania odpowiedzi (paczka GGUF audio.cpp albo jej oryginał)
        import glos
        wyniki = [glos.dopasuj_wynik(w, sprzet or {}) for w in wyniki]
    if zadanie == "grafika" and not pokaz_bez_safetensors:
        wyniki = [w for w in wyniki if not w["nieobslugiwany"]]  # jak w czacie: bez modeli, których silnik nie uruchomi
    if rodzina:
        wyniki = [w for w in wyniki if w.get("rodzina") == rodzina]
    if dopasowanie_maks == "bez_za_duzych":
        wyniki = [w for w in wyniki if w["dopasowanie"] != "za_duzy"]
    elif dopasowanie_maks == "vram":
        wyniki = [w for w in wyniki if w["dopasowanie"] == "ok"]
    return {"wyniki": wyniki[:limit], "wiecej": pelna_strona or przed > len(kandydaci) or len(wyniki) > limit,
            "polecane": polecane(zadanie, sprzet or {})}


def polecane(zadanie: str, sprzet: dict) -> list[dict]:
    """Modele sprawdzone pomiarem (RTX 3050 4 GB); ocena dla bieżącego profilu sprzętu - po ponownym wykryciu
    sprzętu od razu inna (D90). Muzyka: karta albo procesor z wymagań modelu."""
    lista = json.loads(PLIK_POLECANYCH.read_text(encoding="utf-8")).get(zadanie, [])
    if zadanie == "muzyka":
        import muzyka
        return [{**p, "dopasowanie": muzyka.ocena(p, sprzet), "urzadzenie": muzyka.urzadzenie(p, sprzet),
                 "czas_30s": muzyka.szacowany_czas(p, sprzet, 30)} for p in lista
                if p.get("sprawdzone", True)]  # D96: niesprawdzone tylko z wyszukiwarki
    ocen = grafika.ocena if zadanie == "grafika" else lambda r, s: dopasowanie(r, s)
    return [{**p, "dopasowanie": ocen(int(p["pamiec_gb"] * 1024**3), sprzet)} for p in lista]
