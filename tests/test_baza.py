"""Testy bazy: rozmowy, wyszukiwanie po treści, eksport, szablony, ustawienia."""
import pytest

from baza import Baza, normalizuj, tytul_z_tekstu


@pytest.fixture
def baza(tmp_path):
    b = Baza(tmp_path / "czatai.db")
    yield b
    b.zamknij()


def wiad(rola, tresc, **meta):
    return {"role": rola, "content": tresc, "meta": meta}


def test_normalizuj_i_tytul():
    assert normalizuj("Zażółć GĘŚLĄ jaźń, Łódź") == "zazolc gesla jazn, lodz"
    assert tytul_z_tekstu("Krótkie\npytanie") == "Krótkie pytanie"
    assert tytul_z_tekstu("x" * 80) == "x" * 50 + "…"


def test_rozmowa_zapis_i_odczyt(baza):
    rid = baza.utworz_rozmowe("Test dymny", "Qwen/Qwen3-4B", "Odpowiadaj po polsku.", {"temperature": 0.7})
    baza.zapisz_rozmowe(rid, wiadomosci=[wiad("user", "Czym jest test dymny?"),
                                         wiad("assistant", "To szybki test.", tokeny=5)])
    r = baza.pobierz_rozmowe(rid)
    assert r["tytul"] == "Test dymny" and r["model"] == "Qwen/Qwen3-4B" and r["prompt"] == "Odpowiadaj po polsku."
    assert r["parametry"] == {"temperature": 0.7}
    assert [(w["role"], w["content"]) for w in r["wiadomosci"]] == [
        ("user", "Czym jest test dymny?"), ("assistant", "To szybki test.")]
    assert r["wiadomosci"][1]["meta"] == {"tokeny": 5}


def test_edycja_zastepuje_wiadomosci(baza):
    rid = baza.utworz_rozmowe("R", None, "", {})
    baza.zapisz_rozmowe(rid, wiadomosci=[wiad("user", "a"), wiad("assistant", "b"), wiad("user", "c")])
    baza.zapisz_rozmowe(rid, wiadomosci=[wiad("user", "a2")])  # P5: edycja usuwa późniejsze
    assert [w["content"] for w in baza.pobierz_rozmowe(rid)["wiadomosci"]] == ["a2"]


def test_lista_od_najnowszej_i_zmiana_nazwy(baza):
    a = baza.utworz_rozmowe("Pierwsza", None, "", {})
    b = baza.utworz_rozmowe("Druga", None, "", {})
    baza._db.execute("UPDATE rozmowy SET zmieniono = '2020-01-01T00:00:00' WHERE id = ?", (b,))
    assert [r["id"] for r in baza.lista_rozmow()] == [a, b]
    baza.zapisz_rozmowe(b, tytul="Nowa nazwa")
    assert baza.lista_rozmow()[0] == {**baza.lista_rozmow()[0], "id": b, "tytul": "Nowa nazwa"}


def test_wyszukiwanie_po_tresci(baza):
    a = baza.utworz_rozmowe("Kraków", None, "", {})
    baza.zapisz_rozmowe(a, wiadomosci=[wiad("user", "Opowiedz o Łodzi i żółwiach"), wiad("assistant", "Łódź leży…")])
    b = baza.utworz_rozmowe("Inna", None, "", {})
    baza.zapisz_rozmowe(b, wiadomosci=[wiad("user", "test dymny w pytest")])
    assert [r["id"] for r in baza.lista_rozmow("lodz")] == [a]      # bez polskich znaków
    assert [r["id"] for r in baza.lista_rozmow("ŻÓŁW")] == [a]      # przedrostek, wielkie litery
    assert [r["id"] for r in baza.lista_rozmow("krakow")] == [a]    # tytuł też jest przeszukiwany
    assert [r["id"] for r in baza.lista_rozmow("dym pyt")] == [b]   # wszystkie słowa
    assert "[" in baza.lista_rozmow("pytest")[0]["fragment"]        # fragment z zaznaczeniem
    assert baza.lista_rozmow('"; DROP TABLE rozmowy; --') == []      # cudzysłowy nie psują zapytania
    baza.zapisz_rozmowe(b, wiadomosci=[wiad("user", "coś zupełnie innego")])
    assert baza.lista_rozmow("dymny") == []                          # indeks aktualizuje się przy zmianie


def test_usuwanie(baza):
    rid = baza.utworz_rozmowe("Do usunięcia", None, "", {})
    baza.zapisz_rozmowe(rid, wiadomosci=[wiad("user", "unikalneslowo")])
    assert baza.usun_rozmowe(rid) and baza.pobierz_rozmowe(rid) is None
    assert baza.lista_rozmow("unikalneslowo") == []
    assert baza._db.execute("SELECT count(*) FROM wiadomosci").fetchone()[0] == 0
    assert not baza.usun_rozmowe(rid)


def test_eksport_md(baza):
    rid = baza.utworz_rozmowe("Noir", "autor/model", "Pisz krótko.", {"temperature": 0.9})
    baza.zapisz_rozmowe(rid, wiadomosci=[wiad("user", "Zacznij"), wiad("assistant", "Deszcz padał.")])
    md = baza.eksport_md(rid)
    assert md.startswith("# Noir\n") and "- Model: autor/model" in md and "temperature = 0.9" in md
    assert "## Prompt systemowy\n\nPisz krótko." in md
    assert md.index("## Ty\n\nZacznij") < md.index("## Model\n\nDeszcz padał.")
    assert baza.eksport_md(999) is None


def test_szablony(baza):
    startowe = {s["nazwa"] for s in baza.lista_szablonow()}
    assert {"Asystent po polsku", "Tester QA", "Asystent prawny"} <= startowe
    sid = baza.zapisz_szablon("Mój", "treść 1")
    assert baza.zapisz_szablon("Mój", "treść 2") == sid  # ta sama nazwa - nadpisanie
    assert {s["nazwa"]: s["tresc"] for s in baza.lista_szablonow()}["Mój"] == "treść 2"
    assert baza.usun_szablon(sid) and "Mój" not in {s["nazwa"] for s in baza.lista_szablonow()}


def test_ustawienia(baza):
    domyslne = {"motyw": "ciemny", "max_kontekst": 8192, "parametry": {"temperature": 0.7}}
    assert baza.ustawienia(domyslne) == domyslne
    baza.zapisz_ustawienia({"motyw": "jasny", "parametry": {"temperature": 1.0}, "nieznany": 1})
    assert baza.ustawienia(domyslne) == {"motyw": "jasny", "max_kontekst": 8192, "parametry": {"temperature": 1.0}}


def test_trwalosc_po_ponownym_otwarciu(tmp_path):
    b = Baza(tmp_path / "x.db")
    rid = b.utworz_rozmowe("Zostaję", None, "", {})
    b.zamknij()
    b2 = Baza(tmp_path / "x.db")
    assert b2.pobierz_rozmowe(rid)["tytul"] == "Zostaję"
    assert len(b2.lista_szablonow()) == 4  # szablony startowe nie dublują się przy kolejnym starcie
    b2.zamknij()


def test_rodzaj_rozmowy(baza):
    assert baza.pobierz_rozmowe(baza.utworz_rozmowe("Zwykła", None, "", {}))["rodzaj"] == ""
    rid = baza.utworz_rozmowe("Nowa", None, "", {}, "przyjacielska")
    assert baza.pobierz_rozmowe(rid)["rodzaj"] == "przyjacielska" and "Rodzaj rozmowy: przyjacielska" in baza.eksport_md(rid)


def test_wyszukiwanie_w_niewybranych_wersjach(baza):
    """D78: rozgałęzienia - tekst z niewybranej wersji wiadomości i jej dalszego ciągu też jest w indeksie."""
    rid = baza.utworz_rozmowe("t", None, "", {})
    galaz = {"warianty": [{"content": "pytanie o koty", "meta": {},
                           "dalej": [wiad("assistant", "kangurzy wątek"),
                                     {"role": "user", "content": "x", "meta": {"warianty": [
                                         {"content": "zagnieżdżona sowa", "meta": {}}, {"content": "x", "meta": {}}]}}]},
                          {"content": "pytanie o psy", "meta": {}}], "wybrany": 1}
    baza.zapisz_rozmowe(rid, wiadomosci=[{"role": "user", "content": "pytanie o psy", "meta": galaz}])
    assert [r["id"] for r in baza.lista_rozmow("kangurzy")] == [rid]
    assert [r["id"] for r in baza.lista_rozmow("sowa")] == [rid]  # wersja w wersji
    baza.zapisz_rozmowe(rid, tytul="nowy tytuł")  # przebudowa indeksu z bazy też widzi wersje
    assert [r["id"] for r in baza.lista_rozmow("kangurzy")] == [rid]
    assert "kangurzy" not in baza.eksport_md(rid)  # eksport: tylko bieżąca ścieżka


# --- kopia zapasowa (6.5a.1) ---

def test_kopia_bez_sekretow_i_przywracanie(baza, tmp_path):
    rid = baza.utworz_rozmowe("Stara rozmowa", None, "", {})
    baza.zapisz_rozmowe(rid, wiadomosci=[wiad("user", "żółw w kopii")])
    baza.zapisz_ustawienia({"hf_token": "hf_TAJNYTOKEN123", "civitai_klucz": "tajnyklucz", "motyw": "jasny",
                            "folder_modeli": "D:/Stary"})
    plik = tmp_path / "kopia.db"
    baza.kopia(plik)
    surowe = plik.read_bytes()
    assert b"hf_TAJNYTOKEN123" not in surowe and b"tajnyklucz" not in surowe  # także w wolnych stronach pliku
    assert not (tmp_path / "kopia.db-wal").exists()

    baza.usun_rozmowe(rid)
    baza.utworz_rozmowe("Nowa rozmowa", None, "", {})
    baza.zapisz_ustawienia({"hf_token": "hf_NOWY", "motyw": "ciemny", "folder_modeli": "E:/Nowy"})
    baza.przywroc(plik)
    assert [r["tytul"] for r in baza.lista_rozmow()] == ["Stara rozmowa"]
    assert [r["tytul"] for r in baza.lista_rozmow("zolw")] == ["Stara rozmowa"]  # indeks wyszukiwania też wraca
    u = baza.ustawienia({"hf_token": "", "civitai_klucz": "", "motyw": "", "folder_modeli": ""})
    assert u == {"hf_token": "hf_NOWY", "civitai_klucz": "tajnyklucz", "motyw": "jasny", "folder_modeli": "E:/Nowy"}
    baza.utworz_rozmowe("Po przywróceniu", None, "", {})  # baza dalej przyjmuje zapisy
    assert len(baza.lista_rozmow()) == 2


def test_przywracanie_odrzuca_obcy_plik(baza, tmp_path):
    import sqlite3
    smiec = tmp_path / "smiec.db"
    smiec.write_bytes(b"to nie jest baza" * 100)
    obca = tmp_path / "obca.db"
    sqlite3.connect(obca).executescript("CREATE TABLE inna(x); PRAGMA user_version = 1;")
    nowsza = tmp_path / "nowsza.db"
    baza.kopia(nowsza)
    polaczenie = sqlite3.connect(nowsza)
    polaczenie.execute("PRAGMA user_version = 999")
    polaczenie.close()
    rid = baza.utworz_rozmowe("Zostaje", None, "", {})
    for plik, fragment in ((smiec, "nie jest kopia"), (obca, "nie jest kopia"), (nowsza, "nowszej wersji")):
        with pytest.raises(ValueError, match=fragment):
            baza.przywroc(plik)
    assert baza.pobierz_rozmowe(rid)["tytul"] == "Zostaje"


# --- sekrety zaszyfrowane w bazie (6.5a.2) ---

def test_sekrety_zaszyfrowane_w_pliku(tmp_path):
    import platforma
    plik = tmp_path / "czatai.db"
    b = Baza(plik)
    b.zapisz_ustawienia({"hf_token": "hf_TAJNYTOKEN123", "civitai_klucz": "tajnykluczcivitai", "motyw": "jasny"})
    assert b.ustawienia({"hf_token": "", "civitai_klucz": ""}) == {"hf_token": "hf_TAJNYTOKEN123",
                                                                  "civitai_klucz": "tajnykluczcivitai"}
    surowy = b._db.execute("SELECT wartosc FROM ustawienia WHERE klucz = 'hf_token'").fetchone()[0]
    assert platforma.ZNACZNIK_DPAPI in surowy and "TAJNY" not in surowy
    b.zapisz_ustawienia({"hf_token": ""})  # usunięcie tokenu zostaje pustym tekstem
    assert b.ustawienia({"hf_token": "x"})["hf_token"] == ""
    # zapis nie do odczytania (baza z innego konta Windows) = brak tokenu, bez wyjątku
    b._db.execute("UPDATE ustawienia SET wartosc = '\"dpapi:AAAA\"' WHERE klucz = 'hf_token'")
    assert b.ustawienia({"hf_token": "x"})["hf_token"] == ""
    b.zamknij()


def test_stary_jawny_token_szyfrowany_przy_starcie(tmp_path):
    plik = tmp_path / "czatai.db"
    b = Baza(plik)
    b._db.execute("INSERT INTO ustawienia VALUES ('hf_token', '\"hf_STARYJAWNYTOKEN\"')")  # jak przed 6.5a.2
    b._db.commit()
    b.zamknij()
    b = Baza(plik)
    assert b.ustawienia({"hf_token": ""})["hf_token"] == "hf_STARYJAWNYTOKEN"
    b.zamknij()
    assert all(b"hf_STARYJAWNYTOKEN" not in p.read_bytes() for p in tmp_path.iterdir())  # także wolne strony i WAL


def test_szybkosc_modeli(baza):
    """6.5a.17: średnia tok/s na model; krótkie odpowiedzi, przerwane bez pomiaru i bez modelu - pominięte."""
    rid = baza.utworz_rozmowe("Szybkość", "a/szybki", "", {})
    baza.zapisz_rozmowe(rid, wiadomosci=[
        wiad("user", "x", tok_s=99, tokeny=500, model="a/szybki"),  # wiadomość użytkownika się nie liczy
        wiad("assistant", "1", tok_s=30.0, tokeny=200, model="a/szybki"),
        wiad("assistant", "2", tok_s=20.0, tokeny=50, model="a/szybki"),
        wiad("assistant", "3", tok_s=25.0, tokeny=120, model="a/szybki"),
        wiad("assistant", "krótka", tok_s=3.0, tokeny=5, model="a/szybki"),  # czas głównie na prompt
        wiad("assistant", "4", tok_s=8.0, tokeny=100, model="b/wolny"),
        wiad("assistant", "bez pomiaru", tokeny=100, model="b/wolny"),
        wiad("assistant", "bez modelu", tok_s=50.0, tokeny=100),
    ])
    assert baza.szybkosc_modeli() == {
        "a/szybki": {"srednia": 25.0, "mediana": 25.0, "min": 20.0, "max": 30.0, "liczba": 3},
        "b/wolny": {"srednia": 8.0, "mediana": 8.0, "min": 8.0, "max": 8.0, "liczba": 1},
    }
