"""
Configuration of the Spotify support through RPC (used by the Web App's settings page)

Provides ``spotify.config``: settings (enable, Client ID), the Spotify login and a status report. Changes take effect
immediately, without restarting the Jukebox.

Not configurable here: the device name. It is also set in the librespot service and shown for information only.
"""
import logging
import os
import re
import threading
from typing import Any, Dict, Optional

import jukebox.plugs as plugs

from . import login

logger = logging.getLogger('jb.playerspotify')

_CLIENT_ID_RE = re.compile(r'^[A-Za-z0-9]+$')


class SpotifyConfig:
    """
    :param cfg: The Jukebox config handler. Section ``playerspotify`` holds the settings
    :param backend: The :class:`~components.playerspotify.backend.SpotifyBackend` to set up
    :param player_ctrl: The MPD player plugin, or None if it is not loaded
    """

    def __init__(self, cfg, backend, player_ctrl):
        self._cfg = cfg
        self._backend = backend
        self._player_ctrl = player_ctrl
        self._lock = threading.RLock()
        self._pending_login = None

    # ------------------------------------------------------------------
    # Settings access
    # ------------------------------------------------------------------
    @property
    def _enabled(self) -> bool:
        return bool(self._cfg.setndefault('playerspotify', 'enable', value=False))

    @property
    def _client_id(self) -> str:
        return str(self._cfg.setndefault('playerspotify', 'client_id', value='') or '')

    @property
    def _redirect_uri(self) -> str:
        return self._cfg.setndefault('playerspotify', 'redirect_uri', value='http://127.0.0.1:8888/callback')

    @property
    def _token_cache(self) -> str:
        return self._cfg.setndefault('playerspotify', 'token_cache', value='../../shared/settings/spotify_token.json')

    def _auth_manager(self):
        return login.create_auth_manager(self._client_id, self._redirect_uri, self._token_cache)

    def _delete_token(self) -> None:
        path = os.path.expanduser(self._token_cache)
        if os.path.exists(path):
            os.remove(path)
            logger.info("Removed Spotify login token")

    # ------------------------------------------------------------------
    # Apply settings
    # ------------------------------------------------------------------
    def apply(self) -> None:
        """Bring the backend in line with the settings: hand back control, then set up the client again if possible"""
        with self._lock:
            self._backend.release()
            self._backend.set_client(None)
            if not self._enabled:
                logger.info("Spotify support is disabled")
                return
            if not self._client_id:
                logger.warning("Spotify is enabled, but no Client ID is set")
                return
            if self._player_ctrl is None:
                logger.error("Spotify needs the player plugin 'player.ctrl', which is not loaded")
                return
            try:
                import spotipy
                auth_manager = self._auth_manager()
                if not login.has_valid_token(auth_manager):
                    logger.warning("Spotify is enabled, but not logged in")
                    return
                self._backend.set_client(spotipy.Spotify(
                    auth_manager=auth_manager, requests_timeout=5,
                    # No automatic retries: on a rate limit response (HTTP 429) the HTTP library would sleep for the
                    # whole time Spotify asks for and block the calling thread. The backend pauses instead.
                    retries=0, status_retries=0))
            except ImportError:
                logger.error("Python package 'spotipy' is not installed. Spotify support not available")
                return
            except Exception as e:
                logger.error(f"Could not set up Spotify: {e.__class__.__name__}: {e}")
                return
            logger.info(f"Spotify support ready, playing on device '{self._backend.device_name}'")

    # ------------------------------------------------------------------
    # RPC
    # ------------------------------------------------------------------
    @plugs.tag
    def get_status(self) -> Dict[str, Any]:
        """
        Settings and state of the Spotify support

        ``state`` is one of ``disabled``, ``no_client_id``, ``login_required``, ``unavailable`` (a requirement is missing,
        see ``reason``) and ``ready``. ``device_found`` tells whether Spotify knows the librespot device (None: unknown).
        """
        with self._lock:
            status: Dict[str, Any] = {
                'enabled': self._enabled,
                'client_id': self._client_id,
                'redirect_uri': self._redirect_uri,
                'device_name': self._backend.device_name,
                'state': 'ready',
                'reason': '',
                'device_found': None,
            }
            if not status['enabled']:
                status['state'] = 'disabled'
            elif not status['client_id']:
                status['state'] = 'no_client_id'
            elif self._player_ctrl is None:
                status.update(state='unavailable', reason="The player plugin is not loaded")
            else:
                try:
                    import spotipy  # noqa: F401
                except ImportError:
                    status.update(state='unavailable', reason="Python package 'spotipy' is not installed")
                else:
                    if not self._backend.is_ready:
                        status['state'] = 'login_required'
            if status['state'] == 'ready':
                status['device_found'] = self._backend.device_visible()
            return status

    @plugs.tag
    def set_settings(self, enable: Optional[bool] = None, client_id: Optional[str] = None) -> Dict[str, Any]:
        """
        Change the settings, save them to the configuration file and apply them

        Changing the Client ID invalidates the login: it has to be done again.

        :param enable: Switch Spotify support on or off. None: leave as it is
        :param client_id: Client ID of your Spotify app. Empty string: remove it. None: leave as it is
        :raises ValueError: if the Client ID contains other characters than letters and digits
        :return: The new status
        """
        with self._lock:
            if client_id is not None:
                client_id = client_id.strip()
                if client_id and not _CLIENT_ID_RE.match(client_id):
                    raise ValueError("A Client ID consists of letters and digits only")
                if client_id != self._client_id:
                    self._delete_token()
                    self._pending_login = None
                    self._cfg.setn('playerspotify', 'client_id', value=client_id)
            if enable is not None:
                self._cfg.setn('playerspotify', 'enable', value=bool(enable))
            self._cfg.save()
            self.apply()
            return self.get_status()

    @plugs.tag
    def start_login(self) -> str:
        """
        First step of the Spotify login: get the link the user has to open to log in and allow access

        Spotify redirects to ``redirect_uri`` afterwards, where nothing can be opened. The user then copies the address
        from the browser and passes it to :meth:`finish_login`.

        :raises ValueError: if no Client ID is set
        """
        with self._lock:
            if not self._client_id:
                raise ValueError("Set the Client ID first")
            self._pending_login = self._auth_manager()
            return login.start_login(self._pending_login)

    @plugs.tag
    def finish_login(self, redirected_url: str) -> Dict[str, Any]:
        """
        Second step of the Spotify login: pass the address the browser was redirected to

        :param redirected_url: The complete address from the browser's address bar after allowing access
        :raises ValueError: if the login was not started, was refused by the user or the address contains no code
        :return: The new status
        """
        with self._lock:
            if self._pending_login is None:
                raise ValueError("Start the login first")
            failed, reason = login.parse_error(redirected_url)
            if failed:
                self._pending_login = None
                raise ValueError(f"Spotify reported: {reason}")
            login.finish_login(self._pending_login, redirected_url)
            self._pending_login = None
            self.apply()
            return self.get_status()

    @plugs.tag
    def logout(self) -> Dict[str, Any]:
        """Remove the Spotify login (token). Spotify support stays configured, but a new login is required"""
        with self._lock:
            self._pending_login = None
            self._delete_token()
            self.apply()
            return self.get_status()
