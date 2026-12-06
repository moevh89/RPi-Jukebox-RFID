# RPi-Jukebox-RFID Version 3
# Copyright (c) See file LICENSE in project root folder

"""
Spotify support via Spotify Connect (librespot) and the Spotify Web API

Plays Spotify content on the Jukebox by controlling a librespot device through the Web API. Playback commands
(play, pause, next, ...) still go to ``player.ctrl``, which forwards them to this backend while Spotify is playing.
Start content with ``spotify.ctrl.play_uri``.

Spotify is switched off by default. Set it up (enable, Client ID, login) on the Web App's settings page, which uses
``spotify.config``, or with ``playerspotify.enable``, ``playerspotify.client_id`` in the configuration file and the tool
``run_spotify_login.py`` for the one-time login. Without a valid login token Spotify stays inactive.
"""

import logging
from typing import Optional

import jukebox.cfghandler
import jukebox.plugs as plugs
import jukebox.publishing as publishing
from jukebox.multitimer import GenericEndlessTimerClass

from .backend import SpotifyBackend
from .config import SpotifyConfig

logger = logging.getLogger('jb.playerspotify')
cfg = jukebox.cfghandler.get_handler('jukebox')

backend: Optional[SpotifyBackend] = None
status_timer: Optional[GenericEndlessTimerClass] = None


@plugs.finalize
def finalize():
    global backend, status_timer

    device_name = cfg.setndefault('playerspotify', 'device_name', value='Phoniebox')
    poll_interval = cfg.setndefault('playerspotify', 'status_poll_interval', value=2.0)
    package = plugs.loaded_as(__name__)

    player_ctrl = plugs.get('player', 'ctrl') if plugs.exists('player', 'ctrl') else None

    # Both plugins are always available, so Spotify can be set up (and switched off again) at runtime from the Web App.
    # The backend does nothing until the settings are complete and the login has been done
    idle_poll_interval = cfg.setndefault('playerspotify', 'idle_poll_interval', value=5.0)
    takeover_cooldown = cfg.setndefault('playerspotify', 'takeover_cooldown', value=15.0)
    backend = SpotifyBackend(None, device_name, player_ctrl,
                             lambda topic, payload: publishing.get_publisher().send(topic, payload),
                             idle_poll_interval=idle_poll_interval, takeover_cooldown=takeover_cooldown)
    plugs.register(backend, name='ctrl', package=package)
    config = SpotifyConfig(cfg, backend, player_ctrl)
    plugs.register(config, name='config', package=package)
    if player_ctrl is not None:
        player_ctrl.register_backend(backend)
    config.apply()

    status_timer = GenericEndlessTimerClass(f"{package}.timer_status", poll_interval, backend.poll_status)
    status_timer.start()


@plugs.atexit
def atexit(**ignored_kwargs):
    if status_timer is not None:
        status_timer.cancel()
        return status_timer.timer_thread
