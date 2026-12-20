"""CzatAI: serwer FastAPI (API + interfejs w przeglądarce).

Uruchomienie: python app.py  (albo start.bat). Serwer słucha wyłącznie na 127.0.0.1.
"""
import os

# D7: bez telemetrii (przed importem transformers / huggingface_hub). Ładowanie modelu
# nie łączy się z siecią dzięki local_files_only=True w silniku; sieć służy tylko
# wyszukiwaniu i instalacji modeli (ta działa w osobnym procesie - pobieranie.py).
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

import argparse  # noqa: E402
import base64  # noqa: E402
import asyncio  # noqa: E402
import json  # noqa: E402
import re  # noqa: E402
import secrets  # noqa: E402
import shutil  # noqa: E402
import socket  # noqa: E402
import struct  # noqa: E402
import subprocess  # noqa: E402
import sys  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402
import webbrowser  # noqa: E402
import zipfile  # noqa: E402
from datetime import datetime  # noqa: E402
from pathlib import Path  # noqa: E402
from typing import Annotated, Literal  # noqa: E402

import psutil  # noqa: E402
from fastapi import FastAPI, HTTPException, Query, Request  # noqa: E402
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response, StreamingResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from huggingface_hub import HfApi  # noqa: E402
from huggingface_hub.errors import HfHubHTTPError, RepositoryNotFoundError  # noqa: E402
from pydantic import AfterValidator, BaseModel, Field, StringConstraints, field_validator  # noqa: E402
from starlette.background import BackgroundTask  # noqa: E402
from starlette.concurrency import iterate_in_threadpool, run_in_threadpool  # noqa: E402

import aktualizacje  # noqa: E402
import civitai  # noqa: E402
import glos as glos_  # noqa: E402
import internet  # noqa: E402
import karta  # noqa: E402
import llama_serwer  # noqa: E402
import modele  # noqa: E402
import modelscope  # noqa: E402
import mowa  # noqa: E402
import platforma  # noqa: E402
import pliki as pliki_  # noqa: E402
import pobieranie  # noqa: E402
import rodzaje  # noqa: E402
import streszczenie as streszczenie_  # noqa: E402
import grafika  # noqa: E402
import lora as lora_  # noqa: E402
import media_czat  # noqa: E402
import muzyka as muzyka_  # noqa: E402
import fakty as fakty_  # noqa: E402
import cykliczne  # noqa: E402
import openai_api  # noqa: E402
import wektory as wektory_  # noqa: E402
import studio  # noqa: E402
import zadania  # noqa: E402
import sprzet as sprzet_  # noqa: E402
from baza import SEKRETY, ZLA_KOPIA, Baza, tytul_z_tekstu  # noqa: E402
import silnik as silnik_  # noqa: E402
from silnik import DOMYSLNE_PARAMETRY, BladSilnika, Silnik, Zajety, backend_dla  # noqa: E402

KATALOG = Path(__file__).resolve().parent
FOLDER_MODELI = KATALOG / "modele"
FOLDER_METADANYCH = KATALOG / "dane" / "modele"   # metadane z instalacji (szczegóły offline)
FOLDER_KART = KATALOG / "dane" / "karty"          # README i config.json oglądane w „Więcej”
PLIK_SPRZETU = KATALOG / "dane" / "sprzet.json"   # D25: profil sprzętu z pierwszego uruchomienia
PLIK_BAZY = KATALOG / "dane" / "czatai.db"        # rozmowy, szablony, ustawienia
PLIK_AKTUALIZACJI = KATALOG / "dane" / "aktualizacje.json"  # D75: wynik sprawdzania aktualizacji modeli
HOST = "127.0.0.1"
PORT = 8000

DOMYSLNY_PROMPT = "Odpowiadaj zawsze w języku polskim."  # D19
DOMYSLNE_USTAWIENIA = {
    "folder_modeli": str(FOLDER_MODELI),
    "hf_token": "",
    "civitai_klucz": "",  # D93: opcjonalny klucz API Civitai
    "kwantyzacja": "auto",
    "max_kontekst": 8192,
    "parametry": dict(DOMYSLNE_PARAMETRY),
    "prompt": DOMYSLNY_PROMPT,
    "motyw": "ciemny",
    "akcent": "niebieski",
    # głos (D29-D33)
    "glos_jezyk": "pl",
    "glos_tempo": 1.0,  # tempo odtwarzania w przeglądarce (bez zmiany wysokości głosu)
    "glos_czytaj_auto": False,
    # D56: zwykła rozmowa ma własny głos i poziom emocji; D103: model czytania do wyboru
    "glos_model": glos_.DOMYSLNY_MODEL_CZYTANIA,
    "glos_zwykly": "baryton",
    "glos_emocje": 0.6,
    "glos_na_biezaco": True,     # czytanie zdanie po zdaniu w trakcie pisania odpowiedzi
    "glos_ukryj_tekst": False,   # w rozmowie głosowej odpowiedzi się zapisują, ale nie są widoczne
    "glos_pauza": 1.2,           # rozmowa głosowa: tyle sekund ciszy kończy wypowiedź
    "internet": False,  # D42: dostęp modelu do internetu (narzędzia), domyślnie wyłączony
    "kalkulator": True,  # D112: kalkulator jako narzędzie modelu
    "okno_przegladarka": False,  # D83: True - przeglądarka zamiast okna CzatAI (zmiana od następnego uruchomienia)
    # D53: rodzaje rozmowy (imię, płeć, głos, emocje, opis relacji) i forma zwracania się do użytkownika
    "rodzaje": rodzaje.DOMYSLNE_RODZAJE,
    "rozmowa_forma": "n",
    "o_mnie": "",  # D67: notatka użytkownika o sobie, w prompcie systemowym każdej rozmowy
    # D92: ostatnio użyte w Studio modele - nimi model czatu tworzy obrazy i utwory w rozmowie
    "studio_obraz": None,
    "studio_muzyka": None,
    "ostatnia_kopia": "",  # 6.5a.1: kiedy ostatnio pobrano kopię zapasową (tylko do wyświetlenia)
    "cykliczne": [],  # 6.5a.13 (D114): zadania cykliczne
    "cykliczne_stan": {},  # {id: {"ostatnio", "rozmowa", "blad"}} - pisze tylko harmonogram
    "api_wlaczone": False,  # 6.5a.14 (D116): API zgodne z OpenAI pod /v1
    "api_klucz": "",  # powstaje przy pierwszym włączeniu; sekret (baza.SEKRETY)
}

app = FastAPI(title="CzatAI", docs_url=None, redoc_url=None)


@app.middleware("http")
async def straz_hosta(request: Request, wywolaj):
    """Ochrona API przed stronami z internetu otwartymi w tej samej przeglądarce.

    Host spoza listy = DNS rebinding (obca domena wskazująca na 127.0.0.1) - 400. Obcy Origin - 403.
    Żądania zmieniające stan wymagają nagłówka X-CzatAI: obca strona nie może go wysłać bez zgody
    CORS, której serwer nie udziela. Awaryjne wyłączenie: zmienna środowiskowa CZATAI_BEZ_STRAZY=1.
    """
    if os.environ.get("CZATAI_BEZ_STRAZY") != "1":
        dozwolone = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
        if request.headers.get("host", "").lower() not in dozwolone:
            return JSONResponse({"detail": "Nieprawidłowy nagłówek Host."}, status_code=400)
        origin = request.headers.get("origin")
        # D116: API dla innych programów - zamiast X-CzatAI klucz (openai_api), a przeglądarka nigdy, nawet ze swojej strony
        api = request.url.path.startswith("/v1/")
        if origin is not None and (api or origin.lower() not in {f"http://{h}" for h in dozwolone}):
            return JSONResponse({"detail": "Żądanie z obcej strony zostało odrzucone."}, status_code=403)
        if not api and request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get("x-czatai") != "1":
            return JSONResponse({"detail": "Brak nagłówka X-CzatAI - żądanie odrzucone."}, status_code=403)
    odpowiedz = await wywolaj(request)
    if not request.url.path.startswith("/api/"):
        # pliki interfejsu: bez tego przeglądarka po aktualizacji łączyła stary app.js z nowym index.html
        odpowiedz.headers.setdefault("Cache-Control", "no-cache")
    return odpowiedz


silnik = Silnik()
hf = HfApi()
menedzer = pobieranie.MenedzerPobierania(FOLDER_MODELI, FOLDER_METADANYCH)
instalator_llama = llama_serwer.Instalator(KATALOG / "dane")  # silnik GGUF (D39)
instalator_mowy = llama_serwer.Instalator(KATALOG / "dane", llama_serwer.MOWA)  # głos z emocjami (D55)
serwer_mowy = mowa.SerwerMowy(KATALOG / "dane", FOLDER_MODELI)
# D84: rozpoznawanie mowy na karcie zintegrowanej albo procesorze - karta osobna zostaje dla czatu i głosu
rozpoznawanie = mowa.SerwerRozpoznawania(KATALOG / "dane", FOLDER_MODELI)
# D86: grafika - sd.cpp CUDA 12 instalowany razem z pierwszym modelem; modele w <folder modeli>/grafika
instalator_grafiki = llama_serwer.Instalator(KATALOG / "dane", llama_serwer.GRAFIKA)
FOLDER_OPISOW_GRAFIKI = FOLDER_METADANYCH / "grafika"
FOLDER_OPISOW_LORA = FOLDER_METADANYCH / "grafika-lora"  # M1b (D89)
FOLDER_OPISOW_POWIEKSZANIA = FOLDER_METADANYCH / "grafika-powiekszanie"  # D120: model ESRGAN poza listą modeli Studio
serwer_grafiki = studio.SerwerGrafiki(KATALOG / "dane", FOLDER_MODELI / "grafika")
instalacja_grafiki = grafika.Instalacja(menedzer, instalator_grafiki, FOLDER_MODELI / "grafika", FOLDER_OPISOW_GRAFIKI)
galeria = studio.Galeria(KATALOG / "dane" / "media" / "obrazy")
# M3 (D90): muzyka w audio.cpp (ten sam program co głos), modele w <folder modeli>/muzyka
serwer_muzyki = muzyka_.SerwerMuzyki(KATALOG / "dane", FOLDER_MODELI / "muzyka")
# D109: wyszukiwanie w plikach rozmowy po znaczeniu (bge-m3 na procesorze), indeks w dane/wektory.db
wyszukiwanie = wektory_.Wyszukiwanie(wektory_.SerwerWektorow(KATALOG / "dane", FOLDER_MODELI),
                                     wektory_.Indeks(KATALOG / "dane" / "wektory.db"))
instalacja_muzyki = grafika.Instalacja(menedzer, instalator_mowy, FOLDER_MODELI / "muzyka", FOLDER_METADANYCH / "muzyka")
galeria_dzwiekow = studio.Galeria(KATALOG / "dane" / "media" / "dzwieki", ".wav")
# Odinstalowanie, ładowanie i instalacja tego samego modelu wykluczają się - sprawdzenie
# „czy model jest w użyciu” i sama operacja muszą przebiec bez wtrącenia innego żądania.
_blokada_repo = threading.Lock()
_baza: Baza | None = None


def baza() -> Baza:
    global _baza
    if _baza is None:
        _baza = Baza(PLIK_BAZY)
    return _baza


def ustawienia() -> dict:
    u = baza().ustawienia(DOMYSLNE_USTAWIENIA)
    u["rodzaje"] = rodzaje.bez_starych_opisow(u["rodzaje"])  # D79: bez „(hahaha)” z dawnego opisu domyślnego
    return u


def token_hf() -> str | None:
    """Token HF z ustawień. Używany WYŁĄCZNIE dla modeli gated - reszta zapytań jest anonimowa."""
    return ustawienia()["hf_token"] or None


def klucz_civitai() -> str | None:
    """D93: klucz API Civitai z ustawień - wysyłany tylko do civitai.com (nigdy po przekierowaniu na serwer plików)."""
    return ustawienia()["civitai_klucz"] or None


HF_TOKEN = False  # wyszukiwanie i modele bez bramki: zawsze anonimowo


# --- modele danych ---

MAKS_OBRAZOW = 8  # D76: na jedną wiadomość
POCZATKI_OBRAZOW = {"jpeg": (b"\xff\xd8\xff",), "png": (b"\x89PNG\r\n\x1a\n",), "gif": (b"GIF87a", b"GIF89a"),
                    "webp": (b"RIFF",)}


def _sprawdz_obraz(dane: str) -> str:
    """Obraz jako data URL z przeglądarki: typ zgodny z zawartością pliku (parser C++ dostaje tylko prawdziwe obrazy)."""
    m = re.fullmatch(r"data:image/(jpeg|png|gif|webp);base64,([A-Za-z0-9+/]+={0,2})", dane)
    if not m:
        raise ValueError("obraz musi być plikiem JPEG, PNG, GIF albo WebP")
    poczatek = base64.b64decode(m[2][:64] + "=" * (-len(m[2][:64]) % 4))
    if not poczatek.startswith(POCZATKI_OBRAZOW[m[1]]) or (m[1] == "webp" and poczatek[8:12] != b"WEBP"):
        raise ValueError("zawartość pliku nie jest obrazem podanego typu")
    return dane


Obraz = Annotated[str, StringConstraints(max_length=6_000_000), AfterValidator(_sprawdz_obraz)]

# D94: nagrania w wiadomości - przeglądarka zamienia każdy plik i nagranie z mikrofonu na WAV 16 kHz mono 16 bit
MAKS_NAGRAN = 3
MAKS_SEKUND_NAGRAN = 300  # razem w jednej wiadomości (decyzja użytkownika: do 3 nagrań, razem 5 minut)
BAJTY_SEKUNDY_WAV = 32000


def _sprawdz_nagranie(dane: str) -> str:
    """WAV PCM 16 kHz mono 16 bit jako data URL - koder dźwięku w llama-server dostaje tylko taki plik."""
    m = re.fullmatch(r"data:audio/wav;base64,([A-Za-z0-9+/]+={0,2})", dane)
    if not m:
        raise ValueError("nagranie musi być plikiem WAV")
    naglowek = base64.b64decode(m[1][:64])
    if len(naglowek) < 44 or naglowek[:4] != b"RIFF" or naglowek[8:16] != b"WAVEfmt " or naglowek[36:40] != b"data":
        raise ValueError("zawartość nie jest plikiem WAV")
    if struct.unpack("<HHI", naglowek[20:28]) + struct.unpack("<H", naglowek[34:36]) != (1, 1, 16000, 16):
        raise ValueError("nagranie musi być w formacie WAV 16 kHz mono 16 bit")
    return dane


def sekundy_nagrania(dane: str) -> float:
    return max(0, len(dane.split(",", 1)[-1]) * 3 / 4 - 44) / BAJTY_SEKUNDY_WAV


Nagranie = Annotated[str, StringConstraints(max_length=12_900_000), AfterValidator(_sprawdz_nagranie)]


class Wiadomosc(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str
    obrazy: list[Obraz] = Field(default_factory=list, max_length=MAKS_OBRAZOW)  # D76: obrazy wiadomości użytkownika
    nagrania: list[Nagranie] = Field(default_factory=list, max_length=MAKS_NAGRAN)  # D94: nagrania dla modelu z dźwiękiem

    @field_validator("nagrania")
    @classmethod
    def _dlugosc_nagran(cls, nagrania: list[str]) -> list[str]:
        if sum(map(sekundy_nagrania, nagrania)) > MAKS_SEKUND_NAGRAN + 1:
            raise ValueError(f"nagrania w jednej wiadomości mogą trwać razem najwyżej {MAKS_SEKUND_NAGRAN // 60} minut")
        return nagrania


class Parametry(BaseModel):
    temperature: float = Field(DOMYSLNE_PARAMETRY["temperature"], ge=0, le=2)
    top_p: float = Field(DOMYSLNE_PARAMETRY["top_p"], gt=0, le=1)
    top_k: int = Field(DOMYSLNE_PARAMETRY["top_k"], ge=0, le=1000)
    max_new_tokens: int = Field(DOMYSLNE_PARAMETRY["max_new_tokens"], ge=1, le=16384)
    repetition_penalty: float = Field(DOMYSLNE_PARAMETRY["repetition_penalty"], ge=1, le=2)
    myslenie: bool = False  # 6.5a.6: myślenie przed odpowiedzią


MAKS_STRESZCZENIA = 20_000  # znaków
MAKS_WIADOMOSCI = 5000  # ochrona przed żądaniem, które zajęłoby serwer samym liczeniem tokenów


# '' = zwykła rozmowa (D53), rodzaje wbudowane i własne postacie „wlasna-…” (D69)
Rodzaj = Annotated[str, StringConstraints(pattern=rodzaje.WZOR_RODZAJU)]
RodzajUstawien = Annotated[str, StringConstraints(pattern=rodzaje.WZOR_RODZAJU, min_length=1)]  # poza klasą: pole „rodzaje” przesłoniłoby moduł


class CzatZadanie(BaseModel):
    wiadomosci: list[Wiadomosc] = Field(max_length=MAKS_WIADOMOSCI)
    parametry: Parametry = Parametry()
    rodzaj: Rodzaj = ""
    streszczenie: str = Field("", max_length=MAKS_STRESZCZENIA)  # D66: zamiast pierwszych `streszczono` wiadomości
    streszczono: int = Field(0, ge=0)
    kontynuacja: str = Field("", max_length=200_000)  # D70: ucięta odpowiedź do dokończenia
    folder: str = Field("", max_length=500)  # D73: folder roboczy, gdy w rozmowie włączono „Korzystaj z plików”


class TokenyZadanie(BaseModel):
    wiadomosci: list[Wiadomosc] = Field(max_length=MAKS_WIADOMOSCI)
    rodzaj: Rodzaj = ""
    streszczenie: str = Field("", max_length=MAKS_STRESZCZENIA)
    streszczono: int = Field(0, ge=0)


DNI = ("poniedziałek", "wtorek", "środa", "czwartek", "piątek", "sobota", "niedziela")
MIESIACE = ("stycznia", "lutego", "marca", "kwietnia", "maja", "czerwca", "lipca", "sierpnia", "września",
            "października", "listopada", "grudnia")


def opis_chwili(teraz: datetime | None = None) -> str:
    """„niedziela, 2 listopada 2026, godz. 15:42” - bez zależności od ustawień regionalnych systemu."""
    t = teraz or datetime.now()
    return f"{DNI[t.weekday()]}, {t.day} {MIESIACE[t.month - 1]} {t.year}, godz. {t:%H:%M}"


def z_dodatkami(wiadomosci: list[dict], rodzaj: str) -> list[dict]:
    """Co aplikacja dokłada do rozmowy: rodzaj rozmowy (D53) i „O mnie” w prompcie systemowym,
    a aktualną datę i godzinę przy ostatniej wiadomości użytkownika (D67)."""
    u = ustawienia()
    if o_mnie := u["o_mnie"].strip():
        wiadomosci = rodzaje.z_rodzajem(wiadomosci, f"Osoba, z którą rozmawiasz, napisała o sobie (to jej słowa o niej, nie o Tobie):\n„{o_mnie}”")
    if rodzaj and rodzaje.dostepny(rodzaj, u["rodzaje"]):  # opis postaci po notatce, tuż przed rozmową: z odwrotną kolejnością model mylił imiona (pomiar D67)
        wiadomosci = rodzaje.z_rodzajem(wiadomosci, rodzaje.prompt_rodzaju(rodzaj, u["rodzaje"], u["rozmowa_forma"]))
    # data nie w prompcie systemowym: zmieniałaby początek promptu co minutę, a llama.cpp przelicza
    # od pierwszej różnicy (cache_prompt) - cała rozmowa od nowa przy każdej odpowiedzi
    if wiadomosci and wiadomosci[-1]["role"] == "user":
        wiadomosci = [*wiadomosci[:-1], {**wiadomosci[-1],
                                         "content": f"(Teraz jest {opis_chwili()}.)\n{wiadomosci[-1]['content']}"}]
    return wiadomosci


UDZIAL_PLIKOW = 0.35  # D73: najwyżej taka część promptu na fragmenty plików
ZNAKI_NA_TOKEN = 3  # ostrożnie: polski tekst to zwykle 3-4 znaki na token


def folder_rozmowy(sciezka: str) -> Path:
    try:
        return pliki_.folder_roboczy(sciezka)
    except pliki_.BladPlikow as e:
        raise HTTPException(422, str(e)) from None


def z_plikami(wiadomosci: list[dict], folder: str, parametry: dict) -> tuple[list[dict], list[dict]]:
    """D73: fragmenty plików pasujące do pytania - w ostatniej wiadomości użytkownika (jak data, D67), więc
    wcześniejsza część rozmowy zostaje w pamięci podręcznej promptu. Zwraca też źródła do pokazania."""
    if not folder or not wiadomosci or wiadomosci[-1]["role"] != "user":
        return wiadomosci, []
    pytania = [w["content"] for w in wiadomosci if w["role"] == "user"][-2:]  # „a punkt 3?” potrzebuje poprzedniego pytania
    budzet = int(silnik.limit_promptu(parametry) * UDZIAL_PLIKOW * ZNAKI_NA_TOKEN)
    tekst, zrodla = pliki_.fragmenty_do_pytania(folder_rozmowy(folder), "\n".join(pytania), budzet,
                                                wyszukiwanie.oceny)  # D109: po znaczeniu, gdy indeks gotowy
    if not tekst:
        return wiadomosci, []
    return [*wiadomosci[:-1], {**wiadomosci[-1], "content": f"{tekst}\n\nPytanie: {wiadomosci[-1]['content']}"}], zrodla


class ZaladujZadanie(BaseModel):
    model_id: str
    kwantyzacja: Literal["auto", "4bit", "8bit", "brak"] = "auto"
    na_procesorze: bool = False  # D56: czytanie włączone - karta zostaje dla głosu


class PobierzZadanie(BaseModel):
    repo_id: str = Field(pattern=r"^[\w.-]+/[\w.-]+$")
    zgoda_na_kod: bool = False
    plik_gguf: str | None = Field(None, max_length=300, pattern=r"^[^/\\]+\.gguf$")  # wybór z okna „Więcej”
    zrodlo: Literal["hf", "modelscope"] = "hf"  # D64
    obrazy: bool = True  # D76: z projektorem obrazu, jeśli repozytorium GGUF go ma (pole w „Więcej”)


class FolderZadanie(BaseModel):
    id: str | None = None


# --- obsługa błędów ---

@app.exception_handler(Zajety)
async def _zajety(request: Request, e: Zajety):
    if harmonogram.trwa and request.url.path.startswith("/api/czat"):  # D114: kto zajmuje model - i jak go zwolnić
        return JSONResponse({"detail": f"Model wykonuje teraz zadanie cykliczne „{harmonogram.trwa}”. "
                                       "Poczekaj chwilę albo kliknij Stop, żeby je przerwać."}, status_code=409)
    return JSONResponse({"detail": str(e)}, status_code=409)


@app.exception_handler(karta.KartaZajeta)
async def _karta_zajeta(request: Request, e: karta.KartaZajeta):
    return JSONResponse({"detail": str(e), "kod": "karta_zajeta", "czeka_na": e.czeka_na}, status_code=409)


@app.exception_handler(BladSilnika)
async def _blad_silnika(request: Request, e: BladSilnika):
    return JSONResponse({"detail": str(e)}, status_code=400)


@app.exception_handler(modele.BladModeli)
async def _blad_modeli(request: Request, e: modele.BladModeli):
    return JSONResponse({"detail": str(e)}, status_code=404)


@app.exception_handler(glos_.BladGlosu)
async def _blad_glosu(request: Request, e: glos_.BladGlosu):
    return JSONResponse({"detail": str(e)}, status_code=400)


@app.exception_handler(llama_serwer.BladLlama)
async def _blad_llama(request: Request, e: llama_serwer.BladLlama):
    return JSONResponse({"detail": str(e)}, status_code=409)


@app.exception_handler(pobieranie.Zajete)
async def _pobieranie_zajete(request: Request, e: pobieranie.Zajete):
    return JSONResponse({"detail": str(e)}, status_code=409)


def blad_sieci(e: Exception, serwis: str = "Hugging Face") -> HTTPException:
    """Błąd połączenia z Hugging Face albo ModelScope jako czytelna odpowiedź HTTP."""
    if isinstance(e, RepositoryNotFoundError) or getattr(e, "code", None) == 404:  # urllib (ModelScope)
        return HTTPException(404, f"Nie znaleziono modelu na {serwis}.")
    if isinstance(e, HfHubHTTPError):
        return HTTPException(502, f"Hugging Face zwrócił błąd: {e}")
    if isinstance(e, modelscope.BladModelScope):
        return HTTPException(502, str(e))
    return HTTPException(503, f"Brak połączenia z {serwis}. Wyszukiwanie wymaga internetu; czat działa normalnie.")


_profil: dict | None = None


def profil_sprzetu() -> dict:
    """D25: profil sprzętu z dane/sprzet.json; przy pierwszym uruchomieniu wykrywany i zapisywany."""
    global _profil
    if _profil is None:
        _profil = sprzet_.profil_przy_starcie(PLIK_SPRZETU)
    return _profil


def sprzet() -> dict:
    """Budżet pamięci do oceny dopasowania modeli: całkowita pamięć minus zajęta przez system."""
    return sprzet_.budzet(profil_sprzetu())


def sse(typ: str, dane) -> str:
    """Jedno zdarzenie Server-Sent Events; dane jako JSON, więc nowe linie są bezpieczne."""
    return f"event: {typ}\ndata: {json.dumps(dane, ensure_ascii=False)}\n\n"


# --- API: modele i silnik ---

@app.get("/api/modele")
def lista_modeli():
    aktywne = menedzer.aktywne
    FOLDER_MODELI.mkdir(exist_ok=True)
    lista = modele.lista_lokalnych(FOLDER_MODELI, FOLDER_METADANYCH, pomin={aktywne} if aktywne else None)
    stan_aktualizacji = aktualizacje.wczytaj(PLIK_AKTUALIZACJI)
    szybkosc = baza().szybkosc_modeli()  # 6.5a.17
    for m in lista:
        m["szybkosc"] = szybkosc.get(m["id"])
        m["aktualizacja"] = aktualizacje.dla_modelu(stan_aktualizacji, m["id"],
                                                    modele.wczytaj_metadane(FOLDER_METADANYCH, m["id"]))
    return {
        "modele": lista,
        "aktualizacje_sprawdzono": stan_aktualizacji.get("sprawdzono"),
        # D87: modele graficzne (osobna pamięć podręczna w <folder modeli>/grafika) w tej samej tabeli
        "grafika": grafika.zainstalowane(instalacja_grafiki.folder, FOLDER_OPISOW_GRAFIKI),
        "grafika_na_karcie": serwer_grafiki.model if serwer_grafiki.dziala else None,
        "lory": lora_.zainstalowane(instalacja_grafiki.folder, FOLDER_OPISOW_LORA),
        "muzyka": _modele_muzyki()["modele"],
        "powiekszanie": _model_powiekszania(),  # D120
        "zajete": modele.zajete_miejsce(FOLDER_MODELI) + modele.zajete_miejsce(instalacja_grafiki.folder),
        "wolne": psutil.disk_usage(str(FOLDER_MODELI)).free,
        "folder": str(FOLDER_MODELI),
    }


@app.get("/api/modele/szczegoly")
def szczegoly_modelu(id: str):
    return modele.szczegoly_lokalne(FOLDER_MODELI, FOLDER_METADANYCH, id, sprzet())


@app.get("/api/modele/ikona")
def ikona_modelu(id: str):
    """Logo twórcy modelu bazowego zapisane przy instalacji; 404 = interfejs pokaże monogram."""
    plik = modele.plik_ikony(FOLDER_METADANYCH, id)
    if plik is None:
        raise HTTPException(404, "Ten model nie ma ikony.")
    return Response(plik.read_bytes(), media_type=modele.ROZSZERZENIA_IKON[plik.suffix],
                    headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "no-cache"})


@app.delete("/api/modele/{repo_id:path}")
def odinstaluj(repo_id: str):
    with _blokada_repo:
        if silnik.model_id == repo_id and silnik.stan in ("laduje", "gotowy", "generuje"):
            raise HTTPException(409, "Ten model jest załadowany. Najpierw go wyładuj.")
        if menedzer.aktywne == repo_id:
            raise HTTPException(409, "Ten model jest właśnie instalowany. Najpierw anuluj instalację.")
        return {"zwolnione": modele.usun(FOLDER_MODELI, FOLDER_METADANYCH, repo_id)}


@app.post("/api/modele/pobierz", status_code=202)
def zainstaluj(z: PobierzZadanie):
    # proces instalacji użyje tokenu tylko wtedy, gdy model okaże się gated
    b = sprzet()
    with _blokada_repo:  # budżet karta + RAM: dobór pliku kwantyzacji, gdy repozytorium jest GGUF
        menedzer.start(z.repo_id, z_kodem=z.zgoda_na_kod, token=token_hf(), budzet_gguf=b["vram"] + b["ram"],
                       plik_gguf=z.plik_gguf, modelscope_=z.zrodlo == "modelscope", obrazy=z.obrazy)
    return menedzer.stan()


class AktualizacjaZadanie(BaseModel):
    repo_id: str = Field(pattern=r"^[\w.-]+/[\w.-]+$")


@app.post("/api/modele/aktualizuj", status_code=202)
def aktualizuj(z: AktualizacjaZadanie):
    """D75: instalacja najnowszej rewizji z tymi samymi ustawieniami; HF pobiera tylko zmienione pliki,
    a starą wersję usuwa _po_instalacji."""
    meta = modele.wczytaj_metadane(FOLDER_METADANYCH, z.repo_id)
    if not meta or modele.znajdz(FOLDER_MODELI, z.repo_id) is None:
        raise HTTPException(404, f"Model {z.repo_id} nie jest zainstalowany.")
    wynik = aktualizacje.dla_modelu(aktualizacje.wczytaj(PLIK_AKTUALIZACJI), z.repo_id, meta) or {}
    b = sprzet()
    with _blokada_repo:
        if silnik.model_id == z.repo_id and silnik.stan in ("laduje", "gotowy", "generuje"):
            raise HTTPException(409, "Ten model jest załadowany. Wyładuj go przed aktualizacją.")
        # usunięty z repozytorium plik GGUF - instalator dobierze kwantyzację jak przy pierwszej instalacji
        plik = None if wynik.get("plik_gguf_usuniety") else meta.get("plik_gguf")
        menedzer.start(z.repo_id, z_kodem=bool(meta.get("zgoda_na_kod")), token=token_hf(),
                       budzet_gguf=b["vram"] + b["ram"], plik_gguf=plik, modelscope_=meta.get("zrodlo") == "modelscope",
                       obrazy=bool(meta.get("mmproj")))
    return menedzer.stan()


@app.post("/api/modele/obrazy", status_code=202)
def dodaj_obrazy(z: AktualizacjaZadanie):
    """D76: projektor obrazu do zainstalowanego modelu GGUF - ta sama wersja repozytorium, pobiera się tylko on."""
    meta = modele.wczytaj_metadane(FOLDER_METADANYCH, z.repo_id)
    if not meta.get("plik_gguf") or modele.znajdz(FOLDER_MODELI, z.repo_id) is None:
        raise HTTPException(404, f"Model {z.repo_id} nie jest zainstalowanym modelem GGUF.")
    if not modele.wybierz_mmproj(meta.get("pliki") or []):
        raise HTTPException(422, "To repozytorium nie ma projektora obrazu - model nie obsługuje obrazów.")
    with _blokada_repo:
        menedzer.start(z.repo_id, z_kodem=bool(meta.get("zgoda_na_kod")), token=token_hf(), plik_gguf=meta["plik_gguf"],
                       modelscope_=meta.get("zrodlo") == "modelscope", obrazy=True, rewizja=meta.get("rewizja"))
    return menedzer.stan()


def _po_instalacji(stan: dict) -> None:
    """D75: po udanej instalacji zostaje tylko nowa wersja modelu (nie ruszamy wersji załadowanej w silniku)."""
    repo = stan.get("repo_id")
    if stan.get("stan") != "zakonczone" or stan.get("rodzaj") != "model" or not repo:
        return
    if silnik.model_id == repo and silnik.stan in ("laduje", "gotowy", "generuje"):
        return
    with _blokada_repo:
        modele.usun_stare_rewizje(FOLDER_MODELI, repo)


menedzer.po_zakonczeniu = _po_instalacji


def sprawdz_aktualizacje_w_tle() -> None:
    """D75: raz na dobę przy starcie (decyzja użytkownika); bez internetu - po cichu, przy następnym starcie znowu."""
    if not aktualizacje.pora_sprawdzic(aktualizacje.wczytaj(PLIK_AKTUALIZACJI)):
        return

    def praca():
        try:
            aktualizacje.sprawdz_wszystkie(FOLDER_MODELI, FOLDER_METADANYCH, hf, modelscope.info, PLIK_AKTUALIZACJI,
                                           token=token_hf())
        except Exception:  # noqa: BLE001 - sprawdzanie w tle nie może przeszkadzać w pracy
            pass
    threading.Thread(target=praca, name="aktualizacje", daemon=True).start()


@app.post("/api/modele/pobierz/anuluj")
def anuluj_instalacje():
    menedzer.anuluj()
    return {"ok": True}


@app.get("/api/modele/postep")
async def postep_instalacji(request: Request):
    """Strumień SSE ze stanem instalacji; wysyła stan po każdej zmianie."""
    async def strumien():
        wersja = -1
        ostatnio = 0.0
        while not await request.is_disconnected():
            if menedzer.wersja != wersja:
                wersja = menedzer.wersja
                ostatnio = time.monotonic()
                yield sse("stan", menedzer.stan())
            elif time.monotonic() - ostatnio > 15:
                ostatnio = time.monotonic()
                yield ": ping\n\n"  # podtrzymanie połączenia
            await asyncio.sleep(0.3)

    return StreamingResponse(strumien(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


@app.post("/api/modele/folder")
def pokaz_folder(z: FolderZadanie):
    """Otwiera w Eksploratorze folder modelu (albo cały folder modeli)."""
    if z.id:
        sciezka = modele.znajdz(FOLDER_MODELI, z.id, tylko_kompletne=False)
        if sciezka is None:
            raise HTTPException(404, f"Model {z.id} nie jest zainstalowany.")
    else:
        sciezka = FOLDER_MODELI
    if hasattr(os, "startfile"):
        os.startfile(sciezka)  # noqa: S606 - ścieżka z naszej listy, nie od użytkownika
    return {"ok": True}


# --- API: Hugging Face (wymaga internetu) ---

def _liczba(wartosc: str | None, nazwa: str, typ=int):
    """Parametr liczbowy z adresu; pusty („Dowolny”) oznacza brak filtra."""
    if wartosc is None or not wartosc.strip():
        return None
    try:
        return typ(wartosc)
    except ValueError:
        raise HTTPException(422, f"Parametr {nazwa} musi być liczbą.") from None


@app.get("/api/hf/szukaj")
def szukaj_hf(q: str = "", sort: Literal["pobrania", "polubienia", "data", "najnowsze"] = "pobrania",
              max_param: str | None = "8", bez_odmow: bool = True, wolne: bool = False,
              gated: bool = False, bez_safetensors: bool = False, polski: bool = False,
              bazowe: bool = False, dopasowanie: Literal["wszystkie", "bez_za_duzych", "vram"] = "wszystkie",
              rodzina: str | None = None, min_kontekst: str | None = None, gguf: bool = True, skwantowane: bool = False,
              limit: int = Query(30, ge=1, le=modele.MAKS_WYNIKOW), zrodlo: Literal["hf", "modelscope", "civitai"] = "hf",
              zadanie: Literal["czat", "grafika", "mowa", "muzyka", "wideo"] = "czat"):
    if zrodlo == "civitai":  # D93: tylko modele graficzne; filtry, które dotyczą Civitai
        if zadanie != "grafika":
            raise HTTPException(422, "Civitai ma tylko modele graficzne - wybierz zadanie „Grafika”.")
        if rodzina and rodzina not in zadania.rodziny("grafika"):
            raise HTTPException(422, f"Nieznana rodzina modeli: {rodzina}")
        zainstalowane = {o["repo"] for o in grafika.zainstalowane(instalacja_grafiki.folder, FOLDER_OPISOW_GRAFIKI)}
        try:
            return civitai.szukaj(q, sort, sprzet(), limit, rodzina or None, tylko_wolne=wolne, pokaz_nieobslugiwane=bez_safetensors,
                                  pokaz_gguf=gguf, tylko_skwantowane=skwantowane, dopasowanie_maks=dopasowanie,
                                  zainstalowane=zainstalowane, klucz=klucz_civitai())
        except civitai.BladCivitai as e:
            raise HTTPException(502, str(e)) from None
        except Exception as e:  # noqa: BLE001
            raise blad_sieci(e, "Civitai") from e
    if zadanie != "czat":  # M0: inne zadania tylko na HF; te same filtry co w czacie, dopasowane do zadania
        if rodzina and rodzina not in zadania.rodziny(zadanie):
            raise HTTPException(422, f"Nieznana rodzina modeli: {rodzina}")
        try:
            wynik = zadania.szukaj(
                hf, zadanie, q, sort, tylko_wolne=wolne, pokaz_gated=gated, sprzet=sprzet(), limit=limit, token=HF_TOKEN,
                dopasowanie_maks=dopasowanie, tylko_bez_odmow=bez_odmow, tylko_polski=polski,
                pokaz_bez_safetensors=bez_safetensors, pokaz_gguf=gguf, tylko_skwantowane=skwantowane,
                max_parametrow=_liczba(max_param, "max_param", float) or None, rodzina=rodzina or None)
        except Exception as e:  # noqa: BLE001
            raise blad_sieci(e, "Hugging Face") from e
        if zadanie == "mowa":  # D103
            for w_ in wynik["wyniki"]:
                if w_.get("glos"):
                    w_["zainstalowany"] = glos_.sciezka_mowy(FOLDER_MODELI, w_["glos"]) is not None
        if zadanie == "muzyka":
            zainstalowane = muzyka_.zainstalowane(instalacja_muzyki.folder)
            for p_ in wynik["polecane"]:
                p_["zainstalowany"] = p_["id"] in zainstalowane
            for w_ in wynik["wyniki"]:  # D96: oryginał albo paczka GGUF modelu z katalogu
                if w_.get("muzyka"):
                    w_["zainstalowany"] = all(i in zainstalowane for i in w_["muzyka"])
        return wynik
    if rodzina and rodzina not in modele.RODZINY:
        raise HTTPException(422, f"Nieznana rodzina modeli: {rodzina}")
    max_param = _liczba(max_param, "max_param", float)
    min_kontekst = _liczba(min_kontekst, "min_kontekst")
    try:
        ms = zrodlo == "modelscope"  # D64: to samo wyszukiwanie i filtry, inne API
        wynik = modele.szukaj(
            modelscope.ApiModelScope() if ms else hf, q, sort, max_param or None, bez_odmow, wolne, gated, bez_safetensors,
            sprzet=sprzet(), limit=limit, token=HF_TOKEN, tylko_polski=polski, ukryj_bazowe=not bazowe,
            dopasowanie_maks=dopasowanie, rodzina_modelu=rodzina or None, min_kontekst=min_kontekst or None,
            kontekst_modelu=modelscope.kontekst if ms else lambda repo: modele.kontekst_z_hf(repo, FOLDER_KART, HF_TOKEN),
            pokaz_gguf=gguf,
            tylko_skwantowane=skwantowane,
            config_modelu=None if ms else lambda repo: modele.config_z_hf(repo, FOLDER_KART, HF_TOKEN),
        )
    except Exception as e:  # noqa: BLE001
        raise blad_sieci(e, "ModelScope" if ms else "Hugging Face") from e
    zainstalowane = {m["id"] for m in modele.lista_lokalnych(FOLDER_MODELI)}
    for w in wynik["wyniki"]:
        w["zainstalowany"] = w["id"] in zainstalowane
        if ms:
            modelscope.oznacz_wynik(w)
    if not ms:
        _dociagnij_ikony(zainstalowane - {menedzer.aktywne})
    return wynik


_ikony_sprawdzone: set[str] = set()  # raz na uruchomienie: twórca bez logo nie dostaje zapytań przy każdym wyszukiwaniu


def _dociagnij_ikony(zainstalowane: set[str]) -> None:
    """Logo modeli, którym zabrakło go przy instalacji (np. bez internetu); udane wyszukiwanie = HF odpowiada."""
    brak = {r for r in zainstalowane - _ikony_sprawdzone if modele.plik_ikony(FOLDER_METADANYCH, r) is None}
    _ikony_sprawdzone.update(brak)

    def praca():
        from huggingface_hub.utils import get_session
        for repo_id in sorted(brak):
            try:
                tworca = modele.tworca_bazowy(hf, repo_id, modele._karta(hf.model_info(repo_id, token=False).card_data))
                obraz = modele.pobierz_awatar(tworca, get_session())
            except Exception:  # noqa: BLE001 - usunięty lub prywatny model: zostaje monogram
                continue
            if obraz:
                modele.zapisz_ikone(FOLDER_METADANYCH, repo_id, obraz)
    if brak:
        threading.Thread(target=praca, daemon=True).start()


@app.get("/api/hf/rodziny")
def rodziny_modeli(zadanie: Literal["czat", "grafika", "mowa", "muzyka", "wideo"] = "czat"):
    return list(modele.RODZINY) if zadanie == "czat" else zadania.rodziny(zadanie)


@app.get("/api/hf/kod")
def kod_hf(id: str):
    """Analiza plików .py modelu z własnym kodem - pokazywana przed zgodą na instalację."""
    try:
        return modele.kod_hf(hf, id, FOLDER_KART, token=HF_TOKEN)
    except Exception as e:  # noqa: BLE001
        raise blad_sieci(e) from e


@app.get("/api/modele/kod")
def kod_lokalny(id: str):
    return modele.kod_lokalny(FOLDER_MODELI, id)


@app.get("/api/hf/model")
def szczegoly_hf(id: str):
    try:
        wynik = modele.szczegoly_hf(hf, id, FOLDER_KART, sprzet(), token_gated=token_hf())
    except Exception as e:  # noqa: BLE001
        raise blad_sieci(e) from e
    wynik["zainstalowany"] = modele.znajdz(FOLDER_MODELI, id) is not None
    return wynik


@app.get("/api/modelscope/model")
def szczegoly_modelscope(id: str):
    modele.sprawdz_repo_id(id)
    try:
        wynik = modelscope.szczegoly(id, sprzet(), hf)
    except Exception as e:  # noqa: BLE001
        raise blad_sieci(e, "ModelScope") from e
    wynik["zainstalowany"] = modele.znajdz(FOLDER_MODELI, id) is not None
    return wynik


@app.post("/api/silnik/zaladuj", status_code=202)
def zaladuj(z: ZaladujZadanie):
    return _laduj(z, recznie=True)


def _laduj(z: ZaladujZadanie, recznie: bool = False) -> dict:
    """recznie: „Załaduj” użytkownika - karta od bezczynnego Studio, a obraz i utwór w toku nie giną (409, D123)."""
    folder = modele.znajdz(FOLDER_MODELI, z.model_id)
    if folder is None:
        raise HTTPException(404, f"Model {z.model_id} nie jest zainstalowany albo jego instalacja jest niepełna.")
    meta = modele.wczytaj_metadane(FOLDER_METADANYCH, z.model_id)
    gguf = backend_dla(folder) == "llamacpp"
    config = {} if gguf else json.loads((folder / "config.json").read_text(encoding="utf-8"))
    if gguf:
        llama_serwer.sciezka_serwera(KATALOG / "dane")  # od razu czytelny błąd, gdy silnika brak (409)
    zaufaj = False
    if not gguf and modele.wymaga_kodu(config, meta.get("tagi")):
        if not meta.get("zgoda_na_kod"):
            raise HTTPException(409, "Ten model wymaga uruchomienia własnego kodu Pythona, a nie wyrażono "
                                     "na to zgody przy instalacji. Zainstaluj go ponownie z aplikacji.")
        zaufaj = True
        print(f"Uwaga: ładowanie {z.model_id} uruchomi dołączony do modelu kod Pythona "
              "(trust_remote_code, zgoda wyrażona przy instalacji).", flush=True)
    u = ustawienia()
    if recznie:
        karta_.czat_recznie(laduje=True, na_procesorze=z.na_procesorze)
    with _blokada_repo:
        if modele.znajdz(FOLDER_MODELI, z.model_id) is None:  # mógł zniknąć w międzyczasie (odinstalowanie)
            raise HTTPException(404, f"Model {z.model_id} nie jest już zainstalowany.")
        silnik.zaladuj_w_tle(z.model_id, folder, z.kwantyzacja, max_kontekst=u["max_kontekst"],
                             zaufaj_kodowi=zaufaj, na_procesorze=z.na_procesorze)
    return {"stan": "laduje"}


# --- API: silnik GGUF (llama.cpp, D39) ---

@app.get("/api/llama/stan")
def stan_llama():
    return instalator_llama.stan()


class PlikProgramu(BaseModel):
    plik: str | None = Field(None, max_length=1000)  # archiwum pobrane ręcznie (instalacja bez internetu)


@app.post("/api/llama/zainstaluj", status_code=202)
def zainstaluj_llama(z: PlikProgramu | None = None):
    instalator_llama.zainstaluj(z and z.plik)
    return instalator_llama.stan()


@app.delete("/api/llama")
def odinstaluj_llama():
    if silnik.silnik == "llamacpp" and silnik.stan in ("laduje", "gotowy", "generuje"):
        raise HTTPException(409, "Silnik GGUF jest w użyciu. Najpierw wyładuj model.")
    instalator_llama.odinstaluj()
    return instalator_llama.stan()


# --- API: silnik mowy z emocjami (audio.cpp, D55) ---

@app.get("/api/mowa/stan")
def stan_mowy():
    return {**instalator_mowy.stan(), "dziala": serwer_mowy.dziala}


@app.post("/api/mowa/zainstaluj", status_code=202)
def zainstaluj_mowe(z: PlikProgramu | None = None):
    instalator_mowy.zainstaluj(z and z.plik)
    return stan_mowy()


@app.delete("/api/mowa")
def odinstaluj_mowe():
    serwer_mowy.zwolnij()
    instalator_mowy.odinstaluj()
    return stan_mowy()


# --- API: grafika i Studio (etap M1, D86) ---

def _zaladuj_czat(wraca: dict) -> bool:
    """Model czatu wraca po pracy grafiki albo muzyki - te same sprawdzenia co przy „Załaduj” (D49)."""
    try:
        _laduj(ZaladujZadanie(model_id=wraca["model_id"], kwantyzacja=wraca["kwantyzacja"],
                              na_procesorze=wraca["na_procesorze"]))
    except HTTPException as e:
        if e.status_code == 404:
            return False  # model zniknął (odinstalowany) - zostaje bez modelu
        raise RuntimeError(e.detail) from None  # np. brak silnika GGUF - widać w /api/silnik/status
    return True


def _potrzeba_czatu() -> int:
    """Pamięć karty, którą NVML musi pokazać jako wolną, zanim czat na nią wróci (D123)."""
    from backend_llamacpp import MARGINES_KARTY_MIB

    return max(0, sprzet()["vram"] - MARGINES_KARTY_MIB * 2**20)


def wolny_ram() -> int:
    return psutil.virtual_memory().available


def _ram_czatu() -> int:
    """D124: ile RAM zajmie model czatu na procesorze - pliki wag (z projektorem obrazu) i narzut."""
    folder = (silnik.ostatnie_ladowanie or {}).get("folder")
    if not folder:
        return 0
    # shortcut: suma wszystkich wag w folderze (np. dwie kwantyzacje GGUF) - zawyża, więc raczej wyładuje niż przeniesie
    return sum(f.stat().st_size for f in Path(folder).rglob("*") if f.suffix in (".gguf", ".safetensors")) + karta.NARZUT_CUDA


def nowa_karta() -> karta.Karta:
    """Arbiter karty (D123); funkcje zamiast obiektów - testy podmieniają silnik i serwery w module."""
    return karta.Karta(lambda: silnik, lambda: {"grafika": serwer_grafiki, "muzyka": serwer_muzyki, "glos": serwer_mowy},
                       lambda wraca: _zaladuj_czat(wraca), lambda: wolny_vram(), lambda: _potrzeba_czatu(),
                       lambda: wolny_ram(), lambda: _ram_czatu())


karta_ = nowa_karta()


def zwolnij_wszystko() -> None:
    """Wyjście z aplikacji: procesy silników kończą się od razu; Job Object to tylko zabezpieczenie po awarii (D123)."""
    for zwolnij in (serwer_grafiki.zwolnij, serwer_muzyki.zwolnij, serwer_mowy.zwolnij, rozpoznawanie.zwolnij,
                    wyszukiwanie.serwer.zwolnij, silnik.wyladuj):
        try:
            zwolnij()
        except Exception as e:  # noqa: BLE001 - np. model w trakcie odpowiedzi: zostaje Job Object
            print(f"Zamykanie silnika: {e}", flush=True)


def _pilnuj_bezczynnosci() -> None:
    """Decyzja użytkownika: po 5 min bez generowania model graficzny zwalnia kartę, a czat wraca;
    serwer wyszukiwania po znaczeniu kończy pracę po 10 min bez użycia (D109)."""
    while True:
        time.sleep(5)
        try:
            wyszukiwanie.serwer.zwolnij_gdy_bezczynny()
            if serwer_grafiki.pracuje:
                postep_studia()  # stan zadania (i obrazy w galerii) także po zamknięciu Studio - koniec pracy oddaje kartę
            karta_.sprzataj()
        except Exception as e:  # noqa: BLE001 - jeden nieudany przebieg nie może zatrzymać pilnowania (D123)
            print(f"Pilnowanie bezczynności: {e}", flush=True)


def _opis_grafiki(repo: str) -> dict:
    opis = next((o for o in grafika.zainstalowane(instalacja_grafiki.folder, FOLDER_OPISOW_GRAFIKI) if o["repo"] == repo), None)
    if opis is None:
        raise HTTPException(404, "Ten model graficzny nie jest zainstalowany.")
    if not opis["kompletny"]:
        raise HTTPException(409, "Brakuje plików tego modelu. Zainstaluj go ponownie (Modele → Szukaj → Grafika).")
    return opis


class GrafikaZadanie(BaseModel):
    repo: str = Field(pattern=r"^[\w.-]+/[\w.-]+$", max_length=200)
    plik: str | None = Field(None, max_length=500)
    wersja: int | None = Field(None, ge=1)  # D93: wersja modelu z Civitai (domyślnie najnowsza)


def _plan_grafiki(z: GrafikaZadanie) -> dict:
    from huggingface_hub import get_session

    try:
        if civitai.jest(z.repo):
            plan = civitai.plan(hf, civitai.id_modelu(z.repo), sprzet(), z.wersja, z.plik, klucz_civitai())
        else:
            plan = grafika.plan(hf, get_session(), z.repo, sprzet(), plik=z.plik, token=token_hf() or False)
    except grafika.BladGrafiki as e:
        raise HTTPException(422, str(e)) from None
    except Exception as e:  # noqa: BLE001
        raise blad_sieci(e) from e
    folder = instalacja_grafiki.folder
    brakujace = [(plan["repo"], plan["plik"], plan["rozmiar"])] + [(s["repo"], s["plik"], s["rozmiar"]) for s in plan["skladniki"]]
    silnik_g = instalator_grafiki.stan()
    plan["do_pobrania"] = sum(r or 0 for repo, p, r in brakujace if grafika.sciezka(folder, repo, p) is None) \
        + (0 if silnik_g["zainstalowany"] else silnik_g["rozmiar"] or 0)
    plan["silnik_zainstalowany"] = silnik_g["zainstalowany"]
    plan["rozmiar_silnika"] = silnik_g["rozmiar"]
    return plan


@app.post("/api/grafika/plan")
def plan_grafiki(z: GrafikaZadanie):
    return _plan_grafiki(z)


@app.post("/api/grafika/instaluj", status_code=202)
def zainstaluj_grafike(z: GrafikaZadanie):
    plan = _plan_grafiki(z)  # plan liczony od nowa po stronie serwera - nie z danych przeglądarki
    try:
        instalacja_grafiki.start(plan, token=token_hf(), klucz_civitai=klucz_civitai())
    except grafika.BladGrafiki as e:
        raise HTTPException(409, str(e)) from None
    return instalacja_grafiki.stan()


@app.get("/api/grafika/instalacja")
def stan_instalacji_grafiki():
    return {**instalacja_grafiki.stan(), "pobieranie": menedzer.stan(), "silnik": instalator_grafiki.stan()}


@app.post("/api/grafika/instalacja/anuluj")
def anuluj_instalacje_grafiki():
    instalacja_grafiki.anuluj()
    return instalacja_grafiki.stan()


@app.get("/api/grafika/modele")
def modele_grafiki():
    return {"modele": grafika.zainstalowane(instalacja_grafiki.folder, FOLDER_OPISOW_GRAFIKI),
            "silnik": instalator_grafiki.stan(), "zaladowany": serwer_grafiki.model if serwer_grafiki.dziala else None}


@app.delete("/api/grafika/modele/{repo:path}")
def odinstaluj_grafike(repo: str):
    modele.sprawdz_repo_id(repo)
    if instalacja_grafiki.stan().get("trwa"):
        raise HTTPException(409, "Trwa instalacja modelu graficznego.")
    if serwer_grafiki.zadanie and serwer_grafiki.zadanie.get("status") in ("queued", "generating"):
        raise HTTPException(409, "Trwa generowanie obrazu. Poczekaj albo je anuluj.")
    serwer_grafiki.zwolnij()  # Windows nie usunie plików otwartych przez sd-server (także wspólnych składników)
    with _blokada_repo:
        zwolnione = grafika.odinstaluj(instalacja_grafiki.folder, FOLDER_OPISOW_GRAFIKI, repo)
    return {**modele_grafiki(), "zwolnione": zwolnione}


# --- LoRA do grafiki (M1b, D89) ---

def _opis_lory(repo: str, model: dict) -> dict:
    opis = next((o for o in lora_.zainstalowane(instalacja_grafiki.folder, FOLDER_OPISOW_LORA) if o["repo"] == repo), None)
    if opis is None or not opis["kompletny"]:
        raise grafika.BladGrafiki(f"LoRA {repo} nie jest zainstalowana. Dodaj ją ponownie w Studio.")
    if opis["rodzina"] != model["rodzina"]:
        raise grafika.BladGrafiki(f"LoRA {repo.split('/')[-1]} jest do innego rodzaju modelu ({opis['nazwa_rodziny']}).")
    return opis


class LoraZadanie(BaseModel):
    repo: str = Field(pattern=r"^[\w.-]+/[\w.-]+$", max_length=200)
    model: str = Field(pattern=r"^[\w.-]+/[\w.-]+$", max_length=200)  # model graficzny, do którego LoRA ma pasować
    plik: str | None = Field(None, max_length=500)
    wersja: int | None = Field(None, ge=1)  # D93: wersja LoRA z Civitai


@app.get("/api/grafika/lora")
def lory(model: str):
    rodzina = _opis_grafiki(model)["rodzina"]
    return {"rodzina": rodzina, "lory": [{**o, "zgodna": o["rodzina"] == rodzina}
                                         for o in lora_.zainstalowane(instalacja_grafiki.folder, FOLDER_OPISOW_LORA)]}


@app.get("/api/grafika/lora/szukaj")
def szukaj_lory(model: str, q: str = Query("", max_length=200), zrodlo: Literal["hf", "civitai"] = "hf"):
    rodzina = _opis_grafiki(model)["rodzina"]
    zainstalowane = {o["repo"] for o in lora_.zainstalowane(instalacja_grafiki.folder, FOLDER_OPISOW_LORA)}
    try:
        if zrodlo == "civitai":
            return {"rodzina": rodzina, "wyniki": civitai.szukaj_lory(rodzina, q, zainstalowane=zainstalowane, klucz=klucz_civitai())}
        return {"rodzina": rodzina, "wyniki": lora_.szukaj(hf, rodzina, q, zainstalowane_=zainstalowane)}
    except civitai.BladCivitai as e:
        raise HTTPException(502, str(e)) from None
    except Exception as e:  # noqa: BLE001
        raise blad_sieci(e, "Civitai" if zrodlo == "civitai" else "Hugging Face") from e


def _plan_lory(z: LoraZadanie) -> dict:
    from huggingface_hub import get_session

    rodzina = _opis_grafiki(z.model)["rodzina"]
    try:
        if civitai.jest(z.repo):
            plan = civitai.plan_lory(civitai.id_modelu(z.repo), rodzina, z.wersja, z.plik, klucz_civitai())
        else:
            plan = lora_.plan(hf, get_session(), z.repo, rodzina, plik=z.plik, token=token_hf() or False)
    except grafika.BladGrafiki as e:
        raise HTTPException(422, str(e)) from None
    except Exception as e:  # noqa: BLE001
        raise blad_sieci(e) from e
    plan["do_pobrania"] = 0 if grafika.sciezka(instalacja_grafiki.folder, plan["repo"], plan["plik"]) else plan["rozmiar"]
    return plan


@app.post("/api/grafika/lora/plan")
def plan_lory(z: LoraZadanie):
    return _plan_lory(z)


@app.post("/api/grafika/lora/instaluj", status_code=202)
def zainstaluj_lore(z: LoraZadanie):
    plan = _plan_lory(z)
    try:
        instalacja_grafiki.start(plan, token=token_hf(), folder_opisow=FOLDER_OPISOW_LORA, klucz_civitai=klucz_civitai())
    except grafika.BladGrafiki as e:
        raise HTTPException(409, str(e)) from None
    return instalacja_grafiki.stan()


@app.delete("/api/grafika/lora/{repo:path}")
def odinstaluj_lore(repo: str):
    modele.sprawdz_repo_id(repo)
    if instalacja_grafiki.stan().get("trwa"):
        raise HTTPException(409, "Trwa instalacja.")
    if serwer_grafiki.zadanie and serwer_grafiki.zadanie.get("status") in ("queued", "generating"):
        raise HTTPException(409, "Trwa generowanie obrazu. Poczekaj albo je anuluj.")
    (serwer_grafiki.katalog_lora / lora_.nazwa_pliku(repo)).unlink(missing_ok=True)  # dowiązanie trzymałoby plik na dysku
    with _blokada_repo:
        zwolnione = lora_.odinstaluj(instalacja_grafiki.folder, FOLDER_OPISOW_LORA, FOLDER_OPISOW_GRAFIKI, repo)
    return {"zwolnione": zwolnione}


@app.delete("/api/grafika/silnik")
def odinstaluj_silnik_grafiki():
    serwer_grafiki.zwolnij()
    instalator_grafiki.odinstaluj()
    return instalator_grafiki.stan()


class LoraWybor(BaseModel):
    repo: str = Field(pattern=r"^[\w.-]+/[\w.-]+$", max_length=200)
    sila: float = Field(0.8, ge=0, le=lora_.MAKS_SILA)


class StudioZadanie(BaseModel):
    repo: str = Field(pattern=r"^[\w.-]+/[\w.-]+$", max_length=200)
    opis: str = Field(min_length=1, max_length=4000)
    negatyw: str = Field("", max_length=2000)
    szerokosc: int | None = Field(None, ge=64, le=studio.MAKS_BOK)
    wysokosc: int | None = Field(None, ge=64, le=studio.MAKS_BOK)
    kroki: int | None = Field(None, ge=1, le=studio.MAKS_KROKOW)
    cfg: float | None = Field(None, ge=0, le=30)
    sampler: str | None = Field(None, max_length=30)
    ziarno: int | None = Field(None, ge=0, le=2**32 - 1)
    liczba: int = Field(1, ge=1, le=studio.MAKS_OBRAZOW)
    wejscie: str | None = Field(None, max_length=40)  # id obrazu z galerii (image-to-image)
    sila: float = Field(0.6, ge=0.05, le=1.0)
    lora: list["LoraWybor"] = Field(default_factory=list, max_length=lora_.MAKS_LORA)  # M1b: do 3 naraz


@app.post("/api/studio/generuj", status_code=202)
def generuj_obraz(z: StudioZadanie):
    opis = _opis_grafiki(z.repo)
    try:
        parametry = studio.sprawdz_parametry(z.model_dump(), opis["ustawienia"])
        if z.wejscie:
            parametry["wejscie"] = base64.b64encode(galeria.plik(z.wejscie).read_bytes()).decode()
            parametry["wejscie_id"] = z.wejscie
        if z.lora:
            parametry["lora"] = lora_.przygotuj_katalog(serwer_grafiki.katalog_lora, instalacja_grafiki.folder,
                                                        [{"opis": _opis_lory(w.repo, opis), "sila": w.sila} for w in z.lora])
            parametry["lory"] = [{"repo": w.repo, "sila": w.sila} for w in z.lora]
        karta_.zajmij("grafika")  # D49: czat, głos i muzyka na karcie oddają ją grafice
        serwer_grafiki.generuj(opis, parametry)
    except (grafika.BladGrafiki, llama_serwer.BladLlama) as e:
        raise HTTPException(409, str(e)) from None
    baza().zapisz_ustawienia({"studio_obraz": z.repo})  # D92: tym modelem obrazy tworzy też model czatu
    return postep_studia()


_blokada_postepu = threading.Lock()


@app.get("/api/studio/postep")
def postep_studia():
    with _blokada_postepu:  # przeglądarka, pętla pilnująca i obraz w rozmowie - obrazy w galerii zapisane raz
        return _postep_studia()


def _postep_studia():
    z = serwer_grafiki.postep()
    if z is None:
        return {"status": "brak"}
    if z["status"] == "completed" and "zapisane" not in z:
        p = z["parametry"]
        z["zapisane"] = [galeria.zapisz(studio.png_z_base64(b64), {
            "repo": z["model"]["repo"], "rodzina": z["model"]["nazwa_rodziny"], "czas_s": z.get("czas_s"),
            "utworzono": datetime.now().isoformat(timespec="seconds"),
            "parametry": {**{k: v for k, v in p.items() if k not in ("wejscie", "lora")}, "ziarno": p["ziarno"] + i}})
            for i, b64 in enumerate(z.pop("obrazy", []))]
        z.pop("podglad", None)
    return {k: z.get(k) for k in ("status", "krok", "krokow", "przebieg", "podglad", "zapisane", "blad", "czas_s")} | {
        "liczba": z["parametry"]["liczba"], "repo": z["model"]["repo"]}


@app.post("/api/studio/anuluj")
def anuluj_obraz():
    serwer_grafiki.anuluj()
    return {"ok": True}


@app.post("/api/studio/zwolnij")
def zwolnij_studio():
    """Wyjście ze Studio: model graficzny zwalnia kartę, a model czatu wraca (D49) - przy pracy w toku zaraz po
    jej końcu (D123)."""
    wraca = karta_.oddaj("grafika")
    wraca = karta_.oddaj("muzyka") or wraca
    return {"wraca": wraca, "trwa": karta_.wlasciciel in ("grafika", "muzyka")}


# --- API: muzyka (M3, D90) ---

def _modele_muzyki() -> dict:
    s, zainstalowane = sprzet(), muzyka_.zainstalowane(instalacja_muzyki.folder)
    return {"modele": [{**w, "zainstalowany": w["id"] in zainstalowane, "urzadzenie": muzyka_.urzadzenie(w, s),
                        "dopasowanie": muzyka_.ocena(w, s), "czas_30s": muzyka_.szacowany_czas(w, s, 30)} for w in muzyka_.katalog()],
            "na_karcie": serwer_muzyki.model if serwer_muzyki.dziala else None}


@app.get("/api/muzyka/modele")
def modele_muzyki():
    return _modele_muzyki()


class MuzykaInstalacja(BaseModel):
    id: str = Field(max_length=80)


@app.post("/api/muzyka/instaluj", status_code=202)
def zainstaluj_muzyke(z: MuzykaInstalacja):
    try:
        w = muzyka_.wpis(z.id)
        plan = {"repo": w["repo"], "plik": w["plik"], "wzorce": muzyka_.pliki(w), "skladniki": [],  # D96: paczka plików
                "rozmiar": int(w["pamiec_gb"] * 1024**3),
                "opis_id": f"muzyka/{w['id']}", "nazwa": w["nazwa"]}
        instalacja_muzyki.start(plan, token=token_hf())  # silnik audio.cpp doinstaluje się, gdy go brak
    except grafika.BladGrafiki as e:
        raise HTTPException(409, str(e)) from None
    return instalacja_muzyki.stan()


@app.get("/api/muzyka/instalacja")
def stan_instalacji_muzyki():
    return {**instalacja_muzyki.stan(), "pobieranie": menedzer.stan()}


@app.delete("/api/muzyka/modele/{id_}")
def odinstaluj_muzyke(id_: str):
    if instalacja_muzyki.stan().get("trwa"):
        raise HTTPException(409, "Trwa instalacja.")
    try:
        muzyka_.wpis(id_)
    except grafika.BladGrafiki as e:
        raise HTTPException(404, str(e)) from None
    if serwer_muzyki.zadanie and serwer_muzyki.zadanie.get("status") == "generating":
        raise HTTPException(409, "Trwa tworzenie utworu. Poczekaj albo je anuluj.")
    serwer_muzyki.zwolnij()
    shutil.rmtree(serwer_muzyki._folder_dowiazan, ignore_errors=True)  # dowiązania trzymałyby pliki na dysku
    with _blokada_repo:
        zwolnione = muzyka_.odinstaluj(instalacja_muzyki.folder, id_)
    return {**_modele_muzyki(), "zwolnione": zwolnione}


class MuzykaZadanie(BaseModel):
    model: str = Field(max_length=80)
    opis: str = Field(min_length=1, max_length=2000)  # styl, instrumenty, tempo
    tekst: str = Field("", max_length=4000)  # tekst piosenki (tylko modele z wokalem)
    dlugosc: int = Field(30, ge=5, le=muzyka_.MAKS_DLUGOSC_S)
    ziarno: int | None = Field(None, ge=0, le=2**31 - 1)


@app.post("/api/studio/muzyka", status_code=202)
def generuj_muzyke(z: MuzykaZadanie):
    import random

    try:
        w = muzyka_.wpis(z.model)
    except grafika.BladGrafiki as e:
        raise HTTPException(404, str(e)) from None
    if z.model not in muzyka_.zainstalowane(instalacja_muzyki.folder):
        raise HTTPException(409, f"Model {w['nazwa']} nie jest zainstalowany.")
    s = sprzet()
    gdzie = muzyka_.urzadzenie(w, s)
    if gdzie is None:
        raise HTTPException(409, f"Za mało pamięci na {w['nazwa']} na tym komputerze.")
    parametry = {"opis": z.opis.strip(), "tekst": z.tekst.strip() if w.get("wokal") else "", "dlugosc": z.dlugosc,
                 "ziarno": z.ziarno if z.ziarno is not None else random.randrange(2**31)}
    try:
        muzyka_.zapytanie(w, parametry)  # D96: np. MiniMax bez tekstu piosenki - błąd od razu, karta zostaje
    except grafika.BladGrafiki as e:
        raise HTTPException(422, str(e)) from None
    if gdzie == "karta":  # D49 jak grafika: model czatu i głos oddają kartę, obraz kończy pracę
        karta_.zajmij("muzyka")
    try:
        serwer_muzyki.generuj(w, gdzie, parametry, muzyka_.szacowany_czas(w, s, z.dlugosc))
    except grafika.BladGrafiki as e:
        raise HTTPException(409, str(e)) from None
    baza().zapisz_ustawienia({"studio_muzyka": z.model})  # D92: tym modelem utwory tworzy też model czatu
    return postep_muzyki()


# --- obraz i muzyka w rozmowie (M5, D92) ---

def _media_rozmowy() -> media_czat.MediaRozmowy | None:
    """Narzędzia dla modelu czatu: ostatnio użyte w Studio modele (gdy ich brak - pierwsze zainstalowane)."""
    u, obraz, muzyka = ustawienia(), None, None
    if instalator_grafiki.stan()["zainstalowany"]:
        modele_g = [o for o in grafika.zainstalowane(instalacja_grafiki.folder, FOLDER_OPISOW_GRAFIKI) if o["kompletny"]]
        o = next((o for o in modele_g if o["repo"] == u.get("studio_obraz")), modele_g[0] if modele_g else None)
        if o:
            bok = o["ustawienia"]["rozmiar"]
            obraz = {"repo": o["repo"], "nazwa": o.get("nazwa") or o["repo"].split("/")[-1], "rozmiar": f"{bok}×{bok}"}
    if instalator_mowy.stan()["zainstalowany"]:
        s, zainstalowane = sprzet(), muzyka_.zainstalowane(instalacja_muzyki.folder)
        lista = [w for w in muzyka_.katalog() if w["id"] in zainstalowane and muzyka_.urzadzenie(w, s)]
        w = next((w for w in lista if w["id"] == u.get("studio_muzyka")), lista[0] if lista else None)
        if w:
            muzyka = {"id": w["id"], "nazwa": w["nazwa"], "wokal": w.get("wokal"), "gdzie": muzyka_.urzadzenie(w, s),
                      "czas_30s": muzyka_.szacowany_czas(w, s, 30)}
    if not obraz and not muzyka:
        return None
    return media_czat.MediaRozmowy(obraz, muzyka, lambda prompt, stop: _tworz_obraz(obraz["repo"], prompt, stop),
                                   lambda styl, tekst, dlugosc, stop: _tworz_muzyke(muzyka["id"], styl, tekst, dlugosc, stop))


def _po_zakonczeniu(e: karta.KartaZajeta) -> str:
    """D92: obrazu z rozmowy nie zlecamy w tle - karta zgody prosi o ponowne kliknięcie."""
    if e.czeka_na in karta.PRACA:
        return f"{karta.PRACA[e.czeka_na]} – kliknij „Utwórz” ponownie po jego zakończeniu."
    return str(e)


def _tworz_obraz(repo: str, prompt: str, stop):
    try:
        generuj_obraz(StudioZadanie(repo=repo, opis=prompt))  # te same zasady co w Studio (zwolnienie karty, galeria)
    except karta.KartaZajeta as e:
        raise grafika.BladGrafiki(_po_zakonczeniu(e)) from None
    except HTTPException as e:
        karta_.oddaj("grafika", po_s=karta.KARENCJA_S)  # np. start się nie udał - czat wróci jak po obrazie
        raise grafika.BladGrafiki(e.detail) from None
    try:
        while (p := postep_studia())["status"] in ("queued", "generating"):
            if stop.is_set():
                serwer_grafiki.anuluj()
            yield "media_postep", {"rodzaj": "obraz", "krok": p.get("krok"), "krokow": p.get("krokow")}
            time.sleep(0.5)
    finally:
        karta_.oddaj("grafika", po_s=karta.KARENCJA_S)  # D92: czat wraca po karencji albo z następną wiadomością
    if p["status"] != "completed":
        if p["status"] == "cancelled":
            return None
        raise grafika.BladGrafiki(p.get("blad") or "Tworzenie obrazu nie powiodło się.")
    return {"rodzaj": "obraz", "id": p["zapisane"][0], "repo": repo, "opis": prompt,
            "nazwa": _opis_grafiki(repo).get("nazwa")}  # D93: model z Civitai ma nazwę w opisie


def _tworz_muzyke(model: str, styl: str, tekst: str, dlugosc: int, stop):
    try:
        generuj_muzyke(MuzykaZadanie(model=model, opis=styl, tekst=tekst, dlugosc=dlugosc))
    except karta.KartaZajeta as e:
        raise grafika.BladGrafiki(_po_zakonczeniu(e)) from None
    except HTTPException as e:
        raise grafika.BladGrafiki(e.detail) from None
    na_karcie = serwer_muzyki.zadanie and serwer_muzyki.zadanie.get("gdzie") == "karta"
    try:
        while (p := postep_muzyki())["status"] == "generating":
            if stop.is_set():
                serwer_muzyki.anuluj()
            yield "media_postep", {"rodzaj": "muzyka", "uplynelo_s": p["uplynelo_s"], "szacunek_s": p.get("szacunek_s")}
            time.sleep(1)
    finally:
        if na_karcie:
            karta_.oddaj("muzyka", po_s=karta.KARENCJA_S)
    if p["status"] != "completed":
        if p["status"] == "cancelled":
            return None
        raise grafika.BladGrafiki(p.get("blad") or "Tworzenie utworu nie powiodło się.")
    return {"rodzaj": "muzyka", "id": p["zapisane"], "model": model, "opis": styl, "tekst": tekst, "dlugosc": dlugosc}


@app.get("/api/studio/muzyka/postep")
def postep_muzyki():
    z = serwer_muzyki.zadanie
    if z is None:
        return {"status": "brak"}
    if z["status"] == "completed" and "zapisane" not in z:
        z["zapisane"] = galeria_dzwiekow.zapisz(z.pop("wav"), {
            "model": z["model"]["id"], "nazwa_modelu": z["model"]["nazwa"], "gdzie": z["gdzie"], "czas_s": z.get("czas_s"),
            "utworzono": datetime.now().isoformat(timespec="seconds"), "parametry": z["parametry"]})
    return {"status": z["status"], "uplynelo_s": round(time.time() - z["start"], 1), "szacunek_s": z.get("szacunek_s"),
            "gdzie": z["gdzie"], "zapisane": z.get("zapisane"), "blad": z.get("blad"), "czas_s": z.get("czas_s"),
            "model": z["model"]["id"]}


@app.post("/api/studio/muzyka/anuluj")
def anuluj_muzyke():
    serwer_muzyki.anuluj()
    return {"ok": True}


@app.get("/api/studio/dzwieki")
def galeria_muzyki():
    return {"dzwieki": galeria_dzwiekow.lista()}


@app.get("/api/studio/dzwiek/{id_}")
def dzwiek_studia(id_: str, pobierz: bool = False):
    try:
        plik = galeria_dzwiekow.plik(id_)
    except grafika.BladGrafiki as e:
        raise HTTPException(404, str(e)) from None
    naglowki = {"X-Content-Type-Options": "nosniff", "Cache-Control": "max-age=31536000, immutable"}
    if pobierz:
        naglowki["Content-Disposition"] = f'attachment; filename="czatai-{id_}.wav"'
    return Response(plik.read_bytes(), media_type="audio/wav", headers=naglowki)


@app.delete("/api/studio/dzwiek/{id_}")
def usun_dzwiek_studia(id_: str):
    try:
        galeria_dzwiekow.usun(id_)
    except grafika.BladGrafiki as e:
        raise HTTPException(404, str(e)) from None
    return galeria_muzyki()


@app.get("/api/studio/galeria")
def galeria_studia():
    return {"obrazy": galeria.lista(), "powiekszanie": serwer_grafiki.katalog_powiekszania() is not None}


# --- powiększanie obrazów (D120) ---

def _model_powiekszania() -> list[dict]:
    """Model ESRGAN w tabeli Zainstalowane - osobno od modeli Studio, żeby nie trafił na ich listę w Studio."""
    if serwer_grafiki.katalog_powiekszania() is None:
        return []
    p = grafika.POWIEKSZANIE
    return [{"repo": p["repo"], "nazwa": p["nazwa"], "nazwa_rodziny": "ESRGAN ×4", "rozmiar": p["rozmiar"], "kompletny": True,
             "sprawdzone": True, "powiekszanie": True, "licencja": modele.ocena_licencji(p["licencja"].lower()),
             "zainstalowano": modele.wczytaj_metadane(FOLDER_OPISOW_POWIEKSZANIA, p["repo"]).get("zainstalowano")}]


@app.delete("/api/studio/powiekszanie")
def odinstaluj_powiekszanie():
    s = serwer_grafiki
    if s.powieksza or (s.zadanie and s.zadanie.get("status") in ("queued", "generating")):
        raise HTTPException(409, "Silnik grafiki właśnie pracuje. Odinstaluj model powiększania po zakończeniu.")
    if s.dziala and s.z_powiekszaniem:
        s.zwolnij()  # Windows nie usunie pliku otwartego przez sd-server
    return {"zwolnione": grafika.odinstaluj(instalacja_grafiki.folder, FOLDER_OPISOW_POWIEKSZANIA, grafika.POWIEKSZANIE["repo"])}


class PowiekszenieZadanie(BaseModel):
    id: str = Field(max_length=40)


@app.post("/api/studio/powiekszanie/instaluj", status_code=202)
def zainstaluj_powiekszanie():
    """Model ESRGAN (67 MB) przez zwykłą instalację grafiki: pobieranie z sumą SHA-256; silnik, jeśli go brak."""
    p = grafika.POWIEKSZANIE
    try:
        instalacja_grafiki.start({"repo": p["repo"], "plik": p["plik"], "rewizja": None, "skladniki": [], "nazwa": p["nazwa"],
                                  "rozmiar": p["rozmiar"], "licencja": p["licencja"]},
                                 token=token_hf(), folder_opisow=FOLDER_OPISOW_POWIEKSZANIA)
    except grafika.BladGrafiki as e:
        raise HTTPException(409, str(e)) from None
    return instalacja_grafiki.stan()


@app.post("/api/studio/powieksz")
def powieksz_obraz(z: PowiekszenieZadanie):
    """Nowy obraz w galerii: oryginał powiększony ×4; oryginał zostaje."""
    skala = grafika.POWIEKSZANIE["skala"]
    try:
        plik = galeria.plik(z.id)
        dane = plik.read_bytes()
        szer, wys = studio.wymiary_png(dane)
        if max(szer, wys) * skala > grafika.MAKS_POWIEKSZENIA:
            raise HTTPException(422, f"Obraz {szer}×{wys} po powiększeniu ×{skala} przekroczyłby {grafika.MAKS_POWIEKSZENIA} px.")
        karta_.zajmij("grafika")
        start = time.monotonic()
        wynik = serwer_grafiki.powieksz(dane)
        szer_w, wys_w = studio.wymiary_png(wynik)
        opis = json.loads(plik.with_suffix(".json").read_text(encoding="utf-8"))
        nowy = galeria.zapisz(wynik, {
            **{k: v for k, v in opis.items() if k != "id"}, "utworzono": datetime.now().isoformat(timespec="seconds"),
            "czas_s": round(time.monotonic() - start, 1), "powiekszono": opis.get("powiekszono", 1) * skala,
            "z_obrazu": z.id, "parametry": {**opis["parametry"], "szerokosc": szer_w, "wysokosc": wys_w}})
    except (grafika.BladGrafiki, llama_serwer.BladLlama) as e:
        raise HTTPException(409, str(e)) from None
    return {"obrazy": galeria.lista(), "nowy": nowy}


@app.get("/api/studio/obraz/{id_}")
def obraz_studia(id_: str, pobierz: bool = False):
    try:
        plik = galeria.plik(id_)
    except grafika.BladGrafiki as e:
        raise HTTPException(404, str(e)) from None
    naglowki = {"X-Content-Type-Options": "nosniff", "Cache-Control": "max-age=31536000, immutable"}
    if pobierz:
        naglowki["Content-Disposition"] = f'attachment; filename="czatai-{id_}.png"'
    return Response(plik.read_bytes(), media_type="image/png", headers=naglowki)


@app.delete("/api/studio/obraz/{id_}")
def usun_obraz_studia(id_: str):
    try:
        galeria.usun(id_)
    except grafika.BladGrafiki as e:
        raise HTTPException(404, str(e)) from None
    return galeria_studia()


# --- API: głos ---

class GlosInstalacja(BaseModel):
    rodzaj: Literal["mowa"]
    nazwa: str = Field(max_length=40)


class TekstDoCzytania(BaseModel):
    tekst: str = Field(max_length=200_000)


class Mowa(BaseModel):
    tekst: str = Field(min_length=1, max_length=2_000)
    rodzaj: Rodzaj = ""  # głos i emocje rodzaju rozmowy; '' - ustawienia zwykłej rozmowy


class MiejsceNaGlos(BaseModel):
    potrzebne: bool


def wolny_vram() -> int | None:
    """NVML - bez tworzenia kontekstu CUDA w procesie aplikacji; None, gdy nieznana (np. karta AMD)."""
    karta = sprzet_.pamiec_karty()
    return karta[0] if karta else None


@app.get("/api/glos/stan")
def stan_glosu():
    return {**glos_.stan_instalacji(FOLDER_MODELI), "rozpoznawanie": rozpoznawanie.urzadzenie()}


@app.post("/api/glos/zainstaluj", status_code=202)
def zainstaluj_glos(z: GlosInstalacja):
    repo, wzorce = glos_.wzorce_instalacji(z.rodzaj, z.nazwa)
    menedzer.start(repo, glos={"rodzaj": z.rodzaj, "nazwa": z.nazwa, "wzorce": wzorce,
                               "folder": str(glos_.folder_glosu(FOLDER_MODELI))})
    return menedzer.stan()


@app.delete("/api/glos/{rodzaj}/{nazwa}")
def odinstaluj_glos(rodzaj: Literal["mowa"], nazwa: str):
    # plik modelu jest otwarty przez serwer i ma dowiązanie w dane/
    (rozpoznawanie if nazwa == rozpoznawanie.MODEL else serwer_mowy).zapomnij_model()
    glos_.usun(FOLDER_MODELI, rodzaj, nazwa)
    return {"ok": True}


async def _nagranie_z_zadania(request: Request) -> bytes:
    """Nagranie jako treść żądania, z limitem rozmiaru."""
    if int(request.headers.get("content-length") or 0) > glos_.MAKS_AUDIO:
        raise HTTPException(413, "Nagranie jest za duże.")
    czesci, rozmiar = [], 0
    async for kawalek in request.stream():  # licznik także dla przesyłania bez Content-Length
        rozmiar += len(kawalek)
        if rozmiar > glos_.MAKS_AUDIO:
            raise HTTPException(413, "Nagranie jest za duże.")
        czesci.append(kawalek)
    return b"".join(czesci)


@app.post("/api/glos/rozpoznaj")
async def rozpoznaj_mowe(request: Request):
    """Nagranie z przeglądarki (np. audio/webm z MediaRecorder) jako treść żądania → tekst (Parakeet, D84)."""
    audio = await _nagranie_z_zadania(request)
    jezyk = ustawienia()["glos_jezyk"]
    return await run_in_threadpool(rozpoznawanie.rozpoznaj, audio, None if jezyk == "auto" else jezyk)


# --- własne głosy (6.5a.15, D117) ---

@app.post("/api/wlasne-glosy")
async def dodaj_wlasny_glos(request: Request, nazwa: str = Query(min_length=1, max_length=40),
                            tekst: str = Query(min_length=1, max_length=1000), zgoda: bool = False):
    """Próbka głosu jako treść żądania (nagranie z mikrofonu albo plik audio); tekst - co mówi próbka (Audio8)."""
    if not zgoda:
        raise HTTPException(422, "Potwierdź, że to Twój głos albo głos osoby, która zgodziła się na jego użycie.")
    if not nazwa.strip() or not tekst.strip():
        raise HTTPException(422, "Podaj nazwę głosu i tekst próbki.")
    audio = await _nagranie_z_zadania(request)
    await run_in_threadpool(glos_.dodaj_glos, audio, nazwa.strip(), tekst.strip())
    serwer_mowy.zwolnij()  # audio.cpp poznaje próbki przy starcie - uruchomi się od nowa przy czytaniu
    return ustawienia_dla_przegladarki()


@app.get("/api/wlasne-glosy/{id_}/probka")
def probka_wlasnego_glosu(id_: str):
    return FileResponse(glos_.probka_wlasna(id_), media_type="audio/wav", headers={"Cache-Control": "no-store"})


@app.delete("/api/wlasne-glosy/{id_}")
def usun_wlasny_glos(id_: str):
    """Rodzaje rozmowy z tym głosem mówią odtąd domyślnym głosem swojej płci (glos_modelu)."""
    glos_.usun_glos(id_)
    serwer_mowy.zwolnij()
    return ustawienia_dla_przegladarki()


@app.post("/api/glos/przygotuj")
def przygotuj_do_czytania(z: TekstDoCzytania):
    # krótkie fragmenty: synteza całego fragmentu musi się skończyć, zanim zabrzmi - pierwszy dźwięk szybciej
    return {"fragmenty": glos_.podziel_na_fragmenty(glos_.tekst_do_czytania(z.tekst), maks=120)}


def _mow(z: Mowa) -> bytes:
    """WAV głosem z emocjami (D56: jedyny głos); pusty, gdy po usunięciu Markdownu nie ma czego czytać."""
    u = ustawienia()
    tekst = glos_.tekst_do_czytania(z.tekst)
    if not tekst:
        return b""
    model = _model_czytania(u)
    if z.rodzaj and rodzaje.dostepny(z.rodzaj, u["rodzaje"]):
        r = {**rodzaje.domyslny(z.rodzaj), **u["rodzaje"].get(z.rodzaj, {})}
        glos, emocje, plec = r["glos"], r["emocje"], r.get("plec", "m")
    else:
        glos, emocje, plec = u["glos_zwykly"], u["glos_emocje"], "m"
    info = glos_.MODELE_MOWY[model]
    if info["urzadzenie"] != "procesor" and karta_.wlasciciel != "glos":  # np. Studio wzięło kartę po „miejsce”
        karta_.zajmij("glos", int(info.get("karta_gb", 0) * 1024**3))
    return serwer_mowy.syntezuj(tekst, glos_.glos_modelu(model, glos, plec), emocje, wolny_vram, model)


def _model_czytania(u: dict) -> str:
    """D103: model czytania z Ustawień; po jego odinstalowaniu - pierwszy zainstalowany (inaczej czytanie by milkło)."""
    model = u.get("glos_model") or glos_.DOMYSLNY_MODEL_CZYTANIA
    if model in glos_.modele_czytania() and glos_.sciezka_mowy(FOLDER_MODELI, model):
        return model
    return next((n for n in glos_.modele_czytania() if glos_.sciezka_mowy(FOLDER_MODELI, n)), model)


@app.post("/api/glos/mow")
async def mow(z: Mowa):
    wav = await run_in_threadpool(_mow, z)
    if not wav:
        return Response(status_code=204)  # np. sam blok kodu przy czytaniu w trakcie pisania
    return Response(wav, media_type="audio/wav", headers={"Cache-Control": "no-store"})


@app.post("/api/glos/miejsce")
def miejsce_na_glos(z: MiejsceNaGlos):
    """D56: gdy czytanie jest potrzebne, karta należy do głosu, a model czatu idzie na procesor.

    Gdy przestaje być potrzebne: głos zwalnia kartę, a przeniesiony model czatu wraca na nią.
    """
    info = glos_.MODELE_MOWY[_model_czytania(ustawienia())]
    potrzeba = int(info.get("karta_gb", 0) * 1024**3)  # D84: rozpoznawanie mowy nie zajmuje karty osobnej
    if z.potrzebne and info["urzadzenie"] == "procesor":  # D103: np. Supertonic - karta zostaje dla czatu
        z = MiejsceNaGlos(potrzebne=False)
    if z.potrzebne:
        karta_.zajmij("glos", potrzeba)
    else:
        karta_.oddaj("glos")
    return {"przenosi": silnik.stan == "laduje", "stan": silnik.stan, "na_procesorze": silnik.na_procesorze}


# --- API: historia rozmów ---

class WiadomoscZapis(BaseModel):
    role: Literal["user", "assistant"]
    content: str
    meta: dict = Field(default_factory=dict)


class RozmowaNowa(BaseModel):
    tytul: str | None = Field(None, max_length=200)
    model: str | None = None
    prompt: str = ""
    parametry: Parametry = Parametry()
    wiadomosci: list[WiadomoscZapis] = Field(default_factory=list)
    rodzaj: Rodzaj = ""


class RozmowaZmiana(BaseModel):
    tytul: str | None = Field(None, min_length=1, max_length=200)
    model: str | None = None
    prompt: str | None = None
    parametry: Parametry | None = None
    wiadomosci: list[WiadomoscZapis] | None = None
    rodzaj: Rodzaj | None = None
    streszczenie: str | None = Field(None, max_length=MAKS_STRESZCZENIA)
    streszczono: int | None = Field(None, ge=0)
    folder: str | None = Field(None, max_length=500)  # D73: folder roboczy ('' = bez folderu)
    pliki: bool | None = None  # D73: przełącznik „Korzystaj z plików w tej rozmowie”
    przypieta: bool | None = None  # 6.5a.5: porządek w historii
    archiwum: bool | None = None
    grupa: Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)] | None = None  # folder na liście ('' = bez)


def _rozmowa(rozmowa_id: int) -> dict:
    r = baza().pobierz_rozmowe(rozmowa_id)
    if r is None:
        raise HTTPException(404, "Nie ma takiej rozmowy.")
    return r


@app.get("/api/rozmowy")
def lista_rozmow(szukaj: str | None = None):
    return baza().lista_rozmow(szukaj)


@app.post("/api/rozmowy", status_code=201)
def nowa_rozmowa(z: RozmowaNowa):
    # D81: ukryta notatka o ciszy/powitaniu (inicjatywa postaci) to nie pierwsza wiadomość rozmówcy
    pierwsza = next((w.content for w in z.wiadomosci if w.role == "user" and not w.meta.get("ukryta")), "")
    tytul = z.tytul or (tytul_z_tekstu(pierwsza) if pierwsza else "Nowa rozmowa")
    rozmowa_id = baza().utworz_rozmowe(tytul, z.model, z.prompt, z.parametry.model_dump(), z.rodzaj)
    if z.wiadomosci:
        baza().zapisz_rozmowe(rozmowa_id, wiadomosci=[w.model_dump() for w in z.wiadomosci])
    return _rozmowa(rozmowa_id)


@app.get("/api/rozmowy/{rozmowa_id}")
def pokaz_rozmowe(rozmowa_id: int):
    r = _rozmowa(rozmowa_id)
    if r["nowa"]:  # D114: wynik zadania cyklicznego otwarty - bez kropki na liście
        baza().zapisz_rozmowe(rozmowa_id, nowa=False)
    return r


@app.put("/api/rozmowy/{rozmowa_id}")
def zmien_rozmowe(rozmowa_id: int, z: RozmowaZmiana):
    zmiany = z.model_dump(exclude_unset=True)
    if "wiadomosci" in zmiany and zmiany["wiadomosci"] is not None:
        zmiany["wiadomosci"] = [w.model_dump() for w in z.wiadomosci]
    if "parametry" in zmiany and zmiany["parametry"] is not None:
        zmiany["parametry"] = z.parametry.model_dump()
    if not baza().zapisz_rozmowe(rozmowa_id, **zmiany):
        raise HTTPException(404, "Nie ma takiej rozmowy.")
    return {"ok": True}


@app.delete("/api/rozmowy/{rozmowa_id}")
def usun_rozmowe(rozmowa_id: int):
    if not baza().usun_rozmowe(rozmowa_id):
        raise HTTPException(404, "Nie ma takiej rozmowy.")
    return {"ok": True}


STYL_EKSPORTU = """body{max-width:46rem;margin:2rem auto;padding:0 1rem;font:16px/1.6 Georgia,serif;color:#1c1c1c;background:#fff}
h1{font-size:1.6rem;margin-bottom:.2rem}
h2{font:600 .8rem/1.2 system-ui,sans-serif;letter-spacing:.06em;text-transform:uppercase;color:#666;margin:0 0 .4rem}
.dane{font:.85rem system-ui,sans-serif;color:#666;margin-top:0}
article,.prompt{border-top:1px solid #ddd;padding:1rem 0}
.ty{background:#f6f5f1;padding:1rem;border-radius:6px;border-top:0;margin:1rem 0}
.cisza{color:#666;font-style:italic}
pre{background:#f3f3f3;padding:.8rem;border-radius:6px;white-space:pre-wrap;font:.85rem/1.5 Consolas,monospace}
code{font:.9em Consolas,monospace}
img{max-width:100%;border-radius:6px}
table{border-collapse:collapse}td,th{border:1px solid #ccc;padding:.3rem .6rem}
@media print{body{margin:0;max-width:none}.ty{background:none;border:1px solid #ccc}}"""


def _rozmowa_html(r: dict) -> str:
    """Rozmowa jako jeden plik HTML bez zewnętrznych zasobów (6.5a.3): do przeglądarki i do wydruku."""
    from html import escape

    from markdown_it import MarkdownIt

    # html=False: znaczniki z treści wiadomości są wypisywane jako tekst, a odnośniki javascript: odrzucane
    md = MarkdownIt("commonmark", {"html": False, "breaks": True}).enable("table")
    czesci = [f"<h1>{escape(r['tytul'])}</h1>",
              f'<p class="dane">Model: {escape(r["model"] or "nieznany")} · Utworzono: {escape(r["utworzono"].replace("T", " "))}</p>']
    if r["prompt"]:
        czesci.append(f'<section class="prompt"><h2>Prompt systemowy</h2><pre>{escape(r["prompt"])}</pre></section>')
    for w in r["wiadomosci"]:
        meta = w["meta"]
        if meta.get("ukryta"):  # D81: notatka dla modelu o ciszy - w eksporcie tylko linia
            if meta.get("cisza"):
                czesci.append(f'<p class="cisza">{escape(str(meta["cisza"]))} minut ciszy</p>')
            continue
        ty = w["role"] == "user"
        obrazy = "".join(f'<p><img src="{escape(o)}" alt="obraz {i}"></p>' for i, o in enumerate(meta.get("obrazy") or [], 1)
                         if isinstance(o, str) and o.startswith("data:image/"))  # tylko obrazy osadzone, nic z sieci
        czesci.append(f'<article class="{"ty" if ty else "model"}"><h2>{"Ty" if ty else "Model"}</h2>'
                      f'{obrazy}{md.render(w["content"])}</article>')
    return ('<!doctype html>\n<html lang="pl"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            f"<title>{escape(r['tytul'])}</title><style>{STYL_EKSPORTU}</style></head><body>\n"
            + "\n".join(czesci) + "\n</body></html>\n")


@app.post("/api/rozmowy/{rozmowa_id}/fakty")
def fakty_z_rozmowy(rozmowa_id: int):
    """D113: model proponuje trwałe fakty o użytkowniku do „O mnie” (zapis dopiero po jego zatwierdzeniu)."""
    wypowiedzi = [w["content"] for w in _rozmowa(rozmowa_id)["wiadomosci"]
                  if w["role"] == "user" and not w["meta"].get("ukryta")]  # D81: notatka o ciszy to nie wypowiedź
    if not wypowiedzi:
        return {"fakty": []}
    if silnik.stan != "gotowy":
        raise HTTPException(409, "Model pisze odpowiedź albo nie jest załadowany. Spróbuj, gdy będzie gotowy.")
    return {"fakty": fakty_.propozycje(silnik, wypowiedzi, ustawienia()["o_mnie"], getattr(silnik, "silnik", None) == "llamacpp")}


@app.get("/api/rozmowy/{rozmowa_id}/eksport")
def eksport_rozmowy(rozmowa_id: int, format: Literal["md", "html", "json"] = "md"):
    r = _rozmowa(rozmowa_id)
    if format == "json":
        tresc, typ = json.dumps(baza().eksport_json(rozmowa_id), ensure_ascii=False, indent=1), "application/json"
    elif format == "html":
        tresc, typ = _rozmowa_html(r), "text/html; charset=utf-8"
    else:
        tresc, typ = baza().eksport_md(rozmowa_id), "text/markdown; charset=utf-8"
    nazwa = "".join(z if z.isalnum() or z in " -_" else "_" for z in r["tytul"])[:60].strip()
    from urllib.parse import quote
    return PlainTextResponse(tresc, media_type=typ, headers={
        "Content-Disposition": f"attachment; filename=\"rozmowa.{format}\"; filename*=UTF-8''{quote(nazwa or 'rozmowa')}.{format}"})


class RozmowaImport(RozmowaNowa):
    tytul: str = Field(min_length=1, max_length=200)
    streszczenie: str = Field("", max_length=MAKS_STRESZCZENIA)
    streszczono: int = Field(0, ge=0)
    utworzono: datetime | None = None
    zmieniono: datetime | None = None


class Import(BaseModel):
    czatai: Literal[1]  # wersja formatu eksportu JSON
    rozmowy: list[RozmowaImport] = Field(min_length=1, max_length=5000)


@app.post("/api/rozmowy/import", status_code=201)
def importuj_rozmowy(z: Import):
    """6.5a.3: rozmowy z eksportu JSON CzatAI dochodzą jako nowe; istniejące się nie zmieniają."""
    znane, teraz = ustawienia()["rodzaje"], datetime.now()
    for r in z.rozmowy:
        daty = {k: (getattr(r, k) or teraz).replace(tzinfo=None).isoformat(timespec="seconds")
                for k in ("utworzono", "zmieniono")}
        baza().importuj({**r.model_dump(), **daty, "rodzaj": r.rodzaj if r.rodzaj in znane else "",  # postać spoza tego komputera
                         "streszczono": min(r.streszczono, len(r.wiadomosci))})
    return {"zaimportowano": len(z.rozmowy)}


# --- API: kopia zapasowa (6.5a.1) ---

MAKS_KOPIA = 4 * 1024**3   # największy przyjmowany plik kopii i baza po rozpakowaniu
ZOSTAW_KOPII = 3           # tyle automatycznych kopii „przed przywróceniem” zostaje w dane/kopie


def _folder_kopii() -> Path:
    folder = PLIK_BAZY.parent / "kopie"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _zapisz_kopie(cel: Path) -> None:
    """Plik zip z bazą (rozmowy, szablony, postacie, ustawienia) bez tokenu HF i klucza Civitai."""
    surowa = cel.with_suffix(".db")
    try:
        baza().kopia(surowa)
        with zipfile.ZipFile(cel, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(surowa, "czatai.db")
    finally:
        surowa.unlink(missing_ok=True)


@app.get("/api/kopia")
def pobierz_kopie(request: Request):
    # GET nie wymaga X-CzatAI (pobieranie zwykłym odnośnikiem), więc obcą stronę odsiewa nagłówek przeglądarki
    if request.headers.get("sec-fetch-site", "same-origin") not in ("same-origin", "none"):
        raise HTTPException(403, "Żądanie z obcej strony zostało odrzucone.")
    teraz = datetime.now()
    plik = _folder_kopii() / f"pobierana-{teraz:%Y%m%d-%H%M%S}-{secrets.token_hex(2)}.zip"
    _zapisz_kopie(plik)
    baza().zapisz_ustawienia({"ostatnia_kopia": teraz.isoformat(timespec="minutes")})
    return FileResponse(plik, media_type="application/zip", filename=f"CzatAI-kopia-{teraz:%Y-%m-%d-%H%M}.zip",
                        background=BackgroundTask(plik.unlink, missing_ok=True))


@app.post("/api/kopia/przywroc")
async def przywroc_kopie(request: Request):
    """Plik kopii jako treść żądania. Zastępuje rozmowy, szablony, postacie i ustawienia; token HF, klucz Civitai
    i folder modeli zostają obecne. Przedtem zapisuje obecny stan w dane/kopie."""
    if silnik.stan == "generuje":
        raise HTTPException(409, "Model pisze odpowiedź. Przywróć kopię po jej zakończeniu.")
    folder = _folder_kopii()
    znacznik = f"{datetime.now():%Y%m%d-%H%M%S}-{secrets.token_hex(2)}"
    wgrany, surowa = folder / f"wgrana-{znacznik}.zip", folder / f"wgrana-{znacznik}.db"
    try:
        rozmiar = 0
        with wgrany.open("wb") as f:
            async for kawalek in request.stream():
                rozmiar += len(kawalek)
                if rozmiar > MAKS_KOPIA:
                    raise HTTPException(413, "Plik kopii jest za duży.")
                f.write(kawalek)
        return await run_in_threadpool(_przywroc, wgrany, surowa, folder / f"przed-przywroceniem-{znacznik}.zip")
    finally:
        wgrany.unlink(missing_ok=True)
        surowa.unlink(missing_ok=True)


def _przywroc(wgrany: Path, surowa: Path, zabezpieczenie: Path) -> dict:
    try:
        with zipfile.ZipFile(wgrany) as z:
            if z.getinfo("czatai.db").file_size > MAKS_KOPIA:
                raise HTTPException(413, "Plik kopii jest za duży.")
            with z.open("czatai.db") as zrodlo, surowa.open("wb") as cel:
                shutil.copyfileobj(zrodlo, cel)
    except (zipfile.BadZipFile, KeyError, RuntimeError, NotImplementedError):  # zip z hasłem, nieznana kompresja
        raise HTTPException(422, ZLA_KOPIA) from None
    _zapisz_kopie(zabezpieczenie)  # pomyłkę da się cofnąć: obecny stan zostaje w dane/kopie
    try:
        baza().przywroc(surowa)
    except ValueError as e:
        zabezpieczenie.unlink(missing_ok=True)  # nic się nie zmieniło
        raise HTTPException(422, str(e)) from None
    for stara in sorted(zabezpieczenie.parent.glob("przed-przywroceniem-*.zip"))[:-ZOSTAW_KOPII]:
        stara.unlink(missing_ok=True)
    return {"rozmowy": baza().liczba_rozmow(), "zabezpieczenie": str(zabezpieczenie)}


# --- API: szablony promptów ---

class SzablonNowy(BaseModel):
    nazwa: str = Field(min_length=1, max_length=80)
    tresc: str = Field(max_length=20_000)


@app.get("/api/szablony")
def lista_szablonow():
    return baza().lista_szablonow()


@app.post("/api/szablony", status_code=201)
def zapisz_szablon(z: SzablonNowy):
    return {"id": baza().zapisz_szablon(z.nazwa.strip(), z.tresc)}


@app.delete("/api/szablony/{szablon_id}")
def usun_szablon(szablon_id: int):
    if not baza().usun_szablon(szablon_id):
        raise HTTPException(404, "Nie ma takiego szablonu.")
    return {"ok": True}


# --- API: ustawienia ---

def _znany_glos(g: str) -> str:
    """Wbudowany głos któregoś modelu czytania albo istniejący własny (D117). Usunięty własny głos zapisany wcześniej
    w ustawieniach nie psuje czytania: glos_modelu podstawia domyślny głos płci."""
    if g not in glos_.WSZYSTKIE_GLOSY and g not in glos_.GLOSY_PROBEK:
        raise ValueError(f"nieznany głos „{g}”")
    return g


Glos = Annotated[str, AfterValidator(_znany_glos)]


class RodzajRozmowy(BaseModel):
    nazwa: str | None = Field(None, min_length=1, max_length=40)  # D69: tylko własne postacie
    imie: str = Field(min_length=1, max_length=40)
    plec: Literal["m", "k"]
    glos: Glos  # D103: głosy wszystkich modeli czytania i własne (D117)
    emocje: float = Field(ge=0.25, le=2.0)
    opis: str = Field(min_length=1, max_length=5_000)


class ZadanieCykliczne(BaseModel):  # 6.5a.13 (D114)
    id: str | None = Field(None, pattern=r"^[0-9a-f]{32}$")  # brak = nowe zadanie
    nazwa: str = Field(min_length=1, max_length=60)
    polecenie: str = Field(min_length=1, max_length=4000)
    godzina: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    dni: list[Annotated[int, Field(ge=0, le=6)]] = Field(min_length=1, max_length=7)  # 0 = poniedziałek
    wlaczone: bool = True


def _zadania_z_terminem(nowe: list[dict]) -> list[dict]:
    """Id dla nowych zadań i chwila ustawienia terminu (`od`): zadanie dodane albo przestawione po dzisiejszej
    godzinie nie wykonuje się od razu, tylko w następnym terminie (D114)."""
    stare = {z["id"]: z for z in ustawienia()["cykliczne"]}
    wynik = []
    for z in nowe:
        poprzednie = stare.get(z.get("id"))
        termin = lambda x: (x["godzina"], sorted(x["dni"]), x.get("wlaczone", True))  # noqa: E731
        od = poprzednie["od"] if poprzednie and termin(poprzednie) == termin(z) else cykliczne.teraz_iso()
        wynik.append({**z, "id": z.get("id") or secrets.token_hex(16), "wlaczone": z.get("wlaczone", True),
                      "dni": sorted(set(z["dni"])), "od": od})
    return wynik


class UstawieniaZmiana(BaseModel):
    folder_modeli: str | None = Field(None, min_length=3, max_length=500)
    hf_token: str | None = Field(None, max_length=200)
    civitai_klucz: str | None = Field(None, max_length=200)
    kwantyzacja: Literal["auto", "4bit", "8bit", "brak"] | None = None
    max_kontekst: Literal[2048, 4096, 8192, 16384, 32768] | None = None
    parametry: Parametry | None = None
    prompt: str | None = Field(None, max_length=20_000)
    motyw: Literal["ciemny", "jasny", "systemowy"] | None = None
    akcent: Literal["szary", "zielony", "niebieski", "czerwony"] | None = None
    glos_jezyk: Literal["pl", "auto"] | None = None
    glos_tempo: float | None = Field(None, ge=0.5, le=2.0)
    glos_model: Literal[tuple(glos_.modele_czytania())] | None = None  # D103
    glos_zwykly: Glos | None = None
    glos_emocje: float | None = Field(None, ge=0.25, le=2.0)
    glos_na_biezaco: bool | None = None
    glos_ukryj_tekst: bool | None = None
    glos_pauza: float | None = Field(None, ge=0.6, le=3.0)
    glos_czytaj_auto: bool | None = None
    internet: bool | None = None
    kalkulator: bool | None = None  # D112
    okno_przegladarka: bool | None = None
    rodzaje: dict[RodzajUstawien, RodzajRozmowy] | None = None
    rozmowa_forma: Literal["m", "k", "n"] | None = None
    o_mnie: str | None = Field(None, max_length=4000)
    cykliczne: list[ZadanieCykliczne] | None = Field(None, max_length=20)  # D114
    api_wlaczone: bool | None = None  # D116


def maska_tokenu(token: str) -> str | None:
    """D3: token nigdy nie trafia do przeglądarki w całości."""
    if not token:
        return None
    return f"{token[:3]}{'•' * 12}{token[-4:]}" if len(token) > 8 else "•" * 8


def ustawienia_dla_przegladarki() -> dict:
    u = ustawienia()
    token, klucz = u.pop("hf_token"), u.pop("civitai_klucz")
    return {**u, "hf_token_ustawiony": bool(token), "hf_token_maska": maska_tokenu(token),
            "civitai_klucz_ustawiony": bool(klucz), "civitai_klucz_maska": maska_tokenu(klucz),
            "domyslne_parametry": DOMYSLNE_PARAMETRY, "domyslny_prompt": DOMYSLNY_PROMPT,
            "domyslne_rodzaje": rodzaje.DOMYSLNE_RODZAJE, "nowa_postac": rodzaje.NOWA_POSTAC, "glosy_chatterbox": glos_.GLOSY_CHATTERBOX,
            "glosy_wlasne": [{"id": k, **v} for k, v in glos_.wlasne_glosy().items()], **_glosy_modelu(u)}


def _glosy_modelu(u: dict) -> dict:
    """D103: głosy, domyślne głosy i suwak emocji modelu czytania - do list w Rodzajach rozmowy."""
    info = glos_.MODELE_MOWY[_model_czytania(u)]
    return {"glos_model_uzywany": _model_czytania(u), "glosy_modelu": info["glosy"],
            "glosy_domyslne": info["domyslne"], "emocje_modelu": info["emocje"]}


@app.get("/api/ustawienia")
def pokaz_ustawienia():
    return ustawienia_dla_przegladarki()


@app.put("/api/ustawienia")
def zmien_ustawienia(z: UstawieniaZmiana):
    global FOLDER_MODELI
    zmiany = z.model_dump(exclude_unset=True)
    if zmiany.get("parametry") is not None:
        zmiany["parametry"] = z.parametry.model_dump()
    if zmiany.get("rodzaje") is not None:  # zmiana jednego rodzaju nie kasuje pozostałych
        zmiany["rodzaje"] = {**ustawienia()["rodzaje"], **{k: v.model_dump() for k, v in z.rodzaje.items()}}
        if sum(k not in rodzaje.RODZAJE for k in zmiany["rodzaje"]) > rodzaje.MAKS_WLASNYCH:
            raise HTTPException(422, f"Można mieć najwyżej {rodzaje.MAKS_WLASNYCH} własnych postaci.")
    if "hf_token" in zmiany:
        token = (zmiany["hf_token"] or "").strip()
        if token and not token.startswith("hf_"):
            raise HTTPException(422, "Token Hugging Face zaczyna się od „hf_”.")
        zmiany["hf_token"] = token
    if "civitai_klucz" in zmiany:
        klucz = (zmiany["civitai_klucz"] or "").strip()
        if klucz and not re.fullmatch(r"[A-Za-z0-9_-]{16,200}", klucz):
            raise HTTPException(422, "Klucz API Civitai to ciąg liter i cyfr (Civitai → Account settings → API Keys).")
        zmiany["civitai_klucz"] = klucz
    if zmiany.get("cykliczne") is not None:
        zmiany["cykliczne"] = _zadania_z_terminem(zmiany["cykliczne"])
        stan = ustawienia()["cykliczne_stan"]  # stan usuniętych zadań znika razem z nimi
        harmonogram.zapisz_stan({k: v for k, v in stan.items() if k in {z['id'] for z in zmiany['cykliczne']}})
    if zmiany.get("api_wlaczone") and not ustawienia()["api_klucz"]:
        zmiany["api_klucz"] = openai_api.nowy_klucz()
    if zmiany.get("folder_modeli"):
        nowy = Path(zmiany["folder_modeli"]).expanduser()
        if not nowy.is_absolute():
            raise HTTPException(422, "Podaj pełną ścieżkę folderu, np. D:\\Modele.")
        if menedzer.aktywne:
            raise HTTPException(409, "Trwa instalacja modelu. Zmień folder po jej zakończeniu.")
        try:
            nowy.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            raise HTTPException(422, f"Nie można utworzyć folderu: {e}") from None
        zmiany["folder_modeli"] = str(nowy)
        FOLDER_MODELI = nowy
        menedzer.folder_modeli = nowy
        for serwer in (serwer_mowy, rozpoznawanie):
            serwer.zapomnij_model()
            serwer.folder_modeli = nowy
        serwer_grafiki.zwolnij()
        serwer_grafiki.folder_modeli = instalacja_grafiki.folder = nowy / "grafika"
        serwer_muzyki.zwolnij()
        serwer_muzyki.folder_modeli = instalacja_muzyki.folder = nowy / "muzyka"
        wyszukiwanie.serwer.zwolnij()
        wyszukiwanie.serwer.folder_modeli = nowy
    zmiany = {k: v for k, v in zmiany.items() if v is not None or k in ("hf_token", "civitai_klucz")}
    baza().zapisz_ustawienia(zmiany)
    return ustawienia_dla_przegladarki()


@app.delete("/api/rodzaje/{klucz}")
def usun_postac(klucz: str):
    """D69: usuwa własną postać; zapisane z nią rozmowy stają się zwykłymi rozmowami."""
    if not re.fullmatch(rodzaje.WZOR_WLASNEJ, klucz):
        raise HTTPException(422, "Wbudowanych rodzajów rozmowy nie można usunąć.")
    rodzaje_u = ustawienia()["rodzaje"]
    if klucz not in rodzaje_u:
        raise HTTPException(404, "Nie ma takiej postaci.")
    baza().zapisz_ustawienia({"rodzaje": {k: v for k, v in rodzaje_u.items() if k != klucz}})
    baza().wyczysc_rodzaj(klucz)
    return ustawienia_dla_przegladarki()


@app.post("/api/ustawienia/token/sprawdz")
def sprawdz_token():
    """Sprawdza zapisany token (whoami) - jedyne poza modelami gated miejsce, gdzie token trafia do HF."""
    token = token_hf()
    if not token:
        raise HTTPException(400, "Nie zapisano tokenu.")
    try:
        dane = hf.whoami(token=token)
    except HfHubHTTPError as e:
        if getattr(e.response, "status_code", None) == 401:
            raise HTTPException(400, "Token jest nieprawidłowy albo został unieważniony.") from None
        raise blad_sieci(e) from e
    except Exception as e:  # noqa: BLE001
        raise blad_sieci(e) from e
    return {"konto": dane.get("name"), "uprawnienia": (dane.get("auth") or {}).get("accessToken", {}).get("role")}


@app.post("/api/ustawienia/civitai/sprawdz")
def sprawdz_klucz_civitai():
    """D93: sprawdza zapisany klucz API Civitai (/api/v1/me) - poza tym klucz idzie tylko przy modelach i plikach."""
    klucz = klucz_civitai()
    if not klucz:
        raise HTTPException(400, "Nie zapisano klucza.")
    try:
        dane = civitai.konto(klucz)
    except civitai.BladCivitai:
        raise HTTPException(400, "Klucz jest nieprawidłowy albo został unieważniony.") from None
    except Exception as e:  # noqa: BLE001
        raise blad_sieci(e, "Civitai") from e
    return {"konto": dane.get("username") or dane.get("name")}


@app.post("/api/silnik/wyladuj")
def wyladuj():
    silnik.wyladuj()
    karta_.czat_recznie()
    return {"stan": silnik.stan}


@app.get("/api/silnik/status")
def status():
    return {**silnik.status(), "cykliczne": {"trwa": harmonogram.trwa, "wykonano": harmonogram.wykonano},
            "karta": karta_.stan()}


# --- API: profil sprzętu (D25) ---

@app.get("/api/sprzet")
def pokaz_sprzet():
    return profil_sprzetu()


@app.post("/api/sprzet/sprawdz")
def sprawdz_sprzet():
    """Ponowne wykrycie sprzętu (np. po przeniesieniu na inny komputer) i zapis profilu."""
    global _profil
    if silnik.stan in ("laduje", "gotowy", "generuje"):
        raise HTTPException(409, "Wyładuj model przed sprawdzeniem sprzętu - inaczej jego pamięć "
                                 "zostałaby policzona jako zajęta przez system.")
    profil = sprzet_.wykryj()
    sprzet_.zapisz(PLIK_SPRZETU, profil)
    _profil = {**profil, "zmiana": None}
    return _profil


# --- API: czat ---

@app.post("/api/tokeny")
def tokeny(z: TokenyZadanie):
    wiadomosci = z_dodatkami([w.model_dump() for w in z.wiadomosci], z.rodzaj) if z.wiadomosci else []
    wiadomosci = streszczenie_.z_streszczeniem(wiadomosci, z.streszczenie, z.streszczono)
    return {"tokeny": silnik.policz_tokeny(wiadomosci) if wiadomosci else 0,
            "kontekst": silnik.kontekst}


_stop_czatu = threading.Event()  # przerwanie odpowiedzi z internetem także między krokami narzędzi
_zgody = internet.Zgody()  # D43: żądania wysyłające dane czekają tu na decyzję użytkownika


class EdycjaMediow(BaseModel):  # D92: poprawki z karty obrazu / utworu
    opis: str = Field("", max_length=2000)
    tekst: str = Field("", max_length=4000)
    dlugosc: int | None = Field(None, ge=5, le=240)


class ZgodaZadanie(BaseModel):
    id: str = Field(pattern=r"^[0-9a-f]{32}$")
    zezwol: bool
    nazwa: str | None = Field(None, max_length=120)  # D74: nazwa pliku poprawiona w karcie zapisu
    edycja: EdycjaMediow | None = None


@app.post("/api/czat")
async def czat(z: CzatZadanie):
    global _stop_czatu
    await run_in_threadpool(karta_.czat_potrzebny)  # D123: czat zabrany przez Studio wraca albo 409 z powodem
    parametry = z.parametry.model_dump()
    wiadomosci, zrodla = await run_in_threadpool(z_plikami, [w.model_dump() for w in z.wiadomosci], z.folder, parametry)
    wiadomosci = z_dodatkami(wiadomosci, z.rodzaj)
    wiadomosci = streszczenie_.z_streszczeniem(wiadomosci, z.streszczenie, z.streszczono)
    siec = bool(ustawienia().get("internet"))
    kalk = bool(ustawienia().get("kalkulator"))  # D112
    # D92: obraz i muzyka w rozmowie; D94: nie przy wiadomości z nagraniem - Gemma-4 E2B brała nagranie za prośbę
    # o utwór i wywoływała create_music (próba 2026-11-07), a utwór można zamówić następną wiadomością
    nagranie = bool(z.wiadomosci and z.wiadomosci[-1].nagrania)
    media = await run_in_threadpool(_media_rozmowy) if not z.kontynuacja and not nagranie else None
    if (siec or z.folder or media or kalk) and not z.kontynuacja:  # dokończenie odpowiedzi bez nowych narzędzi
        stop = threading.Event()
        zdarzenia = internet.rozmowa(silnik, wiadomosci, parametry, stop, zgody=_zgody,
                                     sekrety=[ustawienia()[k] for k in SEKRETY], siec=siec,
                                     folder=folder_rozmowy(z.folder) if z.folder else None, przeczytano=bool(zrodla),
                                     polecenie=z.wiadomosci[-1].content if z.wiadomosci and z.wiadomosci[-1].role == "user" else "",
                                     media=media, kalkulator=kalk)
        pierwsze = await run_in_threadpool(next, zdarzenia)  # błędy silnika jako zwykła odpowiedź HTTP
        _stop_czatu = stop  # dopiero teraz: odrzucony czat (409) nie może odebrać przyciskowi Stop trwającego

        async def strumien_z_internetem():
            dokonczono = False
            try:
                yield sse(*pierwsze)
                if zrodla:
                    yield sse("zrodla", {"zrodla": zrodla})
                async for typ, dane in iterate_in_threadpool(zdarzenia):
                    yield sse(typ, dane)
                dokonczono = True
            except BladSilnika as e:
                yield sse("blad", {"komunikat": str(e)})
            finally:
                if not dokonczono:  # np. zamknięta karta: pętla kończy się po bieżącym tokenie lub żądaniu
                    stop.set()
                    silnik.stop()

        return StreamingResponse(strumien_z_internetem(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    # Przygotowanie (blokada, szablon, przycięcie kontekstu) przed otwarciem strumienia,
    # żeby błędy typu „model zajęty” wróciły jako zwykła odpowiedź HTTP.
    gen = await run_in_threadpool(silnik.generuj, wiadomosci, parametry, z.kontynuacja)

    async def strumien():
        try:
            yield sse("start", gen.info)
            if zrodla:
                yield sse("zrodla", {"zrodla": zrodla})
            async for typ, dane in iterate_in_threadpool(iter(gen)):
                yield sse(typ, dane)
        except BladSilnika as e:
            yield sse("blad", {"komunikat": str(e)})
        finally:
            gen.zatrzymaj()  # np. po zamknięciu karty przeglądarki w trakcie odpowiedzi

    return StreamingResponse(strumien(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.post("/api/czat/streszczenie")
def streszcz_rozmowe(z: CzatZadanie):
    """D66: wołane przed odpowiedzią; gdy rozmowa się nie mieści, model streszcza najstarszą część."""
    wiadomosci = z_dodatkami([w.model_dump() for w in z.wiadomosci], z.rodzaj)
    if silnik.stan != "gotowy" or not wiadomosci:
        return {"potrzebne": False}
    # D76: najpierw znikają najstarsze obrazy (silnik robi to przy generowaniu), dopiero potem streszczamy tekst
    wiadomosci = silnik_.bez_obrazow(wiadomosci, len(wiadomosci) - 1)
    # miejsce liczone razem z fragmentami plików (D73); streszczenie i tak nie obejmuje ostatniej wiadomości
    z_fragmentami = z_dodatkami(z_plikami([w.model_dump() for w in z.wiadomosci], z.folder, z.parametry.model_dump())[0],
                                z.rodzaj)
    z_fragmentami = silnik_.bez_obrazow(z_fragmentami, len(z_fragmentami) - 1)
    do = streszczenie_.plan(silnik.policz_tokeny, z_fragmentami, z.streszczenie, z.streszczono,
                           silnik.limit_promptu(z.parametry.model_dump()))
    if not do:
        return {"potrzebne": False}
    tekst = streszczenie_.streszcz(silnik, wiadomosci, z.streszczenie, z.streszczono, do)
    return {"potrzebne": True, "streszczenie": tekst, "streszczono": do}


# --- API: folder roboczy rozmowy (6.5.2, D73) ---

class FolderPlikow(BaseModel):
    folder: str = Field(min_length=3, max_length=500)


class ZapisPliku(FolderPlikow):
    nazwa: str = Field(min_length=1, max_length=120)
    tresc: str = Field(max_length=2_000_000)
    nadpisz: bool = False


@app.get("/api/pliki")
def pliki_rozmowy(folder: str = Query(min_length=3, max_length=500)):
    katalog = folder_rozmowy(folder)
    return {"folder": str(katalog), "pliki": pliki_.lista(katalog), "maks": pliki_.MAKS_PLIKOW,
            # D109: stan indeksu po znaczeniu; brakujące fragmenty liczą się w tle
            "znaczenie": wyszukiwanie.stan(katalog, pliki_.teksty_folderu(katalog)),
            "model_znaczenia": {"rozmiar": wektory_.ROZMIAR}}


@app.post("/api/wektory/zainstaluj", status_code=202)
def zainstaluj_wektory():
    """D109: model bge-m3 do wyszukiwania po znaczeniu - jeden plik z repozytorium ggml-org (SHA-256 z HF)."""
    menedzer.start(wektory_.REPO, glos={"rodzaj": "wektory", "nazwa": "bge-m3", "wzorce": [wektory_.PLIK],
                                        "folder": str(wektory_.folder_modelu(FOLDER_MODELI))})
    return menedzer.stan()


@app.delete("/api/wektory")
def odinstaluj_wektory():
    wyszukiwanie.serwer.zwolnij()  # plik modelu jest otwarty przez serwer
    zwolnione = muzyka_._usun_plik(wektory_.folder_modelu(FOLDER_MODELI), wektory_.REPO, wektory_.PLIK)
    return {"zwolnione": zwolnione}


WYBOR_FOLDERU = """import sys, tkinter, tkinter.filedialog
okno = tkinter.Tk(); okno.withdraw(); okno.attributes("-topmost", True)
print(tkinter.filedialog.askdirectory(parent=okno, title="Folder roboczy rozmowy", initialdir=sys.argv[1] or None, mustexist=True))"""


class WyborFolderu(BaseModel):
    folder: str = Field("", max_length=500)  # gdzie otworzyć okno


@app.post("/api/pliki/wybierz")
def wybierz_folder(z: WyborFolderu):
    """Systemowe okno wyboru folderu (osobny proces: tkinter potrzebuje własnego wątku głównego)."""
    start = z.folder if z.folder and Path(z.folder).is_dir() else ""
    wynik = subprocess.run([sys.executable, "-c", WYBOR_FOLDERU, start], capture_output=True, text=True,
                           encoding="utf-8", timeout=3600, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    wybrany = wynik.stdout.strip()
    return {"folder": str(Path(wybrany).resolve()) if wybrany else None}


@app.post("/api/pliki/otworz")
def otworz_folder(z: FolderPlikow):
    katalog = folder_rozmowy(z.folder)
    if hasattr(os, "startfile"):
        os.startfile(katalog)  # noqa: S606 - istniejący katalog otwierany w Eksploratorze
    return {"ok": True}


@app.post("/api/pliki/zapisz")
def zapisz_plik(z: ZapisPliku):
    """Etap 1 (D73): zapis odpowiedzi na prośbę użytkownika; istniejący plik tylko po potwierdzeniu (409)."""
    try:
        cel = pliki_.zapisz(folder_rozmowy(z.folder), z.nazwa, z.tresc, z.nadpisz)
    except FileExistsError:
        raise HTTPException(409, f"Plik „{z.nazwa.strip()}” już jest w folderze.") from None
    except pliki_.BladPlikow as e:
        raise HTTPException(422, str(e)) from None
    except OSError as e:
        raise HTTPException(500, f"Nie udało się zapisać pliku: {e}") from None
    return {"ok": True, "plik": cel.name}


@app.post("/api/czat/stop")
def czat_stop():
    _stop_czatu.set()
    _stop_zadania.set()  # D114: także zadanie cykliczne - inaczej pętla narzędzi ruszyłaby z kolejnym krokiem
    silnik.stop()
    return {"ok": True}


@app.post("/api/czat/zgoda")
def czat_zgoda(z: ZgodaZadanie):
    """Decyzja z okna zgody. Model nie wywoła tego sam: adresy lokalne są dla niego zablokowane."""
    nazwa = None
    if z.nazwa is not None and z.zezwol:
        try:
            nazwa = pliki_.sprawdz_nazwe(z.nazwa)
        except pliki_.BladPlikow as e:
            raise HTTPException(422, str(e)) from None  # karta zostaje - użytkownik poprawia nazwę
    if z.edycja is not None and z.zezwol:
        nazwa = z.edycja.model_dump()
    if not _zgody.rozstrzygnij(z.id, z.zezwol, nazwa):
        raise HTTPException(404, "To żądanie już nie czeka na decyzję (upłynął czas albo odpowiedź zatrzymano).")
    return {"ok": True}


# --- zadania cykliczne (6.5a.13, D114) ---

_stop_zadania = threading.Event()  # przycisk Stop przerywa bieżące zadanie cykliczne


def _wykonaj_cykliczne(z: dict) -> int:
    """Polecenie zadania jak pierwsza wiadomość nowej rozmowy, tą samą pętlą narzędzi co czat. Bez okna zgody:
    żądania wysyłające dane albo z danymi prywatnymi są odrzucane (D43), wyszukiwanie i odczyt stron działają."""
    u = ustawienia()
    parametry = u["parametry"]
    wiadomosci = z_dodatkami([*([{"role": "system", "content": u["prompt"]}] if u["prompt"] else []),
                              {"role": "user", "content": z["polecenie"]}], "")
    tekst, myslenie, kroki, koniec = "", "", [], {}
    _stop_zadania.clear()
    for typ, dane in internet.rozmowa(silnik, wiadomosci, parametry, _stop_zadania, zgody=None,
                                      sekrety=[u[k] for k in SEKRETY], siec=bool(u["internet"]),
                                      polecenie=z["polecenie"], kalkulator=bool(u["kalkulator"])):
        if typ == "token":
            tekst += dane
        elif typ == "mysl":
            myslenie += dane
        elif typ == "krok":
            kroki.append(dane)
        elif typ == "koniec":
            koniec = dane
    # meta jak w przeglądarce po odpowiedzi (app.js, zdarzenie „koniec”)
    meta = {**{k: koniec[k] for k in ("tokeny", "tok_s", "czas", "przerwano", "zmyslone_linki", "linki") if k in koniec},
            "model": silnik.model_id, "kroki": kroki, **({"myslenie": myslenie} if myslenie else {})}
    rozmowa_id = baza().utworz_rozmowe(f"{z['nazwa']} · {datetime.now():%d.%m %H:%M}", silnik.model_id,
                                       u["prompt"], parametry)
    baza().zapisz_rozmowe(rozmowa_id, wiadomosci=[{"role": "user", "content": z["polecenie"], "meta": {}},
                                                   {"role": "assistant", "content": tekst.strip(), "meta": meta}],
                          grupa=cykliczne.GRUPA, nowa=True)
    return rozmowa_id


harmonogram = cykliczne.Harmonogram(
    zadania=lambda: ustawienia()["cykliczne"], stan=lambda: ustawienia()["cykliczne_stan"],
    zapisz_stan=lambda stan: baza().zapisz_ustawienia({"cykliczne_stan": stan}),
    gotowy=lambda: silnik.stan == "gotowy", wykonaj=_wykonaj_cykliczne)


@app.get("/api/cykliczne/stan")
def stan_cyklicznych():
    return {"stan": ustawienia()["cykliczne_stan"], "czeka": harmonogram.czekajace(), "trwa": harmonogram.trwa,
            "model_gotowy": silnik.stan == "gotowy"}


@app.post("/api/cykliczne/{id_}/uruchom", status_code=202)
def uruchom_cykliczne(id_: str):
    if not any(z["id"] == id_ for z in ustawienia()["cykliczne"]):
        raise HTTPException(404, "Nie ma takiego zadania.")
    harmonogram.uruchom_teraz(id_)
    return {"ok": True}


# 6.5a.14 (D116): API zgodne z OpenAI dla innych programów na tym komputerze
app.include_router(openai_api.router(lambda: silnik, ustawienia, lambda: karta_.stan()["powod"]))
app.add_exception_handler(openai_api.BladApi, openai_api.odpowiedz_bledu)


@app.post("/api/openai/klucz")
def nowy_klucz_api():
    """Nowy klucz; stary przestaje działać od razu."""
    baza().zapisz_ustawienia({"api_klucz": openai_api.nowy_klucz()})
    return ustawienia_dla_przegladarki()


# Interfejs: pliki z static/ (index.html pod "/"). Montowany na końcu, po trasach API.
app.mount("/", StaticFiles(directory=KATALOG / "static", html=True), name="static")


# --- uruchamianie ---

def _port_zajety(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        return s.connect_ex((host, port)) == 0


def _otworz_gdy_gotowy(url: str, host: str, port: int, limit_s: float = 60):
    koniec = time.monotonic() + limit_s
    while time.monotonic() < koniec:
        if _port_zajety(host, port):
            webbrowser.open(url)
            return
        time.sleep(0.3)


def main():
    global PORT
    import uvicorn

    platforma.wylacz_dlawienie()

    parser = argparse.ArgumentParser(description="CzatAI - lokalny czat z modelami LLM")
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--bez-przegladarki", action="store_true", help="nie otwieraj przeglądarki")
    parser.add_argument("--dane", type=Path, help="inny folder na bazę i profil sprzętu (np. do testów)")
    args = parser.parse_args()
    PORT = args.port  # straż hosta porównuje nagłówek Host z faktycznym portem
    if args.dane:
        global PLIK_BAZY, PLIK_SPRZETU, PLIK_AKTUALIZACJI, FOLDER_METADANYCH, FOLDER_KART
        global FOLDER_OPISOW_GRAFIKI, FOLDER_OPISOW_LORA, FOLDER_OPISOW_POWIEKSZANIA
        PLIK_BAZY = args.dane / "czatai.db"
        PLIK_SPRZETU = args.dane / "sprzet.json"
        PLIK_AKTUALIZACJI = args.dane / "aktualizacje.json"
        # metadane i logo zainstalowanych modeli oraz karty z „Więcej” - też z danymi, nie w prawdziwym dane/
        FOLDER_METADANYCH, FOLDER_KART = args.dane / "modele", args.dane / "karty"
        FOLDER_OPISOW_GRAFIKI = instalacja_grafiki.folder_opisow = FOLDER_METADANYCH / "grafika"
        FOLDER_OPISOW_LORA = FOLDER_METADANYCH / "grafika-lora"
        FOLDER_OPISOW_POWIEKSZANIA = FOLDER_METADANYCH / "grafika-powiekszanie"
        menedzer.folder_metadanych = FOLDER_METADANYCH
        instalacja_muzyki.folder_opisow = FOLDER_METADANYCH / "muzyka"
        galeria.folder = args.dane / "media" / "obrazy"
        galeria_dzwiekow.folder = args.dane / "media" / "dzwieki"
        wyszukiwanie.indeks.plik = args.dane / "wektory.db"
    glos_.przygotuj_folder_glosow((args.dane or KATALOG / "dane") / "glosy")  # D117: próbki dla audio.cpp
    url = f"http://{HOST}:{args.port}/"

    if _port_zajety(HOST, args.port):
        print(f"CzatAI już działa: {url}")
        if not args.bez_przegladarki:
            webbrowser.open(url)
        return

    global FOLDER_MODELI
    FOLDER_MODELI = Path(ustawienia()["folder_modeli"])  # folder z ustawień
    menedzer.folder_modeli = FOLDER_MODELI
    serwer_mowy.folder_modeli = rozpoznawanie.folder_modeli = FOLDER_MODELI
    serwer_grafiki.folder_modeli = instalacja_grafiki.folder = FOLDER_MODELI / "grafika"
    serwer_muzyki.folder_modeli = instalacja_muzyki.folder = FOLDER_MODELI / "muzyka"
    wyszukiwanie.serwer.folder_modeli = FOLDER_MODELI
    threading.Thread(target=_pilnuj_bezczynnosci, name="bezczynnosc", daemon=True).start()
    harmonogram.start()  # D114
    FOLDER_MODELI.mkdir(parents=True, exist_ok=True)
    modele.sprzataj_niepelne(FOLDER_MODELI)  # resztki po przerwanych instalacjach (D17)
    sprawdz_aktualizacje_w_tle()
    profil = profil_sprzetu()  # przed pierwszym użyciem CUDA, żeby nie liczyć pamięci samej aplikacji
    if profil.get("zmiana"):
        print(f"Uwaga: sprzęt różni się od zapisanego profilu ({profil['zmiana']}). "
              "Odśwież go: Modele → Sprawdź ponownie.")
    gpu = silnik.gpu or "brak GPU z CUDA - praca na CPU"
    print(f"CzatAI: {url}  ({gpu})")
    if not args.bez_przegladarki and not ustawienia()["okno_przegladarka"]:
        import okno
        if okno.dostepne():  # D83: własne okno; zamknięcie go kończy aplikację
            print("Zamknij okno CzatAI, żeby zakończyć aplikację.")
            try:
                okno.uruchom(app, HOST, args.port, url, KATALOG / "dane" / "okno")
                zwolnij_wszystko()
                return
            except Exception as e:  # noqa: BLE001 - zapasowo przeglądarka
                print(f"Nie udało się otworzyć okna CzatAI ({e}) - otwieram przeglądarkę.")
        else:
            print("Brak składnika Microsoft Edge WebView2 - CzatAI otworzy się w przeglądarce.")
    print("Zamknij to okno albo naciśnij Ctrl+C, żeby zatrzymać aplikację.")
    if not args.bez_przegladarki:
        threading.Thread(target=_otworz_gdy_gotowy, args=(url, HOST, args.port), daemon=True).start()
    try:
        uvicorn.run(app, host=HOST, port=args.port, log_level="warning")
    finally:
        zwolnij_wszystko()


if __name__ == "__main__":
    main()
