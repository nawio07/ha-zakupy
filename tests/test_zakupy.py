"""Testy integracji Zakupy."""
from __future__ import annotations

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component

DOMAIN = "zakupy"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


@pytest.fixture
async def setup(hass: HomeAssistant):
    assert await async_setup_component(hass, "http", {})
    entry = MockConfigEntry(domain=DOMAIN, title="Zakupy", data={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_flow_and_entity(hass, setup):
    state = hass.states.get("todo.zakupy")
    assert state is not None
    assert state.state == "0"


async def test_ws_flow(hass, setup, hass_ws_client):
    ws = await hass_ws_client(hass)
    await ws.send_json({"id": 1, "type": "zakupy/subscribe"})
    res = await ws.receive_json()
    assert res["success"]
    ev = await ws.receive_json()
    assert ev["event"]["items"] == []
    assert ev["event"]["catalog"] == []

    await ws.send_json({"id": 2, "type": "zakupy/item/add", "text": "Żółty ser"})
    ev = await ws.receive_json()  # event
    assert ev["type"] == "event"
    assert "catalog" in ev["event"]
    res = await ws.receive_json()
    assert res["result"]["created"] is True
    item = res["result"]["item"]
    assert item["name"] == "Żółty ser"
    assert item["category"] == "nabial"

    # ta sama rzecz inaczej zapisana → bez duplikatu, ilość zaktualizowana
    await ws.send_json({"id": 3, "type": "zakupy/item/add", "text": "2x ser zolty"})
    await ws.receive_json()
    res = await ws.receive_json()
    assert res["result"]["created"] is False
    assert res["result"]["item"]["qty"] == "2x"
    assert res["result"]["item"]["name"] == "Żółty ser"

    # zmiana kategorii = nauka w bazie
    await ws.send_json({"id": 4, "type": "zakupy/item/update", "item_id": item["id"], "category": "inne"})
    ev = await ws.receive_json()
    assert ev["event"]["catalog"][0]["category"] == "inne"
    await ws.receive_json()

    # odhaczenie → event bez katalogu
    await ws.send_json({"id": 5, "type": "zakupy/item/update", "item_id": item["id"], "done": True})
    ev = await ws.receive_json()
    assert "catalog" not in ev["event"]
    assert ev["event"]["items"][0]["done"] is True
    await ws.receive_json()
    assert hass.states.get("todo.zakupy").state == "0"

    await ws.send_json({"id": 6, "type": "zakupy/clear_done"})
    await ws.receive_json()
    res = await ws.receive_json()
    assert res["result"]["removed"] == 1

    # błąd: nieznany sklep
    await ws.send_json({"id": 7, "type": "zakupy/item/add", "text": "chleb", "shop": "Lidl"})
    res = await ws.receive_json()
    assert res["success"] is False
    assert res["error"]["code"] == "zakupy_error"


async def test_shops_zone_service(hass, setup, hass_ws_client):
    hass.states.async_set("zone.lidl_kolo_domu", "0", {"friendly_name": "Lidl"})
    ws = await hass_ws_client(hass)
    await ws.send_json({"id": 1, "type": "zakupy/shops/set",
                        "shops": [{"name": "Lidl", "zone": "zone.lidl_kolo_domu"}, {"name": "Rossmann"}]})
    assert (await ws.receive_json())["success"]

    await hass.services.async_call(DOMAIN, "add_item", {"text": "6x mleko"}, blocking=True)
    await hass.services.async_call(DOMAIN, "add_item", {"text": "szampon", "shop": "rossmann"}, blocking=True)
    await hass.services.async_call(DOMAIN, "add_item", {"text": "500g szynka", "shop": "Lidl"}, blocking=True)
    assert hass.states.get("todo.zakupy").state == "3"

    r = await hass.services.async_call(DOMAIN, "get_items", {"zone": "Lidl"}, blocking=True, return_response=True)
    assert r["is_shop"] and r["shop"] == "Lidl" and r["count"] == 2
    assert "6x Mleko" in r["text"] and "500g Szynka" in r["text"]
    assert "Szampon" not in r["text"]

    r = await hass.services.async_call(DOMAIN, "get_items", {"zone": "Praca"}, blocking=True, return_response=True)
    assert r["is_shop"] is False and r["count"] == 0

    r = await hass.services.async_call(DOMAIN, "get_items", {}, blocking=True, return_response=True)
    assert r["count"] == 3

    await ws.send_json({"id": 2, "type": "zakupy/zones"})
    res = await ws.receive_json()
    assert res["result"]["zones"][0]["entity_id"] == "zone.lidl_kolo_domu"


async def test_todo_services(hass, setup):
    await hass.services.async_call("todo", "add_item", {"item": "3 jogurt"}, target={"entity_id": "todo.zakupy"}, blocking=True)
    r = await hass.services.async_call("todo", "get_items", {}, target={"entity_id": "todo.zakupy"}, blocking=True, return_response=True)
    items = r["todo.zakupy"]["items"]
    assert items[0]["summary"] == "3x Jogurt"
    assert "Nabiał" in items[0]["description"]
    await hass.services.async_call("todo", "update_item", {"item": "3x Jogurt", "status": "completed"}, target={"entity_id": "todo.zakupy"}, blocking=True)
    assert hass.states.get("todo.zakupy").state == "0"
    await hass.services.async_call("todo", "remove_completed_items", {}, target={"entity_id": "todo.zakupy"}, blocking=True)
    r = await hass.services.async_call("todo", "get_items", {}, target={"entity_id": "todo.zakupy"}, blocking=True, return_response=True)
    assert r["todo.zakupy"]["items"] == []


async def test_http_app(hass, setup, hass_client_no_auth):
    client = await hass_client_no_auth()
    r = await client.get("/zakupy", allow_redirects=False)
    assert r.status == 302
    r = await client.get("/zakupy/")
    assert r.status == 200
    body = await r.text()
    assert "<html" in body and "__VERSION__" not in body
    r = await client.get("/zakupy/sw.js")
    assert r.status == 200
    assert r.headers["Content-Type"].startswith("text/javascript")
    r = await client.get("/zakupy/../manifest.json")
    assert r.status == 404


async def test_persistence(hass, setup):
    await hass.services.async_call(DOMAIN, "add_item", {"text": "chleb"}, blocking=True)
    await hass.config_entries.async_reload(setup.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("todo.zakupy").state == "1"
