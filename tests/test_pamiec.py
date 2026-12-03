"""Testy szacowania pamięci i oceny dopasowania do sprzętu."""
from pamiec import (GB, NARZUT_CUDA, dopasowanie, najlepsza_ocena, opis_wag, parametry_osadzen, ram_offloadu,
                    szacunki_pamieci)

QWEN_05B = {"num_hidden_layers": 24, "num_attention_heads": 14, "num_key_value_heads": 2,
            "hidden_size": 896, "vocab_size": 151936, "tie_word_embeddings": True}
# budżet z profilu sprzętu (sprzet.budzet): 4 GB VRAM - 0,3 GB rezerwy, RAM po odjęciu rezerwy
SPRZET = {"vram": int(3.7 * GB), "ram": 8 * GB}


def test_opis_wag_pelna_precyzja():
    w = opis_wag({"BF16": 1_000_000})
    assert w == {"parametry": 1_000_000, "rozmiar": 2_000_000, "skwantowany": False}


def test_opis_wag_wstepnie_skwantowany():
    w = opis_wag({"BF16": 100, "U8": 900})
    assert w["skwantowany"] and w["rozmiar"] == 200 + 900


def test_osadzenia_wspoldzielone_i_nie():
    assert parametry_osadzen(QWEN_05B) == 151936 * 896
    assert parametry_osadzen({**QWEN_05B, "tie_word_embeddings": False}) == 2 * 151936 * 896


def test_szacunek_4bit_zgodny_z_pomiarem():
    # pomiar: Qwen2.5-0.5B w 4-bit zajmował 0,46 GB VRAM (same wagi)
    s = szacunki_pamieci(494_032_768, QWEN_05B, kontekst=0)
    wagi_4bit = s["4bit"] - NARZUT_CUDA
    assert 0.40 * GB < wagi_4bit < 0.52 * GB
    assert s["brak"] > s["8bit"] > s["4bit"]


def test_szacunek_bez_configu():
    s = szacunki_pamieci(1_000_000_000, None)
    assert s["brak"] == 2_000_000_000 + NARZUT_CUDA


def test_dopasowanie():
    assert dopasowanie(int(2 * GB), SPRZET) == "ok"
    assert dopasowanie(int(3.9 * GB), SPRZET) == "offload"  # ponad budżet VRAM
    assert dopasowanie(int(20 * GB), SPRZET) == "za_duzy"
    assert dopasowanie(None, SPRZET) == "nieznane"
    assert dopasowanie(int(1 * GB), {"vram": 0, "ram": 16 * GB}) == "offload"  # bez GPU


def test_przenoszenie_do_ram_zalezy_od_trybu():
    # 1 GB ponad budżet VRAM: bf16 potrzebuje 1 GB RAM, 8-bit ok. 3,8 GB (fp32), 4-bit nie potrafi wcale
    potrzeba = int(4.7 * GB)
    assert ram_offloadu(potrzeba, int(3.7 * GB), "brak") == 1 * GB
    assert 3.7 * GB < ram_offloadu(potrzeba, int(3.7 * GB), "8bit") < 3.9 * GB
    assert ram_offloadu(potrzeba, int(3.7 * GB), "4bit") is None
    assert ram_offloadu(int(2 * GB), int(3.7 * GB), "4bit") == 0
    assert dopasowanie(potrzeba, SPRZET, "brak") == "offload"
    assert dopasowanie(potrzeba, SPRZET, "4bit") == "za_duzy"
    assert dopasowanie(int(6 * GB), SPRZET, "8bit") == "za_duzy"  # 2,3 GB nadmiaru x 3,8 > 75% z 8 GB


def test_najlepsza_ocena():
    assert najlepsza_ocena({"brak": int(1.5 * GB), "8bit": GB, "4bit": GB // 2}, SPRZET)[:2] == ("brak", "ok")
    assert najlepsza_ocena({"brak": 8 * GB, "8bit": 5 * GB, "4bit": int(3 * GB)}, SPRZET)[:2] == ("4bit", "ok")
    assert najlepsza_ocena({"brak": int(8.5 * GB), "8bit": 6 * GB, "4bit": 4 * GB}, SPRZET)[:2] == ("brak", "offload")
    # Bielik-Minitron 7,5 B przy budżecie RAM z profilu tego laptopa (7,8 GB): za duży
    assert najlepsza_ocena({"brak": 16 * GB, "8bit": 9 * GB, "4bit": int(5.2 * GB)}, {"vram": int(3.7 * GB), "ram": int(7.8 * GB)})[1] == "za_duzy"


def test_model_4b_w_4bit_miesci_sie_na_4gb():
    # Specyfikacja, sekcja 2: modele 3-4 B w 4-bit działają na GPU z 4 GB
    qwen3_4b = {"num_hidden_layers": 36, "num_attention_heads": 32, "num_key_value_heads": 8, "head_dim": 128,
                "hidden_size": 2560, "vocab_size": 151936, "tie_word_embeddings": True}
    s = szacunki_pamieci(4_022_468_096, qwen3_4b)
    assert dopasowanie(s["4bit"], SPRZET) == "ok"
    assert dopasowanie(s["brak"], SPRZET) == "offload"
