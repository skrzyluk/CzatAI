"""Okno aplikacji (6.5.6, D83): pywebview z silnikiem Edge (WebView2) zamiast przeglądarki.

Zamknięcie okna kończy całą aplikację (decyzja użytkownika): serwer kończy pracę, a procesy silników (llama-server,
mowa) giną razem z nią (Job Object, platforma.py). Bez WebView2 - przeglądarka jak dotąd (pywebview przeszedłby na
Internet Explorera, w którym interfejs nie działa).
"""
import threading
import time
import winreg
from pathlib import Path

# identyfikator WebView2 Runtime (Evergreen) w Edge Update
_WEBVIEW2 = r"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"


def webview2_zainstalowany() -> bool:
    for galaz, klucz in ((winreg.HKEY_LOCAL_MACHINE, _WEBVIEW2), (winreg.HKEY_CURRENT_USER, _WEBVIEW2.replace(r"WOW6432Node\\", ""))):
        try:
            with winreg.OpenKey(galaz, klucz) as k:
                if winreg.QueryValueEx(k, "pv")[0] not in ("", "0.0.0.0"):
                    return True
        except OSError:
            continue
    return False


def dostepne() -> bool:
    try:
        import webview  # noqa: F401
    except ImportError:
        return False
    return webview2_zainstalowany()


def _menu_kontekstowe(okno) -> None:
    """Menu pod prawym przyciskiem (kopiuj, wklej) - pywebview włącza je tylko w trybie debugowania.
    Ustawienia WebView2 wolno zmieniać tylko w wątku okna."""
    try:
        from System import Action

        forma = okno.native
        forma.Invoke(Action(lambda: setattr(forma.webview.CoreWebView2.Settings, "AreDefaultContextMenusEnabled", True)))
    except Exception:  # noqa: BLE001 - bez menu aplikacja działa (Ctrl+C/Ctrl+V)
        pass


def uruchom(aplikacja, host: str, port: int, url: str, folder_danych: Path, po_otwarciu=None) -> None:
    """Serwer w tle, okno w wątku głównym; wraca po zamknięciu okna (serwer jest wtedy zatrzymany)."""
    import uvicorn
    import webview

    serwer = uvicorn.Server(uvicorn.Config(aplikacja, host=host, port=port, log_level="warning"))
    watek = threading.Thread(target=serwer.run, name="serwer", daemon=True)
    watek.start()
    koniec = time.monotonic() + 60
    while not serwer.started and watek.is_alive() and time.monotonic() < koniec:
        time.sleep(0.1)
    if not serwer.started:
        raise RuntimeError("Serwer CzatAI nie wystartował.")
    webview.settings["ALLOW_DOWNLOADS"] = True  # eksport rozmowy do .md
    # zmaksymalizowane (pasek tytułu i pasek zadań zostają); 1440×920 - rozmiar po „Przywróć w dół”
    okno = webview.create_window("CzatAI", url, width=1440, height=920, min_size=(420, 560), background_color="#121614",
                                 maximized=True, text_select=True)  # pywebview domyślnie blokuje zaznaczanie tekstu
    okno.events.loaded += lambda: _menu_kontekstowe(okno)
    if po_otwarciu:
        okno.events.loaded += lambda: po_otwarciu(okno)
    # private_mode=False: localStorage (motyw, sortowanie) i zgoda na mikrofon zostają między uruchomieniami
    webview.start(gui="edgechromium", private_mode=False, storage_path=str(folder_danych))
    serwer.should_exit = True
    watek.join(timeout=15)
