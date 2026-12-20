"""Logitech Z407 speakers over Bluetooth LE."""

from __future__ import annotations

from homeassistant.components import bluetooth
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_ADDRESS, EVENT_HOMEASSISTANT_STOP, Platform
from homeassistant.core import Event, HomeAssistant

from .z407 import Z407

PLATFORMS = [Platform.BUTTON, Platform.SELECT]

type Z407ConfigEntry = ConfigEntry[Z407]


async def async_setup_entry(hass: HomeAssistant, entry: Z407ConfigEntry) -> bool:
    """Set up a Z407 from a config entry."""
    address: str = entry.data[CONF_ADDRESS]

    # Looked up per connection: the speaker stops advertising while any remote
    # (ours or the puck) is connected, so a device cached at setup can go stale.
    device = Z407(
        address,
        entry.title,
        lambda: bluetooth.async_ble_device_from_address(
            hass, address, connectable=True
        ),
    )
    entry.runtime_data = device

    async def _async_stop(_event: Event) -> None:
        await device.disconnect()

    entry.async_on_unload(
        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, _async_stop)
    )
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: Z407ConfigEntry) -> bool:
    """Unload a config entry."""
    if unloaded := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        await entry.runtime_data.disconnect()
    return unloaded
