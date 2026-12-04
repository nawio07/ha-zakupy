"""Encja todo.zakupy — natywna lista HA (Assist, widok list, automatyzacje)."""
from __future__ import annotations

from homeassistant.components.todo import (
    TodoItem,
    TodoItemStatus,
    TodoListEntity,
    TodoListEntityFeature,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import ZakupyConfigEntry
from .store import ZakupyData, ZakupyError, item_text


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ZakupyConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([ZakupyTodo(entry.runtime_data, entry.entry_id)])


class ZakupyTodo(TodoListEntity):
    _attr_has_entity_name = False
    _attr_name = "Zakupy"
    _attr_icon = "mdi:cart"
    _attr_should_poll = False
    _attr_supported_features = (
        TodoListEntityFeature.CREATE_TODO_ITEM
        | TodoListEntityFeature.UPDATE_TODO_ITEM
        | TodoListEntityFeature.DELETE_TODO_ITEM
        | TodoListEntityFeature.MOVE_TODO_ITEM
    )

    def __init__(self, data: ZakupyData, entry_id: str) -> None:
        self._data = data
        self._attr_unique_id = f"{entry_id}_lista"

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self._data.async_add_listener(self._on_change))

    @callback
    def _on_change(self, _catalog: bool) -> None:
        self.async_write_ha_state()

    @property
    def todo_items(self) -> list[TodoItem]:
        cats = {c["id"]: c for c in self._data.categories}
        result = []
        for i in self._data.items:
            cat = cats.get(i["category"])
            desc = " · ".join(
                x for x in (f"{cat['icon']} {cat['name']}" if cat else None, i.get("shop")) if x
            )
            result.append(
                TodoItem(
                    uid=i["id"],
                    summary=item_text(i),
                    status=TodoItemStatus.COMPLETED if i["done"] else TodoItemStatus.NEEDS_ACTION,
                    description=desc or None,
                )
            )
        return result

    async def async_create_todo_item(self, item: TodoItem) -> None:
        try:
            self._data.add_item(item.summary or "")
        except ZakupyError as err:
            raise ServiceValidationError(str(err)) from err

    async def async_update_todo_item(self, item: TodoItem) -> None:
        try:
            self._data.update_item(
                item.uid or "",
                text=item.summary,
                done=None if item.status is None else item.status == TodoItemStatus.COMPLETED,
            )
        except ZakupyError as err:
            raise ServiceValidationError(str(err)) from err

    async def async_delete_todo_items(self, uids: list[str]) -> None:
        self._data.delete_items(uids)

    async def async_move_todo_item(self, uid: str, previous_uid: str | None = None) -> None:
        try:
            self._data.move_item(uid, previous_uid)
        except ZakupyError as err:
            raise ServiceValidationError(str(err)) from err
