""" Tests for the start-up logic of the playerspotify plugin package
"""
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

# zmq is hard to install for CI (see issue #2050): mock the publisher
sys.modules['jukebox.publishing'] = MagicMock()

import jukebox.plugs as plugs  # noqa: E402

# Do not try to register the plugin package on import
plugs.finalize = lambda f: f
plugs.atexit = lambda f: f

import components.playerspotify as plugin  # noqa: E402


def fake_cfg(**values):
    """Config handler double: returns the configured value or else the default passed to setndefault"""
    cfg = MagicMock()
    cfg.setndefault.side_effect = lambda *keys, value: values.get(keys[-1], value)
    return cfg


class TestFinalize(unittest.TestCase):
    def setUp(self):
        plugin.backend = None
        plugin.status_timer = None

    def run_finalize(self, cfg, **patches):
        with patch.object(plugin, 'cfg', cfg), \
                patch.object(plugin.plugs, 'exists', return_value=patches.get('player_exists', True)), \
                patch.object(plugin.plugs, 'get', return_value=MagicMock()), \
                patch.object(plugin.plugs, 'loaded_as', return_value='spotify'), \
                patch.object(plugin.plugs, 'register') as register, \
                patch.object(plugin, 'GenericEndlessTimerClass') as timer, \
                patch.object(plugin, '_create_client', patches.get('create_client', MagicMock(return_value=MagicMock()))):
            plugin.finalize()
        return register, timer

    def test_disabled_by_default(self):
        register, timer = self.run_finalize(fake_cfg())
        self.assertIsNone(plugin.backend)
        register.assert_not_called()

    def test_enabled_without_client_id(self):
        register, _ = self.run_finalize(fake_cfg(enable=True))
        self.assertIsNone(plugin.backend)
        register.assert_not_called()

    def test_enabled_without_player(self):
        register, _ = self.run_finalize(fake_cfg(enable=True, client_id='x'), player_exists=False)
        self.assertIsNone(plugin.backend)

    def test_enabled_without_token(self):
        register, _ = self.run_finalize(fake_cfg(enable=True, client_id='x'),
                                        create_client=MagicMock(return_value=None))
        self.assertIsNone(plugin.backend)
        register.assert_not_called()

    def test_enabled_registers_backend_and_starts_timer(self):
        register, timer = self.run_finalize(fake_cfg(enable=True, client_id='x'))
        self.assertIsNotNone(plugin.backend)
        register.assert_called_once()
        self.assertEqual(register.call_args.kwargs['name'], 'ctrl')
        timer.return_value.start.assert_called_once()


class TestCreateClient(unittest.TestCase):
    def test_missing_token_file_gives_no_client(self):
        try:
            import spotipy  # noqa: F401
        except ImportError:
            self.skipTest('spotipy not installed')
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(plugin._create_client('client', 'http://127.0.0.1:8888/callback', f'{tmp}/token.json'))


if __name__ == '__main__':
    unittest.main()
