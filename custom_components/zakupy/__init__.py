"""Zakupy — wspólna lista zakupów jako PWA, dane w Home Assistant.

* aplikacja (PWA):  https://<twój-ha>/zakupy/
* encja:           todo.zakupy (Assist, widok list HA, automatyzacje)
* serwisy:         zakupy.add_item, zakupy.get_items
"""
from __future__ import annotations

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN
from .http import async_register_views
from .store import ZakupyData, ZakupyError, item_text
from .websocket import async_register_websocket

PLATFORMS = [Platform.TODO]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type ZakupyConfigEntry = ConfigEntry[ZakupyData]


def get_data(hass: HomeAssistant) -> ZakupyData:
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        raise ZakupyError("Integracja Zakupy nie jest załadowana")
    return entries[0].runtime_data


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    async_register_websocket(hass)
    await async_register_views(hass)
    _register_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ZakupyConfigEntry) -> bool:
    data = ZakupyData(hass)
    await data.async_load()
    entry.runtime_data = data
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ZakupyConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.async_flush()
    return unloaded


def _register_services(hass: HomeAssistant) -> None:
    async def _add_item(call: ServiceCall) -> ServiceResponse:
        try:
            data = get_data(hass)
            user = None
            if call.context.user_id:
                u = await hass.auth.async_get_user(call.context.user_id)
                user = u.name if u else None
            item, created = data.add_item(call.data["text"], call.data.get("shop"), user)
        except ZakupyError as err:
            raise ServiceValidationError(str(err)) from err
        return {"id": item["id"], "text": item_text(item), "created": created}

    async def _get_items(call: ServiceCall) -> ServiceResponse:
        try:
            data = get_data(hass)
        except ZakupyError as err:
            raise ServiceValidationError(str(err)) from err
        shop_arg = call.data.get("shop")
        zone_arg = call.data.get("zone")
        if shop_arg or zone_arg:
            shop = data.resolve_shop(shop_arg, zone_arg)
            if shop is None:
                return {"is_shop": False, "shop": None, "count": 0, "items": [], "text": ""}
        else:
            shop = None
        items = data.pending_for(shop)
        return {
            "is_shop": shop is not None,
            "shop": shop,
            "count": len(items),
            "items": [
                {"text": item_text(i), "category": i["category"], "shop": i.get("shop")}
                for i in items
            ],
            "text": data.summary_text(items),
        }

    hass.services.async_register(
        DOMAIN,
        "add_item",
        _add_item,
        schema=vol.Schema(
            {vol.Required("text"): cv.string, vol.Optional("shop"): cv.string}
        ),
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        "get_items",
        _get_items,
        schema=vol.Schema(
            {vol.Optional("shop"): cv.string, vol.Optional("zone"): cv.string}
        ),
        supports_response=SupportsResponse.ONLY,
    )
