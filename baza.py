"""Baza SQLite: rozmowy, wiadomości, szablony promptów, ustawienia.

Jedno połączenie chronione blokadą (FastAPI wywołuje funkcje z wielu wątków).
Wyszukiwanie po treści: FTS5 na tekście znormalizowanym (bez znaków diakrytycznych, ł→l).
"""
import json
import sqlite3
import statistics
import threading
import unicodedata
from datetime import datetime
from pathlib import Path

import platforma

WERSJA_SCHEMATU = 6

KOLUMNY_ROZMOWY = (("rodzaj", "TEXT NOT NULL DEFAULT ''"), ("streszczenie", "TEXT NOT NULL DEFAULT ''"),
                   ("streszczono", "INTEGER NOT NULL DEFAULT 0"), ("folder", "TEXT NOT NULL DEFAULT ''"),
                   ("pliki", "INTEGER NOT NULL DEFAULT 0"),
                   # 6.5a.5: porządek w historii; „grupa” to folder na liście rozmów („folder” jest zajęty przez D73)
                   ("przypieta", "INTEGER NOT NULL DEFAULT 0"), ("archiwum", "INTEGER NOT NULL DEFAULT 0"),
                   ("grupa", "TEXT NOT NULL DEFAULT ''"),
                   ("nowa", "INTEGER NOT NULL DEFAULT 0"))  # 6.5a.13: wynik zadania cyklicznego, jeszcze nieotwarty

# kopia zapasowa (6.5a.1): sekrety nie trafiają do kopii; przy przywracaniu zostaje też to, co dotyczy tego komputera
SEKRETY = ("hf_token", "civitai_klucz", "api_klucz")  # api_klucz: D116
TYLKO_TEN_KOMPUTER = SEKRETY + ("folder_modeli", "ostatnia_kopia")
ZLA_KOPIA = "To nie jest kopia zapasowa CzatAI."
POLA_EKSPORTU = ("tytul", "model", "prompt", "parametry", "rodzaj", "streszczenie", "streszczono", "utworzono",
                 "zmieniono", "wiadomosci")  # 6.5a.3: eksport JSON

SCHEMAT = """
CREATE TABLE IF NOT EXISTS rozmowy (
    id INTEGER PRIMARY KEY,
    tytul TEXT NOT NULL,
    model TEXT,
    prompt TEXT NOT NULL DEFAULT '',
    parametry TEXT NOT NULL DEFAULT '{}',
    utworzono TEXT NOT NULL,
    zmieniono TEXT NOT NULL,
    rodzaj TEXT NOT NULL DEFAULT '',  -- '' = zwykła rozmowa (D53)
    streszczenie TEXT NOT NULL DEFAULT '',  -- D66: streszczenie najstarszych wiadomości
    streszczono INTEGER NOT NULL DEFAULT 0,  -- ile początkowych wiadomości zastępuje streszczenie
    folder TEXT NOT NULL DEFAULT '',  -- D73: folder roboczy rozmowy
    pliki INTEGER NOT NULL DEFAULT 0  -- D73: czy model korzysta z plików folderu
);
CREATE TABLE IF NOT EXISTS wiadomosci (
    id INTEGER PRIMARY KEY,
    rozmowa_id INTEGER NOT NULL REFERENCES rozmowy(id) ON DELETE CASCADE,
    kolejnosc INTEGER NOT NULL,
    rola TEXT NOT NULL CHECK (rola IN ('user', 'assistant')),
    tresc TEXT NOT NULL,
    meta TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS wiadomosci_rozmowa ON wiadomosci(rozmowa_id, kolejnosc);
CREATE VIRTUAL TABLE IF NOT EXISTS szukaj_fts USING fts5(tekst, rozmowa_id UNINDEXED,
    tokenize = 'unicode61 remove_diacritics 2');
CREATE TABLE IF NOT EXISTS szablony (
    id INTEGER PRIMARY KEY,
    nazwa TEXT NOT NULL UNIQUE,
    tresc TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ustawienia (
    klucz TEXT PRIMARY KEY,
    wartosc TEXT NOT NULL
);
"""

# przykładowe szablony przy pierwszym uruchomieniu (można je zmienić i usunąć)
SZABLONY_STARTOWE = [
    ("Asystent po polsku", "Odpowiadaj zawsze w języku polskim."),
    ("Tester QA", "Jesteś doświadczonym testerem oprogramowania. Odpowiadasz po polsku, konkretnie, "
                  "z przykładami przypadków testowych."),
    ("Asystent prawny", "Pomagasz zrozumieć przepisy i dokumenty prawne. Odpowiadasz po polsku, prostym "
                        "językiem, i zaznaczasz, kiedy sprawa wymaga konsultacji z prawnikiem."),
    ("Pisarz", "Jesteś pisarzem. Piszesz po polsku, obrazowo, z dbałością o styl i dialogi."),
]


def normalizuj(tekst: str) -> str:
    """Tekst do indeksu i zapytań: małe litery, bez znaków diakrytycznych (także ł→l)."""
    tekst = tekst.lower().replace("ł", "l")
    return "".join(z for z in unicodedata.normalize("NFKD", tekst) if not unicodedata.combining(z))


def _teraz() -> str:
    return datetime.now().isoformat(timespec="seconds")


def wszystkie_tresci(wiadomosci: list[dict]) -> list[str]:
    """D78: treści do wyszukiwania - także niewybranych wersji wiadomości i ich dalszego ciągu rozmowy."""
    wynik = []
    for w in wiadomosci:
        wynik.append(w["content"])
        for v in (w.get("meta") or {}).get("warianty") or []:
            if v.get("content") != w["content"]:
                wynik.append(v.get("content") or "")
            wynik += wszystkie_tresci(v.get("dalej") or [])
    return wynik


def tytul_z_tekstu(tekst: str, dlugosc: int = 50) -> str:
    """Tytuł rozmowy z pierwszej wiadomości (spec 3.3)."""
    jedna_linia = " ".join(tekst.split())
    return jedna_linia if len(jedna_linia) <= dlugosc else jedna_linia[:dlugosc].rstrip() + "…"


class Baza:
    def __init__(self, sciezka: Path | str):
        if str(sciezka) != ":memory:":
            Path(sciezka).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(sciezka), check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._blokada = threading.Lock()
        self._do_wyczyszczenia = False
        with self._blokada, self._db:
            self._db.execute("PRAGMA journal_mode = WAL")
            self._db.execute("PRAGMA foreign_keys = ON")
            self._migruj()
        if self._do_wyczyszczenia:  # jawny token nie może zostać w wolnych stronach pliku ani w dzienniku WAL
            with self._blokada:
                self._db.execute("VACUUM")
                self._db.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    def _migruj(self):
        wersja = self._db.execute("PRAGMA user_version").fetchone()[0]
        if wersja < 1:
            self._db.executescript(SCHEMAT)
            self._db.executemany("INSERT OR IGNORE INTO szablony(nazwa, tresc) VALUES (?, ?)", SZABLONY_STARTOWE)
        # kolumny dodane po pierwszej wersji: dopisywane w istniejących bazach (idempotentnie)
        kolumny = {k[1] for k in self._db.execute("PRAGMA table_info(rozmowy)")}
        for nazwa, definicja in KOLUMNY_ROZMOWY:
            if nazwa not in kolumny:
                self._db.execute(f"ALTER TABLE rozmowy ADD COLUMN {nazwa} {definicja}")
        # 6.5a.2: sekrety zapisane przed wprowadzeniem szyfrowania (zwykły tekst) - szyfrowane przy starcie
        for klucz, wartosc in self._db.execute(
                f"SELECT klucz, wartosc FROM ustawienia WHERE klucz IN ({','.join('?' * len(SEKRETY))})", SEKRETY).fetchall():
            jawny = json.loads(wartosc)
            if isinstance(jawny, str) and jawny and not jawny.startswith(platforma.ZNACZNIK_DPAPI):
                self._db.execute("UPDATE ustawienia SET wartosc = ? WHERE klucz = ?", (json.dumps(platforma.chron(jawny)), klucz))
                self._do_wyczyszczenia = True
        self._db.execute(f"PRAGMA user_version = {WERSJA_SCHEMATU}")

    def zamknij(self):
        with self._blokada:
            self._db.close()

    # --- kopia zapasowa (6.5a.1) ---

    def kopia(self, cel: Path) -> None:
        """Spójna kopia bazy w jednym pliku, bez tokenu HF i klucza Civitai."""
        kopia = sqlite3.connect(str(cel))
        try:
            with self._blokada:
                self._db.backup(kopia)
            kopia.execute("PRAGMA journal_mode = DELETE")  # jeden plik, bez -wal
            kopia.execute(f"DELETE FROM ustawienia WHERE klucz IN ({','.join('?' * len(SEKRETY))})", SEKRETY)
            kopia.commit()
            kopia.execute("VACUUM")  # usunięte sekrety nie zostają w wolnych stronach pliku
        finally:
            kopia.close()

    def przywroc(self, zrodlo: Path) -> None:
        """Zastępuje całą bazę zawartością kopii. Sekrety i ustawienia tego komputera zostają obecne."""
        try:
            kopia = sqlite3.connect(f"{Path(zrodlo).resolve().as_uri()}?mode=ro", uri=True)
        except sqlite3.Error:
            raise ValueError(ZLA_KOPIA) from None
        try:
            try:
                wersja = kopia.execute("PRAGMA user_version").fetchone()[0]
                tabele = {w[0] for w in kopia.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            except sqlite3.DatabaseError:
                raise ValueError(ZLA_KOPIA) from None
            if not {"rozmowy", "wiadomosci", "szablony", "ustawienia"} <= tabele:
                raise ValueError(ZLA_KOPIA)
            if wersja > WERSJA_SCHEMATU:
                raise ValueError("Kopia pochodzi z nowszej wersji CzatAI. Zaktualizuj aplikację i spróbuj ponownie.")
            znaki = ",".join("?" * len(TYLKO_TEN_KOMPUTER))
            with self._blokada:
                zostaja = [tuple(w) for w in self._db.execute(
                    f"SELECT klucz, wartosc FROM ustawienia WHERE klucz IN ({znaki})", TYLKO_TEN_KOMPUTER)]
                kopia.backup(self._db)
                with self._db:
                    self._migruj()  # kopia ze starszej wersji aplikacji
                    self._db.execute(f"DELETE FROM ustawienia WHERE klucz IN ({znaki})", TYLKO_TEN_KOMPUTER)
                    self._db.executemany("INSERT INTO ustawienia(klucz, wartosc) VALUES (?, ?)", zostaja)
        finally:
            kopia.close()

    def liczba_rozmow(self) -> int:
        with self._blokada:
            return self._db.execute("SELECT count(*) FROM rozmowy").fetchone()[0]

    # --- rozmowy ---

    def szybkosc_modeli(self, min_tokenow: int = 20) -> dict[str, dict]:
        """6.5a.17: szybkość odpowiedzi (tok/s) na model z wiadomości zapisanych w rozmowach. Krótkie odpowiedzi
        pomijamy - ich czas to głównie czytanie promptu, więc zaniżałyby wynik."""
        with self._blokada:
            wiersze = self._db.execute(
                "SELECT json_extract(meta, '$.model'), json_extract(meta, '$.tok_s') FROM wiadomosci "
                "WHERE rola = 'assistant' AND json_extract(meta, '$.tok_s') > 0 AND json_extract(meta, '$.tokeny') >= ?",
                (min_tokenow,)).fetchall()
        grupy: dict[str, list[float]] = {}
        for model, tok_s in wiersze:
            if isinstance(model, str) and model:
                grupy.setdefault(model, []).append(float(tok_s))
        return {m: {"srednia": round(statistics.fmean(t), 1), "mediana": round(statistics.median(t), 1),
                    "min": round(min(t), 1), "max": round(max(t), 1), "liczba": len(t)} for m, t in grupy.items()}

    def lista_rozmow(self, szukaj: str | None = None) -> list[dict]:
        with self._blokada:
            rozmowy = [dict(w, fragment=None) for w in self._db.execute(
                "SELECT id, tytul, model, zmieniono, przypieta, archiwum, grupa, nowa FROM rozmowy "
                "ORDER BY zmieniono DESC, id DESC")]
            if not (szukaj and szukaj.strip()):
                return rozmowy
            # każde słowo jako przedrostek ("dym"* znajdzie „dymny”); cudzysłowy usunięte z zapytania
            zapytanie = " ".join(f'"{s}"*' for s in normalizuj(szukaj).replace('"', " ").split())
            if not zapytanie:
                return rozmowy
            fragmenty = {}
            for w in self._db.execute(
                    "SELECT rozmowa_id, snippet(szukaj_fts, 0, '[', ']', '…', 8) FROM szukaj_fts "
                    "WHERE szukaj_fts MATCH ? ORDER BY rank", (zapytanie,)):
                fragmenty.setdefault(int(w[0]), w[1])
        return [{**r, "fragment": fragmenty[r["id"]]} for r in rozmowy if r["id"] in fragmenty]

    def utworz_rozmowe(self, tytul: str, model: str | None, prompt: str, parametry: dict, rodzaj: str = "") -> int:
        teraz = _teraz()
        with self._blokada, self._db:
            kursor = self._db.execute(
                "INSERT INTO rozmowy(tytul, model, prompt, parametry, utworzono, zmieniono, rodzaj) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)", (tytul, model, prompt, json.dumps(parametry), teraz, teraz, rodzaj))
            rozmowa_id = kursor.lastrowid
            self._indeksuj(rozmowa_id, tytul, [])
        return rozmowa_id

    def pobierz_rozmowe(self, rozmowa_id: int) -> dict | None:
        with self._blokada:
            r = self._db.execute("SELECT * FROM rozmowy WHERE id = ?", (rozmowa_id,)).fetchone()
            if r is None:
                return None
            wiadomosci = self._db.execute(
                "SELECT rola, tresc, meta FROM wiadomosci WHERE rozmowa_id = ? ORDER BY kolejnosc",
                (rozmowa_id,)).fetchall()
        wynik = dict(r)
        wynik["parametry"] = json.loads(wynik["parametry"])
        wynik["wiadomosci"] = [{"role": w["rola"], "content": w["tresc"], "meta": json.loads(w["meta"])}
                               for w in wiadomosci]
        return wynik

    def zapisz_rozmowe(self, rozmowa_id: int, *, tytul: str | None = None, model: str | None = None,
                       prompt: str | None = None, parametry: dict | None = None,
                       wiadomosci: list[dict] | None = None, rodzaj: str | None = None,
                       streszczenie: str | None = None, streszczono: int | None = None,
                       folder: str | None = None, pliki: bool | None = None, przypieta: bool | None = None,
                       archiwum: bool | None = None, grupa: str | None = None, nowa: bool | None = None) -> bool:
        """Aktualizuje rozmowę; `wiadomosci` (jeśli podane) zastępują całą listę (edycja, ponowienie)."""
        with self._blokada, self._db:
            r = self._db.execute("SELECT tytul FROM rozmowy WHERE id = ?", (rozmowa_id,)).fetchone()
            if r is None:
                return False
            zmiany = {}
            for pole, wartosc in (("tytul", tytul), ("model", model), ("prompt", prompt), ("rodzaj", rodzaj),
                                  ("streszczenie", streszczenie), ("streszczono", streszczono), ("folder", folder),
                                  ("pliki", None if pliki is None else int(pliki))):
                if wartosc is not None:
                    zmiany[pole] = wartosc
            if parametry is not None:
                zmiany["parametry"] = json.dumps(parametry)
            porzadek = {k: v if k == "grupa" else int(v) for k, v in
                        (("przypieta", przypieta), ("archiwum", archiwum), ("grupa", grupa), ("nowa", nowa))
                        if v is not None}
            if zmiany or wiadomosci is not None or not porzadek:
                zmiany["zmieniono"] = _teraz()  # 6.5a.5: samo przypięcie, archiwum i folder nie zmieniają daty rozmowy
            zmiany.update(porzadek)
            self._db.execute(f"UPDATE rozmowy SET {', '.join(f'{k} = ?' for k in zmiany)} WHERE id = ?",
                             (*zmiany.values(), rozmowa_id))
            if wiadomosci is not None:
                self._db.execute("DELETE FROM wiadomosci WHERE rozmowa_id = ?", (rozmowa_id,))
                self._db.executemany(
                    "INSERT INTO wiadomosci(rozmowa_id, kolejnosc, rola, tresc, meta) VALUES (?, ?, ?, ?, ?)",
                    [(rozmowa_id, i, w["role"], w["content"], json.dumps(w.get("meta") or {}))
                     for i, w in enumerate(wiadomosci)])
            if wiadomosci is not None or tytul is not None:
                tresci = wszystkie_tresci(wiadomosci if wiadomosci is not None else [
                    {"content": w[0], "meta": json.loads(w[1])} for w in self._db.execute(
                        "SELECT tresc, meta FROM wiadomosci WHERE rozmowa_id = ? ORDER BY kolejnosc", (rozmowa_id,))])
                self._indeksuj(rozmowa_id, tytul or r["tytul"], tresci)
        return True

    def wyczysc_rodzaj(self, rodzaj: str) -> int:
        """D69: rozmowy z usuniętą postacią stają się zwykłymi rozmowami; zwraca ich liczbę."""
        with self._blokada, self._db:
            return self._db.execute("UPDATE rozmowy SET rodzaj = '' WHERE rodzaj = ?", (rodzaj,)).rowcount

    def _indeksuj(self, rozmowa_id: int, tytul: str, tresci: list[str]):
        self._db.execute("DELETE FROM szukaj_fts WHERE rozmowa_id = ?", (rozmowa_id,))
        self._db.executemany("INSERT INTO szukaj_fts(tekst, rozmowa_id) VALUES (?, ?)",
                             [(normalizuj(t), rozmowa_id) for t in [tytul, *tresci] if t])

    def usun_rozmowe(self, rozmowa_id: int) -> bool:
        with self._blokada, self._db:
            self._db.execute("DELETE FROM szukaj_fts WHERE rozmowa_id = ?", (rozmowa_id,))
            return self._db.execute("DELETE FROM rozmowy WHERE id = ?", (rozmowa_id,)).rowcount > 0

    def eksport_json(self, rozmowa_id: int) -> dict | None:
        """Pełny zapis rozmowy do ponownego importu (6.5a.3); bez folderu roboczego, bo to ścieżka z tego komputera."""
        r = self.pobierz_rozmowe(rozmowa_id)
        return r and {"czatai": 1, "rozmowy": [{k: r[k] for k in POLA_EKSPORTU}]}

    def importuj(self, r: dict) -> int:
        """Dodaje rozmowę z eksportu JSON jako nową (własny numer), z zachowaniem dat."""
        with self._blokada, self._db:
            rozmowa_id = self._db.execute(
                "INSERT INTO rozmowy(tytul, model, prompt, parametry, utworzono, zmieniono, rodzaj, streszczenie, streszczono) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (r["tytul"], r["model"], r["prompt"], json.dumps(r["parametry"]), r["utworzono"], r["zmieniono"],
                 r["rodzaj"], r["streszczenie"], r["streszczono"])).lastrowid
            self._db.executemany(
                "INSERT INTO wiadomosci(rozmowa_id, kolejnosc, rola, tresc, meta) VALUES (?, ?, ?, ?, ?)",
                [(rozmowa_id, i, w["role"], w["content"], json.dumps(w.get("meta") or {}))
                 for i, w in enumerate(r["wiadomosci"])])
            self._indeksuj(rozmowa_id, r["tytul"], wszystkie_tresci(r["wiadomosci"]))
        return rozmowa_id

    def eksport_md(self, rozmowa_id: int) -> str | None:
        """Rozmowa jako Markdown (spec 3.3)."""
        r = self.pobierz_rozmowe(rozmowa_id)
        if r is None:
            return None
        linie = [f"# {r['tytul']}", ""]
        linie.append(f"- Model: {r['model'] or 'nieznany'}")
        linie.append(f"- Utworzono: {r['utworzono'].replace('T', ' ')}")
        if r["rodzaj"]:
            linie.append(f"- Rodzaj rozmowy: {r['rodzaj']}")
        if r["parametry"]:
            linie.append("- Parametry: " + ", ".join(f"{k} = {v}" for k, v in r["parametry"].items()))
        if r["prompt"]:
            linie += ["", "## Prompt systemowy", "", r["prompt"]]
        for w in r["wiadomosci"]:
            if w["meta"].get("ukryta"):  # D81: notatka dla modelu o ciszy - w eksporcie tylko linia
                linie += ["", f"*{w['meta']['cisza']} minut ciszy*"] if w["meta"].get("cisza") else []
                continue
            linie += ["", "## Ty" if w["role"] == "user" else "## Model", ""]
            linie += [f"![obraz {i}]({o})" for i, o in enumerate(w["meta"].get("obrazy") or [], 1)]  # D76: data URL
            linie += [f"*[nagranie: {n.get('nazwa') or 'nagranie'}, {int(n.get('czas_s') or 0) // 60}:{int(n.get('czas_s') or 0) % 60:02d}]*"
                      for n in w["meta"].get("nagrania") or [] if isinstance(n, dict)]  # D94: bez dźwięku w pliku .md
            linie.append(w["content"])
        return "\n".join(linie) + "\n"

    # --- szablony promptów ---

    def lista_szablonow(self) -> list[dict]:
        with self._blokada:
            return [dict(w) for w in self._db.execute("SELECT id, nazwa, tresc FROM szablony ORDER BY nazwa")]

    def zapisz_szablon(self, nazwa: str, tresc: str) -> int:
        """Dodaje szablon albo nadpisuje istniejący o tej nazwie."""
        with self._blokada, self._db:
            self._db.execute("INSERT INTO szablony(nazwa, tresc) VALUES (?, ?) "
                             "ON CONFLICT(nazwa) DO UPDATE SET tresc = excluded.tresc", (nazwa, tresc))
            return self._db.execute("SELECT id FROM szablony WHERE nazwa = ?", (nazwa,)).fetchone()[0]

    def usun_szablon(self, szablon_id: int) -> bool:
        with self._blokada, self._db:
            return self._db.execute("DELETE FROM szablony WHERE id = ?", (szablon_id,)).rowcount > 0

    # --- ustawienia ---

    def ustawienia(self, domyslne: dict) -> dict:
        with self._blokada:
            zapisane = {w["klucz"]: json.loads(w["wartosc"]) for w in self._db.execute("SELECT * FROM ustawienia")}
        for klucz in SEKRETY:  # 6.5a.2: w bazie zaszyfrowane kluczem konta Windows
            if klucz in zapisane:
                zapisane[klucz] = platforma.odchron(zapisane[klucz])
        return {**domyslne, **{k: v for k, v in zapisane.items() if k in domyslne}}

    def zapisz_ustawienia(self, zmiany: dict) -> None:
        zmiany = {k: platforma.chron(v) if k in SEKRETY and v else v for k, v in zmiany.items()}
        with self._blokada, self._db:
            self._db.executemany("INSERT INTO ustawienia(klucz, wartosc) VALUES (?, ?) "
                                 "ON CONFLICT(klucz) DO UPDATE SET wartosc = excluded.wartosc",
                                 [(k, json.dumps(v, ensure_ascii=False)) for k, v in zmiany.items()])
