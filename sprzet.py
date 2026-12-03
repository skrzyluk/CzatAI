"""Profil sprzętu: karta, VRAM, RAM - wykrywany przy pierwszym uruchomieniu i zapisywany (D25).

Oceny dopasowania modeli liczymy z „budżetu”: pamięć całkowita minus to, co zajmuje system.
Profil odświeża się ręcznie („Sprawdź ponownie”), np. po przeniesieniu aplikacji na inny komputer.
"""
import functools
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import psutil

GB = 1024**3
WERSJA = 2  # format profilu; zapisany w innym formacie wykrywa się od nowa
# rezerwy: dolne granice (typowe zużycie) i górne (żeby chwilowo uruchomiona gra czy przeglądarka
# przy wykrywaniu nie zaniżyła ocen na stałe)
REZERWA_VRAM_MIN, REZERWA_VRAM_MAX = int(0.3 * GB), int(1.0 * GB)
REZERWA_RAM_MIN, REZERWA_RAM_MAX_CZESC = 2 * GB, 0.5


def _nvidia_smi() -> dict | None:
    """Karta NVIDIA przez nvidia-smi: nie tworzy kontekstu CUDA, więc nie wlicza pamięci samej aplikacji.

    (torch.cuda.mem_get_info na Windows pokazuje dodatkowo ok. 0,7 GB zarezerwowane przez sterownik WDDM.)
    """
    try:
        wynik = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.total,memory.used", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=10, check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        nazwa, calkowita, zajeta = [x.strip() for x in wynik.stdout.strip().splitlines()[0].split(",")]
        return {"gpu": nazwa, "vram_calkowite": int(calkowita) * 1024**2, "vram_zajete": int(zajeta) * 1024**2}
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None


def _torch_cuda() -> dict | None:
    """Zapasowo, gdy nie ma nvidia-smi: dane z torch (zajętość zawyżona, więc bierzemy minimalną rezerwę)."""
    try:
        import torch

        if not torch.cuda.is_available():
            return None
        _, calkowita = torch.cuda.mem_get_info()
        return {"gpu": torch.cuda.get_device_name(0), "vram_calkowite": calkowita, "vram_zajete": 0}
    except Exception:  # noqa: BLE001
        return None


_nvml = None


def pamiec_karty() -> tuple[int, int] | None:
    """(wolna, całkowita) pamięć karty NVIDIA przez NVML z biblioteki sterownika, albo None.

    W odróżnieniu od torch.cuda.mem_get_info nie tworzy kontekstu CUDA w procesie aplikacji - ten
    zająłby 0,3-0,5 GB karty, której potrzebuje llama-server. Pamięć liczona dla całej karty.
    """
    global _nvml
    try:
        import ctypes

        if _nvml is None:
            nazwa = "nvml.dll" if os.name == "nt" else "libnvidia-ml.so.1"
            biblioteka = ctypes.CDLL(nazwa)
            if biblioteka.nvmlInit_v2() != 0:
                raise OSError("nvmlInit")
            uchwyt = ctypes.c_void_p()
            if biblioteka.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(uchwyt)) != 0:
                raise OSError("nvmlDeviceGetHandleByIndex")
            _nvml = (biblioteka, uchwyt)
        biblioteka, uchwyt = _nvml
        pamiec = (ctypes.c_ulonglong * 3)()  # nvmlMemory_t: total, free, used
        if biblioteka.nvmlDeviceGetMemoryInfo(uchwyt, ctypes.byref(pamiec)) != 0:
            return None
        return pamiec[1], pamiec[0]
    except OSError:
        _nvml = False  # brak sterownika NVIDIA - nie próbujemy ponownie
        return None
    except TypeError:  # _nvml == False
        return None


def _apple(ram_calkowite: int) -> dict | None:
    """Mac z Apple Silicon: karta korzysta z pamięci wspólnej z systemem (Metal).

    shortcut: budżet karty = 65% RAM bez pomiaru zajętości - niesprawdzone na prawdziwym Macu,
    do skalibrowania przy wdrażaniu wersji na macOS.
    """
    import platform

    if sys.platform != "darwin" or platform.machine() != "arm64":
        return None
    return {"typ": "metal", "gpu": "Apple Silicon (Metal)", "vram_calkowite": int(ram_calkowite * 0.65),
            "vram_zajete": 0}


def wykryj() -> dict:
    """Odczytuje sprzęt i liczy budżety pamięci dla modeli."""
    ram = psutil.virtual_memory()
    karta = _nvidia_smi() or _torch_cuda() or _apple(ram.total)
    ram_zajete = ram.total - ram.available
    rezerwa_ram = min(max(ram_zajete, REZERWA_RAM_MIN), int(ram.total * REZERWA_RAM_MAX_CZESC))
    profil = {
        "wersja": WERSJA,
        "wykryto": datetime.now().isoformat(timespec="seconds"),
        "cpu": _nazwa_cpu(),
        "rdzenie": psutil.cpu_count(logical=False),
        "rdzenie_wydajne": rdzenie_wydajne(),
        "typ": "cpu",
        "ram_calkowite": ram.total,
        "ram_zajete_przy_wykrywaniu": ram_zajete,
        "ram_rezerwa": rezerwa_ram,
        "ram_budzet": ram.total - rezerwa_ram,
        "gpu": None, "vram_calkowite": 0, "vram_zajete_przy_wykrywaniu": 0, "vram_rezerwa": 0, "vram_budzet": 0,
    }
    if karta:
        rezerwa_vram = min(max(karta["vram_zajete"], REZERWA_VRAM_MIN), REZERWA_VRAM_MAX)
        profil.update(typ=karta.get("typ", "cuda"), gpu=karta["gpu"], vram_calkowite=karta["vram_calkowite"],
                      vram_zajete_przy_wykrywaniu=karta["vram_zajete"], vram_rezerwa=rezerwa_vram,
                      vram_budzet=karta["vram_calkowite"] - rezerwa_vram)
    return profil


@functools.cache
def rdzenie_wydajne() -> int:
    """Liczba rdzeni wydajnych (P) - na nich obliczenia na CPU idą najszybciej.

    Procesory hybrydowe (np. i7-13620H: 6 P + 4 E) - wątki na rdzeniach E spowalniają całość, bo
    najwolniejszy wątek wyznacza tempo. Windows: klasa wydajności z GetSystemCpuSetInformation;
    gdzie indziej (albo gdy wszystkie rdzenie są jednakowe): rdzenie fizyczne.
    """
    fizyczne = psutil.cpu_count(logical=False) or os.cpu_count() or 4
    if os.name != "nt":
        return fizyczne  # shortcut: macOS/Linux bez rozróżnienia P/E - do zrobienia przy wersji na Maca
    try:
        import ctypes

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        dlugosc = ctypes.c_ulong()
        k32.GetSystemCpuSetInformation(None, 0, ctypes.byref(dlugosc), None, 0)
        bufor = ctypes.create_string_buffer(dlugosc.value)
        if not k32.GetSystemCpuSetInformation(bufor, dlugosc, ctypes.byref(dlugosc), None, 0):
            return fizyczne
        rdzenie, przesuniecie = {}, 0  # SYSTEM_CPU_SET_INFORMATION: Size(4) Type(4) Id(4) Group(2) LP(1) Core(1) ...
        while przesuniecie < dlugosc.value:
            rozmiar = int.from_bytes(bufor.raw[przesuniecie:przesuniecie + 4], "little")
            rdzen, klasa = bufor.raw[przesuniecie + 15], bufor.raw[przesuniecie + 18]  # CoreIndex, EfficiencyClass
            rdzenie[(bufor.raw[przesuniecie + 12], rdzen)] = klasa
            przesuniecie += rozmiar or 32
        najwyzsza = max(rdzenie.values())
        wydajne = sum(1 for k in rdzenie.values() if k == najwyzsza)
        return wydajne if 0 < wydajne < len(rdzenie) else fizyczne
    except (OSError, AttributeError, ValueError):
        return fizyczne


def _nazwa_cpu() -> str | None:
    if os.name == "nt":
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
                return winreg.QueryValueEx(k, "ProcessorNameString")[0].strip()
        except OSError:
            return None
    return None


def wczytaj(plik: Path) -> dict | None:
    """Zapisany profil albo None (brak pliku, uszkodzony plik, nieznany format - wtedy wykrywamy od nowa)."""
    try:
        profil = json.loads(Path(plik).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return None
    if not isinstance(profil, dict):
        return None
    return profil if profil.get("wersja") == WERSJA else None


def zapisz(plik: Path, profil: dict) -> None:
    Path(plik).parent.mkdir(parents=True, exist_ok=True)
    Path(plik).write_text(json.dumps(profil, ensure_ascii=False, indent=1), encoding="utf-8")


def profil_przy_starcie(plik: Path) -> dict:
    """Profil z pliku; przy pierwszym uruchomieniu (albo starym formacie) wykrywa i zapisuje.

    Nie nadpisuje profilu przy kolejnych startach (D25), ale porównuje go z bieżącym sprzętem:
    pole „zmiana” podpowiada w interfejsie, że warto sprawdzić sprzęt ponownie.
    """
    profil = wczytaj(plik)
    if profil is None:
        profil = wykryj()
        zapisz(plik, profil)
        return {**profil, "zmiana": None}
    return {**profil, "zmiana": porownaj(profil)}


def porownaj(profil: dict) -> str | None:
    """Szybkie porównanie zapisanego profilu z bieżącym sprzętem (bez nadpisywania)."""
    biezaca_karta = _nvidia_smi()
    ram = psutil.virtual_memory().total
    zmiany = []
    if (biezaca_karta or {}).get("gpu") != profil.get("gpu") and (biezaca_karta or profil.get("gpu")):
        zmiany.append(f"karta: {profil.get('gpu') or 'brak'} → {(biezaca_karta or {}).get('gpu') or 'brak'}")
    elif biezaca_karta and abs(biezaca_karta["vram_calkowite"] - profil["vram_calkowite"]) > 256 * 1024**2:
        zmiany.append("pamięć karty")
    if abs(ram - profil["ram_calkowite"]) > GB:
        zmiany.append(f"RAM: {profil['ram_calkowite'] / GB:.0f} → {ram / GB:.0f} GB")
    return ", ".join(zmiany) or None


def budzet(profil: dict) -> dict:
    """Budżety pamięci do oceny modeli (pamiec.dopasowanie)."""
    return {"vram": profil.get("vram_budzet", 0), "ram": profil.get("ram_budzet", 0)}
