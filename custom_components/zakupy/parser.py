"""Parsowanie wpisów: ilość, normalizacja nazwy, zgadywanie kategorii.

Czysty Python (bez zależności od HA) — łatwy do testowania.
"""
from __future__ import annotations

import re
import unicodedata

from .const import FALLBACK_CATEGORY

_NUM = r"\d+(?:[.,]\d+)?"
_UNITS = (
    r"szt|sztuk[ai]?|g|gr|dag|dkg|kg|ml|l|litr(?:y|ów)?|op|opak|opakowani[ea]|"
    r"pacz(?:ka|ki|ek)?|but(?:elka|elki|elek)?|zgrz(?:ewka|ewki)?|pęcz(?:ek|ki)?|"
    r"puszk[ai]|puszek|słoik(?:i|ów)?|kostk[ai]|kostek|rolk[ai]|rolek"
)
_RE_PREFIX_X = re.compile(rf"^({_NUM})\s*[x×*]\s*(.+)$", re.I)
_RE_PREFIX_UNIT = re.compile(rf"^({_NUM})\s*({_UNITS})\.?\s+(.+)$", re.I)
_RE_PREFIX_BARE = re.compile(rf"^({_NUM})\s+(.+)$")
_RE_SUFFIX_X = re.compile(rf"^(.+?)\s+(?:[x×*]\s*({_NUM})|({_NUM})\s*[x×*])$", re.I)


def normalize(text: str) -> str:
    """Małe litery, bez polskich znaków i interpunkcji."""
    t = text.lower().replace("ł", "l")
    t = unicodedata.normalize("NFKD", t)
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r"[^a-z0-9]+", " ", t)
    return " ".join(t.split())


def product_key(name: str) -> str:
    """Klucz produktu niezależny od wielkości liter, ogonków i kolejności słów.

    „Ser żółty”, „żółty ser” i „ser zolty” → „ser zolty”.
    """
    return " ".join(sorted(normalize(name).split()))


def parse_entry(text: str) -> tuple[str | None, str]:
    """Rozdziel ilość od nazwy: „6x mleko” → („6x”, „mleko”)."""
    t = " ".join(text.strip().split())
    if not t:
        return None, ""
    m = _RE_PREFIX_X.match(t)
    if m:
        return f"{m.group(1)}x", m.group(2).strip()
    m = _RE_PREFIX_UNIT.match(t)
    if m:
        unit = m.group(2).lower()
        sep = "" if len(unit) <= 3 else " "
        return f"{m.group(1)}{sep}{unit}", m.group(3).strip()
    m = _RE_PREFIX_BARE.match(t)
    if m:
        return f"{m.group(1)}x", m.group(2).strip()
    m = _RE_SUFFIX_X.match(t)
    if m:
        return f"{m.group(2) or m.group(3)}x", m.group(1).strip()
    return None, t


def display_name(name: str) -> str:
    """Pierwsza litera wielka, reszta bez zmian."""
    name = " ".join(name.split())
    return name[:1].upper() + name[1:] if name else name


# ---------------------------------------------------------------------------
# Słownik startowy kategorii. Rdzenie po normalizacji (bez ogonków).
#   "abc"    — słowo zaczyna się od "abc"
#   "=abc"   — dokładnie słowo "abc"
#   "ab cd"  — fraza (od początku słowa)
# Wygrywa najdłuższe dopasowanie. Kategorię poprawioną ręcznie zapamiętuje
# baza produktów — słownik służy tylko przy pierwszym wpisaniu produktu.
# ---------------------------------------------------------------------------
_SEED: dict[str, list[str]] = {
    "warzywa": [
        "jablk", "jablek", "banan", "grusz", "sliwk", "cytryn", "limonk",
        "pomarancz", "mandaryn", "grejpfrut", "winogron", "truskaw", "malin",
        "borowk", "jagod", "arbuz", "melon", "kiwi", "ananas", "awokado",
        "mango", "brzoskwin", "nektaryn", "pomidor", "ogor",  "papryk", "salat",
        "rukol", "szpinak", "kapust", "marchew", "marchw", "ziemniak", "pietrusz",
        "seler", "=por", "pora", "cebul", "czosn", "brokul", "kalafior", "cukini",
        "baklazan", "rzodkiew", "burak", "buracz", "koper", "szczypior", "natk",
        "pieczark", "grzyb", "imbir", "dyni", "owoc", "warzyw", "bazyli",
        "kielki", "roszponk", "jarmuz", "szparag", "fasolka szparag",
    ],
    "pieczywo": [
        "chleb", "bulk", "bulecz", "bagiet", "rogal", "kajzer", "grahamk",
        "tortill", "chalk", "drozdzowk", "pieczyw", "tostow", "croissant",
        "precel", "wrap", "=paczki", "=paczek", "bulka tarta",
    ],
    "nabial": [
        "mlek", "mleczn", "=ser", "=sera", "serek", "serki", "twarog", "jogurt",
        "kefir", "maslank", "smietan", "masl", "jaj", "mozzarell", "parmezan",
        "feta", "gouda", "edam", "mascarpone", "ricott", "skyr", "margaryn",
        "halloumi", "camembert", "brie", "gorgonzol",
    ],
    "mieso": [
        "mies", "kurcz", "piers", "udk", "udziec", "skrzydel", "wolow", "wieprz",
        "schab", "karkow", "boczek", "boczk", "szynk", "kielbas", "parow",
        "salami", "kabanos", "poledwic", "mielon", "kotlet", "filet", "indyk",
        "kaczk", "watrob", "pasztet", "salceson", "mortadel", "chorizo",
        "golonk", "zeberk", "kaszank", "drob", "burger", "baleron", "metk",
    ],
    "ryby": [
        "ryb", "losos", "tunczyk", "dorsz", "sledz", "sledzi", "makrel",
        "pstrag", "krewet", "mintaj", "morszczuk", "sardyn", "owoce morza",
        "paluszki rybne", "szprot",
    ],
    "mrozonki": [
        "mrozon", "=lody", "=lodow", "frytk", "pizz", "nugget", "pierog",
        "kopytk", "uszka", "knedl",
    ],
    "suche": [
        "makaron", "spaghetti", "penne", "fusill", "tagliatell", "lasagne",
        "=ryz", "=ryzu", "kasz", "=maka", "=maki", "platki", "musli", "granol",
        "owsian", "kuskus", "bulgur", "quinoa", "cukier", "cukru", "soczewic",
        "ciecierzyc", "fasol", "groch", "drozdz", "proszek do pieczenia",
        "budyn", "kisiel", "galaretk", "=soda", "skrobi", "zelatyn",
    ],
    "przyprawy": [
        "=sol", "=soli", "pieprz", "przypraw", "olej", "oliw", "ocet", "octu",
        "ketchup", "majonez", "musztard", "=sos", "=sosu", "sosy", "chrzan",
        "vegeta", "bulion", "rosol", "curry", "oregano", "cynamon", "wanili",
        "kmin", "majeran", "ziele angiel", "lisc laur", "sojow", "pesto",
        "papryka slodka", "papryka ostra", "papryka wedzona", "tabasco",
    ],
    "konserwy": [
        "konserw", "przecier", "koncentrat", "passat", "puszk", "kukurydz",
        "groszek", "kiszon", "ogorki kiszon", "ogorek kiszon", "sloik", "oliwk", "kapar", "fasolka po bretonsku",
        "pomidory krojone", "ananas w puszce",
    ],
    "slodycze": [
        "czekolad", "cukierk", "baton", "ciast", "herbatnik", "wafl", "chips",
        "chrupk", "paluszk", "orzesz", "orzech", "migdal", "rodzynk", "zelk",
        "lizak", "guma do zucia", "drazet", "=miod", "=miodu", "dzem", "powidl",
        "nutell", "maslo orzech", "krem czekolad", "popcorn", "krakers", "biszkopt", "sezamk",
        "pralin", "delicj", "markiz", "pierniki", "piernik", "krowk",
    ],
    "kawa": [
        "kaw", "herbat", "kakao", "espresso", "kapsulk", "cappuccino", "yerba",
        "napar", "cykori",
    ],
    "napoje": [
        "=woda", "=wody", "=wode", "sok", "napoj", "cola", "pepsi", "sprite",
        "fanta", "oranzad", "lemoniad", "nektar", "izoton", "energetyk", "tonic",
        "kompot", "mineraln", "syrop", "woda gazowana", "woda niegazowana",
        "red bull", "tymbark", "kubus",
    ],
    "alkohol": [
        "piw", "=wino", "=wina", "=win", "wodk", "whisk", "=rum", "=gin",
        "likier", "prosecco", "szampan", "cydr", "nalewk", "brandy", "koniak",
        "tequil", "aperol", "martini", "radler",
    ],
    "chemia": [
        "papier", "recznik", "do prania", "do naczyn", "do zmywarki", "do wc",
        "do szyb", "do podlog", "zmywak", "gabk", "worki", "worek", "folia",
        "folii", "sciereczk", "scierk", "domestos", "ludwik", "persil", "vizir",
        "perwoll", "lenor", "odplamiacz", "odkamieniacz", "=kret", "zarowk",
        "bateri", "swieczk", "zapalk", "nablyszczacz", "serwetk", "rekawicz",
        "plyn do", "sol do zmywarki", "tabletki do zmywarki", "proszek do prania", "kapsulki do prania", "kostka do wc",
        "odswiezacz", "srodek czysz", "mop", "miotl",
    ],
    "kosmetyki": [
        "szampon", "odzywk", "mydl", "=zel", "zel pod prysznic", "pasta do zeb",
        "szczoteczk", "dezodorant", "antyperspirant", "=krem", "balsam",
        "golark", "maszynk", "pianka do golenia", "podpask", "tampon", "wkladk",
        "pielusz", "pieluch", "chusteczk", "patyczk", "wacik", "nic dentyst", "nici dentyst",
        "perfum", "plaster", "plyn do plukania", "zel do mycia", "chusteczki nawilz",
    ],
    "zwierzeta": [
        "karm", "dla psa", "dla kota", "zwirek", "zwirku", "piasek dla",
        "przysmak dla", "gryzak", "kosc dla",
    ],
}

_RULES: list[tuple[str, str, str]] = []  # (kind, pattern, category)
for _cat, _stems in _SEED.items():
    for _s in _stems:
        if _s.startswith("="):
            _RULES.append(("word", _s[1:], _cat))
        elif " " in _s:
            _RULES.append(("phrase", _s, _cat))
        else:
            _RULES.append(("stem", _s, _cat))


def guess_category(name: str) -> str:
    """Zgadnij kategorię z nazwy produktu.

    Wygrywa najdłuższe dopasowanie, z premią za pierwsze słowo — w polskich
    nazwach rzeczownik stoi zwykle na początku („dżem truskawkowy” → słodycze,
    nie owoce).
    """
    norm = normalize(name)
    if not norm:
        return FALLBACK_CATEGORY
    words = norm.split()
    first = words[0]
    padded = f" {norm}"
    best = 0
    best_cat = FALLBACK_CATEGORY
    for kind, pat, cat in _RULES:
        if kind == "word":
            score = len(pat) + 10 if pat == first else (len(pat) if pat in words else 0)
        elif kind == "phrase":
            score = len(pat) + 10 if norm.startswith(pat) else (len(pat) if f" {pat}" in padded else 0)
        else:
            score = len(pat) + 10 if first.startswith(pat) else (
                len(pat) if any(w.startswith(pat) for w in words) else 0)
        if score > best:
            best = score
            best_cat = cat
    return best_cat
