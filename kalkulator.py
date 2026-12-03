"""Kalkulator dla modelu czatu (plan 6.5a.11, D112): narzędzie `calculate(expression)`.

Małe modele mylą się w rachunkach, a liczby z arkuszy (D95) i stron trafiają do nich jako tekst. Wyrażenie liczy
bezpieczny interpreter drzewa składni Pythona - tylko liczby, działania i lista funkcji poniżej, bez `eval`.
"""
import ast
import math
import operator
import re

MAKS_DLUGOSC = 300        # znaków wyrażenia
MAKS_WYKLADNIK = 1000     # potęgi większe dają liczby, których model i tak nie przeczyta
MAKS_WARTOSC = 1e100

FUNKCJE = {"sqrt": math.sqrt, "abs": abs, "round": round, "min": min, "max": max, "ln": math.log, "log": math.log,
           "log10": math.log10, "log2": math.log2, "exp": math.exp, "sin": math.sin, "cos": math.cos, "tan": math.tan,
           "floor": math.floor, "ceil": math.ceil, "factorial": math.factorial}
STALE = {"pi": math.pi, "e": math.e}
DZIALANIA = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
             ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow}
JEDNOARGUMENTOWE = {ast.UAdd: operator.pos, ast.USub: operator.neg}


class BladRachunku(Exception):
    """Błąd z komunikatem dla modelu (wraca jako wynik narzędzia)."""


def _przygotuj(wyrazenie: str) -> str:
    """Zapis, który modele i ludzie piszą po polsku: ×, ÷, ^, przecinek dziesiętny („12,5”), spacje w tysiącach."""
    w = wyrazenie.strip().replace("×", "*").replace("·", "*").replace("÷", "/").replace("^", "**").replace("−", "-")
    w = re.sub(r"(?<=\d)[  ](?=\d{3}\b)", "", w)  # 12 500 -> 12500
    w = re.sub(r"(\d+(?:[.,]\d+)?)\s*%(?!\s*[\d(])", r"(\1/100)", w)  # 23% -> (23/100); „7 % 3” zostaje resztą
    if not re.search(r"[a-zA-Z]\s*\(", w):  # bez wywołań funkcji przecinek to separator dziesiętny, nie argumentów
        w = re.sub(r"(?<=\d),(?=\d)", ".", w)
    return w


def _licz(wezel):
    if isinstance(wezel, ast.Expression):
        return _licz(wezel.body)
    if isinstance(wezel, ast.Constant) and isinstance(wezel.value, (int, float)) and not isinstance(wezel.value, bool):
        return wezel.value
    if isinstance(wezel, ast.Name) and wezel.id in STALE:
        return STALE[wezel.id]
    if isinstance(wezel, ast.UnaryOp) and type(wezel.op) in JEDNOARGUMENTOWE:
        return JEDNOARGUMENTOWE[type(wezel.op)](_licz(wezel.operand))
    if isinstance(wezel, ast.BinOp) and type(wezel.op) in DZIALANIA:
        lewy, prawy = _licz(wezel.left), _licz(wezel.right)
        if isinstance(wezel.op, ast.Pow) and abs(prawy) > MAKS_WYKLADNIK:
            raise BladRachunku(f"Wykładnik większy niż {MAKS_WYKLADNIK}.")
        wynik = DZIALANIA[type(wezel.op)](lewy, prawy)
        if isinstance(wynik, (int, float)) and abs(wynik) > MAKS_WARTOSC:
            raise BladRachunku("Wynik jest za duży.")
        return wynik
    if (isinstance(wezel, ast.Call) and isinstance(wezel.func, ast.Name) and wezel.func.id in FUNKCJE
            and not wezel.keywords):
        argumenty = [_licz(a) for a in wezel.args]
        if wezel.func.id == "factorial" and (argumenty[0] > 170 or argumenty[0] != int(argumenty[0])):
            raise BladRachunku("Silnia tylko dla liczb całkowitych do 170.")
        return FUNKCJE[wezel.func.id](*argumenty)
    raise BladRachunku("Dozwolone są tylko liczby, działania + - * / // % ** i funkcje: "
                       + ", ".join(FUNKCJE) + ".")


def oblicz(wyrazenie: str) -> str:
    """Wynik jako tekst: liczba całkowita bez części dziesiętnej, inne do 12 cyfr znaczących."""
    if not wyrazenie or len(wyrazenie) > MAKS_DLUGOSC:
        raise BladRachunku(f"Wyrażenie puste albo dłuższe niż {MAKS_DLUGOSC} znaków.")
    try:
        drzewo = ast.parse(_przygotuj(wyrazenie), mode="eval")
    except SyntaxError:
        raise BladRachunku("Niepoprawne wyrażenie. Przykład: (1200 * 0.23) + 50") from None
    try:
        wynik = _licz(drzewo)
    except ZeroDivisionError:
        raise BladRachunku("Dzielenie przez zero.") from None
    except (ValueError, OverflowError, TypeError) as e:
        raise BladRachunku(f"Nie da się policzyć: {e}") from None
    if isinstance(wynik, float) and wynik.is_integer() and abs(wynik) < 1e15:
        wynik = int(wynik)
    return str(wynik) if isinstance(wynik, int) else f"{wynik:.12g}"


def wykonaj(plan: dict) -> tuple[dict, str]:
    """(krok dla interfejsu, wynik dla modelu) - jak narzędzia internetu i plików."""
    wyrazenie = plan["wyrazenie"]
    try:
        wynik = oblicz(wyrazenie)
    except BladRachunku as e:
        return {"opis": f"Liczę: {wyrazenie} – błąd", "ok": False, "rachunek": wyrazenie}, f"Błąd: {e}"
    return {"opis": f"Liczę: {wyrazenie} = {wynik}", "ok": True, "rachunek": wyrazenie}, wynik
