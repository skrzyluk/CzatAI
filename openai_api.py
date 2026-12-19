"""Lokalne API zgodne z OpenAI (plan 6.5a.14, D116): /v1/models i /v1/chat/completions dla innych programów
na tym komputerze (VS Code: Continue, Cline; skrypty z biblioteką openai; curl).

Domyślnie wyłączone. Zamiast nagłówka X-CzatAI wymaga klucza (Authorization: Bearer); żądania z przeglądarki
(z nagłówkiem Origin) odrzuca straż hosta w app.py. Odpowiada goły bieżący model: bez promptu systemowego
aplikacji, pamięci, internetu i narzędzi, nic nie trafia do rozmów. Pole `model` w żądaniu jest pomijane.
"""
import json
import secrets
import time
from typing import Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field
from starlette.concurrency import iterate_in_threadpool, run_in_threadpool

from silnik import BladSilnika, Zajety

CZEKAJ_S = 120  # model zajęty (czat, zadanie cykliczne, ładowanie) - żądanie czeka w kolejce
PREFIKS_KLUCZA = "czatai-"


def nowy_klucz() -> str:
    return PREFIKS_KLUCZA + secrets.token_urlsafe(32)


class BladApi(Exception):
    """Błąd w formacie OpenAI: {"error": {"message", "type", "code"}}."""

    def __init__(self, status: int, komunikat: str, typ: str = "invalid_request_error"):
        super().__init__(komunikat)
        self.status, self.typ = status, typ


async def odpowiedz_bledu(request: Request, e: BladApi) -> JSONResponse:
    return JSONResponse({"error": {"message": str(e), "type": e.typ, "code": e.typ}}, status_code=e.status)


class Wiadomosc(BaseModel):
    role: Literal["system", "developer", "user", "assistant"]
    content: str | list[dict] | None = None


class Zadanie(BaseModel):
    model: str = ""
    messages: list[Wiadomosc] = Field(min_length=1, max_length=2000)
    stream: bool = False
    temperature: float | None = Field(None, ge=0, le=2)
    top_p: float | None = Field(None, gt=0, le=1)
    max_tokens: int | None = Field(None, ge=1, le=16384)
    max_completion_tokens: int | None = Field(None, ge=1, le=16384)


def tekst(content) -> str:
    """Treść wiadomości: napis albo lista części; obsługiwany jest tylko tekst."""
    if content is None or isinstance(content, str):
        return content or ""
    if any(c.get("type") != "text" for c in content):
        raise BladApi(400, "Obsługiwany jest tylko tekst (bez obrazów i dźwięku).")
    return "\n".join(str(c.get("text", "")) for c in content)


def wiadomosci_i_parametry(z: Zadanie) -> tuple[list[dict], dict]:
    wiadomosci = [{"role": "system" if w.role == "developer" else w.role, "content": tekst(w.content)} for w in z.messages]
    parametry = {"temperature": z.temperature, "top_p": z.top_p, "max_new_tokens": z.max_completion_tokens or z.max_tokens}
    return wiadomosci, {k: v for k, v in parametry.items() if v is not None}


def generuj(silnik, wiadomosci: list[dict], parametry: dict, czekaj_s: float = CZEKAJ_S, powod_karty=lambda: None):
    """silnik.generuj, a gdy model jest zajęty albo się ładuje - ponawia do czekaj_s sekund.

    powod_karty(): czemu model czatu oddał kartę (np. Studio) - wtedy 503 server_busy zamiast „nie załadowano” (D123)."""
    koniec = time.monotonic() + czekaj_s
    while True:
        try:
            return silnik.generuj(wiadomosci, parametry)
        except Zajety:
            pass
        except BladSilnika as e:
            if silnik.stan in ("brak", "blad"):
                if powod := powod_karty():
                    raise BladApi(503, f"{powod} Spróbuj później.", "server_busy") from None
                raise BladApi(503, "W CzatAI nie załadowano modelu.", "model_not_loaded") from None
            if silnik.stan != "laduje":  # np. rozmowa nie mieści się w kontekście
                raise BladApi(400, str(e)) from None
        if time.monotonic() >= koniec:
            raise BladApi(503, f"Model jest zajęty dłużej niż {czekaj_s:.0f} s. Spróbuj ponownie.", "server_busy")
        time.sleep(0.5)


def powod_konca(statystyki: dict) -> str:
    return "length" if statystyki.get("ucieto") else "stop"


def router(daj_silnik, ustawienia, powod_karty=lambda: None) -> APIRouter:
    """daj_silnik(): bieżący obiekt silnika (testy podmieniają go w app); ustawienia(): słownik ustawień;
    powod_karty(): arbiter karty (D123) - tło nigdy jej nie zabiera."""

    def sprawdz_klucz(request: Request) -> None:
        u = ustawienia()
        if not u.get("api_wlaczone"):
            raise BladApi(403, "API jest wyłączone. Włącz je w CzatAI: Ustawienia → API dla innych programów.",
                          "permission_denied")
        naglowek = request.headers.get("authorization", "")
        podany = naglowek[7:].strip() if naglowek[:7].lower() == "bearer " else ""
        klucz = u.get("api_klucz") or ""
        if not klucz or not secrets.compare_digest(podany.encode(), klucz.encode()):
            raise BladApi(401, "Nieprawidłowy klucz API (Authorization: Bearer …).", "invalid_api_key")

    r = APIRouter(prefix="/v1", dependencies=[Depends(sprawdz_klucz)])

    @r.get("/models")
    def modele():
        s = daj_silnik()
        dane = [{"id": s.model_id, "object": "model", "created": 0, "owned_by": "czatai"}] \
            if s.stan in ("gotowy", "generuje") and s.model_id else []
        return {"object": "list", "data": dane}

    @r.post("/chat/completions")
    async def czat(z: Zadanie):
        s = daj_silnik()
        wiadomosci, parametry = wiadomosci_i_parametry(z)
        gen = await run_in_threadpool(generuj, s, wiadomosci, parametry, CZEKAJ_S, powod_karty)
        id_, model, utworzono = f"chatcmpl-{secrets.token_hex(12)}", s.model_id, int(time.time())

        def kawalek(delta: dict, powod: str | None = None) -> str:
            return "data: " + json.dumps({"id": id_, "object": "chat.completion.chunk", "created": utworzono,
                                          "model": model, "choices": [{"index": 0, "delta": delta,
                                                                       "finish_reason": powod}]},
                                         ensure_ascii=False) + "\n\n"

        if z.stream:
            async def strumien():
                try:
                    yield kawalek({"role": "assistant", "content": ""})
                    async for typ, dane in iterate_in_threadpool(iter(gen)):
                        if typ == "token":
                            yield kawalek({"content": dane})
                        elif typ == "koniec":
                            yield kawalek({}, powod_konca(dane))
                    yield "data: [DONE]\n\n"
                except BladSilnika as e:
                    yield "data: " + json.dumps({"error": {"message": str(e), "type": "server_error"}},
                                                ensure_ascii=False) + "\n\n"
                finally:
                    gen.zatrzymaj()  # klient rozłączony w trakcie odpowiedzi

            return StreamingResponse(strumien(), media_type="text/event-stream",
                                     headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

        def zbierz():
            czesci, statystyki = [], {}
            try:
                for typ, dane in gen:
                    if typ == "token":
                        czesci.append(dane)
                    elif typ == "koniec":
                        statystyki = dane
            finally:
                gen.zatrzymaj()
            return "".join(czesci), statystyki

        try:
            odpowiedz, statystyki = await run_in_threadpool(zbierz)
        except BladSilnika as e:
            raise BladApi(500, str(e), "server_error") from None
        prompt = gen.info.get("tokeny_promptu", 0)
        wygenerowane = statystyki.get("tokeny", 0)
        return {"id": id_, "object": "chat.completion", "created": utworzono, "model": model,
                "choices": [{"index": 0, "message": {"role": "assistant", "content": odpowiedz},
                             "finish_reason": powod_konca(statystyki)}],
                "usage": {"prompt_tokens": prompt, "completion_tokens": wygenerowane,
                          "total_tokens": prompt + wygenerowane}}

    return r
