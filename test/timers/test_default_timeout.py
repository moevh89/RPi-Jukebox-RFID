""" Tests for remembering the wait time a timer was started with as its default timeout
"""
import sys
import unittest
from unittest.mock import MagicMock

# zmq is hard to install for CI (see issue #2050): mock the publisher
sys.modules['jukebox.publishing'] = MagicMock()

import jukebox.plugs as plugs  # noqa: E402

# Do not try to register the plugin package on import
plugs.finalize = lambda f: f
plugs.atexit = lambda f: f

import components.timers as timers  # noqa: E402
from components.timers.volume_fadeout_shutdown_timer import VolumeFadoutAndShutdown, VolumeFadeoutError  # noqa: E402
from jukebox.multitimer import GenericTimerClass  # noqa: E402


class FakeCfg:
    def __init__(self):
        self.data = {}
        self.saved = 0

    def setn(self, *keys, value):
        node = self.data
        for key in keys[:-1]:
            node = node.setdefault(key, {})
        node[keys[-1]] = value

    def setndefault(self, *keys, value):
        node = self.data
        for key in keys[:-1]:
            node = node.setdefault(key, {})
        return node.setdefault(keys[-1], value)

    def save(self, *args, **kwargs):
        self.saved += 1


class TestRememberDefaultTimeout(unittest.TestCase):
    def setUp(self):
        self.cfg = FakeCfg()
        orig = timers.cfg
        timers.cfg = self.cfg
        self.addCleanup(setattr, timers, 'cfg', orig)

    def test_stores_and_saves(self):
        timers.remember_default_timeout('shutdown')(1800.0)
        self.assertEqual(self.cfg.data['timers']['shutdown']['default_timeout_sec'], 1800)
        self.assertEqual(self.cfg.saved, 1)

    def test_ignores_empty_or_invalid(self):
        for value in (None, 0, -5):
            timers.remember_default_timeout('shutdown')(value)
        self.assertEqual(self.cfg.data, {})
        self.assertEqual(self.cfg.saved, 0)


class TestGenericTimerHook(unittest.TestCase):
    def setUp(self):
        self.hook = MagicMock()
        self.timer = GenericTimerClass('t', 3600, lambda: None, on_new_wait_seconds=self.hook)
        self.addCleanup(self.timer.cancel)

    def test_start_with_wait_time_calls_hook(self):
        self.timer.start(600)
        self.hook.assert_called_once_with(600)
        self.assertEqual(self.timer.get_timeout(), 600)

    def test_start_without_wait_time_does_not(self):
        self.timer.start()
        self.hook.assert_not_called()

    def test_start_of_running_timer_is_ignored(self):
        self.timer.start(600)
        self.timer.start(900)
        self.hook.assert_called_once_with(600)

    def test_failing_hook_does_not_prevent_start(self):
        self.hook.side_effect = RuntimeError('disk full')
        self.timer.start(600)
        self.assertTrue(self.timer.is_alive())

    def test_without_hook(self):
        timer = GenericTimerClass('t2', 3600, lambda: None)
        self.addCleanup(timer.cancel)
        timer.start(600)
        self.assertTrue(timer.is_alive())


class TestFadeoutTimer(unittest.TestCase):
    def setUp(self):
        self.cfg = FakeCfg()
        import components.timers.volume_fadeout_shutdown_timer as module
        orig = module.cfg
        module.cfg = self.cfg
        self.addCleanup(setattr, module, 'cfg', orig)
        self.hook = MagicMock()
        self.timer = VolumeFadoutAndShutdown('fade', on_new_duration=self.hook)
        self.addCleanup(self.timer.cancel)

    def test_reports_default_while_stopped(self):
        self.assertEqual(self.timer.get_state()['wait_seconds'], 600)

    def test_start_with_duration_updates_default_and_calls_hook(self):
        self.timer.start(1200)
        self.hook.assert_called_once_with(1200)
        self.assertEqual(self.timer.default_timeout, 1200)
        self.assertEqual(self.timer.get_state()['wait_seconds'], 1200)
        self.timer.cancel()
        self.assertEqual(self.timer.get_state()['wait_seconds'], 1200)

    def test_start_without_duration_keeps_default(self):
        self.timer.start()
        self.hook.assert_not_called()
        self.assertEqual(self.timer.default_timeout, 600)

    def test_too_short_duration_is_not_remembered(self):
        with self.assertRaises(VolumeFadeoutError):
            self.timer.start(30)
        self.hook.assert_not_called()
        self.assertEqual(self.timer.default_timeout, 600)


class TestFinalizeWiring(unittest.TestCase):
    """The timers created by the plugin remember the wait time they are started with"""
    def setUp(self):
        from unittest.mock import patch
        self.cfg = FakeCfg()
        for target, value in (('cfg', self.cfg), ('plugin', MagicMock()), ('IdleShutdownTimer', MagicMock())):
            patcher = patch.object(timers, target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        timers.plugin.loaded_as.return_value = 'timers'
        timers.finalize()
        self.addCleanup(timers.timer_shutdown.cancel)
        self.addCleanup(timers.timer_stop_player.cancel)

    def test_shutdown_timer(self):
        timers.timer_shutdown.start(900)
        self.assertEqual(self.cfg.data['timers']['shutdown']['default_timeout_sec'], 900)

    def test_stop_player_timer(self):
        timers.timer_stop_player.start(1200)
        self.assertEqual(self.cfg.data['timers']['stop_player']['default_timeout_sec'], 1200)

    def test_fade_timer(self):
        import components.timers.volume_fadeout_shutdown_timer as module
        from unittest.mock import patch
        with patch.object(module, 'cfg', self.cfg):
            timers.timer_fade_volume.start(1500)
            timers.timer_fade_volume.cancel()
        self.assertEqual(self.cfg.data['timers']['volume_fadeout']['default_timeout_sec'], 1500)
