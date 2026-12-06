# RPi-Jukebox-RFID Version 3
# Copyright (c) See file LICENSE in project root folder

import logging
import jukebox.cfghandler
import jukebox.plugs as plugin
from jukebox.multitimer import GenericTimerClass
from .idle_shutdown_timer import IdleShutdownTimer
from .volume_fadeout_shutdown_timer import VolumeFadoutAndShutdown


logger = logging.getLogger('jb.timers')
cfg = jukebox.cfghandler.get_handler('jukebox')


# ---------------------------------------------------------------------------
# Action functions for Timers
# ---------------------------------------------------------------------------
def shutdown():
    logger.info("Shutting down on timer request...")
    plugin.call_ignore_errors('host', 'shutdown')


def stop_player():
    logger.info("Stopping the player on timer request...")
    plugin.call_ignore_errors('player', 'ctrl', 'stop')


def remember_default_timeout(*section):
    """
    Function that stores a timer's wait time as its new default timeout in the configuration file

    The default timeout is what the timer starts with if no wait time is given, and what the Web App offers when a
    timer is set.
    """
    def remember(wait_seconds):
        if wait_seconds is None or wait_seconds <= 0:
            return
        cfg.setn('timers', *section, 'default_timeout_sec', value=int(wait_seconds))
        cfg.save()
    return remember


# ---------------------------------------------------------------------------
# Create the timers
# ---------------------------------------------------------------------------
timer_shutdown: GenericTimerClass
timer_stop_player: GenericTimerClass
timer_fade_volume: VolumeFadoutAndShutdown
timer_idle_shutdown: IdleShutdownTimer


@plugin.finalize
def finalize():
    # Shutdown Timer
    global timer_shutdown
    timeout = cfg.setndefault('timers', 'shutdown', 'default_timeout_sec', value=60 * 60)
    timer_shutdown = GenericTimerClass(f"{plugin.loaded_as(__name__)}.timer_shutdown",
                                       timeout, shutdown,
                                       on_new_wait_seconds=remember_default_timeout('shutdown'))
    timer_shutdown.__doc__ = "Timer for automatic shutdown"
    # Note: Since timer_shutdown is an instance of a class from a different module,
    # auto-registration would register it with that module. Manually set package to this plugin module
    plugin.register(timer_shutdown, name='timer_shutdown', package=plugin.loaded_as(__name__))

    # Stop Playback Timer
    global timer_stop_player
    timeout = cfg.setndefault('timers', 'stop_player', 'default_timeout_sec', value=60 * 60)
    timer_stop_player = GenericTimerClass(f"{plugin.loaded_as(__name__)}.timer_stop_player",
                                          timeout, stop_player,
                                          on_new_wait_seconds=remember_default_timeout('stop_player'))
    timer_stop_player.__doc__ = "Timer for automatic player stop"
    plugin.register(timer_stop_player, name='timer_stop_player', package=plugin.loaded_as(__name__))

    # Volume Fadeout and Shutdown Timer
    global timer_fade_volume
    timer_fade_volume = VolumeFadoutAndShutdown(
        name=f"{plugin.loaded_as(__name__)}.timer_fade_volume",
        on_new_duration=remember_default_timeout('volume_fadeout')
    )
    plugin.register(timer_fade_volume, name='timer_fade_volume', package=plugin.loaded_as(__name__))

    # Idle Timer
    global timer_idle_shutdown
    idle_timeout = cfg.setndefault('timers', 'idle_shutdown', 'timeout_sec', value=0)
    timer_idle_shutdown = IdleShutdownTimer(package=plugin.loaded_as(__name__), idle_timeout=idle_timeout)
    plugin.register(timer_idle_shutdown, name='timer_idle_shutdown', package=plugin.loaded_as(__name__))

    # The idle Timer does work in a little sneaky way
    # Idle is when there are no calls through the plugin module
    # Ahh, but also when music is playing this is not idle...
    # Use setattr to replace plugin._call with a plugin._call that saves last access time

    # Three options:
    # (a) whenever a call happens -> restart timer
    # (b) save last call access time -> when timer times out, check that time with timer and restart if necessary with
    # (c) Sniffer on Publisher -> If nothing happens for ages
    #     Most efficient would be a measure the time in the Publisher and use a callback
    # (d) PubSub starts a Timer with target=shutdown. Timer can reset time via function call
    # delta time

    # MPD


def _timers_present():
    """The timers created by finalize (none of them exists if finalize failed)"""
    names = ('timer_shutdown', 'timer_stop_player', 'timer_fade_volume', 'timer_idle_shutdown')
    return [globals()[name] for name in names if name in globals()]


@plugin.atexit
def atexit(**ignored_kwargs):
    """Stop all timers and return their threads, so the caller can wait for them

    The idle shutdown setting is kept in the configuration: stopping the timers on exit is not a request to disable it.
    """
    threads = []
    for timer in _timers_present():
        if isinstance(timer, IdleShutdownTimer):
            timer.stop_timers()
        else:
            timer.cancel()
        if hasattr(timer, 'timer_threads'):
            threads += timer.timer_threads
        elif getattr(timer, 'timer_thread', None) is not None:
            threads.append(timer.timer_thread)
    return threads
