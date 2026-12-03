"""Testy funkcji silnika, które nie wymagają modelu ani GPU."""
import pytest
import torch
from safetensors.torch import save_file

import threading

from silnik import (
    GB,
    Generowanie,
    czesc_na_cpu,
    maks_kontekst_modelu,
    pamiec_kontekstu,
    policz_parametry,
    przytnij,
    wybierz_kwantyzacje,
    z_promptem_systemowym,
)

# fragment config.json modelu Qwen2.5-0.5B-Instruct
QWEN_05B = {
    "num_hidden_layers": 24,
    "num_attention_heads": 14,
    "num_key_value_heads": 2,
    "hidden_size": 896,
    "max_position_embeddings": 32768,
}


def znaki(wiadomosci):
    return sum(len(w["content"]) for w in wiadomosci)


def w(role, tekst):
    return {"role": role, "content": tekst}


class TestPrzytnij:
    def test_bez_zmian_gdy_miesci_sie(self):
        rozmowa = [w("system", "S"), w("user", "aaaa"), w("assistant", "bbbb")]
        assert przytnij(rozmowa, znaki, 100) == (rozmowa, 0)

    def test_usuwa_najstarsze_i_zachowuje_system(self):
        rozmowa = [w("system", "SS"), w("user", "1111"), w("assistant", "2222"),
                   w("user", "3333"), w("assistant", "4444"), w("user", "5555")]
        wynik, usuniete = przytnij(rozmowa, znaki, 2 + 4 * 3)
        assert wynik[0] == w("system", "SS")
        assert [x["content"] for x in wynik[1:]] == ["3333", "4444", "5555"]
        assert usuniete == 2

    def test_nie_zaczyna_od_odpowiedzi_modelu(self):
        rozmowa = [w("user", "1111"), w("assistant", "2222"), w("user", "3333")]
        wynik, usuniete = przytnij(rozmowa, znaki, 9)
        assert wynik == [w("user", "3333")]
        assert usuniete == 2

    def test_ostatnia_wiadomosc_zostaje_nawet_gdy_za_dluga(self):
        rozmowa = [w("user", "x" * 50)]
        assert przytnij(rozmowa, znaki, 10) == (rozmowa, 0)

    def test_bez_promptu_systemowego(self):
        rozmowa = [w("user", "11"), w("assistant", "22"), w("user", "33")]
        wynik, _ = przytnij(rozmowa, znaki, 4)
        assert wynik == [w("user", "33")]


def test_pamiec_kontekstu_qwen():
    # 2 (K i V) * 24 warstwy * 2 głowy KV * 64 wymiar * 8192 tokeny * 2 bajty
    assert pamiec_kontekstu(QWEN_05B, 8192) == 2 * 24 * 2 * 64 * 8192 * 2


def test_pamiec_kontekstu_z_text_config_i_head_dim():
    config = {"text_config": {"num_hidden_layers": 2, "num_attention_heads": 8, "head_dim": 128}}
    assert pamiec_kontekstu(config, 10) == 2 * 2 * 8 * 128 * 10 * 2


def test_maks_kontekst_modelu():
    assert maks_kontekst_modelu(QWEN_05B) == 32768
    assert maks_kontekst_modelu({"text_config": {"max_position_embeddings": 4096}}) == 4096
    assert maks_kontekst_modelu({}) is None


class TestWyborKwantyzacji:
    def test_maly_model_w_pelnej_precyzji(self):
        assert wybierz_kwantyzacje(494_000_000, QWEN_05B, 8192, int(3.5 * GB)) == "brak"

    def test_duzy_model_w_4bit(self):
        assert wybierz_kwantyzacje(3_100_000_000, QWEN_05B, 8192, int(3.5 * GB)) == "4bit"

    def test_mala_ilosc_wolnej_pamieci(self):
        assert wybierz_kwantyzacje(494_000_000, QWEN_05B, 8192, int(1.2 * GB)) == "4bit"

    def test_za_duzy_na_4bit_to_pelna_precyzja_z_ram(self):
        # 4-bit nie pozwala przenieść warstw do RAM (pomiar 2026-10-20), więc większy model: bf16 z częścią w RAM
        assert wybierz_kwantyzacje(7_500_000_000, QWEN_05B, 8192, int(3.5 * GB)) == "brak"


def test_z_promptem_systemowym():
    assert z_promptem_systemowym([w("user", "a")]) == [w("system", ""), w("user", "a")]
    rozmowa = [w("system", "Pisz krótko."), w("user", "a")]
    assert z_promptem_systemowym(rozmowa) == rozmowa


def test_czesc_na_cpu():
    assert czesc_na_cpu([("cuda:0", 100), ("cuda:0", 300)], True) == 0
    assert czesc_na_cpu([("cpu", 100)], True) == 1
    assert czesc_na_cpu([("cuda:0", 100), ("cpu", 300)], True) == 0.75
    assert czesc_na_cpu([("cuda:0", 50), ("meta", 50)], True) == 0.5
    assert czesc_na_cpu([], True) == 0
    assert czesc_na_cpu([("cpu", 100)], False) == 0  # bez GPU praca na CPU to norma, nie offload


def test_policz_parametry(tmp_path):
    save_file({"a": torch.zeros(10, 20), "b": torch.zeros(5)}, tmp_path / "model-1.safetensors")
    save_file({"c": torch.zeros(3, 3, 3)}, tmp_path / "model-2.safetensors")
    assert policz_parametry(tmp_path) == 200 + 5 + 27


def test_policz_parametry_pusty_folder(tmp_path):
    assert policz_parametry(tmp_path) == 0


def _odpowiedz(fragmenty, mysli=False):
    gen = Generowanie({}, threading.Event(), mysli)
    for f in [*fragmenty, None]:
        gen._kolejka.put(f)
    return "".join(d for typ, d in gen if typ == "token")


def test_myslenie_ukryte():
    assert _odpowiedz(["<thi", "nk>plan", "</th", "ink>\n\nCześć!"]) == "Cześć!"
    assert _odpowiedz(["Najpierw plan.", "</think>", " Cześć!"], mysli=True) == "Cześć!"  # <think> był w prompcie
    assert _odpowiedz(["<think></think>", "Cześć!"]) == "Cześć!"
    assert _odpowiedz(["<b>", "Cześć!</b>"]) == "<b>Cześć!</b>"  # inny znacznik HTML nie jest myśleniem
    assert _odpowiedz(["Zwykła ", "odpowiedź"]) == "Zwykła odpowiedź"
    assert _odpowiedz(["<think>urwane"]) == "<think>urwane"  # bez </think> nic nie ginie


def _z_mysleniem(fragmenty, mysli=False):
    gen = Generowanie({}, threading.Event(), mysli, pokaz_mysli=True)
    for f in [*fragmenty, None]:
        gen._kolejka.put(f)
    zdarzenia = [(typ, d) for typ, d in gen if typ in ("mysl", "token")]
    return tuple("".join(d for typ, d in zdarzenia if typ == rodzaj) for rodzaj in ("mysl", "token"))


def test_myslenie_pokazane():  # 6.5a.6
    assert _z_mysleniem(["<thi", "nk>Najpierw", " plan.</th", "ink>\n\nCześć!", " Jak leci?"]) == ("Najpierw plan.", "Cześć! Jak leci?")
    assert _z_mysleniem(["Plan od razu.", "</think>", " Cześć!"], mysli=True) == ("Plan od razu.", "Cześć!")
    assert _z_mysleniem(["<think></think>", "Cześć!"]) == ("", "Cześć!")
    assert _z_mysleniem(["Zwykła ", "odpowiedź"]) == ("", "Zwykła odpowiedź")  # model bez myślenia
    assert _z_mysleniem(["<b>", "Cześć!</b>"]) == ("", "<b>Cześć!</b>")
    assert _z_mysleniem(["<think>urwane w pół sło"]) == ("urwane w pół sło", "")  # Stop albo limit w trakcie myślenia
    # Gemma-4: inne znaczniki, ten sam podział
    gemma = ["<|chan", "nel>thought\nThinking Process:\n1. Liczę.", "<chan", "nel|>17 razy 23 to 391."]
    assert _z_mysleniem(gemma) == ("\nThinking Process:\n1. Liczę.", "17 razy 23 to 391.")
    assert _odpowiedz(gemma) == "17 razy 23 to 391."  # przy wyłączonym pokazywaniu myślenie znika jak dotąd
    assert _z_mysleniem(["<|channel>inne", " rzeczy"]) == ("", "<|channel>inne rzeczy")
    # myślenie płynie na bieżąco, nie dopiero po </think>
    gen = Generowanie({}, threading.Event(), pokaz_mysli=True)
    gen._kolejka.put("<think>Długi tok myślenia modelu")
    assert next(iter(gen)) == ("mysl", "Długi tok myślenia")


def test_szablon_ze_znacznikiem_generation():
    from backend_llamacpp import _szablon
    szablon = _szablon("{%- for m in messages -%}{%- if m.role == 'assistant' -%}{%- generation -%}"
                       "A:{{ m.content }}{%- endgeneration -%}{%- else -%}U:{{ m.content }}{%- endif -%}{%- endfor -%}")
    assert szablon.render(messages=[{"role": "user", "content": "x"}, {"role": "assistant", "content": "y"}]) == "U:xA:y"


def test_log_llama_liczba_warstw_na_karcie():
    """6.2.3: linia z logu llama-server b11960 przy -lv 4 (pomiar 2026-11-02, Bielik 7B Q4_K_M, RTX 3050 4 GB)."""
    from types import SimpleNamespace

    from backend_llamacpp import BackendLlamaCpp
    b = BackendLlamaCpp()
    log = ["\x1b[34m0.01.185.204\x1b[0m \x1b[32mI \x1b[0mload_tensors: offloading 24 repeating layers to GPU\n",
           "\x1b[34m0.01.185.205\x1b[0m \x1b[32mI \x1b[0mload_tensors: offloaded 25/41 layers to GPU\n",
           *[f"linia {i}\n" for i in range(300)]]  # więcej niż mieści bufor logu
    b._czytaj_log(SimpleNamespace(stderr=iter(log)))
    assert b.warstwy == [25, 41] and len(b._log) == 200


def test_rezerwa_karty_trafia_do_marginesu_llama():
    """6.2.5: pomiar P0 część D - --fit nie widzi Whispera na karcie, więc margines -fitt rośnie o jego pamięć."""
    from silnik import Silnik
    s = Silnik()
    assert s._nowy_backend("llamacpp").rezerwa_mib == 0
    s.rezerwa_karty = lambda: 1350 * 2**20
    assert s._nowy_backend("llamacpp").rezerwa_mib == 1350


def test_generowanie_oznacza_odpowiedz_ucieta_na_limicie():
    """D70: „Kontynuuj” pokazuje się, gdy odpowiedź wyczerpała limit tokenów i nikt jej nie przerwał."""
    from silnik import Generowanie

    def koniec(wygenerowane, przerwane=False, max_nowych=5):
        stop = threading.Event()
        if przerwane:
            stop.set()
        g = Generowanie({}, stop, max_nowych=max_nowych)
        g.wygenerowane = wygenerowane
        g._kolejka.put(None)
        return dict(list(g))["koniec"]["ucieto"]

    assert koniec(5) is True and koniec(4) is False and koniec(5, przerwane=True) is False
    assert koniec(5, max_nowych=None) is False


def test_uszkodzony_plik_safetensors_czytelny_komunikat(tmp_path, monkeypatch):
    """6.1.1: obcięty plik wag - po polsku, co zrobić, zamiast „Error while deserializing header…”."""
    from safetensors import safe_open

    from backend_transformers import BackendTransformers, BladBackendu

    plik = tmp_path / "model.safetensors"
    save_file({"w": torch.zeros(4)}, str(plik))
    plik.write_bytes(plik.read_bytes()[:5])  # jak przerwane kopiowanie

    def zaladuj(*a):
        with safe_open(str(plik), "pt"):
            pass

    b = BackendTransformers(cuda=False)
    monkeypatch.setattr(b, "_zaladuj", zaladuj)
    with pytest.raises(BladBackendu, match="^Plik modelu jest uszkodzony albo niepełny"):
        b.zaladuj(tmp_path, "brak", 8192, False)
