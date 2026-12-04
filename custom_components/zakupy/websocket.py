"""WebSocket API dla aplikacji PWA."""
from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback

from .const import DOMAIN
from .store import ZakupyData, ZakupyError


def _data(hass: HomeAssistant) -> ZakupyData:
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        raise ZakupyError("Integracja Zakupy nie jest załadowana")
    return entries[0].runtime_data


def _guard(func):
    """Zamień ZakupyError na błąd WS."""

    @callback
    def wrapper(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
        try:
            func(hass, connection, msg, _data(hass))
        except ZakupyError as err:
            connection.send_error(msg["id"], "zakupy_error", str(err))

    return wrapper


@websocket_api.websocket_command(
    {vol.Required("type"): "zakupy/subscribe", vol.Optional("catalog_rev"): int}
)
@callback
@_guard
def ws_subscribe(hass, connection, msg, data: ZakupyData) -> None:
    sent_rev = {"catalog": msg.get("catalog_rev", -1)}

    @callback
    def _send(_catalog_changed: bool = False) -> None:
        with_catalog = sent_rev["catalog"] != data.catalog_rev
        sent_rev["catalog"] = data.catalog_rev
        connection.send_message(
            websocket_api.event_message(msg["id"], data.snapshot(with_catalog))
        )

    connection.subscriptions[msg["id"]] = data.async_add_listener(_send)
    connection.send_result(msg["id"])
    _send()


@websocket_api.websocket_command(
    {
        vol.Required("type"): "zakupy/item/add",
        vol.Required("text"): str,
        vol.Optional("shop"): vol.Any(str, None),
    }
)
@callback
@_guard
def ws_add(hass, connection, msg, data: ZakupyData) -> None:
    item, created = data.add_item(msg["text"], msg.get("shop"), connection.user.name)
    connection.send_result(msg["id"], {"item": item, "created": created})


@websocket_api.websocket_command(
    {
        vol.Required("type"): "zakupy/item/update",
        vol.Required("item_id"): str,
        vol.Optional("done"): bool,
        vol.Optional("text"): str,
        vol.Optional("category"): str,
        vol.Optional("shop"): vol.Any(str, None),
    }
)
@callback
@_guard
def ws_update(hass, connection, msg, data: ZakupyData) -> None:
    item = data.update_item(
        msg["item_id"],
        done=msg.get("done"),
        text=msg.get("text"),
        category=msg.get("category"),
        shop=msg["shop"] if "shop" in msg else False,
    )
    connection.send_result(msg["id"], {"item": item})


@websocket_api.websocket_command(
    {vol.Required("type"): "zakupy/item/delete", vol.Required("item_ids"): [str]}
)
@callback
@_guard
def ws_delete(hass, connection, msg, data: ZakupyData) -> None:
    data.delete_items(msg["item_ids"])
    connection.send_result(msg["id"])


@websocket_api.websocket_command({vol.Required("type"): "zakupy/clear_done"})
@callback
@_guard
def ws_clear_done(hass, connection, msg, data: ZakupyData) -> None:
    connection.send_result(msg["id"], {"removed": data.clear_done()})


@websocket_api.websocket_command(
    {
        vol.Required("type"): "zakupy/catalog/update",
        vol.Required("key"): str,
        vol.Optional("name"): str,
        vol.Optional("category"): str,
    }
)
@callback
@_guard
def ws_catalog_update(hass, connection, msg, data: ZakupyData) -> None:
    data.update_catalog(msg["key"], name=msg.get("name"), category=msg.get("category"))
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {vol.Required("type"): "zakupy/catalog/delete", vol.Required("key"): str}
)
@callback
@_guard
def ws_catalog_delete(hass, connection, msg, data: ZakupyData) -> None:
    data.delete_catalog(msg["key"])
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "zakupy/shops/set",
        vol.Required("shops"): [
            {vol.Required("name"): str, vol.Optional("zone"): vol.Any(str, None)}
        ],
    }
)
@callback
@_guard
def ws_shops_set(hass, connection, msg, data: ZakupyData) -> None:
    data.set_shops(msg["shops"])
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "zakupy/categories/set",
        vol.Required("categories"): [
            {vol.Required("id"): str, vol.Optional("name"): str, vol.Optional("icon"): str}
        ],
    }
)
@callback
@_guard
def ws_categories_set(hass, connection, msg, data: ZakupyData) -> None:
    data.set_categories(msg["categories"])
    connection.send_result(msg["id"])


@websocket_api.websocket_command({vol.Required("type"): "zakupy/zones"})
@callback
def ws_zones(hass: HomeAssistant, connection, msg) -> None:
    zones = [
        {"entity_id": s.entity_id, "name": s.name}
        for s in hass.states.async_all("zone")
        if s.entity_id != "zone.home"
    ]
    connection.send_result(msg["id"], {"zones": sorted(zones, key=lambda z: z["name"])})


@callback
def async_register_websocket(hass: HomeAssistant) -> None:
    for handler in (
        ws_subscribe, ws_add, ws_update, ws_delete, ws_clear_done,
        ws_catalog_update, ws_catalog_delete, ws_shops_set, ws_categories_set, ws_zones,
    ):
        websocket_api.async_register_command(hass, handler)
