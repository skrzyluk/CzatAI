"""API zgodne z OpenAI (6.5a.14, D116): klucz, straż hosta, goły model, strumień, czekanie na zajęty model."""
import json

import pytest
from fastapi.testclient import TestClient

import app as aplikacja
import openai_api
from silnik import BladSilnika, Zajety
from test_api import AtrapaGenerowania, atrapa  # noqa: F401 - fikstura

PYTANIE = {"model": "dowolny", "messages": [{"role": "system", "content": "Bądź zwięzły."},
                                            {"role": "user", "content": [{"type": "text", "text": "hej"}]}]}


@pytest.fixture
def program(atrapa, monkeypatch):  # noqa: F811
    """Klient jak zewnętrzny program: bez X-CzatAI i bez Origin, ze strażą hosta."""
    monkeypatch.delenv("CZATAI_BEZ_STRAZY", raising=False)
    ui = TestClient(aplikacja.app, base_url=f"http://127.0.0.1:{aplikacja.PORT}", headers={"X-CzatAI": "1"})
    klucz = ui.put("/api/ustawienia", json={"api_wlaczone": True}).json()["api_klucz"]
    assert klucz.startswith("czatai-") and len(klucz) > 40
    k = TestClient(aplikacja.app, base_url=f"http://127.0.0.1:{aplikacja.PORT}",
                   headers={"Authorization": f"Bearer {klucz}"})
    k.ui, k.klucz = ui, klucz
    return k


def test_wylaczone_i_zly_klucz(atrapa, monkeypatch):  # noqa: F811
    monkeypatch.delenv("CZATAI_BEZ_STRAZY", raising=False)
    k = TestClient(aplikacja.app, base_url=f"http://127.0.0.1:{aplikacja.PORT}")
    odp = k.get("/v1/models")
    assert odp.status_code == 403 and odp.json()["error"]["type"] == "permission_denied"  # domyślnie wyłączone
    assert k.put("/api/ustawienia", json={"api_wlaczone": True}).status_code == 403  # bez X-CzatAI jak dotąd
    k.put("/api/ustawienia", json={"api_wlaczone": True}, headers={"X-CzatAI": "1"})
    assert k.get("/v1/models").status_code == 401
    assert k.get("/v1/models", headers={"Authorization": "Bearer czatai-zly"}).json()["error"]["code"] == "invalid_api_key"


def test_straz_hosta_dla_api(program):
    assert program.get("/v1/models").status_code == 200
    # przeglądarka - także z adresu samej aplikacji - nie dostaje się do API nawet z kluczem
    assert program.get("/v1/models", headers={"Origin": f"http://127.0.0.1:{aplikacja.PORT}"}).status_code == 403
    assert program.post("/v1/chat/completions", json=PYTANIE, headers={"Origin": "app://obsidian.md"}).status_code == 403
    obcy = TestClient(aplikacja.app, base_url="http://zly.pl", headers={"Authorization": f"Bearer {program.klucz}"})
    assert obcy.get("/v1/models").status_code == 400  # DNS rebinding


def test_modele(program, atrapa):  # noqa: F811
    assert program.get("/v1/models").json()["data"] == [
        {"id": "autor/zaladowany", "object": "model", "created": 0, "owned_by": "czatai"}]
    atrapa.stan = "brak"
    assert program.get("/v1/models").json()["data"] == []


def test_odpowiedz_goly_model(program, atrapa):  # noqa: F811
    atrapa.generowanie = AtrapaGenerowania(["Cze", "ść"])
    odp = program.post("/v1/chat/completions", json={**PYTANIE, "temperature": 0.2, "max_tokens": 50})
    assert odp.status_code == 200
    d = odp.json()
    assert d["object"] == "chat.completion" and d["model"] == "autor/zaladowany"
    assert d["choices"][0]["message"] == {"role": "assistant", "content": "Cześć"}
    assert d["choices"][0]["finish_reason"] == "stop"
    assert d["usage"] == {"prompt_tokens": 12, "completion_tokens": 2, "total_tokens": 14}
    wiadomosci, parametry = atrapa.ostatnie
    # bez promptu aplikacji, daty, „O mnie” - dokładnie to, co przysłał program
    assert wiadomosci == [{"role": "system", "content": "Bądź zwięzły."}, {"role": "user", "content": "hej"}]
    assert parametry == {"temperature": 0.2, "max_new_tokens": 50}
    assert atrapa.generowanie.zatrzymane


def test_strumien(program, atrapa):  # noqa: F811
    atrapa.generowanie = AtrapaGenerowania(["a", "b"])
    odp = program.post("/v1/chat/completions", json={**PYTANIE, "stream": True})
    bloki = [b.removeprefix("data: ") for b in odp.text.strip().split("\n\n")]
    assert bloki[-1] == "[DONE]"
    kawalki = [json.loads(b)["choices"][0] for b in bloki[:-1]]
    assert [c["delta"] for c in kawalki] == [{"role": "assistant", "content": ""}, {"content": "a"}, {"content": "b"}, {}]
    assert kawalki[-1]["finish_reason"] == "stop"


def test_bledy(program, atrapa):  # noqa: F811
    obraz = {**PYTANIE, "messages": [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": "x"}}]}]}
    assert program.post("/v1/chat/completions", json=obraz).status_code == 400
    atrapa.wyjatek, atrapa.stan = BladSilnika("Najpierw załaduj model."), "brak"
    odp = program.post("/v1/chat/completions", json=PYTANIE)
    assert odp.status_code == 503 and odp.json()["error"]["code"] == "model_not_loaded"
    aplikacja.karta_.wlasciciel, aplikacja.karta_.czat = "grafika", {"jak": "wyladuj"}  # D123: czat oddał kartę Studio
    odp = program.post("/v1/chat/completions", json=PYTANIE)
    assert odp.status_code == 503 and odp.json()["error"]["code"] == "server_busy" and "Studio" in odp.json()["error"]["message"]
    aplikacja.karta_.wlasciciel = aplikacja.karta_.czat = None
    atrapa.wyjatek, atrapa.stan = BladSilnika("Wiadomość jest za długa i nie mieści się w kontekście modelu."), "gotowy"
    assert program.post("/v1/chat/completions", json=PYTANIE).status_code == 400


def test_czeka_na_zajety_model(monkeypatch):
    monkeypatch.setattr(openai_api.time, "sleep", lambda s: None)

    class Silnik:
        stan, proby = "generuje", 0

        def generuj(self, w, p):
            self.proby += 1
            if self.proby < 3:
                raise Zajety("Model już generuje odpowiedź.")
            return "gen"

    s = Silnik()
    assert openai_api.generuj(s, [], {}) == "gen" and s.proby == 3
    s.proby = -10**9  # zajęty bez końca
    with pytest.raises(openai_api.BladApi) as e:
        openai_api.generuj(s, [], {}, czekaj_s=0)
    assert e.value.status == 503 and e.value.typ == "server_busy"


def test_nowy_klucz_uniewaznia_stary(program):
    nowy = program.ui.post("/api/openai/klucz").json()["api_klucz"]
    assert nowy != program.klucz
    assert program.get("/v1/models").status_code == 401
    assert program.get("/v1/models", headers={"Authorization": f"Bearer {nowy}"}).status_code == 200
    # wyłączenie i ponowne włączenie zostawia klucz
    program.ui.put("/api/ustawienia", json={"api_wlaczone": False})
    assert program.ui.put("/api/ustawienia", json={"api_wlaczone": True}).json()["api_klucz"] == nowy
