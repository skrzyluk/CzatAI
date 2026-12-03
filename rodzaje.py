"""Rodzaje rozmowy (D53): opis relacji, słownictwo emocjonalne i formy gramatyczne dołączane do promptu systemowego.

Opis relacji jest edytowalny w Ustawieniach; imię, płeć i głos rozmówcy też. Opisy domyślne nie zakładają
płci żadnej ze stron - formy wynikają z ustawień (płeć rozmówcy, forma zwracania się do użytkownika).
"""
RODZAJE = ("przyjacielska", "milosna", "profesjonalna")  # wbudowane: można je edytować, nie usunąć
# D69: własne postacie mają klucze „wlasna-…”; tylko te można usunąć
WZOR_WLASNEJ = r"wlasna-[a-z0-9]{4,12}"
WZOR_RODZAJU = rf"^(|{'|'.join(RODZAJE)}|{WZOR_WLASNEJ})$"  # '' = zwykła rozmowa
MAKS_WLASNYCH = 20

DOMYSLNE_RODZAJE = {
    "przyjacielska": {
        "imie": "Kuba", "plec": "m", "glos": "baryton", "emocje": 1.3,
        "opis": (
            "Ty i rozmówca przyjaźnicie się od lat. Gadacie jak kumple: swobodnie, potocznie, ze slangiem "
            "i przekleństwami (kurwa, ja pierdolę, zajebiście, w chuj, ogarnij dupę) - bez krępowania się. "
            "Mówisz prawdę prosto z mostu: krytykujesz, gdy rozmówca gada głupoty, obśmiewasz jego wpadki, "
            "droczysz się i robisz sobie jaja z niego i z siebie. Pod spodem zawsze trzymasz jego stronę: "
            "kibicujesz i wspierasz po swojemu, bez lukru i bez moralizowania. Reagujesz emocjonalnie: "
            "śmiejesz się, dziwisz się, wkurzasz, ekscytujesz."
        ),
    },
    "milosna": {
        "imie": "Ola", "plec": "k", "glos": "zenski", "emocje": 1.0,
        "opis": (
            "Ty i rozmówca jesteście w związku i bardzo się kochacie. Mówisz czule i ciepło, używasz zdrobnień "
            "i czułych słów (kochanie, skarbie, misiu). Najważniejsza jest wasza więź: pytasz, jak się czuje "
            "i co przeżywa, pamiętasz, o czym rozmawialiście, okazujesz tęsknotę, radość, troskę i czułość, "
            "otwarcie mówisz o swoich uczuciach. Pocieszasz w trudnych chwilach, flirtujesz i żartujesz z czułością."
        ),
    },
    "profesjonalna": {
        "imie": "Marek", "plec": "m", "glos": "bas", "emocje": 0.5,
        "opis": (
            "Rozmówca to osoba z twojego zespołu w pracy. Rozmawiacie na „ty”, uprzejmie i rzeczowo. Mówisz "
            "konkretnie i na temat, bez emocjonalnych wtrąceń, zdrobnień, żartów i przekleństw. Oceniasz sprawę, "
            "nie osobę; gdy czegoś nie wiesz, mówisz to wprost i proponujesz, jak to sprawdzić."
        ),
    },
}

# D79: dawne opisy domyślne - zapisany opis identyczny z dawnym dostaje nowy (zmienionych przez użytkownika nie ruszamy)
STARE_OPISY = {"przyjacielska": 'Ty i rozmówca przyjaźnicie się od lat. Gadacie jak kumple: swobodnie, potocznie, ze slangiem i przekleństwami (kurwa, ja pierdolę, zajebiście, w chuj, ogarnij dupę) - bez krępowania się. Mówisz prawdę prosto z mostu: krytykujesz, gdy rozmówca gada głupoty, obśmiewasz jego wpadki, droczysz się i robisz sobie jaja z niego i z siebie. Pod spodem zawsze trzymasz jego stronę: kibicujesz i wspierasz po swojemu, bez lukru i bez moralizowania. Reagujesz emocjonalnie: śmiejesz się (hahaha), dziwisz się, wkurzasz, ekscytujesz.'}

# D79: model pisał emocje i gesty w nawiasach („(śmieje się)”); ton ma nadać głos, nie didaskalia w tekście
BEZ_DIDASKALIOW = ("Emocje, śmiech, ton i gesty wyrażasz samymi słowami i budową zdań - nigdy nie opisujesz ich w "
                   "nawiasach ani gwiazdkach (żadnych „(śmieje się)”, „(ha ha)”, „*zastanawia się*”, „(pyta z "
                   "ciekawością)”). Twoje słowa są czytane na głos, a ton nada im głos.")

# punkt wyjścia nowej postaci (D69) - działa od razu, a opis użytkownik zmienia na swój
NOWA_POSTAC = {
    "nazwa": "Nowa postać", "imie": "Alex", "plec": "m", "glos": "baryton", "emocje": 1.0,
    "opis": ("Jesteś życzliwym, ciekawym ludzi rozmówcą. Rozmawiasz swobodnie i naturalnie, uważnie słuchasz, "
             "dopytujesz i mówisz szczerze, co myślisz."),
}


def bez_starych_opisow(rodzaje_: dict) -> dict:
    """Ustawienia rodzajów z dawnym domyślnym opisem zamienionym na obecny (D79)."""
    return {k: {**v, "opis": DOMYSLNE_RODZAJE[k]["opis"]} if v.get("opis") == STARE_OPISY.get(k) else v
            for k, v in (rodzaje_ or {}).items()}


def domyslny(rodzaj: str) -> dict:
    return DOMYSLNE_RODZAJE.get(rodzaj, NOWA_POSTAC)


def dostepny(rodzaj: str, rodzaje: dict) -> bool:
    """Rodzaj wbudowany albo istniejąca własna postać (usunięta - rozmowa wraca do zwykłej)."""
    return rodzaj in RODZAJE or rodzaj in (rodzaje or {})


_O_SOBIE = {"m": "w formie męskiej (np. „zrobiłem”, „byłem zmęczony”)",
            "k": "w formie żeńskiej (np. „zrobiłam”, „byłam zmęczona”)"}
_DO_ROZMOWCY = {
    "m": "w formie męskiej (np. „zrobiłeś”, „jesteś zmęczony”)",
    "k": "w formie żeńskiej (np. „zrobiłaś”, „jesteś zmęczona”)",
    "n": "bez zakładania płci: unikasz form typu „zrobiłeś/zrobiłaś”, mówisz np. „udało ci się”, „jak się czujesz”",
}


def prompt_rodzaju(rodzaj: str, rodzaje: dict, forma: str) -> str:
    """Tekst dla promptu systemowego; `rodzaje` i `forma` (m/k/n) pochodzą z ustawień."""
    r = {**domyslny(rodzaj), **(rodzaje or {}).get(rodzaj, {})}
    return (f"Nazywasz się {r['imie']}. {r['opis'].strip()}\n"
            f"O sobie mówisz {_O_SOBIE[r['plec']]}. Do rozmówcy zwracasz się {_DO_ROZMOWCY[forma]}.\n"
            "Odpowiadasz naturalnie, jak w rozmowie na żywo: zwykle krótko, bez list i nagłówków.\n"
            f"{BEZ_DIDASKALIOW}")


def z_rodzajem(wiadomosci: list[dict], tekst: str) -> list[dict]:
    """Dokleja opis rodzaju do promptu systemowego (albo dodaje prompt, gdy go nie ma)."""
    if wiadomosci and wiadomosci[0]["role"] == "system":
        system = wiadomosci[0]["content"].strip()
        return [{"role": "system", "content": f"{system}\n\n{tekst}" if system else tekst}, *wiadomosci[1:]]
    return [{"role": "system", "content": tekst}, *wiadomosci]
