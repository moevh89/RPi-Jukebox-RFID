""" Tests for the Spotify login helpers
"""
import json
import os
import stat
import sys
import tempfile
import time
import unittest
from unittest.mock import MagicMock

# zmq is hard to install for CI (see issue #2050): mock the publisher
sys.modules['jukebox.publishing'] = MagicMock()

import jukebox.plugs as plugs  # noqa: E402

# Do not try to register the plugin package on import
plugs.finalize = lambda f: f
plugs.atexit = lambda f: f

from components.playerspotify import login  # noqa: E402

try:
    import spotipy  # noqa: F401
    HAVE_SPOTIPY = True
except ImportError:
    HAVE_SPOTIPY = False

REDIRECT = 'http://127.0.0.1:8888/callback'


def token_file(path, scope):
    with open(path, 'w') as f:
        json.dump({'access_token': 'a', 'refresh_token': 'r', 'token_type': 'Bearer', 'scope': scope,
                   'expires_in': 3600, 'expires_at': int(time.time()) + 3600}, f)


class TestScope(unittest.TestCase):
    def test_scope_contains_playback_and_playlist_permissions(self):
        scopes = set(login.SPOTIFY_SCOPE.split())
        self.assertEqual(scopes, {'user-read-playback-state', 'user-modify-playback-state',
                                  'playlist-read-private', 'playlist-read-collaborative'})


class TestFinishLogin(unittest.TestCase):
    def make_manager(self, tmp, code='thecode'):
        manager = MagicMock()
        manager.cache_handler.cache_path = os.path.join(tmp, 'token.json')
        manager.parse_response_code.return_value = code
        # The real get_access_token writes the token file
        manager.get_access_token.side_effect = lambda **kw: open(manager.cache_handler.cache_path, 'w').close()
        return manager

    def test_code_is_exchanged_and_token_file_is_private(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager = self.make_manager(tmp)
            login.finish_login(manager, f'  {REDIRECT}?code=thecode&state=x \n')
            manager.get_access_token.assert_called_once_with(code='thecode', check_cache=False)
            mode = stat.S_IMODE(os.stat(os.path.join(tmp, 'token.json')).st_mode)
            self.assertEqual(mode, 0o600)

    def test_pasted_text_without_code_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            # spotipy returns the input unchanged if it cannot find a code in it
            manager = self.make_manager(tmp, code=REDIRECT)
            with self.assertRaises(ValueError):
                login.finish_login(manager, REDIRECT)
            manager.get_access_token.assert_not_called()

    def test_error_in_redirect(self):
        self.assertEqual(login.parse_error(f'{REDIRECT}?error=access_denied&state=x'), (True, 'access_denied'))
        self.assertEqual(login.parse_error(f'{REDIRECT}?code=abc'), (False, ''))


@unittest.skipUnless(HAVE_SPOTIPY, 'spotipy not installed')
class TestWithSpotipy(unittest.TestCase):
    def test_authorize_url_has_scopes_and_pkce(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager = login.create_auth_manager('myclient', REDIRECT, f'{tmp}/t.json')
            url = login.start_login(manager)
            self.assertIn('client_id=myclient', url)
            self.assertIn('code_challenge=', url)
            self.assertIn('playlist-read-private', url)

    def test_missing_token_is_invalid(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager = login.create_auth_manager('c', REDIRECT, f'{tmp}/t.json')
            self.assertFalse(login.has_valid_token(manager))

    def test_token_with_all_scopes_is_valid(self):
        with tempfile.TemporaryDirectory() as tmp:
            token_file(f'{tmp}/t.json', login.SPOTIFY_SCOPE)
            self.assertTrue(login.has_valid_token(login.create_auth_manager('c', REDIRECT, f'{tmp}/t.json')))

    def test_token_from_before_playlist_scopes_forces_new_login(self):
        with tempfile.TemporaryDirectory() as tmp:
            token_file(f'{tmp}/t.json', 'user-read-playback-state user-modify-playback-state')
            self.assertFalse(login.has_valid_token(login.create_auth_manager('c', REDIRECT, f'{tmp}/t.json')))


if __name__ == '__main__':
    unittest.main()
