"""Backend Hugging Face Transformers: modele safetensors (bf16, 8-bit, 4-bit bitsandbytes).

Backend nie ma własnego stanu „ładuje/gotowy/generuje” - tym zarządza fasada Silnik (silnik.py).
"""
import copy
import gc
import json
import threading
from pathlib import Path

import psutil
import torch
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig, StoppingCriteria, TextStreamer

from pamiec import GB, maks_kontekst_modelu, pamiec_kontekstu, policz_parametry, szacunki_pamieci

MIN_KONTEKST = 1024  # poniżej tego rozmowa traci sens; przy mniejszej pamięci model po prostu zwolni


class BladBackendu(Exception):
    """Błąd z komunikatem dla użytkownika (fasada zamienia go na BladSilnika)."""


def czesc_na_cpu(tensory, cuda: bool) -> float:
    """Jaka część wag (ważona liczbą elementów) jest poza GPU; 0 = całość na GPU.

    `tensory` to pary (urządzenie, liczba elementów). device_map="auto" po cichu
    przenosi warstwy do RAM, gdy brakuje VRAM (np. gdy kartę zajmuje gra), a wtedy
    generowanie jest dużo wolniejsze. transformers 5 nie ma już hf_device_map,
    więc sprawdzamy urządzenia samych parametrów.
    """
    if not cuda:
        return 0.0
    razem = poza_gpu = 0
    for urzadzenie, liczba in tensory:
        razem += liczba
        if not str(urzadzenie).startswith("cuda"):
            poza_gpu += liczba
    return poza_gpu / razem if razem else 0.0


class _Zatrzymanie(StoppingCriteria):
    """Przerywa generowanie po ustawieniu flagi i liczy wygenerowane tokeny."""

    def __init__(self, flaga: threading.Event, dlugosc_promptu: int):
        self.flaga = flaga
        self.dlugosc_promptu = dlugosc_promptu
        self.wygenerowane = 0

    def __call__(self, input_ids, scores, **kwargs):
        self.wygenerowane = input_ids.shape[-1] - self.dlugosc_promptu
        return self.flaga.is_set()


class _Strumien(TextStreamer):
    """Przekazuje kolejne fragmenty tekstu do fasady (w wątku generowania)."""

    def __init__(self, tok, wyslij):
        super().__init__(tok, skip_prompt=True, skip_special_tokens=True)
        self.wyslij = wyslij

    def on_finalized_text(self, text: str, stream_end: bool = False):
        if text:
            self.wyslij(text)


class BackendTransformers:
    myslenie = False  # 6.5a.6: ustawiane przez silnik przed każdym generowaniem (parametr rozmowy)

    nazwa = "transformers"

    def __init__(self, cuda: bool):
        self.cuda = cuda
        self._model = None
        self._tok = None
        self._tok_licz = None  # osobna kopia tokenizera do liczenia - główną używa wątek generowania
        self._ostatnia = None  # ostatnio próbowana kwantyzacja (do komunikatu o braku pamięci)
        self.kontekst = 0

    # --- ładowanie ---

    def zaladuj(self, folder: Path, kwantyzacja: str, max_kontekst: int, zaufaj_kodowi: bool) -> dict:
        komunikat = None
        try:
            return self._zaladuj(folder, kwantyzacja, max_kontekst, zaufaj_kodowi)
        except torch.cuda.OutOfMemoryError:
            komunikat = ("Model w 4-bit nie mieści się w pamięci karty, a w trybie 4-bit nie da się przenieść "
                         "części modelu do RAM. Wybierz „Bez kwantyzacji” (część trafi do RAM, działa wolniej) "
                         "albo mniejszy model." if self._ostatnia == "4bit" else
                         "Za mało pamięci GPU, żeby załadować ten model. Spróbuj kwantyzacji 4-bit albo mniejszego modelu.")
        except BladBackendu as e:
            komunikat = str(e)
        except Exception as e:  # noqa: BLE001 - komunikat trafia do użytkownika
            tekst = str(e)
            if any(z in tekst for z in ("deserializing header", "MetadataIncompleteBuffer", "HeaderTooLarge",
                                        "InvalidHeader", "incomplete metadata")):  # safetensors: obcięty albo zepsuty plik
                komunikat = "Plik modelu jest uszkodzony albo niepełny. Odinstaluj model i zainstaluj go ponownie."
            elif "disk" in tekst.lower() or "offload_folder" in tekst:
                komunikat = ("Model nie mieści się w pamięci karty i wolnej pamięci RAM. Zamknij inne programy "
                             "(np. przeglądarkę z wieloma kartami) albo wybierz mniejszy model.")
            else:
                komunikat = f"Nie udało się załadować modelu: {tekst}"
        self.zwolnij()  # poza except - inaczej pamięć po nieudanej próbie zostaje zajęta
        raise BladBackendu(komunikat)

    def _zaladuj(self, folder, kwantyzacja, max_kontekst, zaufaj_kodowi):
        self._ostatnia = kwantyzacja
        config = json.loads((folder / "config.json").read_text(encoding="utf-8"))
        maks = maks_kontekst_modelu(config)
        self.kontekst = min(max_kontekst, maks) if maks else max_kontekst

        wolny_vram = torch.cuda.mem_get_info()[0] if self.cuda else 0
        if not self.cuda:
            proby = ["brak"]  # bitsandbytes wymaga GPU
            potrzeba = szacunki_pamieci(policz_parametry(folder), config, self.kontekst)["brak"]
            if potrzeba > psutil.virtual_memory().available - int(1.5 * GB):
                raise BladBackendu(f"Ten model na procesorze potrzebuje ok. {potrzeba / GB:.0f} GB RAM, a tyle nie ma wolnego "
                                   "(karta jest zajęta przez głos albo jej brak). Użyj wersji GGUF tego modelu - "
                                   "na procesorze jest szybsza i zajmuje kilka razy mniej pamięci.")
        elif kwantyzacja == "auto":
            # D28: pełna precyzja, gdy się mieści; inaczej najpierw 4-bit w całości na karcie (pomiar:
            # Bielik 7,5 B - 4,5 tok/s), a dopiero gdy 4-bit się nie zmieści - bf16 z częścią w RAM (0,1 tok/s).
            miesci_sie = szacunki_pamieci(policz_parametry(folder), config, self.kontekst)["brak"] <= wolny_vram
            proby = ["brak"] if miesci_sie else ["4bit", "brak"]
        else:
            proby = [kwantyzacja]

        # local_files_only: ładowanie nigdy nie łączy się z siecią (D7)
        self._tok = AutoTokenizer.from_pretrained(folder, trust_remote_code=zaufaj_kodowi, local_files_only=True)
        for nr, kwantyzacja in enumerate(proby):
            self._ostatnia = kwantyzacja
            try:
                self._model = AutoModelForCausalLM.from_pretrained(
                    folder, trust_remote_code=zaufaj_kodowi, local_files_only=True,
                    **self._opcje_ladowania(kwantyzacja, config, torch.cuda.mem_get_info()[0] if self.cuda else 0),
                )
                self._model.eval()
                self._test_generowania()
                break
            except (torch.cuda.OutOfMemoryError, BladBackendu):
                if nr == len(proby) - 1:
                    raise
            # następna próba (auto: 4-bit się nie zmieścił); sprzątanie dopiero po wyjściu z except,
            # bo traceback trzyma referencje do tensorów i pamięć karty nie zostałaby zwolniona
            self._model = None
            gc.collect()
            torch.cuda.empty_cache()
        self._tok_licz = copy.deepcopy(self._tok)
        offload = czesc_na_cpu(((t.device, t.numel()) for t in self._model.parameters()), self.cuda)
        ograniczony, ostrzezenie = self._dopasuj_kontekst(config, offload)
        return {"kwantyzacja": kwantyzacja, "offload": offload, "kontekst": self.kontekst,
                "kontekst_ograniczony": ograniczony, "ostrzezenie": ostrzezenie}

    def _dopasuj_kontekst(self, config: dict, offload: float) -> tuple[bool, str | None]:
        """Ogranicza kontekst do tego, co zmieści się w wolnej pamięci karty po załadowaniu modelu.

        Bez tego dłuższa rozmowa przelewa się do pamięci współdzielonej Windows i generowanie spada
        do ułamka tokenu na sekundę (pomiar P0: Bielik 7,5 B w 4-bit, 4096 tokenów - 0,9 tok/s).
        """
        if not self.cuda or offload > 0:
            return False, None
        na_token = pamiec_kontekstu(config, 1)
        if not na_token:
            return False, None
        wolny = torch.cuda.mem_get_info()[0] - int(0.3 * GB)  # zapas na obliczenia pośrednie
        mozliwy = (max(0, wolny) // na_token) // 256 * 256
        ostrzezenie = None
        if mozliwy < MIN_KONTEKST:
            # Nawet minimalny kontekst się nie mieści: Windows po cichu przeniesie nadmiar do RAM
            # i generowanie spadnie do ułamka tokenu na sekundę - mówimy to wprost zamiast milczeć (D38).
            ostrzezenie = (f"Model zajął prawie całą pamięć karty: na rozmowę zostało miejsce na ok. {mozliwy} "
                           f"tokenów, a minimum to {MIN_KONTEKST}. Dłuższa rozmowa przeleje się do RAM i odpowiedzi "
                           "mocno zwolnią. Lepiej wybrać mniejszy model albo jego wersję GGUF.")
            mozliwy = MIN_KONTEKST
        if mozliwy < self.kontekst:
            self.kontekst = mozliwy
            return True, ostrzezenie
        return False, ostrzezenie

    def _test_generowania(self):
        """Jeden token zaraz po załadowaniu: wykrywa modele, które „ładują się”, ale nie działają
        (np. 4-bit z częścią w RAM w transformers 5 - błąd meta tensor przy generowaniu)."""
        try:
            wejscie = self._tok("Test", return_tensors="pt", add_special_tokens=True)["input_ids"]
            with torch.inference_mode():
                self._model.generate(input_ids=wejscie.to(self._model.device),
                                     attention_mask=torch.ones_like(wejscie).to(self._model.device),
                                     max_new_tokens=1, do_sample=False,
                                     pad_token_id=self._tok.pad_token_id or self._tok.eos_token_id)
        except torch.cuda.OutOfMemoryError:
            raise
        except Exception as e:
            raise BladBackendu(f"Model załadował się, ale nie potrafi generować tekstu ({e}). "
                               "Spróbuj innej kwantyzacji albo mniejszego modelu.") from e

    def _opcje_ladowania(self, kwantyzacja: str, config: dict | None = None, wolny_vram: int = 0) -> dict:
        if not self.cuda:
            return {"dtype": torch.bfloat16, "device_map": "cpu"}
        dtype = torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
        if kwantyzacja == "4bit":
            # 4-bit wyłącznie w całości na karcie: przeniesienie warstw do RAM w tym trybie nie działa
            # (transformers 5 + bitsandbytes: błąd meta tensor przy generowaniu, pomiar 2026-10-20)
            return {"dtype": dtype, "device_map": {"": 0}, "quantization_config": BitsAndBytesConfig(
                load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=dtype)}
        # bf16 i 8-bit: część warstw może trafić do RAM; limity pamięci zostawiają miejsce na cache KV
        # (karta) i na system (RAM), a gdy to nie wystarcza, ładowanie kończy się czytelnym błędem.
        zapas_karty = pamiec_kontekstu(config or {}, min(self.kontekst, 4096)) + int(0.4 * GB)
        wolny_ram = psutil.virtual_memory().available - int(1.5 * GB)
        opcje = {"dtype": dtype, "device_map": "auto",
                 "max_memory": {0: max(int(0.3 * GB), wolny_vram - zapas_karty), "cpu": max(0, wolny_ram)}}
        if kwantyzacja == "8bit":
            opcje["quantization_config"] = BitsAndBytesConfig(load_in_8bit=True, llm_int8_enable_fp32_cpu_offload=True)
        return opcje

    def zwolnij(self):
        self._model = None
        self._tok = None
        self._tok_licz = None
        gc.collect()
        if self.cuda:
            torch.cuda.empty_cache()

    # --- tokeny i szablon rozmowy ---

    def prompt(self, wiadomosci: list[dict], tok=None) -> str:
        tok = tok or self._tok
        try:
            return tok.apply_chat_template(wiadomosci, add_generation_prompt=True, tokenize=False,
                                           enable_thinking=self.myslenie)  # jak w backend_llamacpp
        except Exception:
            # Niektóre szablony (np. Gemma) nie znają roli "system": prompt systemowy
            # doklejamy wtedy do pierwszej wiadomości użytkownika (pusty pomijamy).
            system, reszta = wiadomosci[0]["content"], [dict(w) for w in wiadomosci[1:]]
            if system and reszta and reszta[0]["role"] == "user":
                reszta[0]["content"] = f"{system}\n\n{reszta[0]['content']}"
            return tok.apply_chat_template(reszta, add_generation_prompt=True, tokenize=False,
                                           enable_thinking=self.myslenie)

    def tokeny(self, wiadomosci: list[dict], do_liczenia: bool = False, dopisek: str = "") -> list[int]:
        """dopisek: początek odpowiedzi modelu, którą ma kontynuować (D70) - po otwarciu jego wiadomości."""
        tok = (self._tok_licz if do_liczenia else None) or self._tok
        return tok(self.prompt(wiadomosci, tok) + dopisek, add_special_tokens=False)["input_ids"]

    # --- generowanie (w wątku fasady) ---

    def generuj(self, ids: list[int], p: dict, max_nowych: int, stop: threading.Event, wyslij) -> int:
        urzadzenie = self._model.device
        wejscie = torch.tensor([ids], device=urzadzenie)
        zatrzymanie = _Zatrzymanie(stop, len(ids))
        opcje = {
            "input_ids": wejscie,
            "attention_mask": torch.ones_like(wejscie),
            "max_new_tokens": max_nowych,
            "repetition_penalty": float(p["repetition_penalty"]),
            "streamer": _Strumien(self._tok, wyslij),
            "stopping_criteria": [zatrzymanie],
            "pad_token_id": self._tok.pad_token_id or self._tok.eos_token_id,
        }
        if float(p["temperature"]) > 0:
            opcje.update(do_sample=True, temperature=float(p["temperature"]),
                         top_p=float(p["top_p"]), top_k=int(p["top_k"]))
        else:
            opcje.update(do_sample=False, temperature=None, top_p=None, top_k=None)
        brak_pamieci = False
        try:
            with torch.inference_mode():
                self._model.generate(**opcje)
        except torch.cuda.OutOfMemoryError:
            brak_pamieci = True
        except Exception as e:  # noqa: BLE001
            raise BladBackendu(f"Błąd generowania: {e}") from e
        if brak_pamieci:  # sprzątanie poza except: traceback trzymał referencje do tensorów
            del opcje, wejscie
            gc.collect()
            torch.cuda.empty_cache()
            raise BladBackendu("Zabrakło pamięci GPU podczas generowania. Skróć rozmowę, "
                               "zmniejsz max_new_tokens albo załaduj model w 4-bit.")
        return zatrzymanie.wygenerowane
