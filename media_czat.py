"""Obraz i muzyka w rozmowie (etap M5, D92): narzędzia create_image i create_music dla modelu czatu.

Decyzje użytkownika: przed utworzeniem karta zgody z opisem do poprawienia (model, szacowany czas); wynik pojawia się
w odpowiedzi od razu, a model czatu wraca na kartę w tle (nie komentuje wyniku); tworzy model ostatnio użyty w Studio.
Samo tworzenie (zwolnienie karty, serwer grafiki/muzyki, zapis w galerii) wstrzykuje app.py - tu tylko logika rozmowy.
"""
OPISY = {
    "create_image": "- create_image(prompt) - tworzy obraz z opisu. prompt po angielsku, zgodny z prośbą użytkownika: "
                    "co przedstawia, gdzie, styl, światło. Użyj, gdy użytkownik prosi o obraz, rysunek, zdjęcie albo ilustrację.",
    "create_music": "- create_music(style, lyrics, duration) - tworzy utwór muzyczny. style: gatunek, instrumenty, nastrój, "
                    "rodzaj wokalu; lyrics: tekst piosenki w języku użytkownika z częściami [Verse] i [Chorus] albo pusty "
                    "dla utworu instrumentalnego; duration: długość w sekundach (10-120, zwykle 30). Użyj, gdy użytkownik "
                    "prosi o muzykę, piosenkę albo melodię.",
}
ZASADY = ("Obraz albo utwór użytkownik zobaczy od razu po utworzeniu - przed wywołaniem napisz jedno krótkie zdanie, "
          "co tworzysz, a po wywołaniu niczego już nie dopisuj.")
DLUGOSCI = (10, 20, 30, 60, 120)


def _liczba(v, domyslna: int) -> int:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return domyslna


class MediaRozmowy:
    """`obraz`: {"repo", "nazwa", "rozmiar", "czas_s"} albo None; `muzyka`: {"id", "nazwa", "wokal", "gdzie", "czas_30s"}
    albo None. `tworz_obraz(prompt, stop)` i `tworz_muzyke(styl, tekst, dlugosc, stop)`: generatory zdarzeń
    ("media_postep", dane), które zwracają wynik {"rodzaj", "id", ...} albo rzucają wyjątek z komunikatem."""

    def __init__(self, obraz: dict | None, muzyka: dict | None, tworz_obraz, tworz_muzyke):
        self.obraz, self.muzyka = obraz, muzyka
        self.tworz_obraz, self.tworz_muzyke = tworz_obraz, tworz_muzyke
        self.narzedzia = tuple(n for n, v in (("create_image", obraz), ("create_music", muzyka)) if v)
        rodzaje = [r for r, v in (("obrazy", obraz), ("utwory muzyczne", muzyka)) if v]
        self.dostep = f"Możesz tworzyć {' i '.join(rodzaje)}."
        self.opis_narzedzi = "\n".join(OPISY[n] for n in self.narzedzia)
        self.zasady = ZASADY
        # przykład z „...” - konkretny opis model przepisywał do wywołania (pomiar z Bielikiem 7B)
        self.przyklad = ('{"name": "create_image", "arguments": {"prompt": "..."}}' if obraz
                         else '{"name": "create_music", "arguments": {"style": "...", "lyrics": "", "duration": 30}}')

    def plan(self, nazwa: str, w: dict) -> dict:
        if nazwa == "create_image":
            prompt = str(w.get("prompt") or w.get("content") or w.get("query") or "").strip()[:2000]
            if not prompt:
                return {"opis": "Nieudane wywołanie narzędzia", "blad": "Brak opisu obrazu w polu prompt."}
            return {"narzedzie": nazwa, "media": "obraz", "zgoda": True, "opis": "Tworzę obraz", "prompt": prompt,
                    "karta": {"typ": "obraz", "opis": prompt, "model": self.obraz["nazwa"],
                              "szczegoly": self.obraz.get("rozmiar"), "czas_s": self.obraz.get("czas_s")}}
        styl = str(w.get("style") or w.get("prompt") or w.get("content") or "").strip()[:2000]
        if not styl:
            return {"opis": "Nieudane wywołanie narzędzia", "blad": "Brak opisu utworu w polu style."}
        tekst = str(w.get("lyrics") or "").strip()[:4000] if self.muzyka.get("wokal") else ""
        dlugosc = min(DLUGOSCI, key=lambda d: abs(d - _liczba(w.get("duration"), 30)))
        return {"narzedzie": nazwa, "media": "muzyka", "zgoda": True, "opis": "Tworzę utwór", "styl": styl, "tekst": tekst,
                "dlugosc": dlugosc,
                "karta": {"typ": "muzyka", "opis": styl, "tekst": tekst, "dlugosc": dlugosc, "dlugosci": list(DLUGOSCI),
                          "wokal": bool(self.muzyka.get("wokal")), "model": self.muzyka["nazwa"], "gdzie": self.muzyka.get("gdzie"),
                          "czas_30s": self.muzyka.get("czas_30s")}}

    def wykonaj(self, plan: dict, stop):
        """Generator zdarzeń; zwraca (krok, wynik albo None, tekst dla modelu przy błędzie)."""
        e = plan.get("edycja") or {}
        try:
            if plan["media"] == "obraz":
                prompt = str(e.get("opis") or plan["prompt"]).strip()[:2000] or plan["prompt"]
                wynik = yield from self.tworz_obraz(prompt, stop)
            else:
                styl = str(e.get("opis") or plan["styl"]).strip()[:2000] or plan["styl"]
                tekst = str(e.get("tekst", plan["tekst"]) if self.muzyka.get("wokal") else "").strip()[:4000]
                dlugosc = _liczba(e.get("dlugosc"), plan["dlugosc"])
                dlugosc = dlugosc if dlugosc in DLUGOSCI else plan["dlugosc"]
                wynik = yield from self.tworz_muzyke(styl, tekst, dlugosc, stop)
        except Exception as blad:  # noqa: BLE001 - komunikat wraca do modelu i do kroku w odpowiedzi
            return {"opis": plan["opis"], "ok": False, "powod": str(blad)}, None, \
                f"Nie udało się: {blad}. Powiedz to użytkownikowi krótko, bez ponawiania."
        if wynik is None:  # zatrzymane przez użytkownika
            return {"opis": plan["opis"], "ok": False, "powod": "przerwano"}, None, "Przerwano."
        return {"opis": plan["opis"], "ok": True}, wynik, ""
