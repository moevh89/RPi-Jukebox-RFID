# Bluetooth speaker: play music from your phone

The Jukebox can act as a Bluetooth speaker. You pair a phone once, then music from any app on the phone (Spotify,
YouTube Music, a podcast app, ...) plays on the box. This is the way to play Spotify if Spotify Connect (see
[Spotify](./spotify.md)) does not work for you.

The audio itself reaches the speakers through PulseAudio. The plugin `playerbluetooth` adds the control: as soon as
the phone starts playing, the Jukebox takes over, which means

- play, pause, next and previous from GPIO buttons, RFID cards or the Web App act on the **phone** (via AVRCP),
- shuffle and repeat are passed on to the phone, if its player supports them,
- title and artist show up in the player of the Web App,
- MPD pauses, so the two do not play at once. Starting a folder by card pauses the phone again.

Volume always acts on the Jukebox's audio output, it does not change the volume of the phone.

## Requirements

- A Bluetooth adapter and the Bluetooth service (`bluetooth.service`). The installer option *disable Bluetooth*
  (`DISABLE_BLUETOOTH`) switches both off to save boot time. To switch them on again:

  ```bash
  sudo systemctl enable --now hciuart
  sudo systemctl enable --now bluetooth
  ```

  (`hciuart` only exists on Raspberry Pis with the on-board adapter.)
- The Python package `jeepney` (part of `requirements.txt`).
- `bluetooth: playerbluetooth` in the `modules` section of `shared/settings/jukebox.yaml` (the default
  configuration has it, older configuration files need the line added after the `spotify` line).

## Pairing a phone

In the Web App open **Settings** and press **Start pairing mode**. For three minutes the Jukebox is visible and
accepts a pairing request; then everything is switched off again, nobody can pair outside of this time. Select the
box in the Bluetooth settings of the phone and confirm. The phone is marked as trusted, so it connects on its own
later.

The same from the command line: `bluetooth.pairing.start_pairing` (optional argument `timeout` in seconds, 10 to 600),
`bluetooth.pairing.stop_pairing` and `bluetooth.pairing.pairing_status`.

## Sounds

A short sound tells you when the pairing mode starts and when a device connects. A device that is already connected
when the Jukebox starts does not trigger a sound. The sounds are played like the start-up sound, with the jingle volume.
They are `resources/audio/bluetooth_pairing.wav` and `bluetooth_connected.wav`. Use other wav files, or an empty
value for silence, in the configuration.

## Status LED and button

While the pairing mode is on, the status LED (the output device connected with `register_status_led_callback` in
`gpio.yaml`) pulses. The Web App has a switch in the settings (*Status LED*) that turns the LED off until the next
restart; the pulse during pairing still shows.

A button can start the pairing mode. A dual press of a `TwinButton` held for 5 seconds works like this, with
`ab_hold_time` as own hold time of the dual press (a shorter dual press is a normal short press):

```yaml
  SkipTwin:
    type: TwinButton
    kwargs:
      a: 20
      b: 21
      hold_time: 0.8
      hold_repeat: true
      ab_hold_time: 5.0
    actions:
      on_short_press_a:  { alias: next_song }
      on_short_press_b:  { alias: prev_song }
      on_short_press_ab: { alias: toggle }
      on_long_press_ab:  { package: bluetooth, plugin: pairing, method: start_pairing }
```

Note that with a long dual press configured, the short dual press (play/pause) happens when the buttons are released,
not when the second one is pressed.

## Configuration

```yaml
playerbluetooth:
  enable: true
  status_poll_interval: 1.0
  connected_sound: ../../resources/audio/bluetooth_connected.wav
  pairing_sound: ../../resources/audio/bluetooth_pairing.wav
```

## Limits

- With `pulse.toggle_on_connect: true` every new audio device that appears in PulseAudio switches the output to the
  secondary output of the audio configuration. If none is configured, or its sink does not exist (for example a phone
  that streams to the Jukebox), the Jukebox only logs "Could not set output" or "Sink index ... out of range" and keeps
  the current output. If a secondary output (e.g. a Bluetooth speaker) is configured and its sink exists, a connecting
  phone may switch to it. Set `toggle_on_connect: false` if you use the Jukebox as Bluetooth speaker only.
- Seeking is not possible (AVRCP has no seek command).
- *Second swipe: restart* sends "previous" to the phone, which restarts the song (or goes back one song).
- Whether title, artist and shuffle/repeat arrive depends on the phone's player.
- Several phones: the first one that plays is followed.
- The adapter of the Raspberry Pi 3 shares its antenna with WLAN. Under load the sound can stutter.
