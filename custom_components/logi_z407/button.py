"""Buttons for Logitech Z407."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import Z407ConfigEntry
from .entity import Z407Entity
from . import z407


@dataclass(frozen=True, kw_only=True)
class Z407ButtonDescription(ButtonEntityDescription):
    """Describes a Z407 button."""

    command: bytes


BUTTONS: tuple[Z407ButtonDescription, ...] = (
    Z407ButtonDescription(
        key="volume_up", translation_key="volume_up", command=z407.VOLUME_UP
    ),
    Z407ButtonDescription(
        key="volume_down", translation_key="volume_down", command=z407.VOLUME_DOWN
    ),
    Z407ButtonDescription(
        key="bass_up", translation_key="bass_up", command=z407.BASS_UP
    ),
    Z407ButtonDescription(
        key="bass_down", translation_key="bass_down", command=z407.BASS_DOWN
    ),
    Z407ButtonDescription(
        key="play_pause", translation_key="play_pause", command=z407.PLAY_PAUSE
    ),
    Z407ButtonDescription(
        key="next_track", translation_key="next_track", command=z407.NEXT_TRACK
    ),
    Z407ButtonDescription(
        key="previous_track",
        translation_key="previous_track",
        command=z407.PREV_TRACK,
    ),
    Z407ButtonDescription(
        key="bluetooth_pairing",
        translation_key="bluetooth_pairing",
        command=z407.BLUETOOTH_PAIRING,
        entity_category=EntityCategory.CONFIG,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: Z407ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up Z407 buttons."""
    async_add_entities(
        Z407Button(entry.runtime_data, description) for description in BUTTONS
    )


class Z407Button(Z407Entity, ButtonEntity):
    """Sends one command per press."""

    entity_description: Z407ButtonDescription

    def __init__(self, device: z407.Z407, description: Z407ButtonDescription) -> None:
        super().__init__(device, description.key)
        self.entity_description = description

    async def async_press(self) -> None:
        """Send the command."""
        await self._send(self.entity_description.command)
