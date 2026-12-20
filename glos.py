"""Głos: katalog modeli audio.cpp (rozpoznawanie mowy - Parakeet, D84; czytanie odpowiedzi - modele do wyboru, D103)
i przygotowanie tekstu oraz nagrań; same serwery audio.cpp - mowa.py.

Modele głosowe leżą w modele/glos/ (struktura pamięci podręcznej HF); instaluje je ten sam
proces co modele czatu (pobieranie.py), z weryfikacją SHA-256.
"""
import io
import json
import os
import re
import secrets
import shutil
import wave
from datetime import datetime
from pathlib import Path

import modele

# D55: głos z emocjami - Chatterbox (audio.cpp, GGUF) mówi barwą z próbki WAV w glosy/ (pochodzenie: glosy/README.md)
# D84: rozpoznawanie mowy - Parakeet TDT 0.6B v3 (NVIDIA, CC-BY-4.0, 25 języków europejskich, w tym polski)
REPO_MOWY = "audio-cpp/audio.cpp-gguf"
FOLDER_PROBEK = Path(__file__).resolve().parent / "glosy"
# próbki WAV dla modeli klonujących głos (Chatterbox, Audio8); teksty próbek - glosy/teksty.json (Audio8 ich wymaga)
GLOSY_CHATTERBOX = {"bas": "męski, bas", "baryton": "męski, baryton", "zenski": "kobiecy",
                    "student": "młody męski", "studentka": "młody kobiecy"}
GLOSY_PROBEK = GLOSY_CHATTERBOX
# D103: wbudowane głosy Supertonic 3 (zasoby voice_style_* w pliku GGUF)
GLOSY_SUPERTONIC = {**{f"M{i}": f"męski {i}" for i in range(1, 6)}, **{f"F{i}": f"kobiecy {i}" for i in range(1, 6)}}

# Modele audio.cpp. Czytanie odpowiedzi (D103): pomiar 2026-11-14 na karcie 4 GB / procesorze 10-rdzeniowym, zdanie 7-8 s mowy;
# „karta”/„procesor” - gdzie liczy; rtf - czas syntezy / czas mowy po rozgrzaniu.
MODELE_MOWY = {
    "chatterbox": {"plik": "Chatterbox-GGUF/chatterbox-q8_0.gguf", "opis": "głos z emocjami (Chatterbox)",
                   "nazwa": "Chatterbox Q8", "rozmiar": 2_088_000_000, "rodzina": "chatterbox", "zadanie": "clon",
                   "glosy": GLOSY_PROBEK, "domyslne": {"m": "baryton", "k": "zenski"}, "emocje": True,
                   "urzadzenie": "karta", "karta_gb": 2.9, "rtf": 0.5, "oryginaly": ["ResembleAI/chatterbox"],
                   "info": "Mówi z emocjami, barwą Twoich próbek głosu. 2,1 GB na dysku, ok. 2,8 GB karty - "
                           "w trakcie czytania model czatu działa na procesorze."},
    "supertonic": {"plik": "Supertonic-3-GGUF/supertonic-3-q8_0.gguf", "opis": "Supertonic 3",
                   "nazwa": "Supertonic 3 Q8", "rozmiar": 454_076_228, "rodzina": "supertonic", "zadanie": "tts",
                   "glosy": GLOSY_SUPERTONIC, "domyslne": {"m": "M1", "k": "F1"}, "emocje": False,
                   "urzadzenie": "procesor", "rtf": 0.22, "oryginaly": ["Supertone/supertonic-3"],
                   "info": "Bardzo szybki, 10 wbudowanych głosów, bez emocji. 0,45 GB; liczy na procesorze "
                           "(zdanie w ok. 1,7 s), więc karta zostaje w całości dla modelu czatu."},
    "audio8": {"repo": "audio-cpp/Audio8-TTS-Realistic-0.6b-GGUF", "plik": "audio8-tts-realistic-0.6b-q8_0.gguf",
               "opis": "Audio8 TTS Realistic", "nazwa": "Audio8 TTS Realistic 0.6B Q8", "rozmiar": 1_430_000_000,
               "rodzina": "audio8_tts", "zadanie": "tts", "glosy": GLOSY_PROBEK, "domyslne": {"m": "baryton", "k": "zenski"},
               "emocje": False, "tekst_probki": True, "urzadzenie": "karta", "karta_gb": 3.5, "rtf": 0.5,
               "oryginaly": ["Edge0/Audio8-TTS-Realistic-0.6b"],
               "info": "Naturalna mowa barwą Twoich próbek głosu, bez suwaka emocji. 1,4 GB na dysku, ok. 3,5 GB karty "
                       "(prawie cała karta 4 GB) - w trakcie czytania model czatu działa na procesorze."},
    "parakeet": {"plik": "Parakeet-TDT-0.6B-v3-GGUF/parakeet-tdt-0.6b-v3-q8_0.gguf",
                 "opis": "rozpoznawanie mowy (Parakeet TDT 0.6B v3)", "rozmiar": 915_000_000,
                 "rodzina": "parakeet_tdt", "zadanie": "asr"},
}
DOMYSLNY_MODEL_CZYTANIA = "chatterbox"


def modele_czytania() -> dict:
    """Modele, którymi można czytać odpowiedzi (bez rozpoznawania mowy)."""
    return {n: i for n, i in MODELE_MOWY.items() if i["zadanie"] != "asr"}


WSZYSTKIE_GLOSY = sorted({g for i in modele_czytania().values() for g in i["glosy"]})


def dopasuj_wynik(wynik: dict, sprzet: dict) -> dict:
    """Wynik wyszukiwarki (zadanie Mowa) -> model czytania, który go uruchamia w audio.cpp: paczka GGUF albo jej
    oryginał (D103, jak muzyka w D96). Inne modele zostają „jeszcze nieobsługiwane”."""
    from pamiec import GB, dopasowanie

    id_ = next((n for n, i in modele_czytania().items()
                if wynik["id"] in {*i.get("oryginaly", []), i.get("repo")} - {None, REPO_MOWY}), None)
    if id_ is None:
        return wynik
    i = MODELE_MOWY[id_]
    pamiec = int(i.get("karta_gb", 0) * GB) if i["urzadzenie"] == "karta" else 0
    ocena = dopasowanie(pamiec, sprzet) if pamiec else "ok"
    return {**wynik, "nieobslugiwany": None, "glos": id_, "biblioteka": "audio.cpp", "rozmiar": i["rozmiar"],
            "pamiec": pamiec or None, "dopasowanie": ocena}


def glos_modelu(model: str, glos_: str, plec: str = "m") -> str:
    """Głos z ustawień albo - gdy wybrany model go nie ma (np. „baryton” w Supertonicu) - jego domyślny dla płci."""
    info = MODELE_MOWY[model]
    return glos_ if glos_ in info["glosy"] else info["domyslne"].get(plec, next(iter(info["glosy"])))


def tekst_probki(glos_: str) -> str:
    """Co mówi próbka głosu (Audio8 klonuje głos tylko z tekstem próbki)."""
    teksty = json.loads((FOLDER_PROBEK / "teksty.json").read_text(encoding="utf-8"))
    if glos_ in teksty:
        return teksty[glos_]
    if glos_ in (wlasne := wlasne_glosy()):
        return wlasne[glos_]["tekst"]
    raise BladGlosu(f"Brak tekstu próbki głosu „{glos_}” w glosy/teksty.json.")


# --- własne głosy (6.5a.15, D117) ---

WBUDOWANE_PROBKI = dict(GLOSY_PROBEK)
# audio.cpp czyta próbki z jednego folderu: app.py ustawia dane/glosy (wbudowane kopiowane przy starcie + własne)
FOLDER_GLOSOW = FOLDER_PROBEK
MAKS_WLASNYCH = 10
SEKUNDY_PROBKI = (5, 30)  # zalecane 10–20 s
CZESTOTLIWOSC_PROBKI = 24_000  # jak wbudowana próbka żeńska


def wlasne_glosy() -> dict:
    """{id: {nazwa, tekst, sekundy, dodano}} z dane/glosy/wlasne.json."""
    try:
        return json.loads((FOLDER_GLOSOW / "wlasne.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _odswiez_liste(wlasne: dict) -> None:
    # shortcut: wspólny słownik GLOSY_PROBEK zmieniany w miejscu - widzą go MODELE_MOWY i lista głosów w Rodzajach;
    # gdyby własne głosy miały różnić się między modelami, zamienić na funkcję zwracającą głosy modelu
    for k in [k for k in GLOSY_PROBEK if k not in WBUDOWANE_PROBKI]:
        del GLOSY_PROBEK[k]
    GLOSY_PROBEK.update({k: v["nazwa"] for k, v in wlasne.items()})


def _zapisz_wlasne(wlasne: dict) -> None:
    (FOLDER_GLOSOW / "wlasne.json").write_text(json.dumps(wlasne, ensure_ascii=False, indent=1), encoding="utf-8")
    _odswiez_liste(wlasne)


def przygotuj_folder_glosow(folder: Path) -> None:
    """Folder próbek dla audio.cpp: kopie wbudowanych (glosy/) i własne nagrania użytkownika."""
    global FOLDER_GLOSOW
    FOLDER_GLOSOW = Path(folder)
    FOLDER_GLOSOW.mkdir(parents=True, exist_ok=True)
    if FOLDER_GLOSOW != FOLDER_PROBEK:
        for probka in FOLDER_PROBEK.glob("*.wav"):
            cel = FOLDER_GLOSOW / probka.name
            if not cel.exists() or cel.stat().st_size != probka.stat().st_size:
                shutil.copyfile(probka, cel)
    _odswiez_liste(wlasne_glosy())


def dodaj_glos(audio: bytes, nazwa: str, tekst: str) -> str:
    """Nagranie (webm, wav, mp3…) -> próbka WAV 24 kHz mono w FOLDER_GLOSOW; zwraca id głosu."""
    wlasne = wlasne_glosy()
    if len(wlasne) >= MAKS_WLASNYCH:
        raise BladGlosu(f"Można mieć najwyżej {MAKS_WLASNYCH} własnych głosów. Usuń któryś, żeby dodać nowy.")
    wav, sekundy = nagranie_wav(audio, CZESTOTLIWOSC_PROBKI)
    od, do = SEKUNDY_PROBKI
    if not od <= sekundy <= do:
        raise BladGlosu(f"Próbka ma {sekundy:.0f} s, a potrzeba od {od} do {do} s mowy (najlepiej 10–20 s).")
    id_ = f"wlasny-{secrets.token_hex(4)}"
    (FOLDER_GLOSOW / f"{id_}.wav").write_bytes(wav)
    wlasne[id_] = {"nazwa": nazwa, "tekst": tekst, "sekundy": round(sekundy, 1),
                   "dodano": datetime.now().isoformat(timespec="minutes")}
    _zapisz_wlasne(wlasne)
    return id_


def probka_wlasna(id_: str) -> Path:
    if id_ not in wlasne_glosy():
        raise BladGlosu("Nie ma takiego głosu.")
    return FOLDER_GLOSOW / f"{id_}.wav"


def usun_glos(id_: str) -> None:
    wlasne = wlasne_glosy()
    if wlasne.pop(id_, None) is None:
        raise BladGlosu("Nie ma takiego głosu.")
    (FOLDER_GLOSOW / f"{id_}.wav").unlink(missing_ok=True)
    _zapisz_wlasne(wlasne)

MAKS_AUDIO = 25 * 1024**2


class BladGlosu(Exception):
    """Błąd z komunikatem dla użytkownika."""


# --- instalowane modele głosowe ---

def folder_glosu(folder_modeli: Path) -> Path:
    return Path(folder_modeli) / "glos"


def sciezka_mowy(folder_modeli: Path, nazwa: str) -> Path | None:
    """Plik GGUF modelu mowy z emocjami (duże repo, pobieramy jeden plik - szukamy we wszystkich rewizjach)."""
    info = MODELE_MOWY.get(nazwa)
    if info is None:
        return None
    repo = modele.folder_repo(folder_glosu(folder_modeli), info.get("repo", REPO_MOWY))
    for snapshot in sorted((repo / "snapshots").glob("*"), key=lambda p: p.stat().st_mtime, reverse=True):
        if (snapshot / info["plik"]).is_file():
            return snapshot / info["plik"]
    return None


def wzorce_instalacji(rodzaj: str, nazwa: str) -> tuple[str, list[str]]:
    """(repo, wzorce plików) dla procesu instalacji."""
    if rodzaj == "mowa" and nazwa in MODELE_MOWY:
        return MODELE_MOWY[nazwa].get("repo", REPO_MOWY), [MODELE_MOWY[nazwa]["plik"]]
    raise BladGlosu(f"Nieznany model głosowy: {rodzaj}/{nazwa}")


def usun(folder_modeli: Path, rodzaj: str, nazwa: str) -> None:
    plik = sciezka_mowy(folder_modeli, nazwa) if rodzaj == "mowa" else None
    if plik is None:
        raise BladGlosu("Ten model mowy nie jest zainstalowany.")
    # repo audio.cpp ma wiele modeli: usuwamy tylko ten plik (dowiązanie i blob, na który wskazuje)
    cel = Path(os.path.realpath(plik))
    plik.unlink(missing_ok=True)
    if cel != plik and cel.exists():
        cel.unlink()


def stan_instalacji(folder_modeli: Path) -> dict:
    return {
        "mowa": {n: {"zainstalowany": sciezka_mowy(folder_modeli, n) is not None, "opis": i["opis"],
                     "rozmiar": i["rozmiar"]} for n, i in MODELE_MOWY.items()},
        "glosy_chatterbox": GLOSY_CHATTERBOX,
        # D103: modele czytania do wyboru w Ustawieniach → Głos
        "czytanie": [{"id": n, "zainstalowany": sciezka_mowy(folder_modeli, n) is not None,
                      **{k: i[k] for k in ("nazwa", "rozmiar", "info", "urzadzenie", "emocje", "glosy")}}
                     for n, i in modele_czytania().items()],
    }


# --- przygotowanie tekstu do czytania ---

# D79: krótki opis emocji albo gestu w nawiasie lub gwiazdkach: „(śmieje się)”, „(ha ha)”, „*zastanawia się*”.
# Zwykłe nawiasy („(np. 5 kg)”, „(Strengths)”) i wyróżnienia („*bardzo*”) zostają. Ta sama reguła: static/app.js.
CZASOWNIKI_DIDASKALIOW = (
    "śmieje śmieję uśmiecha uśmiecham chichocze chichoczę rechocze parska parskam wzdycha wzdycham pyta pytam mówi "
    "mówię szepcze szepczę mruga mrugam przytula przytulam całuje całuję kiwa kiwam patrzy patrzę zerka zerkam "
    "zastanawia zastanawiam krzyczy krzyczę płacze płaczę rumieni rumienię puszcza puszczam ziewa ziewam macha macham "
    "wzrusza wzruszam mruczy mruczę klaszcze klaszczę przewraca przewracam drapie drapię kręci kręcę marszczy marszczę "
    "chrząka chrząkam szlocha cmoka cmokam laughs smiles sighs giggles winks").split()
WTRACENIE = re.compile(r"\s*(?:\(([^()\n]{1,60})\)|(?<![*\w])\*([^*\n]{1,60})\*(?![*\w]))")


def _didaskalia(tresc: str) -> bool:
    t = tresc.strip().lower()
    slowa = re.findall(r"[^\W\d_]+", t)
    if not slowa or len(slowa) > 6 or re.search(r"\d", t):
        return False
    if all(re.fullmatch(r"(?:ha|he|hi|cha|hah)+", s) for s in slowa):
        return True  # „ha ha”, „hahaha”, „hehe”
    return slowa[0] in CZASOWNIKI_DIDASKALIOW or any(s in ("się", "śmiech", "uśmiech", "westchnienie", "śmiechem")
                                                    for s in slowa)


def bez_didaskaliow(tekst: str) -> str:
    """Tekst bez opisów emocji i gestów w nawiasach i gwiazdkach (D79); kod (``` i `…`) bez zmian."""
    czesci = re.split(r"(```.*?(?:```|$)|`[^`\n]*`)", tekst, flags=re.S)
    wynik = "".join(c if i % 2 else WTRACENIE.sub(lambda m: "" if _didaskalia(m.group(1) or m.group(2)) else m.group(0), c)
                    for i, c in enumerate(czesci))
    return re.sub(r"[ \t]+([,.!?…])", r"\1", wynik).strip() if wynik != tekst else tekst


def tekst_do_czytania(markdown: str) -> str:
    """Odpowiedź modelu (Markdown) jako zwykły tekst dla syntezy: bez kodu, linków i znaczników."""
    t = re.sub(r"```.*?(```|$)", " Fragment kodu pominięty. ", bez_didaskaliow(markdown), flags=re.S)
    t = re.sub(r"`([^`]*)`", r"\1", t)
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", t)                    # obrazki
    t = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", t)                  # [tekst](adres) -> tekst
    t = re.sub(r"https?://\S+", " link ", t)
    t = re.sub(r"^\s{0,3}#{1,6}\s*", "", t, flags=re.M)            # nagłówki
    t = re.sub(r"^\s*>\s?", "", t, flags=re.M)                       # cytaty
    t = re.sub(r"^\s*[-*+]\s+", "", t, flags=re.M)                   # punkty listy
    t = re.sub(r"^\s*\|?\s*:?-{3,}.*$", "", t, flags=re.M)           # linie oddzielające w tabelach
    t = t.replace("|", ", ")
    t = re.sub(r"(\*\*|__|\*|_|~~)(.+?)\1", r"\2", t)               # pogrubienia, kursywa
    t = re.sub(r"<[^>]+>", " ", t)
    t = re.sub(r"[ \t]+", " ", t)
    return re.sub(r"\n{2,}", "\n", t).strip()


def podziel_na_fragmenty(tekst: str, maks: int = 300) -> list[str]:
    """Fragmenty do kolejnego czytania (pierwszy dźwięk szybko); dzielone na granicach zdań."""
    fragmenty, biezacy = [], ""
    for zdanie in re.split(r"(?<=[.!?…:;])\s+|\n+", tekst):
        zdanie = zdanie.strip()
        if not zdanie:
            continue
        while len(zdanie) > maks:  # bardzo długie zdanie: tniemy na przecinkach/spacjach
            ciecie = max(zdanie.rfind(",", 0, maks), zdanie.rfind(" ", 0, maks))
            ciecie = ciecie if ciecie > maks // 3 else maks
            if biezacy:
                fragmenty.append(biezacy)
                biezacy = ""
            fragmenty.append(zdanie[:ciecie + 1].strip())
            zdanie = zdanie[ciecie + 1:].strip()
        if biezacy and len(biezacy) + 1 + len(zdanie) > maks:
            fragmenty.append(biezacy)
            biezacy = zdanie
        else:
            biezacy = f"{biezacy} {zdanie}".strip()
    if biezacy:
        fragmenty.append(biezacy)
    return fragmenty


# --- nagranie do rozpoznania (D84) ---

CZESTOTLIWOSC = 16_000


def nagranie_16k(audio: bytes) -> tuple[bytes, float]:
    """Nagranie z przeglądarki (webm/opus, wav…) jako WAV 16 kHz mono i jego długość w sekundach.
    Parakeet przyjmuje różne częstotliwości, ale 16 kHz to jego natywna - a dekodowanie webm i tak jest po naszej stronie."""
    return nagranie_wav(audio, CZESTOTLIWOSC)


def nagranie_wav(audio: bytes, czestotliwosc: int) -> tuple[bytes, float]:
    """Nagranie (webm/opus, wav, mp3…) jako WAV mono o danej częstotliwości i jego długość w sekundach."""
    import av

    if not audio:
        raise BladGlosu("Brak nagrania.")
    if len(audio) > MAKS_AUDIO:
        raise BladGlosu("Nagranie jest za długie.")
    try:
        przelicz = av.AudioResampler(format="s16", layout="mono", rate=czestotliwosc)
        with av.open(io.BytesIO(audio)) as plik:
            pcm = b"".join(bytes(k.planes[0])[: k.samples * 2] for ramka in plik.decode(audio=0)
                           for k in przelicz.resample(ramka))
            pcm += b"".join(bytes(k.planes[0])[: k.samples * 2] for k in przelicz.resample(None))
    except Exception as e:  # noqa: BLE001 - uszkodzone albo nieobsługiwane nagranie
        raise BladGlosu(f"Nie udało się odczytać nagrania: {e}") from e
    wynik = io.BytesIO()
    with wave.open(wynik, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(czestotliwosc)
        w.writeframes(pcm)
    return wynik.getvalue(), len(pcm) / 2 / czestotliwosc
