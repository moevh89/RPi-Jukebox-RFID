""" Tests for the start-up logic and the sounds of the playerbluetooth plugin package
"""
import sys
import unittest
from unittest.mock import MagicMock, patch

# zmq is hard to install for CI (see issue #2050): mock the publisher
sys.modules['jukebox.publishing'] = MagicMock()

import jukebox.plugs as plugs  # noqa: E402

# Do not try to register the plugin package on import
plugs.finalize = lambda f: f
plugs.atexit = lambda f: f

import components.playerbluetooth as plugin  # noqa: E402

CONNECTED = '../../resources/audio/bluetooth_connected.wav'
PAIRING = '../../resources/audio/bluetooth_pairing.wav'


class FakeCfg:
    """Config handler double: a flat dict keyed by the last key"""
    def __init__(self, **values):
        self.data = dict(values)

    def setndefault(self, *keys, value):
        return self.data.setdefault(keys[-1], value)

    def getn(self, *keys, default=None):
        return self.data.get(keys[-1], default)


class TestPlaySound(unittest.TestCase):
    def test_plays_the_configured_file_with_the_jingle_service(self):
        with patch.object(plugin, 'cfg', FakeCfg(connected_sound=CONNECTED)), \
                patch.object(plugin.plugs, 'call_ignore_errors') as call:
            plugin.play_sound('connected_sound')
        call.assert_called_once()
        self.assertEqual(call.call_args.args, ('jingle', 'play'))
        self.assertEqual(call.call_args.kwargs['args'], [CONNECTED])
        self.assertTrue(call.call_args.kwargs['as_thread'])

    def test_empty_or_missing_setting_is_silent(self):
        for cfg in (FakeCfg(connected_sound=''), FakeCfg(connected_sound=None), FakeCfg()):
            with patch.object(plugin, 'cfg', cfg), patch.object(plugin.plugs, 'call_ignore_errors') as call:
                plugin.play_sound('connected_sound')
            call.assert_not_called()

    def test_default_sound_files_exist_and_are_wav(self):
        import os
        import wave
        base = os.path.join(os.path.dirname(__file__), '..', '..', 'resources', 'audio')
        for name in ('bluetooth_connected.wav', 'bluetooth_pairing.wav'):
            with wave.open(os.path.join(base, name)) as w:
                self.assertGreater(w.getnframes() / w.getframerate(), 0.2)


class TestFinalize(unittest.TestCase):
    def setUp(self):
        plugin.backend = plugin.pairing = plugin.client = plugin.status_timer = None

    def run_finalize(self, cfg):
        player = MagicMock()
        with patch.object(plugin, 'cfg', cfg), \
                patch.object(plugin.plugs, 'exists', return_value=True), \
                patch.object(plugin.plugs, 'get', return_value=player), \
                patch.object(plugin.plugs, 'loaded_as', return_value='bluetooth'), \
                patch.object(plugin.plugs, 'register'), \
                patch.object(plugin, 'GenericEndlessTimerClass'):
            plugin.finalize()
        return player

    def test_default_sounds_are_configured(self):
        cfg = FakeCfg()
        self.run_finalize(cfg)
        self.assertEqual(cfg.data['connected_sound'], CONNECTED)
        self.assertEqual(cfg.data['pairing_sound'], PAIRING)

    def test_connect_and_pairing_events_play_their_sounds(self):
        cfg = FakeCfg()
        self.run_finalize(cfg)
        with patch.object(plugin, 'cfg', cfg), patch.object(plugin.plugs, 'call_ignore_errors') as call:
            plugin.backend._on_connected('Pixel 8')
            plugin.pairing._on_started()
        self.assertEqual([c.kwargs['args'] for c in call.call_args_list], [[CONNECTED], [PAIRING]])

    def test_status_led_pulses_while_pairing_mode_is_on(self):
        cfg = FakeCfg(connected_sound='', pairing_sound='')
        self.run_finalize(cfg)
        with patch.object(plugin, 'cfg', cfg), patch.object(plugin.plugs, 'exists', return_value=True), \
                patch.object(plugin.plugs, 'call_ignore_errors') as call:
            plugin.pairing._on_started()
            plugin.pairing._on_stopped()
        self.assertEqual([(c.args, c.kwargs['args']) for c in call.call_args_list],
                         [(('gpio', 'status_led_pulse'), [True]), (('gpio', 'status_led_pulse'), [False])])

    def test_no_status_led_plugin_means_no_call(self):
        with patch.object(plugin.plugs, 'exists', return_value=False), \
                patch.object(plugin.plugs, 'call_ignore_errors') as call:
            plugin.pulse_status_led(True)
        call.assert_not_called()

    def test_disabled(self):
        self.run_finalize(FakeCfg(enable=False))
        self.assertIsNone(plugin.backend)


if __name__ == '__main__':
    unittest.main()
