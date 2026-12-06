"""
Player backend for music a phone streams to the Jukebox over Bluetooth (A2DP) and controls via AVRCP
"""
import logging
import threading
import time
from typing import Any, Callable, Dict, Optional

from components.player.backend import ExternalPlayerBackend
from .bluez import BluezError

logger = logging.getLogger('jb.playerbluetooth')

#: Polls without a Bluetooth player (phone disconnected or closed its player) before control goes back to MPD
_LOST_POLLS_LIMIT = 2


def map_player_to_status(props: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Convert the properties of a BlueZ ``MediaPlayer1`` into a status dict using the MPD keys the WebUI understands

    Time values are in seconds, flags are the strings '0' / '1' as with MPD.
    """
    if not props:
        return {'state': 'stop'}
    bluez_status = props.get('Status', 'stopped')
    if bluez_status in ('playing', 'forward-seek', 'reverse-seek'):
        state = 'play'
    elif bluez_status == 'paused':
        state = 'pause'
    else:
        state = 'stop'
    track = props.get('Track') or {}
    repeat = props.get('Repeat', 'off')
    return {
        'state': state,
        'elapsed': (props.get('Position') or 0) / 1000,
        'duration': (track.get('Duration') or 0) / 1000,
        'title': track.get('Title', ''),
        'artist': track.get('Artist', ''),
        'album': track.get('Album', ''),
        'file': '',
        'random': '0' if props.get('Shuffle', 'off') == 'off' else '1',
        'repeat': '0' if repeat == 'off' else '1',
        'single': '1' if repeat == 'singletrack' else '0',
        'source': 'bluetooth',
        'device': props.get('DeviceName', ''),
    }


class BluetoothBackend(ExternalPlayerBackend):
    """
    External player backend for a phone that streams music to the Jukebox over Bluetooth

    The audio itself reaches the speakers through PulseAudio without our help. This backend takes care of the control:
    it notices when the phone starts playing, makes the transport commands of ``player.ctrl`` (play, pause, next,
    previous, e.g. from GPIO buttons) work on the phone, and publishes the track information.

    :param client: A :class:`components.playerbluetooth.bluez.BluezMediaClient` (or compatible)
    :param player_ctrl: The MPD player plugin (``player.ctrl``) that hands over control to this backend
    :param publish: Function ``publish(topic, payload)`` for status publishing
    :param clock: Time source in seconds, replaceable for tests
    :param takeover_cooldown: Seconds after our own stop in which a phone that still reports 'playing' is not taken
        over again
    :param on_connected: Called with the device name when a device connects (not for devices that were already
        connected when the first status was read)
    """
    name = 'bluetooth'

    def __init__(self, client, player_ctrl, publish: Callable[[str, Dict[str, Any]], None],
                 clock: Callable[[], float] = time.monotonic, takeover_cooldown: float = 5.0,
                 on_connected: Optional[Callable[[str], None]] = None):
        self._client = client
        self._player_ctrl = player_ctrl
        self._publish = publish
        self._clock = clock
        self._takeover_cooldown = takeover_cooldown
        self._on_connected = on_connected
        self._known_connected: Optional[set] = None
        self._cooldown_until = 0.0
        self._lock = threading.RLock()
        self._path: Optional[str] = None
        self._last_status: Dict[str, Any] = {'state': 'stop'}
        self._idle_state: Optional[str] = None
        self._lost_polls = 0
        self._unavailable_logged = False

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _is_active(self) -> bool:
        return self._player_ctrl is not None and self._player_ctrl.active_backend is self

    def _snapshot(self):
        """Players and connected devices. ``connected`` is None if BlueZ cannot be read"""
        try:
            players, connected = self._client.snapshot()
        except BluezError as e:
            if not self._unavailable_logged:
                logger.info(f"Bluetooth media players cannot be read: {e}")
                self._unavailable_logged = True
            return {}, None
        self._unavailable_logged = False
        return players, connected

    def _read_players(self) -> Dict[str, Dict[str, Any]]:
        return self._snapshot()[0]

    def _note_connections(self, connected: Optional[Dict[str, str]]) -> None:
        """Tell the owner about devices that connected since the last look. The very first look only takes note"""
        if connected is None:
            return
        known, self._known_connected = self._known_connected, set(connected)
        if known is None or self._on_connected is None:
            return
        new = sorted(name for path, name in connected.items() if path not in known)
        if new:
            logger.info(f"Bluetooth device connected: {', '.join(new)}")
            try:
                self._on_connected(new[0])
            except Exception as e:  # noqa: BLE001 - a failing notification must not stop the status polling
                logger.error(f"Notification about the connected device failed: {e.__class__.__name__}: {e}")

    def _select(self, players: Dict[str, Dict[str, Any]]) -> Optional[str]:
        """The player to follow: the one we know, else one that is playing, else any"""
        if self._path in players:
            return self._path
        for path, props in players.items():
            if props.get('Status') == 'playing':
                return path
        return next(iter(players), None)

    def _command(self, method: str) -> None:
        path = self._path
        if path is None:
            path = self._select(self._read_players())
        if path is None:
            logger.warning(f"Bluetooth '{method}': no phone with a media player connected")
            return
        try:
            self._client.command(path, method)
        except BluezError as e:
            logger.error(f"Bluetooth '{method}' failed: {e}")

    def _set_property(self, name: str, value: str) -> None:
        if self._path is None:
            logger.warning(f"Bluetooth '{name}': no phone with a media player connected")
            return
        try:
            self._client.set_property(self._path, name, value)
        except BluezError as e:
            logger.error(f"Bluetooth setting {name} failed: {e}")

    # ------------------------------------------------------------------
    # ExternalPlayerBackend interface
    # ------------------------------------------------------------------
    def play(self) -> None:
        self._command('Play')

    def stop(self) -> None:
        # Called when MPD starts playing: pause the phone. Its status may lag behind, so do not take over again at once
        self._cooldown_until = self._clock() + self._takeover_cooldown
        self._command('Pause')
        with self._lock:
            self._last_status = {'state': 'stop'}

    def pause(self, state: int = 1) -> None:
        self._command('Pause' if state else 'Play')

    def toggle(self) -> None:
        self._command('Pause' if self._last_status.get('state') == 'play' else 'Play')

    def restart(self) -> None:
        # AVRCP knows no 'start playlist again': "previous" restarts the song (or goes back one, shortly after its start)
        self._command('Previous')

    def next(self) -> None:
        self._command('Next')

    def prev(self) -> None:
        self._command('Previous')

    def seek(self, new_time: Any) -> None:
        logger.warning("Seeking is not possible for music streamed over Bluetooth")

    def shuffle(self, option: str = 'toggle') -> None:
        if option == 'toggle':
            state = self._last_status.get('random') != '1'
        elif option == 'enable':
            state = True
        elif option == 'disable':
            state = False
        else:
            logger.error(f"'{option}' does not exist for 'shuffle'")
            return
        self._set_property('Shuffle', 'alltracks' if state else 'off')

    def repeat(self, option: str = 'toggle') -> None:
        repeat_on = self._last_status.get('repeat') == '1'
        single_on = self._last_status.get('single') == '1'
        if option == 'toggle':
            mode = 'alltracks' if not repeat_on else ('singletrack' if not single_on else 'off')
        elif option == 'toggle_repeat':
            mode = 'off' if repeat_on else 'alltracks'
        elif option == 'toggle_repeat_single':
            mode = 'off' if single_on else 'singletrack'
        elif option == 'enable_repeat':
            mode = 'alltracks'
        elif option == 'enable_repeat_single':
            mode = 'singletrack'
        elif option == 'disable':
            mode = 'off'
        else:
            logger.error(f"'{option}' does not exist for 'repeat'")
            return
        self._set_property('Repeat', mode)

    def playerstatus(self) -> Dict[str, Any]:
        return self._last_status

    # ------------------------------------------------------------------
    # Status polling
    # ------------------------------------------------------------------
    def poll_status(self) -> None:
        """
        Read the phone's player and publish its status. Called periodically by a timer.

        While MPD is in control: if the phone *starts* playing, take control (MPD is paused). While this backend is in
        control: if the phone's player is gone for a while (disconnected), hand control back to MPD.
        """
        if self._player_ctrl is None:
            return
        players, connected = self._snapshot()
        self._note_connections(connected)
        path = self._select(players)
        props = players.get(path) if path is not None else None

        if self._is_active():
            self._poll_active(path, props)
        else:
            self._poll_idle(path, props)

    def _poll_active(self, path: Optional[str], props: Optional[Dict[str, Any]]) -> None:
        if props is None:
            self._lost_polls += 1
            if self._lost_polls >= _LOST_POLLS_LIMIT:
                logger.info("Bluetooth media player is gone. Handing control back to MPD")
                with self._lock:
                    self._last_status = {'state': 'stop'}
                    self._path = None
                self._lost_polls = 0
                self._idle_state = None
                self._player_ctrl.backend_stopped(self)
            return
        self._lost_polls = 0
        status = map_player_to_status(props)
        with self._lock:
            self._path = path
            self._last_status = status
        self._publish('playerstatus', status)

    def _poll_idle(self, path: Optional[str], props: Optional[Dict[str, Any]]) -> None:
        bluez_status = props.get('Status') if props else None
        previous, self._idle_state = self._idle_state, bluez_status
        # Only the change to 'playing' counts: a phone that keeps playing after our own pause must not take over again
        if bluez_status != 'playing' or previous == 'playing' or self._clock() < self._cooldown_until:
            return
        status = map_player_to_status(props)
        with self._lock:
            self._path = path
            self._last_status = status
        self._lost_polls = 0
        logger.info(f"'{status['device']}' started playing over Bluetooth. Taking over playback control")
        self._player_ctrl.backend_started(self)
        self._publish('playerstatus', status)
