# RPi-Jukebox-RFID Version 3
# Copyright (c) See file LICENSE in project root folder

"""
Spotify support via Spotify Connect (librespot) and the Spotify Web API

Plays Spotify content on the Jukebox by controlling a librespot device through the Web API. Playback commands
(play, pause, next, ...) still go to ``player.ctrl``, which forwards them to this backend while Spotify is playing.
Start content with ``spotify.ctrl.play_uri``.

The plugin is disabled by default. Enable it with ``playerspotify.enable: true`` and set ``client_id``.
The one-time login that creates the token cache is a separate step; without a valid token the plugin stays inactive.
"""

import logging
import os
from typing import Optional

import jukebox.cfghandler
import jukebox.plugs as plugs
import jukebox.publishing as publishing
from jukebox.multitimer import GenericEndlessTimerClass

from .backend import SpotifyBackend

logger = logging.getLogger('jb.playerspotify')
cfg = jukebox.cfghandler.get_handler('jukebox')

# Permissions requested from the user. Changing these requires a new login (token cache is checked against them)
SPOTIFY_SCOPE = 'user-read-playback-state user-modify-playback-state'

backend: Optional[SpotifyBackend] = None
status_timer: Optional[GenericEndlessTimerClass] = None


def _create_client(client_id: str, redirect_uri: str, token_cache: str):
    """
    Create a spotipy client from the cached login token

    Returns None if there is no valid token. We must not let spotipy start an interactive login here, as there is
    nobody to answer it on a headless Jukebox.
    """
    import spotipy
    from spotipy.cache_handler import CacheFileHandler
    from spotipy.oauth2 import SpotifyPKCE

    cache_handler = CacheFileHandler(cache_path=os.path.expanduser(token_cache))
    auth_manager = SpotifyPKCE(client_id=client_id, redirect_uri=redirect_uri, scope=SPOTIFY_SCOPE,
                               cache_handler=cache_handler, open_browser=False)
    if auth_manager.validate_token(cache_handler.get_cached_token()) is None:
        return None
    return spotipy.Spotify(auth_manager=auth_manager, requests_timeout=5, retries=1)


@plugs.finalize
def finalize():
    global backend, status_timer

    if not cfg.setndefault('playerspotify', 'enable', value=False):
        logger.info("Spotify support is disabled (playerspotify.enable)")
        return

    client_id = cfg.setndefault('playerspotify', 'client_id', value='')
    redirect_uri = cfg.setndefault('playerspotify', 'redirect_uri', value='http://127.0.0.1:8888/callback')
    token_cache = cfg.setndefault('playerspotify', 'token_cache', value='../../shared/settings/spotify_token.json')
    device_name = cfg.setndefault('playerspotify', 'device_name', value='Phoniebox')
    poll_interval = cfg.setndefault('playerspotify', 'status_poll_interval', value=2.0)

    if not client_id:
        logger.error("Spotify enabled but playerspotify.client_id is not set. Spotify support not available")
        return
    if not plugs.exists('player', 'ctrl'):
        logger.error("Spotify needs the player plugin 'player.ctrl', which is not loaded")
        return

    try:
        client = _create_client(client_id, redirect_uri, token_cache)
    except ImportError:
        logger.error("Python package 'spotipy' is not installed. Spotify support not available")
        return
    except Exception as e:
        logger.error(f"Could not set up Spotify login: {e.__class__.__name__}: {e}")
        return
    if client is None:
        logger.error(f"No valid Spotify login token found in '{token_cache}'. Run the Spotify login first")
        return

    player_ctrl = plugs.get('player', 'ctrl')
    backend = SpotifyBackend(client, device_name, player_ctrl,
                             lambda topic, payload: publishing.get_publisher().send(topic, payload))
    plugs.register(backend, name='ctrl', package=plugs.loaded_as(__name__))
    player_ctrl.register_backend(backend)

    status_timer = GenericEndlessTimerClass(f"{plugs.loaded_as(__name__)}.timer_status",
                                            poll_interval, backend.poll_status)
    status_timer.start()
    logger.info(f"Spotify support ready, playing on device '{device_name}'")


@plugs.atexit
def atexit(**ignored_kwargs):
    if status_timer is not None:
        status_timer.cancel()
        return status_timer.timer_thread
