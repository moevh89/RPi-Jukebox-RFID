""" Tests for the hand-over between MPD and an external player backend (e.g. Spotify)
"""
import sys
import unittest
from unittest.mock import MagicMock

# zmq is hard to install for CI (see issue #2050): mock the publisher
sys.modules['jukebox.publishing'] = MagicMock()

import jukebox.plugs as plugs  # noqa: E402

# Do not register plugins on import
plugs.register = lambda *a, **k: (lambda f: f) if not (len(a) == 1 and callable(a[0])) else a[0]
plugs.initialize = lambda f: f
plugs.atexit = lambda f: f

import components.playermpd as playermpd  # noqa: E402
from components.player.backend import ExternalPlayerBackend  # noqa: E402


class FakeBackend(ExternalPlayerBackend):
    name = 'fake'

    def __init__(self):
        self.calls = []

    def play(self):
        self.calls.append('play')

    def stop(self):
        self.calls.append('stop')

    def pause(self, state=1):
        self.calls.append(('pause', state))

    def toggle(self):
        self.calls.append('toggle')

    def restart(self):
        self.calls.append('restart')

    def next(self):
        self.calls.append('next')

    def prev(self):
        self.calls.append('prev')

    def seek(self, new_time):
        self.calls.append(('seek', new_time))

    def shuffle(self, option='toggle'):
        self.calls.append(('shuffle', option))

    def repeat(self, option='toggle'):
        self.calls.append(('repeat', option))

    def playerstatus(self):
        return {'state': 'play', 'title': 'spotify'}


def make_player():
    """PlayerMPD without MPD connection and without status thread"""
    p = playermpd.PlayerMPD.__new__(playermpd.PlayerMPD)
    p._backend = None
    p._registered_backends = {}
    p.mpd_client = MagicMock()
    p.mpd_lock = MagicMock()  # context manager mock
    p.mpd_status = {'state': 'play', 'random': '0', 'repeat': '0', 'single': '0', 'pos': '0', 'playlistlength': '3'}
    p.music_player_status = {'player_status': {'last_played_folder': 'album'}, 'audio_folder_status': {}}
    p.second_swipe_action = MagicMock()
    return p


class TestBackendDelegation(unittest.TestCase):
    def setUp(self):
        self.player = make_player()
        self.backend = FakeBackend()
        self.player.register_backend(self.backend)

    def test_without_active_backend_mpd_is_used(self):
        self.player.toggle()
        self.player.mpd_client.pause.assert_called_once_with()
        self.assertEqual(self.backend.calls, [])
        self.assertIs(self.player.playerstatus(), self.player.mpd_status)

    def test_start_pauses_mpd_and_forwards_transport_commands(self):
        self.player.backend_started(self.backend)
        self.player.mpd_client.pause.assert_called_once_with(1)

        self.player.toggle()
        self.player.next()
        self.player.prev()
        self.player.pause(0)
        self.player.seek(12)
        self.player.shuffle('enable')
        self.player.repeat('disable')
        self.player.play()
        self.player.stop()
        self.assertEqual(self.backend.calls, ['toggle', 'next', 'prev', ('pause', 0), ('seek', 12),
                                              ('shuffle', 'enable'), ('repeat', 'disable'), 'play', 'stop'])
        self.assertEqual(self.player.playerstatus(), {'state': 'play', 'title': 'spotify'})
        # MPD itself was never touched beyond the initial pause
        self.player.mpd_client.next.assert_not_called()

    def test_mpd_playback_stops_backend(self):
        self.player.backend_started(self.backend)
        self.player.play_single('song.mp3')
        self.assertEqual(self.backend.calls, ['stop'])
        self.assertIsNone(self.player._backend)
        self.player.mpd_client.play.assert_called()

    def test_unregistered_backend_is_refused(self):
        with self.assertRaises(ValueError):
            self.player.backend_started(_Other())

    def test_backend_stopped_returns_control(self):
        self.player.backend_started(self.backend)
        self.player.backend_stopped(self.backend)
        self.player.toggle()
        self.assertEqual(self.backend.calls, [])

    def test_same_folder_swipe_is_first_swipe_while_backend_active(self):
        playermpd.play_card_callbacks = MagicMock()  # normally created in initialize()
        self.player.play_folder = MagicMock()
        self.player.backend_started(self.backend)
        self.player.play_card('album')
        self.player.second_swipe_action.assert_not_called()
        self.player.play_folder.assert_called_once()


class _Other(FakeBackend):
    name = 'other'


if __name__ == '__main__':
    unittest.main()
