"""Stałe integracji Zakupy."""
DOMAIN = "zakupy"
VERSION = "1.0.1"

APP_URL = "/zakupy"
STORAGE_KEY = "zakupy.data"
STORAGE_VERSION = 1

# Kupione pozycje starsze niż tyle dni są usuwane automatycznie
DONE_RETENTION_DAYS = 7
# Maksymalna liczba produktów w bazie podpowiedzi
CATALOG_LIMIT = 3000

# Domyślne kategorie (kolejność = kolejność na liście, jak alejki w sklepie)
DEFAULT_CATEGORIES: list[dict[str, str]] = [
    {"id": "warzywa", "name": "Warzywa i owoce", "icon": "🥦"},
    {"id": "pieczywo", "name": "Pieczywo", "icon": "🥖"},
    {"id": "nabial", "name": "Nabiał i jaja", "icon": "🧀"},
    {"id": "mieso", "name": "Mięso i wędliny", "icon": "🥩"},
    {"id": "ryby", "name": "Ryby", "icon": "🐟"},
    {"id": "mrozonki", "name": "Mrożonki", "icon": "🧊"},
    {"id": "suche", "name": "Makarony, kasze, mąka", "icon": "🍝"},
    {"id": "przyprawy", "name": "Przyprawy, sosy, oleje", "icon": "🧂"},
    {"id": "konserwy", "name": "Konserwy i słoiki", "icon": "🥫"},
    {"id": "slodycze", "name": "Słodycze i przekąski", "icon": "🍫"},
    {"id": "kawa", "name": "Kawa i herbata", "icon": "☕"},
    {"id": "napoje", "name": "Napoje", "icon": "🧃"},
    {"id": "alkohol", "name": "Alkohol", "icon": "🍺"},
    {"id": "chemia", "name": "Chemia i dom", "icon": "🧽"},
    {"id": "kosmetyki", "name": "Kosmetyki i higiena", "icon": "🧴"},
    {"id": "zwierzeta", "name": "Zwierzęta", "icon": "🐾"},
    {"id": "inne", "name": "Inne", "icon": "🛒"},
]
FALLBACK_CATEGORY = "inne"
