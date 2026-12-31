"""Config and options flow. The integration starts empty; every card is added here."""

from __future__ import annotations

import re
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    EntitySelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    EntitySelectorConfig,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
)

from .const import (
    CONF_ATTRIBUTE,
    CONF_CARDS,
    CONF_ENTITIES,
    CONF_ENTITY,
    CONF_KEY,
    CONF_KIND,
    CONF_LABEL,
    CONF_MATCH,
    CONF_PAGE,
    CONF_SHAPE,
    CONF_SUBTRACT,
    DOMAIN,
    MAX_PAGES,
    KEY_PATTERN,
    PAGE_OFF,
    SHAPE_TILE,
    SHAPES,
    KIND_COUNT,
    KIND_ENTITY,
)


def _entity_schema(with_key: bool) -> vol.Schema:
    fields: dict[Any, Any] = {}
    if with_key:
        fields[vol.Required(CONF_KEY)] = TextSelector()
    fields[vol.Required(CONF_ENTITY)] = EntitySelector()
    fields[vol.Optional(CONF_ATTRIBUTE)] = TextSelector()
    fields[vol.Optional(CONF_SUBTRACT)] = NumberSelector(NumberSelectorConfig(mode=NumberSelectorMode.BOX, step="any"))
    fields[vol.Optional(CONF_LABEL)] = TextSelector()
    fields[vol.Required(CONF_PAGE, default=1)] = NumberSelector(NumberSelectorConfig(min=PAGE_OFF, max=MAX_PAGES, step=1, mode=NumberSelectorMode.BOX))
    fields[vol.Required(CONF_SHAPE, default=SHAPE_TILE)] = SelectSelector(SelectSelectorConfig(options=list(SHAPES), translation_key="shape", mode=SelectSelectorMode.LIST))
    return vol.Schema(fields)


def _count_schema(with_key: bool) -> vol.Schema:
    fields: dict[Any, Any] = {}
    if with_key:
        fields[vol.Required(CONF_KEY)] = TextSelector()
    fields[vol.Required(CONF_ENTITIES)] = EntitySelector(EntitySelectorConfig(multiple=True))
    fields[vol.Required(CONF_MATCH, default="on")] = TextSelector()
    fields[vol.Optional(CONF_LABEL)] = TextSelector()
    fields[vol.Required(CONF_PAGE, default=1)] = NumberSelector(NumberSelectorConfig(min=PAGE_OFF, max=MAX_PAGES, step=1, mode=NumberSelectorMode.BOX))
    fields[vol.Required(CONF_SHAPE, default=SHAPE_TILE)] = SelectSelector(SelectSelectorConfig(options=list(SHAPES), translation_key="shape", mode=SelectSelectorMode.LIST))
    return vol.Schema(fields)


def _clean(user_input: dict[str, Any]) -> dict[str, Any]:
    """Drop empty optional fields."""
    return {k: v for k, v in user_input.items() if v not in (None, "", [])}


class HomeGlanceConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add Home Glance. One instance, no cards to start."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        if user_input is not None:
            return self.async_create_entry(title="Home Glance", data={}, options={CONF_CARDS: []})
        return self.async_show_form(step_id="user")

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return HomeGlanceOptionsFlow()


class HomeGlanceOptionsFlow(OptionsFlow):
    """Add, edit and remove cards."""

    def __init__(self) -> None:
        self._cards: list[dict[str, Any]] | None = None
        self._editing: str | None = None

    @property
    def cards(self) -> list[dict[str, Any]]:
        if self._cards is None:
            self._cards = [dict(c) for c in self.config_entry.options.get(CONF_CARDS, [])]
        return self._cards

    def _save(self) -> ConfigFlowResult:
        return self.async_create_entry(data={**self.config_entry.options, CONF_CARDS: self.cards})

    def _key_error(self, key: str) -> str | None:
        if not re.match(KEY_PATTERN, key or ""):
            return "key_invalid"
        if any(c[CONF_KEY] == key for c in self.cards):
            return "key_exists"
        return None

    def _keys(self) -> list[str]:
        return [c[CONF_KEY] for c in self.cards]

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        options = ["add_entity", "add_count"]
        if self.cards:
            options += ["edit", "remove"]
        return self.async_show_menu(step_id="init", menu_options=options)

    async def _add(self, step: str, kind: str, schema: vol.Schema, user_input: dict[str, Any] | None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input = _clean(user_input)
            user_input[CONF_KEY] = str(user_input.get(CONF_KEY, "")).strip().lower()
            error = self._key_error(user_input[CONF_KEY])
            if error:
                errors[CONF_KEY] = error
            else:
                self.cards.append({CONF_KIND: kind, **user_input})
                return self._save()
        return self.async_show_form(
            step_id=step,
            data_schema=self.add_suggested_values_to_schema(schema, user_input or {}),
            errors=errors,
        )

    async def async_step_add_entity(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._add("add_entity", KIND_ENTITY, _entity_schema(True), user_input)

    async def async_step_add_count(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._add("add_count", KIND_COUNT, _count_schema(True), user_input)

    async def async_step_edit(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            self._editing = user_input[CONF_KEY]
            card = next(c for c in self.cards if c[CONF_KEY] == self._editing)
            return await (self.async_step_edit_count() if card.get(CONF_KIND) == KIND_COUNT else self.async_step_edit_entity())
        return self.async_show_form(
            step_id="edit",
            data_schema=vol.Schema({vol.Required(CONF_KEY): SelectSelector(SelectSelectorConfig(options=self._keys(), mode=SelectSelectorMode.DROPDOWN))}),
        )

    async def _edit(self, step: str, schema: vol.Schema, user_input: dict[str, Any] | None) -> ConfigFlowResult:
        card = next(c for c in self.cards if c[CONF_KEY] == self._editing)
        if user_input is not None:
            # Only this form's own fields are replaced: icon, limits, warnings and spark are set elsewhere and stay.
            for field in schema.schema:
                card.pop(str(field), None)
            card.setdefault(CONF_KIND, KIND_ENTITY)
            card.update(_clean(user_input))
            return self._save()
        return self.async_show_form(
            step_id=step,
            data_schema=self.add_suggested_values_to_schema(schema, card),
            description_placeholders={"key": card[CONF_KEY]},
        )

    async def async_step_edit_entity(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._edit("edit_entity", _entity_schema(False), user_input)

    async def async_step_edit_count(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._edit("edit_count", _count_schema(False), user_input)

    async def async_step_remove(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            drop = set(user_input.get(CONF_CARDS, []))
            self._cards = [c for c in self.cards if c[CONF_KEY] not in drop]
            return self._save()
        return self.async_show_form(
            step_id="remove",
            data_schema=vol.Schema({vol.Required(CONF_CARDS): SelectSelector(SelectSelectorConfig(options=self._keys(), multiple=True, mode=SelectSelectorMode.LIST))}),
        )
