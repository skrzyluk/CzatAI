"""Kod zależny od systemu operacyjnego w jednym miejscu (Windows dziś, macOS w przyszłości).

Reszta aplikacji woła stąd funkcje bez sprawdzania os.name.
"""
import os
import subprocess

import psutil

BEZ_OKNA = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # procesy potomne bez okna konsoli (Windows)


def wylacz_dlawienie() -> bool:
    """Wyłącza dławienie energetyczne (EcoQoS) procesu serwera na Windows (D34).

    Okno konsoli CzatAI zwykle jest w tle (użytkownik pracuje w przeglądarce), a Windows w trybie
    „Zrównoważonym” przenosi wtedy proces na wolne rdzenie. Pomiar 2026-10-20: synteza głosu
    w procesie w tle trwała 6,5-11,7 s zamiast 0,8 s.
    """
    if os.name != "nt":
        return False
    import ctypes
    from ctypes import wintypes

    class StanDlawienia(ctypes.Structure):  # PROCESS_POWER_THROTTLING_STATE
        _fields_ = [("Version", wintypes.ULONG), ("ControlMask", wintypes.ULONG), ("StateMask", wintypes.ULONG)]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.GetCurrentProcess.restype = wintypes.HANDLE
    k32.SetProcessInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    stan = StanDlawienia(1, 1, 0)  # ControlMask = EXECUTION_SPEED, StateMask = 0 -> bez dławienia
    return bool(k32.SetProcessInformation(k32.GetCurrentProcess(), 4, ctypes.byref(stan), ctypes.sizeof(stan)))


def zakoncz_drzewo(pid: int) -> None:
    """Kończy proces razem z potomnymi (Python z venv na Windows uruchamia interpreter jako proces potomny)."""
    try:
        rodzic = psutil.Process(pid)
        procesy = [*rodzic.children(recursive=True), rodzic]
    except psutil.Error:
        return
    for p in procesy:
        try:
            p.kill()
        except psutil.Error:
            pass
    psutil.wait_procs(procesy, timeout=5)


_zadanie = None  # uchwyt Job Object - żyje tyle, co aplikacja


def koncz_z_aplikacja(proces: subprocess.Popen) -> None:
    """Proces potomny zginie razem z aplikacją, także po jej awarii (Windows: Job Object).

    Ważne dla llama-server: osierocony proces trzymałby całą pamięć karty graficznej.
    Poza Windows: shortcut - sprzątanie tylko przy normalnym zamknięciu (zakoncz_drzewo), do zrobienia na macOS.
    """
    global _zadanie
    if os.name != "nt":
        return
    import ctypes
    from ctypes import wintypes

    class Limity(ctypes.Structure):  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION (pola bez znaczenia - zera)
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD), ("IoInfo", ctypes.c_uint64 * 6),
                    ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateJobObjectW.restype = wintypes.HANDLE
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    if _zadanie is None:
        uchwyt = k32.CreateJobObjectW(None, None)
        limity = Limity(LimitFlags=0x2000)  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not uchwyt or not k32.SetInformationJobObject(uchwyt, 9, ctypes.byref(limity), ctypes.sizeof(limity)):
            print(f"Uwaga: Job Object niedostępny (błąd {ctypes.get_last_error()}) - po awarii CzatAI "
                  "proces silnika może zostać w pamięci.", flush=True)  # D123
            return
        _zadanie = uchwyt
    proces_uchwyt = k32.OpenProcess(0x0100 | 0x0001, False, proces.pid)  # PROCESS_SET_QUOTA | PROCESS_TERMINATE
    if not proces_uchwyt or not k32.AssignProcessToJobObject(_zadanie, proces_uchwyt):
        print(f"Uwaga: procesu {proces.pid} nie dołączono do Job Object (błąd {ctypes.get_last_error()}).", flush=True)
    if proces_uchwyt:
        k32.CloseHandle(proces_uchwyt)


# --- ochrona sekretów (6.5a.2): token HF i klucz Civitai w bazie ---

ZNACZNIK_DPAPI = "dpapi:"


def _dpapi(dane: bytes, zaszyfruj: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):  # DATA_BLOB
        _fields_ = [("rozmiar", wintypes.DWORD), ("dane", ctypes.POINTER(ctypes.c_char))]

    crypt32, k32 = ctypes.WinDLL("crypt32", use_last_error=True), ctypes.WinDLL("kernel32")
    k32.LocalFree.argtypes = [ctypes.c_void_p]
    bufor = ctypes.create_string_buffer(dane, len(dane))
    wejscie, wyjscie = Blob(len(dane), bufor), Blob()
    funkcja = crypt32.CryptProtectData if zaszyfruj else crypt32.CryptUnprotectData
    # 1 = CRYPTPROTECT_UI_FORBIDDEN: nigdy nie pokazuj okna systemu
    if not funkcja(ctypes.byref(wejscie), None, None, None, None, 1, ctypes.byref(wyjscie)):
        raise OSError(ctypes.get_last_error(), "DPAPI odmówiło")
    try:
        return ctypes.string_at(wyjscie.dane, wyjscie.rozmiar)
    finally:
        k32.LocalFree(wyjscie.dane)


def chron(tekst: str) -> str:
    """Szyfruje sekret kluczem konta Windows (DPAPI): plik bazy skopiowany na inne konto albo komputer go nie zdradzi."""
    if not tekst or os.name != "nt":
        return tekst  # shortcut: poza Windows zwykły tekst, przy macOS (plan 6.6.2) pęk kluczy
    import base64
    return ZNACZNIK_DPAPI + base64.b64encode(_dpapi(tekst.encode("utf-8"), True)).decode("ascii")


def odchron(zapis: str) -> str:
    """Odwraca chron(). Zapis sprzed szyfrowania wraca bez zmian; nie do odczytania na tym koncie - pusty."""
    if not isinstance(zapis, str) or not zapis.startswith(ZNACZNIK_DPAPI):
        return zapis
    import base64
    try:
        return _dpapi(base64.b64decode(zapis[len(ZNACZNIK_DPAPI):]), False).decode("utf-8")
    except (OSError, ValueError):
        return ""
