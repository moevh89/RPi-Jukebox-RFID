""" Tests for the second swipe: swiping the card of the music that is already playing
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
from components.playermpd.playcontentcallback import PlayCardState  # noqa: E402
from components.player.backend import ExternalPlayerBackend  # noqa: E402


class FakeCfg:
    def __init__(self, option='toggle'):
        self.data = {'second_swipe_action': option}
        self.saved = 0

    def setndefault(self, *keys, value):
        return self.data.setdefault(keys[1], value)

    def setn(self, *keys, value):
        self.data[keys[1]] = value

    def save(self, *args, **kwargs):
        self.saved += 1


class Backend(ExternalPlayerBackend):
    name = 'fake'

    def __init__(self):
        self.restarted = 0
        self.toggled = 0

    def restart(self):
        self.restarted += 1

    def toggle(self):
        self.toggled += 1

    def play(self): pass  # noqa: E704
    def stop(self): pass  # noqa: E704
    def pause(self, state=1): pass  # noqa: E704
    def next(self): pass  # noqa: E704
    def prev(self): pass  # noqa: E704
    def seek(self, new_time): pass  # noqa: E704
    def shuffle(self, option='toggle'): pass  # noqa: E704
    def repeat(self, option='toggle'): pass  # noqa: E704
    def playerstatus(self): return {}  # noqa: E704


def make_player(option='toggle', state='play', last_folder='album'):
    """PlayerMPD without MPD connection. MPD commands are mocks"""
    playermpd.cfg = FakeCfg(option)
    p = playermpd.PlayerMPD.__new__(playermpd.PlayerMPD)
    p._backend = None
    p._registered_backends = {}
    p.mpd_client = MagicMock()
    p.mpd_lock = MagicMock()
    p.mpd_status = {'state': state, 'random': '0', 'repeat': '0', 'single': '0', 'pos': '0', 'playlistlength': '3'}
    p.music_player_status = {'player_status': {'last_played_folder': last_folder}, 'audio_folder_status': {}}
    p.second_swipe_action_dict = {'toggle': p.toggle, 'play': p.play, 'skip': p.next, 'rewind': p.rewind,
                                  'replay': p.replay, 'restart': p.replay, 'replay_if_stopped': p.replay_if_stopped}
    p.decode_2nd_swipe_option()
    p.play_folder = MagicMock()
    playermpd.play_card_callbacks = MagicMock()
    return p


class TestOptions(unittest.TestCase):
    def test_options_from_config(self):
        for configured, expected in [('toggle', 'toggle'), ('RESTART', 'restart'), ('skip', 'skip'),
                                     ('replay_if_stopped', 'replay_if_stopped'), ('rewind', 'rewind'),
                                     ('ignore', 'ignore'), ('none', 'ignore'), ('nonsense', 'ignore')]:
            self.assertEqual(make_player(configured).second_swipe_option, expected, configured)

    def test_ignore_has_no_action(self):
        self.assertIsNone(make_player('none').second_swipe_action)
        self.assertIsNone(make_player('nonsense').second_swipe_action)

    def test_get_second_swipe(self):
        self.assertEqual(make_player('toggle').get_second_swipe(),
                         {'option': 'toggle', 'options': ['restart', 'toggle', 'skip', 'ignore', 'replay_if_stopped']})

    def test_set_second_swipe_applies_and_saves(self):
        p = make_player('toggle')
        result = p.set_second_swipe('skip')
        self.assertEqual(result['option'], 'skip')
        self.assertEqual(playermpd.cfg.data['second_swipe_action'], 'skip')
        self.assertEqual(playermpd.cfg.saved, 1)
        self.assertEqual(p.second_swipe_action, p.next)

    def test_set_second_swipe_refuses_other_options(self):
        p = make_player('toggle')
        for option in ('custom', 'rewind', 'none', '', 'bogus'):
            with self.assertRaises(ValueError):
                p.set_second_swipe(option)
        self.assertEqual(playermpd.cfg.saved, 0)
        self.assertEqual(p.second_swipe_option, 'toggle')

    def test_rpc_callable(self):
        for name in ('get_second_swipe', 'set_second_swipe'):
            self.assertTrue(getattr(getattr(playermpd.PlayerMPD, name), 'plugs_callable', False), name)


class TestCardSwipe(unittest.TestCase):
    def test_other_folder_is_first_swipe(self):
        p = make_player('toggle', last_folder='other')
        p.play_card('album')
        p.play_folder.assert_called_once_with('album', False)
        playermpd.play_card_callbacks.run_callbacks.assert_called_once_with('album', PlayCardState.firstSwipe)

    def test_toggle(self):
        p = make_player('toggle')
        p.play_card('album')
        p.mpd_client.pause.assert_called_once_with()
        p.play_folder.assert_not_called()
        playermpd.play_card_callbacks.run_callbacks.assert_called_once_with('album', PlayCardState.secondSwipe)

    def test_skip(self):
        p = make_player('skip')
        p.play_card('album')
        p.mpd_client.next.assert_called_once_with()
        p.play_folder.assert_not_called()

    def test_restart_plays_folder_again(self):
        p = make_player('restart')
        p.play_card('album')
        p.play_folder.assert_called_once_with('album', resume=False)  # via replay: without recursive flag

    def test_ignore_does_nothing_even_when_stopped(self):
        for state in ('play', 'pause', 'stop'):
            p = make_player('none', state=state)
            p.play_card('album')
            p.play_folder.assert_not_called()
            self.assertEqual(p.mpd_client.method_calls, [], state)

    def test_replay_if_stopped(self):
        p = make_player('replay_if_stopped', state='pause')
        p.play_card('album')
        p.play_folder.assert_not_called()
        self.assertEqual(p.mpd_client.method_calls, [])

        p = make_player('replay_if_stopped', state='stop')
        p.play_card('album')
        p.play_folder.assert_called_once_with('album', False)

    def test_finished_playlist_is_first_swipe(self):
        for option in ('toggle', 'skip', 'restart', 'play', 'rewind'):
            p = make_player(option, state='stop')
            p.play_card('album')
            p.play_folder.assert_called_once_with('album', False)
            p.mpd_client.pause.assert_not_called()
            playermpd.play_card_callbacks.run_callbacks.assert_called_once_with('album', PlayCardState.firstSwipe)

    def test_missing_state_counts_as_stopped(self):
        p = make_player('toggle')
        p.mpd_status = {}
        p.play_card('album')
        p.play_folder.assert_called_once()

    def test_music_started_elsewhere_makes_the_card_a_first_swipe(self):
        for start in (lambda p: p.play_single('song.mp3'), lambda p: p.play_album('Artist', 'Album')):
            p = make_player('toggle')
            start(p)
            p.play_card('album')
            p.play_folder.assert_called_once_with('album', False)

    def test_replay_without_known_folder_does_nothing(self):
        p = make_player('restart', last_folder='')
        p.replay()
        p.replay_if_stopped()
        p.play_folder.assert_not_called()


class TestWithBackend(unittest.TestCase):
    def setUp(self):
        self.player = make_player('toggle', last_folder='')
        self.backend = Backend()
        self.player.register_backend(self.backend)
        self.player.backend_started(self.backend)

    def test_handle_second_swipe_toggle_goes_to_backend(self):
        self.assertTrue(self.player.handle_second_swipe())
        self.assertEqual(self.backend.toggled, 1)
        self.player.mpd_client.pause.assert_called_once_with(1)  # only the pause when Spotify took over

    def test_restart_goes_to_backend_not_to_mpd(self):
        self.player.set_second_swipe('restart')
        self.assertTrue(self.player.handle_second_swipe())
        self.assertEqual(self.backend.restarted, 1)
        self.player.play_folder.assert_not_called()

    def test_ignore_and_replay_if_stopped_do_nothing(self):
        for option in ('ignore', 'replay_if_stopped'):
            self.player.set_second_swipe(option)
            self.assertTrue(self.player.handle_second_swipe())
        self.assertEqual((self.backend.restarted, self.backend.toggled), (0, 0))

    def test_stopped_is_refused_except_for_ignore(self):
        self.assertFalse(self.player.handle_second_swipe(stopped=True))
        self.player.set_second_swipe('ignore')
        self.assertTrue(self.player.handle_second_swipe(stopped=True))

    def test_replay_if_stopped_method_is_a_noop_while_backend_is_active(self):
        self.player.mpd_status['state'] = 'stop'
        self.player.replay_if_stopped()
        self.player.play_folder.assert_not_called()

    def test_before_action_runs_only_for_second_swipe(self):
        calls = []
        self.assertFalse(self.player.handle_second_swipe(stopped=True, before_action=lambda: calls.append(1)))
        self.assertEqual(calls, [])
        self.assertTrue(self.player.handle_second_swipe(before_action=lambda: calls.append(1)))
        self.assertEqual(calls, [1])


if __name__ == '__main__':
    unittest.main()
