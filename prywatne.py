"""Wykrywanie danych prywatnych w żądaniach, które model chce wysłać do internetu (D43).

Heurystyka - nie gwarancja: wzorce z sumami kontrolnymi (PESEL, karta, IBAN/NRB) ograniczają fałszywe
alarmy, a wykryte fragmenty tylko zatrzymują żądanie do decyzji użytkownika. Nic nie jest wycinane.
"""
import getpass
import os
import re

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.[A-Za-z]{2,}")
# telefon tylko z prefiksem kraju albo w grupach z separatorami - goły ciąg 9 cyfr to częściej identyfikator w adresie
_TELEFON = re.compile(r"(?<![\w+])(?:(?:\+|00)48[\s-]?\d{3}[\s-]?\d{3}[\s-]?\d{3}|\d{3}[\s-]\d{3}[\s-]\d{3}"
                      r"|\+(?!48)\d{1,3}[\s-]?\d{2,4}(?:[\s-]?\d{2,4}){2,3})(?![\w])")
_PESEL = re.compile(r"(?<!\d)\d{11}(?!\d)")
_KARTA = re.compile(r"(?<![\d-])\d(?:[ -]?\d){12,18}(?![\d-])")
_IBAN = re.compile(r"(?<![A-Z0-9])[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){2,7}(?:[ ]?[A-Z0-9]{1,4})?(?![A-Z0-9])")
_NRB = re.compile(r"(?<!\d)\d{2}(?:[ ]?\d{4}){6}(?!\d)")
_SEKRETY = [
    ("token Hugging Face", re.compile(r"\bhf_[A-Za-z0-9]{30,}")),
    ("klucz API", re.compile(r"\b(?:sk-(?:proj-|ant-)?[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_\w{30,}"
                             r"|AKIA[0-9A-Z]{16}|xox[abposr]-[A-Za-z0-9-]{10,}|AIza[0-9A-Za-z_-]{35})")),
    ("token JWT", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}")),
    ("token Bearer", re.compile(r"Bearer\s+[A-Za-z0-9._~+/=-]{16,}")),
    ("klucz prywatny", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("hasło", re.compile(r"(?i)\b(?:password|passwd|pwd|hasło|haslo|pass)\b\s*[\"']?\s*[:=]\s*[\"']?[^\s\"'&,;}]{3,}")),
]


def _pesel_ok(s: str) -> bool:
    wagi = (1, 3, 7, 9, 1, 3, 7, 9, 1, 3)
    if (10 - sum(int(c) * w for c, w in zip(s, wagi)) % 10) % 10 != int(s[10]):
        return False
    miesiac, dzien = int(s[2:4]) % 20, int(s[4:6])
    return 1 <= miesiac <= 12 and 1 <= dzien <= 31


def _luhn_ok(cyfry: str) -> bool:
    suma = 0
    for i, c in enumerate(reversed(cyfry)):
        d = int(c) * (2 if i % 2 else 1)
        suma += d - 9 if d > 9 else d
    return suma % 10 == 0 and len(set(cyfry)) > 1  # bez 0000…


def _iban_ok(s: str) -> bool:
    s = s.replace(" ", "")
    przestawiony = s[4:] + s[:4]
    return int("".join(str(int(c, 36)) for c in przestawiony)) % 97 == 1


def _uzytkownik() -> list[tuple[str, re.Pattern]]:
    """Nazwa użytkownika i komputera Windows (słowo, nie fragment) oraz ścieżki profilu."""
    wynik = [("ścieżka profilu użytkownika", re.compile(r"(?i)[A-Z]:[\\/]+Users[\\/]+[^\\/\s\"'?&]+|/(?:home|Users)/[^/\s\"'?&]+"))]
    nazwy = {("nazwa użytkownika Windows", n) for n in (os.environ.get("USERNAME"), _login())}
    nazwy.add(("nazwa komputera", os.environ.get("COMPUTERNAME")))
    for rodzaj, nazwa in nazwy:
        if nazwa and len(nazwa) >= 3:
            wynik.append((rodzaj, re.compile(rf"(?i)(?<![\w]){re.escape(nazwa)}(?![\w])")))
    return wynik


def _login() -> str | None:
    try:
        return getpass.getuser()
    except Exception:  # noqa: BLE001 - brak nazwy użytkownika w środowisku
        return None


_WZORCE_UZYTKOWNIKA = _uzytkownik()


def wykryj(tekst: str, sekrety: list[str] | tuple = ()) -> list[dict]:
    """Lista {"rodzaj", "fragment"} - dane wyglądające na prywatne. sekrety: dokładne wartości (np. token HF)."""
    if not tekst:
        return []
    znalezione: list[tuple[str, str]] = []
    for s in sekrety:
        if s and len(s) >= 6 and s in tekst:
            znalezione.append(("zapisany token aplikacji", s))
    znalezione += [("adres e-mail", m.group()) for m in _EMAIL.finditer(tekst)]
    znalezione += [("numer telefonu", m.group()) for m in _TELEFON.finditer(tekst)]
    znalezione += [("PESEL", m.group()) for m in _PESEL.finditer(tekst) if _pesel_ok(m.group())]
    for m in _KARTA.finditer(tekst):
        cyfry = re.sub(r"\D", "", m.group())
        if 13 <= len(cyfry) <= 19 and _luhn_ok(cyfry):
            znalezione.append(("numer karty płatniczej", m.group()))
    znalezione += [("numer konta (IBAN)", m.group()) for m in _IBAN.finditer(tekst) if _iban_ok(m.group())]
    znalezione += [("numer konta (NRB)", m.group()) for m in _NRB.finditer(tekst) if _iban_ok("PL" + m.group().replace(" ", ""))]
    for rodzaj, wzorzec in (*_SEKRETY, *_WZORCE_UZYTKOWNIKA):
        znalezione += [(rodzaj, m.group()) for m in wzorzec.finditer(tekst)]
    wynik, widziane = [], set()
    for rodzaj, fragment in znalezione:
        if fragment not in widziane:
            widziane.add(fragment)
            wynik.append({"rodzaj": rodzaj, "fragment": fragment})
    return wynik
