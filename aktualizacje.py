"""Aktualizacje zainstalowanych modeli (D75): co zmieniło się w repozytorium od instalacji i nowsze wersje u autora.

Sprawdzane raz na dobę przy starcie aplikacji (decyzja użytkownika). Porównujemy tylko pliki, które CzatAI
pobiera dla tego modelu: lokalny skrót bierzemy z nazwy blobu w pamięci podręcznej HF (dowiązanie w snapshocie
wskazuje plik nazwany SHA-256 dla plików LFS albo git SHA-1 dla małych), więc nie trzeba czytać gigabajtów.
Zmiana samego opisu (README, licencja) nie jest aktualizacją.
"""
import hashlib
import json
import os
import re
from datetime import datetime, timedelta
from pathlib import Path

import modele
from bezpieczenstwo import sha256_pliku

CO_ILE = timedelta(hours=24)
OPISOWE = ("README", "LICENSE", "NOTICE", ".gitattributes")
# numer wersji z kropką (v3.0, 3.5), ale nie rozmiar modelu (0.5B, 1.5M)
WERSJA = re.compile(r"(?<![\d.])[vV]?(\d+(?:\.\d+)+)(?![\d.]*[bBmMkK](?:[-_.]|$))")


def rodzaj_pliku(nazwa: str) -> str:
    """wagi | szablon | parametry | konfiguracja | opis - do opisu zmian w interfejsie."""
    n = nazwa.lower()
    if n.endswith((".gguf", ".safetensors", ".bin", ".pt", ".pth")):
        return "wagi"
    if nazwa.startswith(OPISOWE) or n.endswith((".md", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg")):
        return "opis"
    if n.startswith(("tokenizer", "chat_template", "special_tokens")) or n.endswith((".jinja", ".model", ".tiktoken")) \
            or n in ("merges.txt", "vocab.txt", "vocab.json"):
        return "szablon"
    if n == "generation_config.json":
        return "parametry"
    return "konfiguracja"


def _git_sha1(sciezka: Path) -> str:
    dane = sciezka.read_bytes()
    return hashlib.sha1(b"blob %d\0" % len(dane) + dane).hexdigest()  # noqa: S324 - identyfikator gita, nie zabezpieczenie


def skrot_lokalny(sciezka: Path, sha256: bool) -> str | None:
    """Skrót pliku z nazwy blobu (pamięć podręczna HF), a gdy to zwykły plik (ModelScope, kopia) - liczony."""
    if not sciezka.exists():
        return None
    if sciezka.is_symlink():
        nazwa = Path(os.readlink(sciezka)).name
        if re.fullmatch(r"[0-9a-f]{64}" if sha256 else r"[0-9a-f]{40}", nazwa):
            return nazwa
    return sha256_pliku(sciezka) if sha256 else _git_sha1(sciezka)


def porownaj(info, snapshot: Path, meta: dict) -> dict:
    """Zmiany w plikach, które CzatAI pobiera dla tego modelu: {"zmiany": [...], "plik_gguf_usuniety": bool}."""
    plik_gguf = meta.get("plik_gguf")
    z_kodem = bool(meta.get("zgoda_na_kod"))

    def pobierany(nazwa):
        if plik_gguf:
            return nazwa in (plik_gguf, meta.get("mmproj")) or modele.pobierany_gguf(nazwa)
        return modele.pobierany(nazwa, z_kodem)

    zdalne = {s.rfilename: s for s in info.siblings or [] if pobierany(s.rfilename)}
    zmiany = []
    for nazwa, s in sorted(zdalne.items()):
        lfs = getattr(s, "lfs", None)
        oczekiwany = getattr(lfs, "sha256", None) if lfs is not None else getattr(s, "blob_id", None)
        if not oczekiwany:
            continue  # serwis nie podał skrótu - nie zgadujemy
        lokalny = skrot_lokalny(snapshot / nazwa, sha256=lfs is not None)
        if lokalny != oczekiwany:
            rozmiar = getattr(lfs, "size", None) if lfs is not None else getattr(s, "size", None)
            zmiany.append({"plik": nazwa, "rodzaj": rodzaj_pliku(nazwa), "rozmiar": rozmiar,
                           "nowy": lokalny is None})
    usuniety = bool(plik_gguf) and plik_gguf not in zdalne
    if usuniety:
        zmiany.append({"plik": plik_gguf, "rodzaj": "wagi", "rozmiar": None, "usuniety": True})
    return {"zmiany": zmiany, "plik_gguf_usuniety": usuniety}


def nowsze_wersje(api, repo_id: str, limit: int = 3) -> list[str]:
    """Repozytoria autora o tej samej nazwie z wyższym numerem wersji (Bielik-…-v3.0-… → v3.1). Heurystyka po nazwie."""
    autor, nazwa = repo_id.split("/", 1)
    m = WERSJA.search(nazwa)
    if not m:
        return []
    przed, po = nazwa[:m.start()], nazwa[m.end():]
    wzor = re.compile(re.escape(przed) + r"[vV]?(\d+(?:\.\d+)+)" + re.escape(po), re.I)
    wersja = tuple(int(c) for c in m.group(1).split("."))
    znalezione = []
    for kandydat in api.list_models(author=autor, search=przed.strip("-_ .") or nazwa, limit=100):
        k = kandydat.id.split("/", 1)[1]
        if (t := wzor.fullmatch(k)) and (w := tuple(int(c) for c in t.group(1).split("."))) > wersja:
            znalezione.append((w, kandydat.id))
    return [r for _, r in sorted(znalezione, reverse=True)[:limit]]


def sprawdz_model(repo_id: str, snapshot: Path, meta: dict, api, info_ms=None, token=False) -> dict:
    """Wynik dla jednego modelu: stan aktualny | aktualizacja | blad, zmiany, nowsze wersje."""
    ms = meta.get("zrodlo") == "modelscope"
    info = info_ms(repo_id) if ms else api.model_info(repo_id, files_metadata=True, token=token)
    wynik = {"rewizja_lokalna": meta.get("rewizja"), "rewizja": info.sha, "zmiany": [], "plik_gguf_usuniety": False}
    if info.sha != meta.get("rewizja"):
        wynik.update(porownaj(info, snapshot, meta))
    istotne = [z for z in wynik["zmiany"] if z["rodzaj"] != "opis"]
    wynik["stan"] = "aktualizacja" if istotne else "aktualny"
    wynik["do_pobrania"] = sum(z["rozmiar"] or 0 for z in wynik["zmiany"])
    try:  # ModelScope: bez podpowiedzi nowszych wersji (wyszukiwarka nie filtruje po autorze)
        wynik["nowsze"] = [] if ms else nowsze_wersje(api, repo_id)
    except Exception:  # noqa: BLE001 - podpowiedź nie może zepsuć wyniku sprawdzenia
        wynik["nowsze"] = []
    return wynik


def wczytaj(plik: Path) -> dict:
    try:
        return json.loads(plik.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"sprawdzono": None, "modele": {}}


def pora_sprawdzic(dane: dict, teraz: datetime | None = None) -> bool:
    try:
        return (teraz or datetime.now()) - datetime.fromisoformat(dane["sprawdzono"]) >= CO_ILE
    except (KeyError, TypeError, ValueError):
        return True


def sprawdz_wszystkie(folder_modeli: Path, folder_metadanych: Path, api, info_ms, plik: Path, token=None) -> dict:
    """Sprawdza wszystkie zainstalowane modele i zapisuje wynik. Bez odpowiedzi serwisów (brak internetu) -
    nie zmienia daty, więc następny start sprawdzi ponownie."""
    wyniki, udane = {}, 0
    for m in modele.lista_lokalnych(folder_modeli, folder_metadanych):
        meta = modele.wczytaj_metadane(folder_metadanych, m["id"])
        if not meta.get("rewizja"):
            continue  # model sprzed zapisywania rewizji - nie ma z czym porównać
        try:
            wyniki[m["id"]] = sprawdz_model(m["id"], Path(m["sciezka"]), meta, api, info_ms,
                                            token=token if meta.get("gated") else False)
            udane += 1
        except Exception as e:  # noqa: BLE001 - usunięte, prywatne albo brak sieci
            wyniki[m["id"]] = {"stan": "blad", "blad": str(e)[:300], "rewizja_lokalna": meta.get("rewizja")}
    dane = wczytaj(plik)
    if udane:
        dane = {"sprawdzono": datetime.now().isoformat(timespec="seconds"), "modele": wyniki}
        plik.parent.mkdir(parents=True, exist_ok=True)
        plik.write_text(json.dumps(dane, ensure_ascii=False, indent=1), encoding="utf-8")
    return dane


def dla_modelu(dane: dict, repo_id: str, meta: dict) -> dict | None:
    """Wynik do pokazania; nieaktualny po aktualizacji albo reinstalacji (inna rewizja lokalna) - pomijany."""
    w = (dane.get("modele") or {}).get(repo_id)
    if not w or w.get("stan") == "blad" or w.get("rewizja_lokalna") != meta.get("rewizja"):
        return None
    return w
