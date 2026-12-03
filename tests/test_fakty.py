"""Propozycje faktów do „O mnie” z całej rozmowy (plan 6.5a.12, D113)."""
import fakty


def test_odczyt_i_filtr_smieci_z_pomiaru():
    odp = ('{"fakty": ["Mam na imię Marta.", "Pracuję jako pielęgniarka", "Ma wizytę u dentysty jutro o 9:00.", '
           '"Użytkownik poprosił o wierszyk o jesieni.", "Planuje obejrzeć film na Netflixie.", "mam na imię marta"]}')
    assert fakty.wybierz(fakty.odczytaj(odp), "") == ["Mam na imię Marta.", "Pracuję jako pielęgniarka."]


def test_bez_faktow_juz_zapisanych_w_o_mnie():
    assert fakty.wybierz(["Mam na imię Marta.", "Mam celiakię."], "Mam na imie Marta.\nLubię koty.") == ["Mam celiakię."]


def test_odpowiedz_bez_json():
    assert fakty.odczytaj("Nie wiem.") == [] and fakty.odczytaj('{"fakty": "nie lista"}') == []


def test_zapytanie_tylko_z_wypowiedzi_bez_notatki_czasu():
    z = fakty.zapytanie(["(Teraz jest środa, 3 listopada 2026, godz. 10:00.)\nMam na imię Marta.", "  "])
    assert z[0]["content"] == fakty.INSTRUKCJA and z[1]["content"] == "Rozmowa:\nUżytkownik: Mam na imię Marta."


class Silnik:
    def __init__(self, odpowiedz):
        self.odpowiedz, self.parametry = odpowiedz, None

    def generuj(self, wiadomosci, parametry):
        self.parametry = parametry
        yield "token", self.odpowiedz
        yield "koniec", {}


def test_propozycje_z_gramatyka_tylko_w_gguf():
    s = Silnik('{"fakty": ["Mieszkam w Gdańsku."]}')
    assert fakty.propozycje(s, ["Mieszkam w Gdańsku."], "", gguf=True) == ["Mieszkam w Gdańsku."]
    assert s.parametry["gramatyka"] == fakty.GRAMATYKA
    fakty.propozycje(s, ["x"], "", gguf=False)
    assert "gramatyka" not in s.parametry


def test_fakty_bez_oparcia_w_wypowiedziach_odrzucone():
    """Próba 2026-11-17: rozmowa o wierszyku, Bielik zmyślił miejsce zamieszkania i zawód."""
    wyp = ["Napisz wierszyk o jesieni.", "Ładny. A teraz krótszy.", "Dziękuję."]
    zmyslone = ["Mieszkam w Warszawie.", "Jestem nauczycielką języka polskiego.", "Lubię czytać książki."]
    assert fakty.wybierz(zmyslone, "", wyp) == []
    wyp = ["Przy okazji: mieszkam w Gdańsku i dojeżdżam do pracy rowerem."]
    assert fakty.wybierz(["Mieszkam w Gdańsku.", "Dojeżdżam do pracy rowerem.", "Mieszkam w Polsce."], "", wyp) == [
        "Mieszkam w Gdańsku.", "Dojeżdżam do pracy rowerem."]
