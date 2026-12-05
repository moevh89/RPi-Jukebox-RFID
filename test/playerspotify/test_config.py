""" Tests for the RPC configuration of the Spotify support (spotify.config)
"""
import os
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

from components.playerspotify.backend import SpotifyBackend  # noqa: E402
from components.playerspotify.config import SpotifyConfig  # noqa: E402
from components.playerspotify import config as config_module  # noqa: E402


class FakeCfg:
    def __init__(self, **values):
        self.data = dict(values)
        self.saved = 0

    def setndefault(self, *keys, value):
        return self.data.setdefault(keys[-1], value)

    def setn(self, *keys, value):
        self.data[keys[-1]] = value

    def save(self, *args, **kwargs):
        self.saved += 1


class ConfigTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.token = os.path.join(self.tmp.name, 'token.json')
        self.cfg = FakeCfg(token_cache=self.token)
        self.player = MagicMock()
        self.backend = SpotifyBackend(None, 'Phoniebox', self.player, MagicMock())
        self.player.active_backend = None
        self.config = SpotifyConfig(self.cfg, self.backend, self.player)
        # spotipy and the login helpers are not under test here
        patcher = patch.dict(sys.modules, {'spotipy': MagicMock()})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.login = MagicMock()
        self.login.has_valid_token.return_value = True
        self.login.parse_error.return_value = (False, '')
        self.login.start_login.return_value = 'https://accounts.spotify.com/authorize?x'
        patcher = patch.object(config_module, 'login', self.login)
        patcher.start()
        self.addCleanup(patcher.stop)

    def write_token(self):
        with open(self.token, 'w') as f:
            f.write('{}')


class TestStatus(ConfigTestCase):
    def test_default_is_disabled(self):
        status = self.config.get_status()
        self.assertEqual((status['state'], status['enabled'], status['client_id']), ('disabled', False, ''))
        self.assertEqual(status['device_name'], 'Phoniebox')
        self.assertEqual(status['redirect_uri'], 'http://127.0.0.1:8888/callback')

    def test_enabled_without_client_id(self):
        self.cfg.data['enable'] = True
        self.assertEqual(self.config.get_status()['state'], 'no_client_id')

    def test_enabled_without_login(self):
        self.cfg.data.update(enable=True, client_id='abc')
        self.login.has_valid_token.return_value = False
        self.config.apply()
        self.assertEqual(self.config.get_status()['state'], 'login_required')

    def test_ready_reports_device(self):
        self.cfg.data.update(enable=True, client_id='abc')
        self.config.apply()
        self.assertTrue(self.backend.is_ready)
        with patch.object(self.backend, 'device_visible', return_value=True):
            status = self.config.get_status()
        self.assertEqual((status['state'], status['device_found']), ('ready', True))

    def test_client_does_not_retry_by_itself(self):
        # A retry on a rate limit response (HTTP 429) would sleep for as long as Spotify asks and block the caller
        self.cfg.data.update(enable=True, client_id='abc')
        self.config.apply()
        kwargs = sys.modules['spotipy'].Spotify.call_args.kwargs
        self.assertEqual((kwargs['retries'], kwargs['status_retries']), (0, 0))

    def test_without_player_plugin(self):
        self.cfg.data.update(enable=True, client_id='abc')
        config = SpotifyConfig(self.cfg, self.backend, None)
        config.apply()
        self.assertFalse(self.backend.is_ready)
        self.assertEqual(config.get_status()['state'], 'unavailable')

    def test_without_spotipy(self):
        self.cfg.data.update(enable=True, client_id='abc')
        with patch.dict(sys.modules, {'spotipy': None}):
            self.assertEqual(self.config.get_status()['state'], 'unavailable')
            self.config.apply()
        self.assertFalse(self.backend.is_ready)


class TestSetSettings(ConfigTestCase):
    def test_enable_and_client_id_are_saved_and_applied(self):
        status = self.config.set_settings(enable=True, client_id='  abc123 ')
        self.assertEqual((self.cfg.data['enable'], self.cfg.data['client_id']), (True, 'abc123'))
        self.assertEqual(self.cfg.saved, 1)
        self.assertTrue(self.backend.is_ready)
        self.assertEqual(status['client_id'], 'abc123')

    def test_none_leaves_values_unchanged(self):
        self.cfg.data.update(enable=True, client_id='abc')
        self.config.set_settings(enable=False)
        self.assertEqual((self.cfg.data['enable'], self.cfg.data['client_id']), (False, 'abc'))

    def test_disable_switches_backend_off(self):
        self.config.set_settings(enable=True, client_id='abc')
        self.assertTrue(self.backend.is_ready)
        self.config.set_settings(enable=False)
        self.assertFalse(self.backend.is_ready)

    def test_invalid_client_id_is_refused_and_nothing_saved(self):
        with self.assertRaises(ValueError):
            self.config.set_settings(client_id='abc; rm -rf')
        self.assertEqual(self.cfg.saved, 0)
        self.assertNotIn('client_id', self.cfg.data)

    def test_changed_client_id_removes_login(self):
        self.cfg.data.update(enable=True, client_id='old')
        self.write_token()
        self.config.set_settings(client_id='new')
        self.assertFalse(os.path.exists(self.token))

    def test_same_client_id_keeps_login(self):
        self.cfg.data.update(enable=True, client_id='same')
        self.write_token()
        self.config.set_settings(client_id='same')
        self.assertTrue(os.path.exists(self.token))

    def test_active_spotify_is_stopped_when_settings_change(self):
        self.config.set_settings(enable=True, client_id='abc')
        self.player.active_backend = self.backend
        self.backend._sp.devices.return_value = {'devices': [{'id': 'd', 'name': 'Phoniebox'}]}
        self.config.set_settings(enable=False)
        self.player.backend_stopped.assert_called_once_with(self.backend)


class TestLogin(ConfigTestCase):
    def test_start_requires_client_id(self):
        with self.assertRaises(ValueError):
            self.config.start_login()

    def test_start_returns_link(self):
        self.cfg.data['client_id'] = 'abc'
        self.assertEqual(self.config.start_login(), 'https://accounts.spotify.com/authorize?x')

    def test_finish_requires_start(self):
        with self.assertRaises(ValueError):
            self.config.finish_login('http://127.0.0.1:8888/callback?code=x')

    def test_finish_success_activates_spotify(self):
        self.cfg.data.update(enable=True, client_id='abc')
        self.login.has_valid_token.return_value = False
        self.config.apply()
        self.assertFalse(self.backend.is_ready)
        self.config.start_login()
        self.login.has_valid_token.return_value = True
        status = self.config.finish_login('http://127.0.0.1:8888/callback?code=x')
        self.login.finish_login.assert_called_once()
        self.assertTrue(self.backend.is_ready)
        self.assertEqual(status['state'], 'ready')

    def test_finish_with_refused_access(self):
        self.cfg.data['client_id'] = 'abc'
        self.config.start_login()
        self.login.parse_error.return_value = (True, 'access_denied')
        with self.assertRaisesRegex(ValueError, 'access_denied'):
            self.config.finish_login('http://127.0.0.1:8888/callback?error=access_denied')
        self.login.finish_login.assert_not_called()
        # The login must be started again
        with self.assertRaises(ValueError):
            self.config.finish_login('http://127.0.0.1:8888/callback?code=x')

    def test_finish_with_bad_address_keeps_login_pending(self):
        self.cfg.data['client_id'] = 'abc'
        self.config.start_login()
        self.login.finish_login.side_effect = ValueError('No authorization code found')
        with self.assertRaises(ValueError):
            self.config.finish_login('nonsense')
        self.login.finish_login.side_effect = None
        self.config.finish_login('http://127.0.0.1:8888/callback?code=x')

    def test_logout_removes_token_and_deactivates(self):
        self.config.set_settings(enable=True, client_id='abc')
        self.write_token()
        self.login.has_valid_token.return_value = False
        status = self.config.logout()
        self.assertFalse(os.path.exists(self.token))
        self.assertFalse(self.backend.is_ready)
        self.assertEqual(status['state'], 'login_required')


if __name__ == '__main__':
    unittest.main()
