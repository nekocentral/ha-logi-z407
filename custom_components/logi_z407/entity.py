"""Base entity for Logitech Z407."""

from __future__ import annotations

from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.entity import Entity

from .z407 import Z407, Z407Error


class Z407Entity(Entity):
    """A Z407 entity. Always available: the speaker can't be polled, and it
    goes quiet on BLE while the puck remote holds the connection."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, device: Z407, key: str) -> None:
        self._device = device
        self._attr_unique_id = f"{device.address}_{key}"
        self._attr_device_info = DeviceInfo(
            connections={(CONNECTION_BLUETOOTH, device.address)},
            name=device.name,
            manufacturer="Logitech",
            model="Z407",
        )

    async def _send(self, command: bytes) -> None:
        try:
            await self._device.send(command)
        except Z407Error as err:
            raise HomeAssistantError(str(err)) from err
