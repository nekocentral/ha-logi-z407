"""Input source select for Logitech Z407."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import Z407ConfigEntry
from .entity import Z407Entity
from .z407 import INPUT_COMMANDS, INPUTS, Z407


async def async_setup_entry(
    hass: HomeAssistant,
    entry: Z407ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the input select."""
    async_add_entities([Z407InputSelect(entry.runtime_data)])


class Z407InputSelect(Z407Entity, SelectEntity, RestoreEntity):
    """The active input.

    The speaker reports its input in the handshake and on every switch, so
    the state is exact whenever HA connects. A switch made with the puck
    shows up at HA's next connection; until then the last known value stays.
    """

    _attr_translation_key = "input"
    _attr_options = list(INPUTS)

    def __init__(self, device: Z407) -> None:
        super().__init__(device, "input")
        self._restored: str | None = None

    async def async_added_to_hass(self) -> None:
        """Restore the last known input and follow updates."""
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) and last.state in INPUTS:
            self._restored = last.state
        self.async_on_remove(self._device.add_listener(self.async_write_ha_state))

    @property
    def current_option(self) -> str | None:
        """Return the last known input."""
        return self._device.input or self._restored

    async def async_select_option(self, option: str) -> None:
        """Switch input."""
        await self._send(INPUT_COMMANDS[option])
