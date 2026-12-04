"""Dane listy zakupów: pozycje, baza produktów, sklepy, kategorie."""
from __future__ import annotations

from collections.abc import Callable
import copy
import time
from typing import Any
import uuid

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.storage import Store

from .const import (
    CATALOG_LIMIT,
    DEFAULT_CATEGORIES,
    DONE_RETENTION_DAYS,
    FALLBACK_CATEGORY,
    STORAGE_KEY,
    STORAGE_VERSION,
)
from .parser import display_name, guess_category, normalize, parse_entry, product_key


class ZakupyError(Exception):
    """Błąd zgłaszany użytkownikowi."""


def _now() -> float:
    return round(time.time(), 3)


def item_text(item: dict[str, Any]) -> str:
    """Tekst pozycji do wyświetlenia: „6x Mleko”."""
    return f"{item['qty']} {item['name']}" if item.get("qty") else item["name"]


class ZakupyData:
    """Magazyn danych z powiadamianiem słuchaczy o zmianach."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, STORAGE_KEY, atomic_writes=True
        )
        self.items: list[dict[str, Any]] = []
        self.catalog: dict[str, dict[str, Any]] = {}
        self.shops: list[dict[str, Any]] = []
        self.categories: list[dict[str, str]] = copy.deepcopy(DEFAULT_CATEGORIES)
        self.catalog_rev = 0
        self.rev = 0
        self._listeners: list[Callable[[bool], None]] = []

    # ------------------------------------------------------------ persistence

    async def async_load(self) -> None:
        data = await self._store.async_load() or {}
        self.items = list(data.get("items", []))
        self.catalog = dict(data.get("catalog", {}))
        self.shops = list(data.get("shops", []))
        cats = data.get("categories")
        if cats:
            self.categories = cats
        cutoff = _now() - DONE_RETENTION_DAYS * 86400
        self.items = [
            i for i in self.items if not (i.get("done") and (i.get("done_at") or 0) < cutoff)
        ]

    async def async_flush(self) -> None:
        """Zapisz natychmiast (przy wyładowaniu/przeładowaniu wpisu)."""
        await self._store.async_save(self._to_save())

    def _to_save(self) -> dict[str, Any]:
        return {
            "items": self.items,
            "catalog": self.catalog,
            "shops": self.shops,
            "categories": self.categories,
        }

    @callback
    def _changed(self, catalog: bool = False) -> None:
        self.rev += 1
        if catalog:
            self.catalog_rev += 1
        self._store.async_delay_save(self._to_save, 1)
        for listener in list(self._listeners):
            listener(catalog)

    @callback
    def async_add_listener(self, listener: Callable[[bool], None]) -> Callable[[], None]:
        self._listeners.append(listener)

        def _remove() -> None:
            if listener in self._listeners:
                self._listeners.remove(listener)

        return _remove

    # --------------------------------------------------------------- helpers

    def _cat_ids(self) -> set[str]:
        return {c["id"] for c in self.categories}

    def _shop_names(self) -> list[str]:
        return [s["name"] for s in self.shops]

    def _check_shop(self, shop: str | None) -> str | None:
        if not shop:
            return None
        for name in self._shop_names():
            if name.casefold() == shop.strip().casefold():
                return name
        raise ZakupyError(f"Nieznany sklep „{shop}”")

    def _check_category(self, category: str) -> str:
        if category not in self._cat_ids():
            raise ZakupyError(f"Nieznana kategoria „{category}”")
        return category

    def get_item(self, item_id: str) -> dict[str, Any]:
        for item in self.items:
            if item["id"] == item_id:
                return item
        raise ZakupyError("Pozycja nie istnieje")

    def _learn(self, name: str) -> tuple[str, str, str]:
        """Znajdź/utwórz produkt w bazie. Zwraca (klucz, nazwa, kategoria)."""
        key = product_key(name)
        if not key:
            raise ZakupyError("Pusta nazwa produktu")
        entry = self.catalog.get(key)
        if entry is None:
            cat = guess_category(name)
            if cat not in self._cat_ids():
                cat = FALLBACK_CATEGORY
            entry = {"name": display_name(name), "category": cat, "count": 0, "last": 0}
            self.catalog[key] = entry
            self._prune_catalog()
        entry["count"] = int(entry.get("count", 0)) + 1
        entry["last"] = _now()
        return key, entry["name"], entry["category"]

    def _prune_catalog(self) -> None:
        if len(self.catalog) <= CATALOG_LIMIT:
            return
        ranked = sorted(self.catalog.items(), key=lambda kv: (kv[1].get("count", 0), kv[1].get("last", 0)))
        for key, _ in ranked[: len(self.catalog) - CATALOG_LIMIT]:
            del self.catalog[key]

    # ------------------------------------------------------------ operations

    @callback
    def add_item(
        self, text: str, shop: str | None = None, user: str | None = None
    ) -> tuple[dict[str, Any], bool]:
        """Dodaj pozycję. Zwraca (pozycja, czy_nowa)."""
        qty, name = parse_entry(text)
        if not normalize(name):
            raise ZakupyError("Pusta nazwa produktu")
        shop = self._check_shop(shop)
        key, canon, category = self._learn(name)
        for item in self.items:
            if item["key"] == key and not item["done"] and item.get("shop") == shop:
                if qty and item.get("qty") != qty:
                    item["qty"] = qty
                    self._changed(catalog=True)
                else:
                    self._changed(catalog=True)
                return item, False
        item = {
            "id": uuid.uuid4().hex[:12],
            "key": key,
            "name": canon,
            "qty": qty,
            "category": category,
            "shop": shop,
            "done": False,
            "added_by": user,
            "added_at": _now(),
            "done_at": None,
        }
        self.items.append(item)
        self._changed(catalog=True)
        return item, True

    @callback
    def update_item(
        self,
        item_id: str,
        *,
        done: bool | None = None,
        text: str | None = None,
        category: str | None = None,
        shop: str | None | bool = False,
    ) -> dict[str, Any]:
        """Zmień pozycję. shop=False → bez zmian, None/"" → bez sklepu."""
        item = self.get_item(item_id)
        catalog_changed = False
        if text is not None and text.strip() and text.strip() != item_text(item):
            qty, name = parse_entry(text)
            if not normalize(name):
                raise ZakupyError("Pusta nazwa produktu")
            item["qty"] = qty
            new_key = product_key(name)
            if new_key != item["key"]:
                key, canon, cat = self._learn(name)
                item.update(key=key, name=canon, category=cat)
            else:
                # ta sama pozycja, inna pisownia — aktualizuj nazwę w bazie
                canon = display_name(name)
                item["name"] = canon
                if new_key in self.catalog:
                    self.catalog[new_key]["name"] = canon
            catalog_changed = True
        if category is not None and category != item["category"]:
            item["category"] = self._check_category(category)
            if item["key"] in self.catalog:
                self.catalog[item["key"]]["category"] = category  # nauka
            catalog_changed = True
        if shop is not False:
            item["shop"] = self._check_shop(shop or None)
        if done is not None and bool(done) != item["done"]:
            item["done"] = bool(done)
            item["done_at"] = _now() if done else None
        self._changed(catalog=catalog_changed)
        return item

    @callback
    def delete_items(self, item_ids: list[str]) -> None:
        ids = set(item_ids)
        self.items = [i for i in self.items if i["id"] not in ids]
        self._changed()

    @callback
    def clear_done(self) -> int:
        before = len(self.items)
        self.items = [i for i in self.items if not i["done"]]
        removed = before - len(self.items)
        self._changed()
        return removed

    @callback
    def move_item(self, item_id: str, previous_id: str | None) -> None:
        item = self.get_item(item_id)
        self.items.remove(item)
        if previous_id is None:
            self.items.insert(0, item)
        else:
            prev = self.get_item(previous_id)
            self.items.insert(self.items.index(prev) + 1, item)
        self._changed()

    # ------------------------------------------------------------- catalog

    @callback
    def update_catalog(
        self, key: str, *, name: str | None = None, category: str | None = None
    ) -> None:
        entry = self.catalog.get(key)
        if entry is None:
            raise ZakupyError("Produkt nie istnieje w bazie")
        if category is not None:
            entry["category"] = self._check_category(category)
        if name is not None and name.strip():
            if product_key(name) != key:
                raise ZakupyError("Nowa nazwa musi oznaczać ten sam produkt (te same słowa)")
            entry["name"] = display_name(name)
        for item in self.items:
            if item["key"] == key and not item["done"]:
                item["name"] = entry["name"]
                item["category"] = entry["category"]
        self._changed(catalog=True)

    @callback
    def delete_catalog(self, key: str) -> None:
        self.catalog.pop(key, None)
        self._changed(catalog=True)

    # ---------------------------------------------------------- shops/cats

    @callback
    def set_shops(self, shops: list[dict[str, Any]]) -> None:
        clean: list[dict[str, Any]] = []
        seen: set[str] = set()
        for s in shops:
            name = " ".join(str(s.get("name", "")).split())
            if not name or name.casefold() in seen:
                continue
            seen.add(name.casefold())
            clean.append({"name": name, "zone": s.get("zone") or None})
        renamed = {o["name"] for o in self.shops} - {c["name"] for c in clean}
        for item in self.items:
            if item.get("shop") in renamed:
                item["shop"] = None
        self.shops = clean
        self._changed()

    @callback
    def set_categories(self, categories: list[dict[str, str]]) -> None:
        clean = []
        seen: set[str] = set()
        for c in categories:
            cid = str(c.get("id", "")).strip()
            if not cid or cid in seen:
                continue
            seen.add(cid)
            clean.append(
                {"id": cid, "name": str(c.get("name") or cid), "icon": str(c.get("icon") or "🛒")}
            )
        if FALLBACK_CATEGORY not in seen:
            clean.append(next(c for c in DEFAULT_CATEGORIES if c["id"] == FALLBACK_CATEGORY))
        ids = {c["id"] for c in clean}
        for item in self.items:
            if item["category"] not in ids:
                item["category"] = FALLBACK_CATEGORY
        for entry in self.catalog.values():
            if entry["category"] not in ids:
                entry["category"] = FALLBACK_CATEGORY
        self.categories = clean
        self._changed(catalog=True)

    # -------------------------------------------------------------- queries

    def resolve_shop(self, shop: str | None = None, zone: str | None = None) -> str | None:
        """Znajdź sklep po nazwie albo po strefie (nazwa lub entity_id strefy)."""
        if shop:
            for name in self._shop_names():
                if name.casefold() == shop.strip().casefold():
                    return name
            return None
        if zone:
            z = zone.strip().casefold()
            for s in self.shops:
                zid = (s.get("zone") or "").casefold()
                if zid and zid == z:
                    return s["name"]
                if zid:
                    st = self.hass.states.get(s["zone"])
                    if st and st.name.casefold() == z:
                        return s["name"]
                if s["name"].casefold() == z:
                    return s["name"]
        return None

    def pending_for(self, shop: str | None) -> list[dict[str, Any]]:
        """Niekupione pozycje dla sklepu (przypisane do niego + bez sklepu)."""
        return [
            i for i in self.items
            if not i["done"] and (shop is None or i.get("shop") in (None, shop))
        ]

    def summary_text(self, items: list[dict[str, Any]]) -> str:
        order = {c["id"]: n for n, c in enumerate(self.categories)}
        icons = {c["id"]: c["icon"] for c in self.categories}
        groups: dict[str, list[str]] = {}
        for i in sorted(items, key=lambda i: order.get(i["category"], 999)):
            groups.setdefault(i["category"], []).append(item_text(i))
        return "\n".join(f"{icons.get(c, '•')} {', '.join(names)}" for c, names in groups.items())

    def snapshot(self, with_catalog: bool) -> dict[str, Any]:
        data: dict[str, Any] = {
            "rev": self.rev,
            "items": self.items,
            "shops": self.shops,
            "categories": self.categories,
            "catalog_rev": self.catalog_rev,
        }
        if with_catalog:
            data["catalog"] = [
                {"key": k, "name": v["name"], "category": v["category"],
                 "count": v.get("count", 0), "last": v.get("last", 0)}
                for k, v in self.catalog.items()
            ]
        return data
