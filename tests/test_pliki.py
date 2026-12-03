"""Folder roboczy rozmowy (6.5.2, D73): odczyt formatów, dobór fragmentów, bezpieczny zapis, API."""
import zipfile

import pytest

import pliki


def pdf(sciezka, strony: list[str]):
    """Najprostszy PDF z tekstem (czcionka standardowa, bez polskich znaków) - po stronie na element listy."""
    obiekty = ["<< /Type /Catalog /Pages 2 0 R >>",
               f"<< /Type /Pages /Kids [{' '.join(f'{4 + 2 * i} 0 R' for i in range(len(strony)))}] /Count {len(strony)} >>",
               "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    for i, tekst in enumerate(strony):
        strumien = f"BT /F1 12 Tf 72 720 Td ({tekst}) Tj ET" if tekst else ""
        obiekty.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> "
                       f"/Contents {5 + 2 * i} 0 R >>")
        obiekty.append(f"<< /Length {len(strumien)} >>\nstream\n{strumien}\nendstream")
    dane, przesuniecia = b"%PDF-1.4\n", []
    for n, o in enumerate(obiekty, 1):
        przesuniecia.append(len(dane))
        dane += f"{n} 0 obj\n{o}\nendobj\n".encode("latin-1")
    xref = len(dane)
    dane += f"xref\n0 {len(obiekty) + 1}\n0000000000 65535 f \n".encode()
    dane += "".join(f"{p:010d} 00000 n \n" for p in przesuniecia).encode()
    dane += f"trailer\n<< /Size {len(obiekty) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    sciezka.write_bytes(dane)


def docx(sciezka, akapity):
    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    tresc = "".join(f"<w:p><w:r><w:t>{a}</w:t></w:r></w:p>" for a in akapity)
    with zipfile.ZipFile(sciezka, "w") as z:
        z.writestr("word/document.xml", f'<w:document xmlns:w="{w}"><w:body>{tresc}</w:body></w:document>')


def odt(sciezka, naglowek, akapity):
    t = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"
    o = "urn:oasis:names:tc:opendocument:xmlns:office:1.0"
    tresc = f"<text:h>{naglowek}</text:h>" + "".join(f"<text:p>{a}</text:p>" for a in akapity)
    with zipfile.ZipFile(sciezka, "w") as z:
        z.writestr("content.xml", f'<office:document-content xmlns:office="{o}" xmlns:text="{t}">'
                                  f'<office:body><office:text>{tresc}</office:text></office:body></office:document-content>')


@pytest.fixture
def folder(tmp_path):
    (tmp_path / "notatki.md").write_text("# Najem\n\nCzynsz wynosi 2500 zł miesięcznie.\n\nKaucja: dwa czynsze.", encoding="utf-8")
    (tmp_path / "stary.txt").write_bytes("Zażółć gęślą jaźń".encode("cp1250"))
    docx(tmp_path / "umowa.docx", ["Umowa najmu lokalu", "Wypowiedzenie z zachowaniem trzech miesięcy."])
    odt(tmp_path / "regulamin.odt", "Regulamin", ["Zwierzęta są dozwolone."])
    pdf(tmp_path / "skan.pdf", ["", ""])
    pdf(tmp_path / "aneks.pdf", ["Aneks numer 1", "Termin platnosci do 10 dnia miesiaca"])
    (tmp_path / "obraz.png").write_bytes(b"\x89PNG")
    (tmp_path / "~$umowa.docx").write_bytes(b"blokada Worda")
    (tmp_path / "zepsuty.docx").write_bytes(b"to nie zip")
    return pliki.folder_roboczy(str(tmp_path))


def test_lista_czyta_formaty_i_opisuje_stan(folder):
    wynik = {p["plik"]: p for p in pliki.lista(folder)}
    assert set(wynik) == {"notatki.md", "stary.txt", "umowa.docx", "regulamin.odt", "skan.pdf", "aneks.pdf", "zepsuty.docx",
                          "obraz.png"}  # bez pliku blokady Worda „~$…”
    assert wynik["obraz.png"]["stan"] == "nieobslugiwany"
    assert [p for p in pliki.pliki_folderu(folder) if p.suffix == ".png"] == []  # do modelu trafiają tylko czytane formaty
    assert wynik["aneks.pdf"]["stan"] == "ok" and wynik["aneks.pdf"]["opis"] == "2 str."
    assert wynik["skan.pdf"] == {"plik": "skan.pdf", "stan": "pusty", "opis": "skan bez warstwy tekstu"}
    assert wynik["zepsuty.docx"]["stan"] == "blad"
    assert all(wynik[n]["stan"] == "ok" for n in ("notatki.md", "stary.txt", "umowa.docx", "regulamin.odt"))


def test_odczyt_tekstu_i_miejsc(folder):
    assert pliki._jednostki(folder / "stary.txt") == [("akapit 1", "Zażółć gęślą jaźń")]  # cp1250
    assert pliki._jednostki(folder / "regulamin.odt") == [("akapit 1", "Regulamin"), ("akapit 2", "Zwierzęta są dozwolone.")]
    assert pliki._jednostki(folder / "aneks.pdf") == [("s. 1", "Aneks numer 1"), ("s. 2", "Termin platnosci do 10 dnia miesiaca")]
    assert pliki._fragmenty(pliki._jednostki(folder / "aneks.pdf")) == [("s. 1", "Aneks numer 1"),
                                                                        ("s. 2", "Termin platnosci do 10 dnia miesiaca")]


def test_dlugi_tekst_dzielony_na_fragmenty_z_zakladka():
    slowa = " ".join(f"slowo{i}" for i in range(600))
    fragmenty = pliki._fragmenty([("akapit 1", slowa)])
    assert len(fragmenty) > 3 and all(len(t) <= pliki.DLUGOSC_FRAGMENTU for _, t in fragmenty)
    assert fragmenty[0][1].split()[-1] in fragmenty[1][1]  # zakładka: koniec fragmentu powtórzony w następnym


def test_male_pliki_w_calosci_ze_zrodlami(folder):
    tekst, zrodla = pliki.fragmenty_do_pytania(folder, "ile wynosi czynsz?", 100_000)
    assert tekst.startswith(pliki.NAGLOWEK) and "[notatki.md, akapit 1]" in tekst and "Zwierzęta" in tekst
    assert {"plik": "aneks.pdf", "miejsce": "s. 2"} in zrodla


def test_duze_pliki_wybor_po_slowach_z_odmiana(folder):
    tekst, zrodla = pliki.fragmenty_do_pytania(folder, "Jaki jest okres wypowiedzenia umowy?", 80)
    assert zrodla == [{"plik": "umowa.docx", "miejsce": "akapit 1"}] and "trzech miesięcy" in tekst
    tekst, zrodla = pliki.fragmenty_do_pytania(folder, "zwierzeta", 60)  # bez polskich znaków
    assert zrodla == [{"plik": "regulamin.odt", "miejsce": "akapit 1"}]
    assert pliki.fragmenty_do_pytania(folder, "kosmos rakieta", 60) == (pliki.BRAK, [])


def test_pusty_folder_bez_tekstu(tmp_path):
    assert pliki.fragmenty_do_pytania(tmp_path, "cokolwiek", 1000) == ("", [])


def test_folder_roboczy_wymaga_istniejacego_katalogu(tmp_path):
    with pytest.raises(pliki.BladPlikow):
        pliki.folder_roboczy("wzgledny")
    with pytest.raises(pliki.BladPlikow):
        pliki.folder_roboczy(str(tmp_path / "nie-ma"))


def test_podfoldery_i_limit(tmp_path, monkeypatch):
    (tmp_path / "a" / "b").mkdir(parents=True)
    (tmp_path / ".git").mkdir()
    (tmp_path / "a" / "b" / "x.txt").write_text("x")
    (tmp_path / ".git" / "y.txt").write_text("y")
    assert [p.relative_to(tmp_path).as_posix() for p in pliki.pliki_folderu(tmp_path)] == ["a/b/x.txt"]
    for i in range(5):
        (tmp_path / f"{i}.md").write_text("z")
    monkeypatch.setattr(pliki, "MAKS_PLIKOW", 3)
    assert len(pliki.pliki_folderu(tmp_path)) == 3


def test_odczyt_z_pamieci_do_zmiany_pliku(tmp_path):
    plik = tmp_path / "a.txt"
    plik.write_text("pierwsza wersja")
    assert pliki._odczyt(plik)["fragmenty"][0][1] == "pierwsza wersja"
    plik.write_text("druga, dłuższa wersja")
    assert pliki._odczyt(plik)["fragmenty"][0][1] == "druga, dłuższa wersja"


def test_zapis_tylko_w_folderze_i_bez_nadpisywania(tmp_path):
    assert pliki.zapisz(tmp_path, " podsumowanie.md ", "# Wynik").read_text(encoding="utf-8") == "# Wynik"
    with pytest.raises(FileExistsError):
        pliki.zapisz(tmp_path, "podsumowanie.md", "inne")
    pliki.zapisz(tmp_path, "podsumowanie.md", "nowe", nadpisz=True)
    assert (tmp_path / "podsumowanie.md").read_text(encoding="utf-8") == "nowe"
    for zla in ("..\\poza.md", "../poza.md", "a/b.md", "skrypt.bat", "bez", ".ukryty.md", "C:x.md", "a\x00.md"):
        with pytest.raises(pliki.BladPlikow):
            pliki.zapisz(tmp_path, zla, "x")
    assert not (tmp_path.parent / "poza.md").exists()


# --- narzędzia modelu (etap 2, D74) ---

import threading  # noqa: E402

import internet  # noqa: E402
from test_internet import Silnik, Zgody, zbierz  # noqa: E402


def wywolanie(nazwa, **argumenty):
    return f'<tool_call>{internet.json.dumps({"name": nazwa, "arguments": argumenty}, ensure_ascii=False)}</tool_call>'


class ZgodaZNazwa(Zgody):
    def __init__(self, decyzja, nazwa=None):
        super().__init__(decyzja)
        self.nazwa = nazwa

    def zglos(self, nr):
        internet.Zgody.zglos(self, nr)
        self.pytania += 1
        self.rozstrzygnij(nr, self.decyzja, self.nazwa)


def test_instrukcja_tylko_z_wlaczonymi_narzedziami():
    same_pliki = internet.z_instrukcja([], siec=False, pliki_=True)[0]["content"]
    assert "read_file" in same_pliki and "search(" not in same_pliki and "internetu" not in same_pliki
    oba = internet.z_instrukcja([], siec=True, pliki_=True)[0]["content"]
    assert "search(" in oba and "write_file" in oba
    assert "list_files" not in internet.z_instrukcja([])[0]["content"]


def test_plan_i_wykonanie_odczytu(folder):
    krok, wynik = pliki.wykonaj_narzedzie(internet.przygotuj(wywolanie("read_file", path="Aneks.PDF"), folder=folder), 10_000)
    assert krok == {"opis": "Czytam plik: Aneks.PDF", "ok": True, "plik": "aneks.pdf"}
    assert wynik.startswith("Plik aneks.pdf:\n[s. 1]\nAneks numer 1") and "[s. 2]" in wynik
    krok, wynik = pliki.wykonaj_narzedzie(internet.przygotuj(wywolanie("czytaj_plik", plik="../poza.txt"), folder=folder), 1000)
    assert not krok["ok"] and "Nie ma pliku" in wynik and "notatki.md" in wynik
    _, wynik = pliki.wykonaj_narzedzie(internet.przygotuj(wywolanie("read_file", path="skan.pdf"), folder=folder), 1000)
    assert "skan bez warstwy tekstu" in wynik
    _, wynik = pliki.wykonaj_narzedzie(internet.przygotuj(wywolanie("list_files"), folder=folder), 1000)
    assert "umowa.docx - " in wynik and "obraz.png - nie da się przeczytać" in wynik
    assert "Dostępne: list_files" in internet.przygotuj(wywolanie("search", query="x"), folder=folder, siec=False)["blad"]
    assert "Dostępne: search, fetch, http." in internet.przygotuj(wywolanie("read_file", path="a"))["blad"]  # bez folderu


def test_plan_zapisu_sprawdza_nazwe_i_tresc(folder):
    plan = internet.przygotuj(wywolanie("write_file", path="wynik.md", content="# A"), folder=folder)
    assert plan["zgoda"] and plan["tresc_pliku"] == "# A" and plan["istnieje"] is False
    assert internet.przygotuj(wywolanie("write_file", path="notatki.md", tresc="x"), folder=folder)["istnieje"]  # „tresc”
    for zla in ("a.exe", "../a.md", "CON.md", "nul.txt"):
        assert "blad" in internet.przygotuj(wywolanie("write_file", path=zla, content="x"), folder=folder)
    assert "treść" in internet.przygotuj(wywolanie("write_file", path="a.md"), folder=folder)["blad"]


@pytest.mark.parametrize("zgody,nazwa,plik,tresc", [
    (ZgodaZNazwa(True), "zadania.md", "zadania.md", "- kocioł"),
    (ZgodaZNazwa(True, "lista.md"), "lista.md", "lista.md", "- kocioł"),  # nazwa poprawiona w karcie
    (ZgodaZNazwa(False), None, "zadania.md", None),
])
def test_petla_odczyt_i_zapis_za_zgoda(folder, zgody, nazwa, plik, tresc):
    s = Silnik([[wywolanie("read_file", path="notatki.md")], [wywolanie("write_file", path="zadania.md", content="- kocioł")],
                ["Gotowe."]])
    zdarzenia, tekst = zbierz(internet.rozmowa(s, [{"role": "user", "content": "zrób listę"}], {}, threading.Event(),
                                               zgody=zgody, siec=False, folder=folder))
    karta = next(d for t, d in zdarzenia if t == "zgoda")
    assert karta["rodzaj"] == "zapis" and karta["plik"] == "zadania.md" and karta["tresc"] == "- kocioł" and not karta["istnieje"]
    kroki = [d for t, d in zdarzenia if t == "krok"]
    assert kroki[0]["plik"] == "notatki.md" and kroki[0]["ok"]
    assert pliki.PRZYPOMNIENIE in s.wywolania[1][-1]["content"]
    if tresc:
        assert (folder / plik).read_text(encoding="utf-8") == tresc and kroki[1]["zatwierdzono"] and kroki[1]["plik"] == plik
    else:
        assert not (folder / plik).exists() and kroki[1]["odrzucono"] and "nie zgodził" in s.wywolania[2][-1]["content"]


def test_zastapienie_tylko_pliku_z_karty(folder):
    for nazwa, oczekiwane in ((None, "nowa"), ("umowa.docx.md", None)):
        (folder / "x.md").write_text("stara", encoding="utf-8")
        (folder / "umowa.docx.md").write_text("inny", encoding="utf-8")
        s = Silnik([[wywolanie("write_file", path="x.md", content="nowa")], ["ok"]])
        zdarzenia, _ = zbierz(internet.rozmowa(s, [{"role": "user", "content": "?"}], {}, threading.Event(),
                                               zgody=ZgodaZNazwa(True, nazwa), siec=False, folder=folder))
        assert next(d for t, d in zdarzenia if t == "zgoda")["istnieje"]
        krok = [d for t, d in zdarzenia if t == "krok"][0]
        if oczekiwane:
            assert (folder / "x.md").read_text(encoding="utf-8") == "nowa" and krok["ok"]
        else:  # zmieniona nazwa wskazuje inny istniejący plik - bez zastępowania
            assert (folder / "umowa.docx.md").read_text(encoding="utf-8") == "inny" and not krok["ok"]


def test_po_odczycie_pliku_internet_za_zgoda(folder):
    szukaj = wywolanie("search", query="czynsz 2500")
    atrapa = lambda plan, limit: ({"opis": plan["opis"], "ok": True}, "wynik")  # noqa: E731
    s = Silnik([[szukaj], ["a"]])
    zdarzenia, _ = zbierz(internet.rozmowa(s, [{"role": "user", "content": "?"}], {}, threading.Event(), atrapa,
                                           ZgodaZNazwa(True), folder=folder))
    assert not [d for t, d in zdarzenia if t == "zgoda"]  # nic jeszcze nie przeczytano
    s = Silnik([[wywolanie("read_file", path="notatki.md")], [szukaj], ["a"]])
    zdarzenia, _ = zbierz(internet.rozmowa(s, [{"role": "user", "content": "?"}], {}, threading.Event(), atrapa,
                                           ZgodaZNazwa(True), folder=folder))
    karta = next(d for t, d in zdarzenia if t == "zgoda")
    assert karta["po_plikach"] and karta["zapytanie"] == "czynsz 2500"
    s = Silnik([[szukaj], ["a"]])  # fragmenty plików (D73) już w pytaniu
    zdarzenia, _ = zbierz(internet.rozmowa(s, [{"role": "user", "content": "?"}], {}, threading.Event(), atrapa,
                                           ZgodaZNazwa(False), folder=folder, przeczytano=True))
    assert [d for t, d in zdarzenia if t == "krok"][0]["odrzucono"]


def test_przypomnienie_z_poleceniem_po_wyniku(folder):
    s = Silnik([[wywolanie("read_file", path="notatki.md")], ["ok"]])
    zbierz(internet.rozmowa(s, [{"role": "user", "content": "x"}], {}, threading.Event(), siec=False, folder=folder,
                            polecenie="Zapisz listę w zadania.md"))
    ostatnia = s.wywolania[1][-1]["content"]
    assert ostatnia.endswith(f"</tool_response>\nPolecenie użytkownika: „Zapisz listę w zadania.md”\n{pliki.PRZYPOMNIENIE}")


# --- D95: arkusze, strony WWW, RTF, pliki tekstowe ---

def xlsx(sciezka):
    """Dwa arkusze: tekst współdzielony, liczba, data (styl 1 = format 14), pusta kolumna w środku, tekst wpisany."""
    s = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    r = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    with zipfile.ZipFile(sciezka, "w") as z:
        z.writestr("xl/workbook.xml", f'<workbook {s} {r}><sheets><sheet name="Faktury" sheetId="1" r:id="rId1"/>'
                                      f'<sheet name="Inne" sheetId="2" r:id="rId2"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Target="/xl/worksheets/sheet2.xml"/>'
                   '</Relationships>')
        z.writestr("xl/sharedStrings.xml", f'<sst {s}><si><t>Data</t></si><si><t>Kwota</t></si><si><t>Kontrahent</t></si>'
                                           f'<si><r><t>Żabka</t></r><r><t> Sp. z o.o.</t></r></si></sst>')
        z.writestr("xl/styles.xml", f'<styleSheet {s}><cellXfs count="2"><xf numFmtId="0"/><xf numFmtId="14"/></cellXfs></styleSheet>')
        z.writestr("xl/worksheets/sheet1.xml", f'<worksheet {s}><sheetData>'
                   '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c><c r="D1" t="s"><v>2</v></c></row>'
                   '<row r="3"><c r="A3" s="1"><v>46082</v></c><c r="B3"><v>1200.0</v></c><c r="D3" t="s"><v>3</v></c></row>'
                   '</sheetData></worksheet>')
        z.writestr("xl/worksheets/sheet2.xml", f'<worksheet {s}><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>Uwagi</t></is></c>'
                   '</row><row r="2"><c r="A2" t="inlineStr"><is><t>zapłacone</t></is></c></row></sheetData></worksheet>')


def ods(sciezka):
    o, t, x = ("urn:oasis:names:tc:opendocument:xmlns:office:1.0", "urn:oasis:names:tc:opendocument:xmlns:table:1.0",
               "urn:oasis:names:tc:opendocument:xmlns:text:1.0")
    komorka = lambda tekst, *a: f'<table:table-cell {" ".join(a)}><text:p>{tekst}</text:p></table:table-cell>'  # noqa: E731
    wiersze = ("<table:table-row>" + komorka("Data") + komorka("Kwota") + "</table:table-row>"
               '<table:table-row table:number-rows-repeated="1000"><table:table-cell table:number-columns-repeated="1024"/></table:table-row>'
               "<table:table-row>" + komorka("01.03.26", 'office:date-value="2026-03-01T00:00:00"') + komorka("1200")
               + '<table:table-cell table:number-columns-repeated="1022"/></table:table-row>')
    with zipfile.ZipFile(sciezka, "w") as z:
        z.writestr("content.xml", f'<office:document-content xmlns:office="{o}" xmlns:table="{t}" xmlns:text="{x}"><office:body>'
                                  f'<office:spreadsheet><table:table table:name="Arkusz1">{wiersze}</table:table>'
                                  "</office:spreadsheet></office:body></office:document-content>")


def test_arkusze_z_nazwami_kolumn(tmp_path):
    xlsx(tmp_path / "f.xlsx")
    assert pliki._jednostki(tmp_path / "f.xlsx") == [
        ("arkusz Faktury, w. 3", "Data: 2026-03-01; Kwota: 1200; Kontrahent: Żabka Sp. z o.o."),  # pusta kolumna C pominięta
        ("arkusz Inne, w. 2", "Uwagi: zapłacone")]
    ods(tmp_path / "f.ods")
    assert pliki._jednostki(tmp_path / "f.ods") == [("arkusz Arkusz1, w. 1002", "Data: 2026-03-01; Kwota: 1200")]
    (tmp_path / "f.csv").write_bytes("Data;Kwota;Opis\n2026-03-01;1200,50;Czynsz\n;;\n2026-04-02;87;\n".encode("cp1250"))
    assert pliki._jednostki(tmp_path / "f.csv") == [("w. 2", "Data: 2026-03-01; Kwota: 1200,50; Opis: Czynsz"),
                                                     ("w. 4", "Data: 2026-04-02; Kwota: 87")]
    (tmp_path / "jedna.csv").write_text("tylko nagłówek\n", encoding="utf-8")
    assert pliki._jednostki(tmp_path / "jedna.csv") == [("w. 1", "tylko nagłówek")]


def test_html_rtf_i_tekstowe(tmp_path):
    (tmp_path / "s.html").write_text("<html><head><title>T</title><style>p{}</style><script>zle()</script></head><body>"
                                     "<h1>Umowa</h1><p>Czynsz &amp; kaucja <b>2400 zł</b>.</p><table><tr><td>A</td><td>1</td></tr>"
                                     "</table></body></html>", encoding="utf-8")
    assert [t for _, t in pliki._jednostki(tmp_path / "s.html")] == ["T", "Umowa", "Czynsz & kaucja 2400 zł.", "A | 1"]
    (tmp_path / "d.rtf").write_text(r"{\rtf1\ansi\ansicpg1250{\fonttbl{\f0 Arial;}}{\*\generator X;}\pard Zaliczka: 300 z\'b3\par "
                                    r"Nast\u281?pna \{linia\}\par}", encoding="ascii")
    assert [t for _, t in pliki._jednostki(tmp_path / "d.rtf")] == ["Zaliczka: 300 zł", "Następna {linia}"]
    (tmp_path / "dane.json").write_text('{"klient": "Łukasz"}', encoding="utf-8")
    assert pliki._jednostki(tmp_path / "dane.json") == [("akapit 1", '{"klient": "Łukasz"}')]
    assert {p.name for p in pliki.pliki_folderu(tmp_path)} >= {"s.html", "d.rtf", "dane.json"}
