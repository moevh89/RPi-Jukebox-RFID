""" Tests for the start-up logic of the playerspotify plugin package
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

import components.playerspotify as plugin  # noqa: E402


class FakeCfg:
    """Config handler double"""
    def __init__(self, **values):
        self.data = dict(values)

    def setndefault(self, *keys, value):
        return self.data.setdefault(keys[-1], value)

    def setn(self, *keys, value):
        self.data[keys[-1]] = value

    def save(self, *args, **kwargs):
        pass


class TestFinalize(unittest.TestCase):
    def setUp(self):
        plugin.backend = None
        plugin.status_timer = None

    def run_finalize(self, cfg, player_exists=True):
        player = MagicMock()
        with patch.object(plugin, 'cfg', cfg), \
                patch.object(plugin.plugs, 'exists', return_value=player_exists), \
                patch.object(plugin.plugs, 'get', return_value=player), \
                patch.object(plugin.plugs, 'loaded_as', return_value='spotify'), \
                patch.object(plugin.plugs, 'register') as register, \
                patch.object(plugin, 'GenericEndlessTimerClass') as timer:
            plugin.finalize()
        return register, timer, player

    def test_plugins_are_registered_even_if_disabled(self):
        register, timer, player = self.run_finalize(FakeCfg())
        names = sorted(c.kwargs['name'] for c in register.call_args_list)
        self.assertEqual(names, ['config', 'ctrl'])
        self.assertFalse(plugin.backend.is_ready)
        player.register_backend.assert_called_once_with(plugin.backend)
        timer.return_value.start.assert_called_once()

    def test_device_name_from_config(self):
        self.run_finalize(FakeCfg(device_name='MyBox'))
        self.assertEqual(plugin.backend.device_name, 'MyBox')

    def test_without_player_plugin(self):
        register, timer, player = self.run_finalize(FakeCfg(enable=True, client_id='abc'), player_exists=False)
        self.assertEqual(register.call_count, 2)
        self.assertFalse(plugin.backend.is_ready)
        player.register_backend.assert_not_called()


if __name__ == '__main__':
    unittest.main()
