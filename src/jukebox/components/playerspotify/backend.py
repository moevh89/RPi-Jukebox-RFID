"""
Spotify backend: Spotify Connect (librespot as playback device) controlled through the Spotify Web API

librespot is the playback device on the Jukebox. This module does not play audio, it tells Spotify via Web API which
content the device shall play and relays transport commands and the playback status.
"""
import logging
import re
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from components.player.backend import ExternalPlayerBackend
import jukebox.plugs as plugs

logger = logging.getLogger('jb.playerspotify')

_URI_RE = re.compile(r'^spotify:(track|album|playlist|artist|show|episode):([A-Za-z0-9]+)$')
_URL_RE = re.compile(r'^https?://open\.spotify\.com/(?:intl-[a-z]+/)?'
                     r'(track|album|playlist|artist|show|episode)/([A-Za-z0-9]+)')

# Kinds that are started as a context (list of tracks), all others are started as single item
_CONTEXT_KINDS = ('album', 'playlist', 'artist', 'show')

# Spotify returns at most 50 playlists per request. Stop at a sane total, so a huge library cannot block the RPC call
_PLAYLISTS_PAGE_SIZE = 50
_PLAYLISTS_MAX = 500

# Number of consecutive polls without our device playing before control is handed back to MPD
_LOST_POLLS_LIMIT = 3


# Pause after a rate limit response (HTTP 429) without a usable Retry-After header, in seconds
_RATE_LIMIT_DEFAULT_PAUSE = 30


class SpotifyError(Exception):
    pass


class SpotifyRateLimited(SpotifyError):
    """Spotify asked us to slow down (HTTP 429). No requests are sent until the pause is over"""


def retry_after_seconds(error: Exception) -> Optional[float]:
    """Pause in seconds requested by a Spotify rate limit error (HTTP 429), None for any other error"""
    if getattr(error, 'http_status', None) != 429:
        return None
    try:
        pause = float((getattr(error, 'headers', None) or {}).get('Retry-After'))
    except (TypeError, ValueError):
        return _RATE_LIMIT_DEFAULT_PAUSE
    return max(pause, 1.0)


def parse_spotify_uri(text: str) -> Tuple[str, str]:
    """
    Accept a Spotify URI (``spotify:playlist:<id>``) or an open.spotify.com URL

    :return: Tuple of (kind, normalized URI)
    :raises ValueError: If ``text`` is neither
    """
    text = (text or '').strip()
    for regex in (_URI_RE, _URL_RE):
        match = regex.match(text)
        if match:
            kind, item_id = match.groups()
            return kind, f"spotify:{kind}:{item_id}"
    raise ValueError(f"Not a Spotify URI or URL: '{text}'")


def map_playback_to_status(playback: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Convert a Spotify Web API playback object into a status dict using the MPD keys the WebUI understands

    Time values are in seconds, flags are the strings '0' / '1' as with MPD.
    """
    if not playback:
        return {'state': 'stop'}
    item = playback.get('item') or {}
    if item.get('artists'):
        artist = ', '.join(a.get('name', '') for a in item['artists'])
    else:
        artist = (item.get('show') or {}).get('publisher') or (item.get('show') or {}).get('name', '')
    album = item.get('album') or item.get('show') or {}
    images = album.get('images') or []
    repeat_state = playback.get('repeat_state', 'off')
    status = {
        'state': 'play' if playback.get('is_playing') else 'pause',
        'elapsed': (playback.get('progress_ms') or 0) / 1000,
        'duration': (item.get('duration_ms') or 0) / 1000,
        'title': item.get('name', ''),
        'artist': artist,
        'album': album.get('name', ''),
        'file': item.get('uri', ''),
        'songid': item.get('id', ''),
        'random': '1' if playback.get('shuffle_state') else '0',
        'repeat': '1' if repeat_state in ('context', 'track') else '0',
        'single': '1' if repeat_state == 'track' else '0',
        'source': 'spotify',
    }
    if images:
        status['coverart'] = images[0].get('url', '')
    return status


class SpotifyBackend(ExternalPlayerBackend):
    """
    External player backend for Spotify

    :param sp: A ``spotipy.Spotify`` instance (or compatible), or None as long as Spotify is not set up. The client is
        set and removed at runtime with :meth:`set_client`
    :param device_name: Name of the librespot device as shown in Spotify Connect
    :param player_ctrl: The MPD player plugin (``player.ctrl``) that hands over control to this backend
    :param publish: Function ``publish(topic, payload)`` for status publishing
    :param clock: Time source in seconds, replaceable for tests
    :param idle_poll_interval: Seconds between checks whether Spotify was started on our device from outside (e.g. in
        the Spotify app) while Spotify is not in control. 0 switches the check off
    :param takeover_cooldown: Seconds after the Jukebox stopped Spotify itself (e.g. because a local card started) in
        which Spotify is not taken over again. Spotify may still report 'playing' for a moment, which would otherwise
        look like a start from outside. 0 switches the cooldown off
    """
    name = 'spotify'

    def __init__(self, sp, device_name: str, player_ctrl, publish: Callable[[str, Dict[str, Any]], None],
                 clock: Callable[[], float] = time.monotonic, idle_poll_interval: float = 5.0,
                 takeover_cooldown: float = 15.0):
        self._sp = sp
        self._clock = clock
        self._idle_poll_interval = idle_poll_interval
        self._takeover_cooldown = takeover_cooldown
        self._next_idle_poll = 0.0
        self._no_takeover_until = 0.0
        self._pause_until = 0.0
        self._device_name = device_name
        self._player_ctrl = player_ctrl
        self._publish = publish
        self._lock = threading.RLock()
        self._device_id: Optional[str] = None
        self._last_status: Dict[str, Any] = {'state': 'stop'}
        self._lost_polls = 0
        # The content that was started last: (kind, uri). For second swipe detection and restart
        self._last_content: Optional[Tuple[str, str]] = None

    # ------------------------------------------------------------------
    # Setup
    # ------------------------------------------------------------------
    @property
    def device_name(self) -> str:
        return self._device_name

    @property
    def is_ready(self) -> bool:
        """True, if a Spotify client is set, i.e. Spotify is set up and logged in"""
        return self._sp is not None

    def set_client(self, sp) -> None:
        """Set (or with None remove) the Spotify client. The caller must call :meth:`release` before"""
        with self._lock:
            self._sp = sp
            self._device_id = None
            self._lost_polls = 0
            self._last_content = None
            self._pause_until = 0.0

    def release(self) -> None:
        """Stop playback and hand control back to MPD, if Spotify is in control. Used before the client is replaced"""
        if self._is_active():
            self.stop()
            self._player_ctrl.backend_stopped(self)
        with self._lock:
            self._last_status = {'state': 'stop'}
            self._last_content = None

    def device_visible(self) -> Optional[bool]:
        """Is our librespot device known to Spotify? None, if that cannot be determined (not set up, or error)"""
        if self._sp is None or self.rate_limit_pause() > 0:
            return None
        try:
            return any(d.get('name') == self._device_name for d in self._sp.devices().get('devices', []))
        except Exception as e:
            self._note_error(e)
            logger.error(f"Could not read Spotify devices: {e.__class__.__name__}: {e}")
            return None

    # ------------------------------------------------------------------
    # Rate limit
    # ------------------------------------------------------------------
    def rate_limit_pause(self) -> float:
        """Seconds left until requests are allowed again after Spotify rate limited us, 0 if there is no pause"""
        return max(0.0, self._pause_until - self._clock())

    def _note_error(self, error: Exception) -> None:
        """If the error is a rate limit response, stop sending requests for the time Spotify asked for"""
        pause = retry_after_seconds(error)
        if pause is not None:
            self._pause_until = self._clock() + pause
            logger.warning(f"Spotify rate limit reached. No requests for {pause:.0f} s")

    def _check_rate_limit(self) -> None:
        pause = self.rate_limit_pause()
        if pause > 0:
            raise SpotifyRateLimited(f"Spotify rate limit reached, try again in {pause:.0f} s")

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _find_device_id(self) -> str:
        """Look up the id of our librespot device. Ids change when librespot restarts, so cache only until failure"""
        with self._lock:
            if self._sp is None:
                raise SpotifyError("Spotify is not set up (enable it and log in)")
            self._check_rate_limit()
            if self._device_id is not None:
                return self._device_id
            devices = self._sp.devices().get('devices', [])
            for device in devices:
                if device.get('name') == self._device_name:
                    self._device_id = device['id']
                    logger.debug(f"Found Spotify device '{self._device_name}'")
                    return self._device_id
        known = [d.get('name') for d in devices]
        raise SpotifyError(f"Spotify device '{self._device_name}' not found (available: {known}). "
                           f"Is librespot running and is it using that name?")

    def _command(self, method: str, *args, **kwargs):
        """
        Run a Web API command (name of a spotipy method) on our device

        Errors are logged and swallowed, the device id is re-resolved next time.
        """
        try:
            return getattr(self._sp, method)(*args, device_id=self._find_device_id(), **kwargs)
        except Exception as e:
            self._note_error(e)
            self._device_id = None
            logger.error(f"Spotify command failed: {e.__class__.__name__}: {e}")
            return None

    def _is_active(self) -> bool:
        return self._player_ctrl is not None and getattr(self._player_ctrl, 'active_backend', None) is self

    # ------------------------------------------------------------------
    # RPC: start content
    # ------------------------------------------------------------------
    @plugs.tag
    def play_uri(self, uri: str) -> None:
        """
        Play a Spotify album, playlist, artist, show, track or episode on the Jukebox

        :param uri: Spotify URI (``spotify:playlist:...``) or open.spotify.com URL
        """
        kind, uri = parse_spotify_uri(uri)
        if self._sp is None or self._player_ctrl is None:
            logger.error(f"Cannot play '{uri}': Spotify is not set up (enable it and log in)")
            return
        # Second swipe: the same content is already under Spotify's control. Spotify has no 'stopped' state,
        # a finished or lost session hands control back to MPD (see poll_status), then it is a first swipe
        if self._is_active() and self._last_content == (kind, uri):
            if self._player_ctrl.handle_second_swipe(stopped=False):
                return
        if not self._start(kind, uri):
            return
        self._lost_polls = 0
        self._player_ctrl.backend_started(self)

    @plugs.tag
    def list_playlists(self) -> List[Dict[str, Any]]:
        """
        The playlists of the logged-in user (own, followed and collaborative ones), for selecting one for a card

        Each entry has ``name``, ``uri``, ``owner``, ``tracks`` (number of tracks, None if unknown) and ``image``
        (URL of a cover image, empty if there is none).

        :raises SpotifyError: if Spotify is not set up
        """
        if self._sp is None:
            raise SpotifyError("Spotify is not set up (enable it and log in)")
        self._check_rate_limit()
        playlists: List[Dict[str, Any]] = []
        offset = 0
        while len(playlists) < _PLAYLISTS_MAX:
            try:
                page = self._sp.current_user_playlists(limit=_PLAYLISTS_PAGE_SIZE, offset=offset)
            except Exception as e:
                self._note_error(e)
                raise
            for item in page.get('items') or []:
                if not item or not item.get('uri'):  # Spotify may return empty entries
                    continue
                images = item.get('images') or []
                # The track count is a nested object whose name differs between API versions
                tracks = (item.get('tracks') or item.get('items') or {}).get('total')
                playlists.append({
                    'name': item.get('name', ''),
                    'uri': item['uri'],
                    'owner': (item.get('owner') or {}).get('display_name', ''),
                    'tracks': tracks,
                    'image': images[0].get('url', '') if images else '',
                })
            if not page.get('next'):
                break
            offset += _PLAYLISTS_PAGE_SIZE
        return playlists[:_PLAYLISTS_MAX]

    def _start(self, kind: str, uri: str) -> bool:
        """Start content on our device and remember it. Returns False (and logs) if that failed"""
        try:
            device_id = self._find_device_id()
            if kind in _CONTEXT_KINDS:
                self._sp.start_playback(device_id=device_id, context_uri=uri)
            else:
                self._sp.start_playback(device_id=device_id, uris=[uri])
        except Exception as e:
            self._note_error(e)
            self._device_id = None
            logger.error(f"Could not play '{uri}': {e.__class__.__name__}: {e}")
            return False
        logger.info(f"Playing {uri} on '{self._device_name}'")
        self._last_content = (kind, uri)
        return True

    # ------------------------------------------------------------------
    # ExternalPlayerBackend interface
    # ------------------------------------------------------------------
    def play(self) -> None:
        self._command('start_playback')

    def restart(self) -> None:
        content = self._last_content
        if content is not None:
            self._start(*content)

    def stop(self) -> None:
        # Spotify knows no stop, only pause
        self._no_takeover_until = self._clock() + self._takeover_cooldown
        self._command('pause_playback')

    def pause(self, state: int = 1) -> None:
        if state:
            self._command('pause_playback')
        else:
            self._command('start_playback')

    def toggle(self) -> None:
        if self._last_status.get('state') == 'play':
            self._command('pause_playback')
        else:
            self._command('start_playback')

    def next(self) -> None:
        self._command('next_track')

    def prev(self) -> None:
        self._command('previous_track')

    def seek(self, new_time: Any) -> None:
        self._command('seek_track', int(float(new_time) * 1000))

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
        self._command('shuffle', state)

    def repeat(self, option: str = 'toggle') -> None:
        # Same options as PlayerMPD.repeat. Spotify: 'off' -> 'context' (repeat all) -> 'track' (repeat single)
        repeat_on = self._last_status.get('repeat') == '1'
        single_on = self._last_status.get('single') == '1'
        if option == 'toggle':
            mode = 'context' if not repeat_on else ('track' if not single_on else 'off')
        elif option == 'toggle_repeat':
            mode = 'off' if repeat_on else 'context'
        elif option == 'toggle_repeat_single':
            mode = 'off' if single_on else 'track'
        elif option == 'enable_repeat':
            mode = 'context'
        elif option == 'enable_repeat_single':
            mode = 'track'
        elif option == 'disable':
            mode = 'off'
        else:
            logger.error(f"'{option}' does not exist for 'repeat'")
            return
        self._command('repeat', mode)

    def playerstatus(self) -> Dict[str, Any]:
        return self._last_status

    # ------------------------------------------------------------------
    # Status polling
    # ------------------------------------------------------------------
    def _take_over_external_playback(self) -> None:
        """
        Take control if Spotify plays on our device although we did not start it, e.g. from the Spotify app

        Only music that is playing is taken over, a paused session is left alone. Checked at most once per
        ``idle_poll_interval`` to spare the Web API request limit.
        """
        if self._player_ctrl is None or self._idle_poll_interval <= 0:
            return
        now = self._clock()
        if now < self._next_idle_poll or now < self._no_takeover_until:
            return
        self._next_idle_poll = now + self._idle_poll_interval
        try:
            playback = self._sp.current_playback()
        except Exception as e:
            self._note_error(e)
            logger.debug(f"Could not check for Spotify playback: {e.__class__.__name__}: {e}")
            return
        device_name = ((playback or {}).get('device') or {}).get('name')
        if not playback or device_name != self._device_name or not playback.get('is_playing'):
            return
        status = map_playback_to_status(playback)
        with self._lock:
            self._last_status = status
            self._last_content = None  # Unknown: a card swipe for it counts as first swipe
        self._lost_polls = 0
        logger.info("Spotify was started on this device from outside. Taking over playback control")
        self._player_ctrl.backend_started(self)
        self._publish('playerstatus', status)

    def poll_status(self) -> None:
        """
        Fetch the playback status and publish it. Called periodically by a timer.

        While MPD is in control, only look from time to time whether Spotify was started on our device from outside
        (see :meth:`_take_over_external_playback`). While Spotify is in control: if our device stops being the playback
        device (e.g. someone switched to a phone, or Spotify closed the idle session), control is handed back to MPD.
        """
        if self._sp is None or self.rate_limit_pause() > 0:
            return
        if not self._is_active():
            self._take_over_external_playback()
            return
        try:
            playback = self._sp.current_playback()
        except Exception as e:
            self._note_error(e)
            logger.error(f"Could not read Spotify playback status: {e.__class__.__name__}: {e}")
            return

        device_name = ((playback or {}).get('device') or {}).get('name')
        if playback is None or device_name != self._device_name:
            self._lost_polls += 1
            if self._lost_polls >= _LOST_POLLS_LIMIT:
                logger.info("Spotify playback no longer on this device. Handing control back to MPD")
                with self._lock:
                    self._last_status = {'state': 'stop'}
                    self._last_content = None
                self._lost_polls = 0
                self._player_ctrl.backend_stopped(self)
            return

        self._lost_polls = 0
        status = map_playback_to_status(playback)
        with self._lock:
            self._last_status = status
        self._publish('playerstatus', status)
