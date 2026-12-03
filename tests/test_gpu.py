"""Test integracyjny na prawdziwym modelu: najmniejszym kompletnym modelu z folderu modele/."""
import json
import time
from pathlib import Path

import pytest
import torch

import modele
from silnik import Silnik, Zajety, policz_parametry, wybierz_kwantyzacje

FOLDER = Path(__file__).resolve().parent.parent / "modele"
# tylko modele, które w 4-bit zmieszczą się w całości na karcie (test ma być szybki i nie zależeć od RAM)
_vram = torch.cuda.get_device_properties(0).total_memory if torch.cuda.is_available() else 0
_kandydaci = sorted((m for m in modele.lista_lokalnych(FOLDER) if m["kompletny"] and not m["wymaga_kodu"]
                     and m["parametry"] and m["parametry"] * 0.6 + 1.2 * 1024**3 < _vram),
                    key=lambda m: m["rozmiar"])
MODEL = _kandydaci[0]["id"] if _kandydaci else None
sciezka = Path(_kandydaci[0]["sciezka"]) if _kandydaci else None

pytestmark = [
    pytest.mark.gpu,
    pytest.mark.skipif(not torch.cuda.is_available(), reason="brak CUDA"),
    pytest.mark.skipif(sciezka is None, reason="brak zainstalowanego modelu, który w 4-bit mieści się na karcie"),
]


def czekaj_na(silnik, stany, limit=180):
    koniec = time.monotonic() + limit
    while silnik.stan not in stany:
        assert time.monotonic() < koniec, f"przekroczono czas, stan: {silnik.stan}"
        time.sleep(0.2)


@pytest.fixture(scope="module")
def silnik():
    s = Silnik()
    s.wolny_vram_przed = torch.cuda.mem_get_info()[0]
    s.zaladuj_w_tle(MODEL, sciezka, "auto")
    czekaj_na(s, ("gotowy", "blad"))
    assert s.stan == "gotowy", s.blad
    yield s
    s.wyladuj()


def test_auto_kwantyzacja_wg_wolnej_pamieci(silnik):
    # Wynik zależy od tego, ile VRAM zajmują inne programy (np. gry).
    config = json.loads((sciezka / "config.json").read_text(encoding="utf-8"))
    oczekiwana = wybierz_kwantyzacje(policz_parametry(sciezka), config, 8192, silnik.wolny_vram_przed)
    assert silnik.kwantyzacja == oczekiwana
    assert silnik.kontekst <= 8192
    if silnik.wolny_vram_przed > 2.5 * 1024**3 and policz_parametry(sciezka) < 600_000_000:
        assert silnik.kwantyzacja == "brak"  # mały model przy wolnej karcie: pełna precyzja


def test_generowanie(silnik):
    gen = silnik.generuj([{"role": "user", "content": "Powiedz: dzień dobry"}],
                         {"temperature": 0, "max_new_tokens": 20})
    zdarzenia = list(gen)
    tekst = "".join(d for t, d in zdarzenia if t == "token")
    typ, statystyki = zdarzenia[-1]
    assert typ == "koniec"
    assert tekst.strip()
    assert 0 < statystyki["tokeny"] <= 20
    assert silnik.stan == "gotowy"


def test_brak_ukrytego_promptu_systemowego(silnik):
    # D16: bez promptu użytkownika szablon (np. Qwen) nie może dokleić własnego („You are Qwen…”)
    prompt = silnik._prompt([{"role": "user", "content": "Cześć"}])
    assert "Alibaba" not in prompt and "You are" not in prompt
    assert silnik._prompt([{"role": "system", "content": "Pisz krótko."},
                           {"role": "user", "content": "Cześć"}]).count("Pisz krótko.") == 1


def test_stop_ponizej_sekundy_i_blokada(silnik):
    gen = silnik.generuj([{"role": "user", "content": "Napisz długie opowiadanie o Krakowie."}],
                         {"temperature": 0.7, "max_new_tokens": 500})
    with pytest.raises(Zajety):
        silnik.generuj([{"role": "user", "content": "drugie"}])
    it = iter(gen)
    for _ in range(5):
        next(it)
    t = time.perf_counter()
    gen.zatrzymaj()
    reszta = list(it)
    assert time.perf_counter() - t < 1.0
    assert reszta[-1][0] == "koniec" and reszta[-1][1]["przerwano"]
    assert reszta[-1][1]["tokeny"] < 500


def test_przycinanie_kontekstu(silnik):
    dlugi = "słowo " * 3000  # ok. 3-6 tys. tokenów na wiadomość
    rozmowa = [{"role": "system", "content": "Odpowiadaj krótko."},
               {"role": "user", "content": dlugi}, {"role": "assistant", "content": dlugi},
               {"role": "user", "content": "Ile to 2+2?"}]
    gen = silnik.generuj(rozmowa, {"temperature": 0, "max_new_tokens": 10})
    assert gen.info["usuniete"] >= 1
    assert gen.info["tokeny_promptu"] <= gen.info["kontekst"] - 10
    list(gen)


def test_wyladowanie_zwalnia_vram():
    przed = torch.cuda.memory_allocated()  # model z innych testów może być nadal załadowany
    s = Silnik()
    s.zaladuj_w_tle(MODEL, sciezka, "4bit")
    czekaj_na(s, ("gotowy", "blad"))
    assert s.stan == "gotowy", s.blad
    assert s.kwantyzacja == "4bit"
    if s.offload > 0:
        s.wyladuj()
        pytest.skip(f"za mało wolnego VRAM - {s.offload:.1%} modelu trafiło do RAM")
    assert torch.cuda.memory_allocated() - przed > 200 * 1024**2
    s.wyladuj()
    assert s.stan == "brak"
    assert torch.cuda.memory_allocated() - przed < 20 * 1024**2
