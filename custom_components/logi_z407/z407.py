"""BLE client for the Logitech Z407 speakers.

Protocol: https://github.com/freundTech/logi-z407-reverse-engineering/blob/main/doc/Protocol.md

The speaker accepts a single BLE control connection and stops advertising while
one is open, so this client connects on demand and drops the link after a short
idle period. That keeps the original puck remote usable as a fallback.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import logging

from bleak.backends.device import BLEDevice
from bleak.exc import BleakCharacteristicNotFoundError, BleakError
from bleak_retry_connector import (
    BleakClientWithServiceCache,
    establish_connection,
)

_LOGGER = logging.getLogger(__name__)

SERVICE_UUID = "0000fdc2-0000-1000-8000-00805f9b34fb"
COMMAND_UUID = "c2e758b9-0e78-41e0-b0cb-98a593193fc5"
RESPONSE_UUID = "b84ac9c6-29c5-46d4-bba1-9d534784330f"

# Commands (written to COMMAND_UUID)
BASS_UP = bytes.fromhex("8000")
BASS_DOWN = bytes.fromhex("8001")
VOLUME_UP = bytes.fromhex("8002")
VOLUME_DOWN = bytes.fromhex("8003")
PLAY_PAUSE = bytes.fromhex("8004")
NEXT_TRACK = bytes.fromhex("8005")
PREV_TRACK = bytes.fromhex("8006")
INPUT_BLUETOOTH = bytes.fromhex("8101")
INPUT_AUX = bytes.fromhex("8102")
INPUT_USB = bytes.fromhex("8103")
BLUETOOTH_PAIRING = bytes.fromhex("8200")
FACTORY_RESET = bytes.fromhex("8300")  # deliberately not exposed in HA

_HANDSHAKE_INIT = bytes.fromhex("8405")
_HANDSHAKE_ACK = bytes.fromhex("8400")
_RESP_INIT = bytes.fromhex("d40501")
# Reply to the ACK: d400 + the active input (01 Bluetooth, 02 AUX, 03 USB),
# verified on a real Z407. The doc misreads this as two status replies.
_RESP_ACK_PREFIX = bytes.fromhex("d400")

INPUTS = ("bluetooth", "aux", "usb")
INPUT_COMMANDS = {
    "bluetooth": INPUT_BLUETOOTH,
    "aux": INPUT_AUX,
    "usb": INPUT_USB,
}
# Command confirmations (c1xx) and "switch complete" notifications (cf0x).
_INPUT_BY_RESPONSE = {
    bytes.fromhex("c101"): "bluetooth",
    bytes.fromhex("c102"): "aux",
    bytes.fromhex("c103"): "usb",
    bytes.fromhex("cf04"): "bluetooth",
    bytes.fromhex("cf05"): "aux",
    bytes.fromhex("cf06"): "usb",
}
_INPUT_BY_HANDSHAKE = {1: "bluetooth", 2: "aux", 3: "usb"}

HANDSHAKE_TIMEOUT = 5.0
CONFIRM_TIMEOUT = 2.0
DISCONNECT_TIMEOUT = 5.0
DEFAULT_IDLE_TIMEOUT = 30.0


# What a dropped or flaky BLE link can raise (D-Bus and ESPHome proxies
# included). TimeoutError is an OSError, listed for clarity.
_LINK_ERRORS = (BleakError, TimeoutError, EOFError, OSError)


class Z407Error(Exception):
    """Raised when a command cannot be delivered."""


class Z407:
    """On-demand connection to one Z407."""

    def __init__(
        self,
        address: str,
        name: str,
        get_ble_device: Callable[[], BLEDevice | None],
        idle_timeout: float = DEFAULT_IDLE_TIMEOUT,
    ) -> None:
        self.address = address
        self.name = name
        self._get_ble_device = get_ble_device
        self._idle_timeout = idle_timeout
        self._client: BleakClientWithServiceCache | None = None
        self._connecting_client: BleakClientWithServiceCache | None = None
        self._lock = asyncio.Lock()
        self._waiting: dict[bytes, asyncio.Future[None]] = {}
        self._idle_handle: asyncio.TimerHandle | None = None
        self._idle_task: asyncio.Task[None] | None = None
        self._activity_seq = 0
        self._listeners: list[Callable[[], None]] = []
        self.input: str | None = None

    def add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        """Call listener when the known state changes; returns a remover."""
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    async def send(self, command: bytes) -> None:
        """Send one command and wait for the speaker to confirm it.

        Waiting for the confirmation also paces back-to-back commands. If an
        already-open link turns out to be dead, reconnect and try once more.
        """
        async with self._lock:
            self._activity_seq += 1
            self._cancel_idle_disconnect()
            reused = self._client is not None and self._client.is_connected
            try:
                try:
                    await self._ensure_connected()
                    await self._send_confirmed(command)
                except _LINK_ERRORS as err:
                    if not reused:
                        raise
                    _LOGGER.debug(
                        "Open link to %s failed (%s), reconnecting", self.name, err
                    )
                    await self._drop_client()
                    await self._ensure_connected()
                    await self._send_confirmed(command)
            except _LINK_ERRORS as err:
                await self._drop_client()
                raise Z407Error(f"Sending to {self.name} failed: {err}") from err
            finally:
                # Also covers cancellation: an open link always gets an idle
                # timer, so it can't lock out the puck remote indefinitely.
                if self._client is not None:
                    self._schedule_idle_disconnect()

    async def _send_confirmed(self, command: bytes) -> None:
        assert self._client is not None
        # Every command 8Xyy is confirmed with CXyy.
        confirmation = bytes((command[0] | 0x40, command[1]))
        future: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self._waiting = {confirmation: future}
        try:
            async with asyncio.timeout(CONFIRM_TIMEOUT):
                await self._write(self._client, command)
                await future
        finally:
            self._waiting = {}

    async def disconnect(self) -> None:
        """Close the BLE connection, if open."""
        async with self._lock:
            self._activity_seq += 1
            await self._drop_client()

    async def _ensure_connected(self) -> None:
        if self._client is not None and self._client.is_connected:
            return
        ble_device = self._get_ble_device()
        if ble_device is None:
            raise Z407Error(
                f"{self.name} is not advertising. It only advertises while no "
                "remote is connected: is the puck remote holding the connection?"
            )
        client = await establish_connection(
            BleakClientWithServiceCache,
            ble_device,
            self.name,
            disconnected_callback=self._on_disconnect,
            max_attempts=3,
        )
        self._connecting_client = client
        try:
            await client.start_notify(RESPONSE_UUID, self._on_notify)
            await self._handshake(client)
        except BaseException as err:
            if isinstance(err, BleakCharacteristicNotFoundError):
                # A bad cached service table would fail every connect; drop it.
                try:
                    await client.clear_cache()
                except _LINK_ERRORS as cache_err:
                    _LOGGER.debug("Clearing cache failed: %s", cache_err)
            await self._safe_disconnect(client)
            raise
        finally:
            self._connecting_client = None
        self._client = client
        _LOGGER.debug("Connected to %s", self.name)

    async def _handshake(self, client: BleakClientWithServiceCache) -> None:
        loop = asyncio.get_running_loop()
        try:
            async with asyncio.timeout(HANDSHAKE_TIMEOUT):
                self._waiting = {_RESP_INIT: (init := loop.create_future())}
                await self._write(client, _HANDSHAKE_INIT)
                await init
                self._waiting = {_RESP_ACK_PREFIX: (ack := loop.create_future())}
                await self._write(client, _HANDSHAKE_ACK)
                await ack
        finally:
            self._waiting = {}

    @staticmethod
    async def _write(client: BleakClientWithServiceCache, data: bytes) -> None:
        # Write without response, as the official remote and other clients do.
        await client.write_gatt_char(COMMAND_UUID, data, response=False)

    def _on_notify(self, _char: object, data: bytearray) -> None:
        payload = bytes(data)
        _LOGGER.debug("%s notification: %s", self.name, payload.hex())
        for prefix, future in self._waiting.items():
            if payload.startswith(prefix) and not future.done():
                future.set_result(None)
        if payload.startswith(_RESP_ACK_PREFIX) and len(payload) >= 3:
            new_input = _INPUT_BY_HANDSHAKE.get(payload[2])
        else:
            new_input = _INPUT_BY_RESPONSE.get(payload[:2])
        if new_input is not None and new_input != self.input:
            self.input = new_input
            for listener in list(self._listeners):
                listener()

    def _on_disconnect(self, client: BleakClientWithServiceCache) -> None:
        if client is not self._client and client is not self._connecting_client:
            return  # a link we already dropped
        _LOGGER.debug("%s disconnected", self.name)
        if client is self._client:
            self._client = None
            self._cancel_idle_disconnect()
        # Fail a pending handshake step or confirmation now instead of
        # letting it run into its timeout.
        for future in self._waiting.values():
            if not future.done():
                future.set_exception(BleakError(f"{self.name} disconnected"))

    def _schedule_idle_disconnect(self) -> None:
        self._cancel_idle_disconnect()
        seq = self._activity_seq
        loop = asyncio.get_running_loop()
        self._idle_handle = loop.call_later(
            self._idle_timeout, self._idle_expired, seq
        )

    def _idle_expired(self, seq: int) -> None:
        self._idle_handle = None
        if seq != self._activity_seq:
            return
        # Keep a reference so the task is not garbage-collected mid-run.
        task = asyncio.get_running_loop().create_task(self._idle_disconnect(seq))
        self._idle_task = task
        task.add_done_callback(self._on_idle_task_done)

    async def _idle_disconnect(self, seq: int) -> None:
        async with self._lock:
            if seq != self._activity_seq:
                return
            await self._drop_client()

    def _on_idle_task_done(self, task: asyncio.Task[None]) -> None:
        if self._idle_task is task:
            self._idle_task = None
        if not task.cancelled() and (err := task.exception()) is not None:
            _LOGGER.debug("Idle disconnect from %s failed: %s", self.name, err)

    def _cancel_idle_disconnect(self) -> None:
        if self._idle_handle is not None:
            self._idle_handle.cancel()
            self._idle_handle = None

    async def _drop_client(self) -> None:
        self._cancel_idle_disconnect()
        client, self._client = self._client, None
        if client is not None:
            await self._safe_disconnect(client)

    async def _safe_disconnect(self, client: BleakClientWithServiceCache) -> None:
        try:
            async with asyncio.timeout(DISCONNECT_TIMEOUT):
                await client.disconnect()
        except (BleakError, TimeoutError, EOFError, OSError) as err:
            _LOGGER.debug("Disconnect from %s failed: %s", self.name, err)
