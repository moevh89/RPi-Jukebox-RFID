""" Tests that RFID cards can start Spotify content through the play_spotify alias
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

import jukebox.utils as utils  # noqa: E402
from components.playerspotify.backend import SpotifyBackend  # noqa: E402


class TestPlaySpotifyAlias(unittest.TestCase):
    def test_alias_points_to_tagged_play_uri(self):
        action = utils.decode_rpc_command({'alias': 'play_spotify', 'args': 'spotify:playlist:abc123'})
        self.assertEqual((action['package'], action['plugin'], action['method']), ('spotify', 'ctrl', 'play_uri'))
        self.assertEqual(action['args'], 'spotify:playlist:abc123')
        method = getattr(SpotifyBackend, action['method'])
        self.assertTrue(getattr(method, 'plugs_callable', False), 'play_uri must be tagged for RPC')

    def test_card_with_link_argument(self):
        link = 'https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M?si=abc'
        action = utils.decode_rpc_command({'alias': 'play_spotify', 'args': [link]})
        self.assertEqual(action['args'], [link])

    def test_card_swipe_calls_backend(self):
        """Full path as for a swiped card: decode the card entry, call the plugin method with its args"""
        sp = MagicMock()
        sp.devices.return_value = {'devices': [{'id': 'dev1', 'name': 'Phoniebox'}]}
        player = MagicMock()
        backend = SpotifyBackend(sp, 'Phoniebox', player, MagicMock())
        action = utils.decode_rpc_command({'alias': 'play_spotify', 'args': ['spotify:playlist:abc123']})
        getattr(backend, action['method'])(*action['args'])
        sp.start_playback.assert_called_once_with(device_id='dev1', context_uri='spotify:playlist:abc123')
        player.backend_started.assert_called_once_with(backend)


if __name__ == '__main__':
    unittest.main()
