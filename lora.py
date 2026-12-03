"""LoRA do grafiki (etap M1b, D89): wyszukiwanie dla rodziny modelu, instalacja, pliki dla sd-server.

Decyzje użytkownika: LoRA w Studio pod wyborem modelu, do 3 naraz z własną siłą, tylko zgodne z rodziną modelu,
słowo wyzwalające dodawane do opisu na kliknięcie. Źródło: Hugging Face (Civitai - osobna decyzja D-M6).
Rodzinę LoRA ustalamy z tagu base_model (nazwa modelu bazowego), a przy instalacji sprawdzamy nagłówek pliku.
"""
import json
import os
import re
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import grafika
import modele

MAKS_LORA = 3
MAKS_SILA = 1.5
MAKS_ROZMIAR = 3 << 30  # większe pliki to raczej całe modele niż LoRA
# rodzina modelu graficznego -> fragmenty nazwy modelu bazowego w tagu base_model; kolejność ma znaczenie
BAZY = [
    ("qwen_image_2_1", ("qwen-image-2.1",), ()),
    ("qwen_image", ("qwen-image",), ("edit",)),
    ("z_image", ("z-image",), ()),
    ("flux2_klein_4b", ("klein-4b",), ()),
    ("flux2_klein_9b", ("klein-9b",), ()),
    ("flux2", ("flux.2-dev", "flux2-dev"), ()),
    ("chroma", ("chroma",), ()),
    ("flux", ("flux.1", "flux1"), ("kontext", "fill", "canny", "depth", "redux")),
    ("sd3", ("stable-diffusion-3",), ()),
    ("sdxl", ("stable-diffusion-xl", "sdxl", "sd_xl", "pony", "illustrious", "animagine", "noobai", "realvisxl",
              "juggernaut", "playground-v2", "-xl"), ("inpaint",)),
    ("sd2", ("stable-diffusion-2", "sd-turbo", "sd2"), ()),
    ("sd1", ("stable-diffusion-v1", "sd-v1", "v1-5", "sd15", "sd1.5", "dreamshaper", "realistic_vision"), ("inpaint",)),
]
# główne modele bazowe rodziny - osobne zapytania o LoRA z tagiem base_model:adapter:<baza>
GLOWNE = {"flux": ["black-forest-labs/FLUX.1-dev", "black-forest-labs/FLUX.1-schnell"],
          "sdxl": ["stabilityai/stable-diffusion-xl-base-1.0"],
          "sd1": ["runwayml/stable-diffusion-v1-5", "stable-diffusion-v1-5/stable-diffusion-v1-5"],
          "sd3": ["stabilityai/stable-diffusion-3.5-large", "stabilityai/stable-diffusion-3.5-medium"],
          "qwen_image": ["Qwen/Qwen-Image"], "qwen_image_2_1": ["Qwen/Qwen-Image-2.1"],
          "z_image": ["Tongyi-MAI/Z-Image-Turbo", "Tongyi-MAI/Z-Image"],
          "flux2_klein_4b": ["black-forest-labs/FLUX.2-klein-4B"], "flux2_klein_9b": ["black-forest-labs/FLUX.2-klein-9B"],
          "chroma": ["lodestones/Chroma"]}
ZNACZNIKI_LORA = re.compile(r"lora|\.alpha$|lokr|hada_|dora_scale", re.I)
ROZSZERZENIA = ["author", "downloads", "likes", "lastModified", "gated", "cardData", "tags"]


def rodzina_bazy(baza: str) -> str | None:
    b = baza.lower()
    for rodzina, fragmenty, wykluczenia in BAZY:
        if any(f in b for f in fragmenty) and not any(w in b for w in wykluczenia):
            return rodzina
    return None


def rodzina_lory(tagi: list[str]) -> str | None:
    """Rodzina z tagu base_model (adapter); None - nieznana albo inna (np. wideo)."""
    bazy = [t.split(":", 2)[-1] for t in tagi if t.startswith("base_model:adapter:")] or \
        [t.split(":", 1)[1] for t in tagi if t.startswith("base_model:") and t.count(":") == 1]
    return next((r for r in map(rodzina_bazy, bazy) if r), None)


def slowa(card_data) -> str | None:
    """Słowo wyzwalające z karty (instance_prompt, jak w treningu diffusers/ai-toolkit)."""
    karta = modele._karta(card_data)
    s = karta.get("instance_prompt")
    return s.strip()[:200] if isinstance(s, str) and s.strip() else None


def pliki(siblings) -> list[tuple[str, int]]:
    return sorted(((s.rfilename, s.size or 0) for s in siblings or []
                   if s.rfilename.lower().endswith(".safetensors") and 0 < (s.size or 0) <= MAKS_ROZMIAR), key=lambda p: p[0].lower())


def domyslny_plik(repo: str, lista: list[tuple[str, int]]) -> str:
    """Jeden plik - ten; kilka - ten z nazwą repozytorium, inaczej największy (pierwsze epoki treningu są mniejsze/gorsze)."""
    nazwa = repo.split("/")[-1].lower()
    return next((n for n, _ in lista if nazwa in n.lower()), max(lista, key=lambda p: p[1])[0])


def szukaj(api, rodzina: str, fraza: str = "", limit: int = 30, zainstalowane_: set | None = None) -> list[dict]:
    """LoRA do obrazów zgodne z rodziną modelu, wg pobrań."""
    fraza = " ".join(fraza.split()) or None
    opcje = {"pipeline_tag": "text-to-image", "sort": "downloads", "expand": ROZSZERZENIA, "gated": False}
    zapytania = [["lora"]] + [["lora", f"base_model:adapter:{b}"] for b in GLOWNE.get(rodzina, [])]
    with ThreadPoolExecutor(max_workers=6) as pula:
        listy = list(pula.map(lambda f: list(api.list_models(search=fraza, filter=f, limit=300 if len(f) == 1 else 100, **opcje)),
                              zapytania))
    zebrane = {}
    for lista in listy:
        for m in lista:
            zebrane.setdefault(m.id, m)
    wyniki = []
    for m in sorted(zebrane.values(), key=lambda m: m.downloads or 0, reverse=True):
        if rodzina_lory(list(m.tags or [])) != rodzina:
            continue
        karta = modele._karta(m.card_data)
        wyniki.append({"id": m.id, "autor": m.author or m.id.split("/")[0], "nazwa": m.id.split("/")[-1],
                       "pobrania": m.downloads or 0, "polubienia": m.likes or 0, "slowa": slowa(m.card_data),
                       "licencja": modele.ocena_licencji(karta.get("license")), "rodzina": rodzina,
                       "zainstalowana": m.id in (zainstalowane_ or set())})
        if len(wyniki) >= limit:
            break
    return wyniki


def plan(api, sesja, repo: str, rodzina_modelu: str, plik: str | None = None, token=False) -> dict:
    """Co pobrać: plik LoRA zgodny z rodziną modelu (tag base_model) i będący LoRA (nagłówek)."""
    from huggingface_hub import hf_hub_url

    info = api.model_info(repo, files_metadata=True, token=token)
    rodzina = rodzina_lory(list(info.tags or []))
    if rodzina != rodzina_modelu:
        raise grafika.BladGrafiki("Ta LoRA jest do innego rodzaju modelu" + (f" ({_nazwa(rodzina)})" if rodzina else "")
                                  + f" niż wybrany ({_nazwa(rodzina_modelu)}).")
    lista = pliki(info.siblings)
    if not lista:
        raise grafika.BladGrafiki("W tym repozytorium nie ma pliku LoRA (.safetensors).")
    plik = plik or domyslny_plik(repo, lista)
    rozmiary = dict(lista)
    if plik not in rozmiary:
        raise grafika.BladGrafiki(f"Plik {plik} nie jest plikiem LoRA z tego repozytorium.")
    tensory = grafika.tensory_z_hf(sesja, hf_hub_url(repo, plik, revision=info.sha), rozmiary[plik],
                                   {"authorization": f"Bearer {token}"} if token else None)
    if not any(ZNACZNIKI_LORA.search(n) for n in tensory):
        raise grafika.BladGrafiki("To nie jest plik LoRA (brak warstw adaptera w nagłówku) - może cały model.")
    return {"repo": repo, "rewizja": info.sha, "plik": plik, "rozmiar": rozmiary[plik], "kandydaci": lista[:200],
            "rodzina": rodzina, "nazwa_rodziny": _nazwa(rodzina), "slowa": slowa(info.card_data),
            "licencja": modele.ocena_licencji(modele._karta(info.card_data).get("license")), "skladniki": [], "lora": True}


def _nazwa(rodzina: str | None) -> str:
    return next((r["nazwa"] for r in grafika.katalog()["rodziny"] if r["id"] == rodzina), rodzina or "nieznany")


# --- zainstalowane LoRA (pliki w dane/modele/grafika, opisy w metadanych/grafika-lora) ---

def zainstalowane(folder: Path, folder_opisow: Path) -> list[dict]:
    wynik = []
    for p in sorted(Path(folder_opisow).glob("*.json")):
        try:
            opis = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        opis["kompletny"] = grafika.sciezka(folder, opis["repo"], opis["plik"]) is not None
        wynik.append(opis)
    return wynik


def odinstaluj(folder: Path, folder_opisow: Path, folder_modeli_opisow: Path, repo: str) -> int:
    """Usuwa LoRA (opis i pliki z magazynu blobs/), chyba że to repozytorium jest też modelem albo składnikiem."""
    modele.plik_metadanych(folder_opisow, repo).unlink(missing_ok=True)
    uzywane = {r for o in grafika.zainstalowane(folder, folder_modeli_opisow) for r in [o["repo"], *(s["repo"] for s in o["skladniki"])]}
    if repo in uzywane or not modele.folder_repo(folder, repo).is_dir():
        return 0
    return modele.usun(folder, None, repo)


def nazwa_pliku(repo: str) -> str:
    return modele.sprawdz_repo_id(repo).replace("/", "--") + ".safetensors"


def przygotuj_katalog(katalog: Path, folder: Path, wybrane: list[dict]) -> list[dict]:
    """Dowiązania wybranych LoRA w katalogu --lora-model-dir; zwraca pole `lora` zadania sd-server.

    `wybrane`: [{"opis": opis LoRA, "sila": liczba}]. Twarde dowiązanie do zweryfikowanego pliku nie zajmuje
    miejsca; na innym dysku - kopia (jak model głosu).
    """
    katalog.mkdir(parents=True, exist_ok=True)
    wynik = []
    for w in wybrane:
        zrodlo = grafika.sciezka(folder, w["opis"]["repo"], w["opis"]["plik"])
        if zrodlo is None:
            raise grafika.BladGrafiki(f"Brakuje pliku LoRA {w['opis']['repo']}. Zainstaluj ją ponownie.")
        blob, cel = Path(os.path.realpath(zrodlo)), katalog / nazwa_pliku(w["opis"]["repo"])
        if not (cel.exists() and cel.stat().st_size == blob.stat().st_size and os.path.samefile(cel, blob)):
            cel.unlink(missing_ok=True)
            try:
                os.link(blob, cel)
            except OSError:
                shutil.copyfile(blob, cel)
        wynik.append({"path": cel.name, "multiplier": round(float(w["sila"]), 3)})
    return wynik
