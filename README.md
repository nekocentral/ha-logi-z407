# Logitech Z407 for Home Assistant

Controls Logitech Z407 speakers over Bluetooth LE, the same way the puck remote does.
Protocol from [freundTech/logi-z407-reverse-engineering](https://github.com/freundTech/logi-z407-reverse-engineering/blob/main/doc/Protocol.md), with the handshake corrections from its [PR #2](https://github.com/freundTech/logi-z407-reverse-engineering/pull/2) (verified on real hardware).

## Install

### HACS

1. In HACS, open the ⋮ menu → **Custom repositories**, add `https://github.com/nekocentral/ha-logi-z407` with type **Integration**.
2. Search for **Logitech Z407**, download it, and restart Home Assistant.

### Manual

Copy `custom_components/logi_z407` into your HA config folder (`/config/custom_components/logi_z407`) and restart Home Assistant.

### Then

1. Disconnect the puck remote (pull its battery, or leave it idle for 5 minutes). The speaker only advertises while no remote is connected.
2. The speaker should show up under **Settings → Devices & services** as discovered. If not, add **Logitech Z407** by hand.

## Entities

- Buttons: volume up/down, bass up/down, play/pause, next/previous track, Bluetooth pairing mode
- Select: input (Bluetooth / AUX / USB)

Factory reset is left out on purpose.

**Mute:** there's no mute command. On AUX, **Play/pause** mutes and unmutes instead, like the puck's middle button. It's a toggle and the speaker doesn't report whether it's muted (both presses reply `c004` and the handshake doesn't change), so HA can't show a mute state.

## How it behaves

- **Connects on demand.** The first command connects and does the handshake (about 1–2 s). The link stays open for 30 s after the last command, then closes so the puck remote can connect again.
- **Volume and bass are buttons only.** The speaker never reports levels, so there's nothing for a slider to show.
- **Input is read on every connect.** The handshake reply carries the active input (`d40001` Bluetooth, `d40002` AUX, `d40003` USB; the protocol doc gets this wrong), and switches are reported while connected. A switch made with the puck shows up the next time HA connects.
- **One controller at a time.** While the puck is connected, HA can't reach the speaker and a press shows an error, and the other way round for 30 s after an HA command.

## Credits

This integration only exists because others reverse-engineered the protocol:

- [freundTech](https://github.com/freundTech): the original reverse engineering in [logi-z407-reverse-engineering](https://github.com/freundTech/logi-z407-reverse-engineering), including the UUIDs and the basic command set.
- [dansleboby](https://github.com/dansleboby) ([PR #1](https://github.com/freundTech/logi-z407-reverse-engineering/pull/1)): the handshake, command confirmations and input-switch notifications.
- [Damocles078](https://github.com/Damocles078) ([PR #2](https://github.com/freundTech/logi-z407-reverse-engineering/pull/2)): the handshake reply carries the active input, and `cf0b` means "ready".
- [lnaranjo57](https://github.com/lnaranjo57) ([issue #4](https://github.com/freundTech/logi-z407-reverse-engineering/issues/4)): reported the `d40002` handshake reply that trips up clients that follow the doc.

## Debug logging

```yaml
logger:
  logs:
    custom_components.logi_z407: debug
```
