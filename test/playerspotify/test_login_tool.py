""" Tests for the one-time login tool run_spotify_login.py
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

import run_spotify_login as tool  # noqa: E402


class TestLoginTool(unittest.TestCase):
    def write_config(self, tmp, text):
        path = os.path.join(tmp, 'jukebox.yaml')
        with open(path, 'w') as f:
            f.write(text)
        return path

    def test_read_settings(self):
        with tempfile.TemporaryDirectory() as tmp:
            conf = self.write_config(tmp, "playerspotify:\n  client_id: abc\n  device_name: Box\n")
            self.assertEqual(tool.read_settings(conf), {'client_id': 'abc', 'device_name': 'Box'})
            self.assertEqual(tool.read_settings(os.path.join(tmp, 'missing.yaml')), {})
            self.assertEqual(tool.read_settings(self.write_config(tmp, "system:\n  box_name: x\n")), {})

    def test_no_client_id_fails_without_prompt(self):
        with tempfile.TemporaryDirectory() as tmp:
            conf = self.write_config(tmp, "playerspotify:\n  enable: true\n  client_id: ''\n")
            with patch('builtins.input', side_effect=AssertionError('must not prompt')):
                self.assertEqual(tool.main(['-c', conf]), 1)

    def test_error_redirect_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            conf = self.write_config(tmp, f"playerspotify:\n  client_id: abc\n  token_cache: {tmp}/t.json\n")
            with patch('builtins.input', return_value='http://127.0.0.1:8888/callback?error=access_denied'), \
                    patch.object(tool.login, 'create_auth_manager', return_value=MagicMock()), \
                    patch.object(tool.login, 'start_login', return_value='https://accounts.spotify.com/authorize?x'):
                self.assertEqual(tool.main(['-c', conf]), 1)

    def test_successful_login_writes_via_finish_login(self):
        with tempfile.TemporaryDirectory() as tmp:
            conf = self.write_config(tmp, f"playerspotify:\n  client_id: abc\n  token_cache: {tmp}/t.json\n")
            with patch('builtins.input', return_value='http://127.0.0.1:8888/callback?code=xyz'), \
                    patch.object(tool.login, 'create_auth_manager', return_value=MagicMock()), \
                    patch.object(tool.login, 'start_login', return_value='https://accounts.spotify.com/authorize?x'), \
                    patch.object(tool.login, 'finish_login') as finish:
                self.assertEqual(tool.main(['-c', conf]), 0)
            finish.assert_called_once()


if __name__ == '__main__':
    unittest.main()
