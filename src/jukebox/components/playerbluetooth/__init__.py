# RPi-Jukebox-RFID Version 3
# Copyright (c) See file LICENSE in project root folder

"""
Control of music streamed from a phone over Bluetooth

The Jukebox acts as Bluetooth speaker: a phone paired with it plays music, PulseAudio sends it to the speakers. This
plugin adds the control. As soon as the phone starts playing, playback commands of ``player.ctrl`` (play, pause, next,
previous, shuffle, repeat, e.g. from GPIO buttons) go to the phone via AVRCP, and title and artist show up in the
player. Volume is not affected, it always acts on the Jukebox's audio output.

Needs the Python package ``jeepney`` and a running BlueZ (``bluetooth.service``). Without them the plugin does nothing.
The pairing mode (``bluetooth.pairing.start_pairing``, a button in the Web App's settings) makes the Jukebox visible
for a few minutes so a phone can pair with it. A sound tells when the pairing mode starts and when a device connects
(``playerbluetooth.pairing_sound`` and ``playerbluetooth.connected_sound``, empty means silent). While it is on, the status
LED pulses (see ``gpio.status_led_pulse``).

Switch it off with ``playerbluetooth.enable: false``.
"""

import logging
from typing import Optional

import jukebox.cfghandler
import jukebox.plugs as plugs
import jukebox.publishing as publishing
from jukebox.multitimer import GenericEndlessTimerClass

from .backend import BluetoothBackend
from .bluez import BluezMediaClient
from .pairing import BluetoothPairing

logger = logging.getLogger('jb.playerbluetooth')
cfg = jukebox.cfghandler.get_handler('jukebox')


def play_sound(setting: str) -> None:
    """Play the sound file configured as ``playerbluetooth.<setting>`` (nothing if it is empty)"""
    path = cfg.getn('playerbluetooth', setting, default=None)
    if path:
        plugs.call_ignore_errors('jingle', 'play', args=[path], as_thread=True, thread_name='BluetoothSound')


def pulse_status_led(pulse: bool) -> None:
    """Let the status LED pulse while the pairing mode is on (nothing if there is no status LED)"""
    if plugs.exists('gpio', 'status_led_pulse'):
        plugs.call_ignore_errors('gpio', 'status_led_pulse', args=[pulse])


backend: Optional[BluetoothBackend] = None
pairing: Optional[BluetoothPairing] = None
client: Optional[BluezMediaClient] = None
status_timer: Optional[GenericEndlessTimerClass] = None


@plugs.finalize
def finalize():
    global backend, client, pairing, status_timer

    if not cfg.setndefault('playerbluetooth', 'enable', value=True):
        logger.info("Bluetooth player control is switched off")
        return
    try:
        import jeepney  # noqa: F401
    except ImportError:
        logger.warning("Python package 'jeepney' is missing: Bluetooth player control is not available")
        return
    if not plugs.exists('player', 'ctrl'):
        logger.warning("No player.ctrl plugin: Bluetooth player control is not available")
        return

    poll_interval = cfg.setndefault('playerbluetooth', 'status_poll_interval', value=1.0)
    cfg.setndefault('playerbluetooth', 'connected_sound', value='../../resources/audio/bluetooth_connected.wav')
    cfg.setndefault('playerbluetooth', 'pairing_sound', value='../../resources/audio/bluetooth_pairing.wav')
    package = plugs.loaded_as(__name__)
    player_ctrl = plugs.get('player', 'ctrl')

    client = BluezMediaClient()
    backend = BluetoothBackend(client, player_ctrl,
                               lambda topic, payload: publishing.get_publisher().send(topic, payload),
                               on_connected=lambda name: play_sound('connected_sound'))
    plugs.register(backend, name='ctrl', package=package)
    pairing = BluetoothPairing(client, on_started=lambda: (pulse_status_led(True), play_sound('pairing_sound')),
                               on_stopped=lambda: pulse_status_led(False))
    plugs.register(pairing, name='pairing', package=package)
    player_ctrl.register_backend(backend)

    status_timer = GenericEndlessTimerClass(f"{package}.timer_status", poll_interval, backend.poll_status)
    status_timer.start()


@plugs.atexit
def atexit(**ignored_kwargs):
    if pairing is not None:
        pairing.stop_pairing()
    if status_timer is not None:
        status_timer.cancel()
    if client is not None:
        client.close()
    if status_timer is not None:
        return status_timer.timer_thread
