""" Tests for the playback settings of a folder: resume, shuffle, repeat
"""
import sys
import unittest
from unittest.mock import MagicMock, call, patch

# zmq is hard to install for CI (see issue #2050): mock the publisher
sys.modules['jukebox.publishing'] = MagicMock()

import jukebox.plugs as plugs  # noqa: E402

# Do not register plugins on import
plugs.register = lambda *a, **k: (lambda f: f) if not (len(a) == 1 and callable(a[0])) else a[0]
plugs.initialize = lambda f: f
plugs.atexit = lambda f: f

import components.playermpd as playermpd  # noqa: E402


class FakeStatusFile(dict):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.save_to_json = MagicMock()


class FakeCollector:
    def __init__(self, library_path):
        pass

    def parse(self, folder, recursive):
        self.uris = [f'{folder}/01.mp3', f'{folder}/02.mp3']

    def __iter__(self):
        return iter(self.uris)


def make_player(folder_status=None, last_folder=''):
    """PlayerMPD without MPD connection. MPD commands are mocks"""
    p = playermpd.PlayerMPD.__new__(playermpd.PlayerMPD)
    p._backend = None
    p._registered_backends = {}
    p.mpd_client = MagicMock()
    p.mpd_lock = MagicMock()
    p.mpd_retry_with_mutex = lambda func, *args: func(*args)
    p.mpd_status = {}
    p._previous_poll = {}
    p._last_resume_save = 0.0
    p.current_folder_status = {}
    p.music_player_status = FakeStatusFile(
        player_status={'last_played_folder': last_folder},
        audio_folder_status={'album': dict(folder_status)} if folder_status is not None else {})
    return p


def settings(p, folder='album'):
    return p.music_player_status['audio_folder_status'][folder]


class PlayFolderTestCase(unittest.TestCase):
    def setUp(self):
        patcher = patch('components.playermpd.playlistgenerator.PlaylistCollector', FakeCollector)
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = patch('components.playermpd.components.player.get_music_library_path', lambda: '/music')
        patcher.start()
        self.addCleanup(patcher.stop)


class TestConfigRpc(unittest.TestCase):
    def test_defaults_are_all_off(self):
        p = make_player()
        self.assertEqual(p.get_folder_config('album'),
                         {'resume': False, 'shuffle': False, 'loop': False, 'single': False})

    def test_set_stores_saves_and_returns(self):
        p = make_player()
        config = p.set_folder_config('album', resume=True, shuffle=True)
        self.assertEqual(config, {'resume': True, 'shuffle': True, 'loop': False, 'single': False})
        self.assertEqual((settings(p)['RESUME'], settings(p)['SHUFFLE']), ('ON', 'ON'))
        p.music_player_status.save_to_json.assert_called()
        self.assertEqual(p.get_folder_config('album'), config)

    def test_set_changes_only_given_settings(self):
        p = make_player({'RESUME': 'ON', 'LOOP': 'ON'})
        config = p.set_folder_config('album', loop=False, single=True)
        self.assertEqual(config, {'resume': True, 'shuffle': False, 'loop': False, 'single': True})

    def test_get_does_not_create_an_entry(self):
        p = make_player()
        p.get_folder_config('other')
        self.assertEqual(p.music_player_status['audio_folder_status'], {})

    def test_invalid_values(self):
        p = make_player()
        for kwargs in ({'folder': ''}, {'folder': None}, {'folder': 'album', 'resume': 'yes'},
                       {'folder': 'album', 'shuffle': 1}):
            with self.assertRaises(ValueError):
                p.set_folder_config(**kwargs)
        self.assertEqual(p.music_player_status['audio_folder_status'], {})

    def test_applied_at_once_to_the_playing_folder(self):
        p = make_player(last_folder='album')
        p.set_folder_config('album', shuffle=True, loop=True)
        p.mpd_client.random.assert_called_with(1)
        p.mpd_client.repeat.assert_called_with(1)
        p.mpd_client.single.assert_called_with(0)

    def test_not_applied_to_another_folder(self):
        p = make_player(last_folder='other')
        p.set_folder_config('album', shuffle=True)
        p.mpd_client.random.assert_not_called()


class TestPlayFolder(PlayFolderTestCase):
    def test_defaults_reset_shuffle_and_repeat(self):
        p = make_player()
        p.play_folder('album')
        p.mpd_client.random.assert_called_once_with(0)
        p.mpd_client.repeat.assert_called_once_with(0)
        p.mpd_client.single.assert_called_once_with(0)
        p.mpd_client.play.assert_called_once_with()

    def test_shuffle(self):
        p = make_player({'SHUFFLE': 'ON'})
        p.play_folder('album')
        p.mpd_client.random.assert_called_once_with(1)

    def test_loop_repeats_the_playlist(self):
        p = make_player({'LOOP': 'ON'})
        p.play_folder('album')
        p.mpd_client.repeat.assert_called_once_with(1)
        p.mpd_client.single.assert_called_once_with(0)

    def test_single_repeats_the_song(self):
        p = make_player({'SINGLE': 'ON'})
        p.play_folder('album')
        p.mpd_client.repeat.assert_called_once_with(1)
        p.mpd_client.single.assert_called_once_with(1)

    def test_the_folder_becomes_the_current_one(self):
        p = make_player({'RESUME': 'ON'})
        p.play_folder('album')
        self.assertIs(p.current_folder_status, settings(p))
        self.assertEqual(p.music_player_status['player_status']['last_played_folder'], 'album')


class TestResume(PlayFolderTestCase):
    SAVED = {'RESUME': 'ON', 'CURRENTFILENAME': 'album/02.mp3', 'CURRENTSONGPOS': '1', 'ELAPSED': '83.5'}

    def test_continues_at_the_saved_position(self):
        p = make_player(self.SAVED)
        p.mpd_client.playlistfind.return_value = [{'id': '7', 'file': 'album/02.mp3'}]
        p.play_folder('album')
        p.mpd_client.playlistfind.assert_called_once_with('file', 'album/02.mp3')
        self.assertEqual(p.mpd_client.mock_calls[-2:], [call.seekid('7', 83.5), call.play()])

    def test_starts_at_the_beginning_if_the_song_is_gone(self):
        p = make_player(self.SAVED)
        p.mpd_client.playlistfind.return_value = []
        p.play_folder('album')
        p.mpd_client.seekid.assert_not_called()
        p.mpd_client.play.assert_called_once_with()

    def test_nothing_saved(self):
        p = make_player({'RESUME': 'ON'})
        p.play_folder('album')
        p.mpd_client.playlistfind.assert_not_called()
        p.mpd_client.play.assert_called_once_with()

    def test_unreadable_position(self):
        p = make_player(dict(self.SAVED, ELAPSED='soon'))
        p.play_folder('album')
        p.mpd_client.seekid.assert_not_called()
        p.mpd_client.play.assert_called_once_with()

    def test_resume_off_ignores_the_saved_position(self):
        p = make_player(dict(self.SAVED, RESUME='OFF'))
        p.play_folder('album')
        p.mpd_client.seekid.assert_not_called()

    def test_restart_ignores_the_saved_position(self):
        p = make_player(self.SAVED)
        p.play_folder('album', resume=False)
        p.mpd_client.seekid.assert_not_called()
        p.mpd_client.play.assert_called_once_with()

    def test_resume_works_together_with_shuffle(self):
        p = make_player(dict(self.SAVED, SHUFFLE='ON'))
        p.mpd_client.playlistfind.return_value = [{'id': '7'}]
        p.play_folder('album')
        p.mpd_client.random.assert_called_once_with(1)
        p.mpd_client.seekid.assert_called_once_with('7', 83.5)

    def test_resume_rpc_without_position(self):
        p = make_player()
        p.resume()
        p.mpd_client.seek.assert_not_called()


def poll_status(state='play', elapsed='10.0', duration='200.0', songid='1', nextsong='2', file='album/01.mp3'):
    status = {'state': state, 'songid': songid, 'song': '0', 'playlistlength': '2'}
    if state in ('play', 'pause'):
        status.update(elapsed=elapsed, duration=duration)
        if nextsong is not None:
            status['nextsong'] = nextsong
    return status, {'file': file, 'id': songid}


class TestPolling(unittest.TestCase):
    def setUp(self):
        self.p = make_player({'RESUME': 'ON'}, last_folder='album')
        self.p.current_folder_status = settings(self.p)
        self.now = 1000.0
        patcher = patch('components.playermpd.time.monotonic', lambda: self.now)
        patcher.start()
        self.addCleanup(patcher.stop)

    def poll(self, *args, **kwargs):
        status, current = poll_status(*args, **kwargs)
        self.p.mpd_client.status.return_value = status
        self.p.mpd_client.currentsong.return_value = current
        self.p._mpd_status_poll()

    @property
    def saves(self):
        return self.p.music_player_status.save_to_json.call_count

    def test_remembers_the_position_while_playing(self):
        self.poll(elapsed='42.5')
        s = settings(self.p)
        self.assertEqual((s['CURRENTFILENAME'], s['ELAPSED'], s['PLAYSTATUS']), ('album/01.mp3', '42.5', 'play'))

    def test_never_changes_the_settings(self):
        settings(self.p).update(SHUFFLE='ON', LOOP='ON', SINGLE='ON')
        self.poll()
        s = settings(self.p)
        self.assertEqual((s['RESUME'], s['SHUFFLE'], s['LOOP'], s['SINGLE']), ('ON', 'ON', 'ON', 'ON'))

    def test_a_stopped_player_keeps_the_position(self):
        self.poll(elapsed='42.5')
        self.poll(state='stop')
        s = settings(self.p)
        self.assertEqual((s['ELAPSED'], s['PLAYSTATUS']), ('42.5', 'stop'))

    def test_saves_when_playback_is_paused(self):
        self.poll()
        before = self.saves
        self.poll(state='pause')
        self.assertEqual(self.saves, before + 1)

    def test_saves_when_the_song_changes(self):
        self.poll()
        before = self.saves
        self.poll(songid='2', file='album/02.mp3')
        self.assertEqual(self.saves, before + 1)

    def test_saves_regularly_while_playing(self):
        self.poll()
        before = self.saves
        self.now += playermpd.RESUME_SAVE_INTERVAL - 1
        self.poll(elapsed='20.0')
        self.assertEqual(self.saves, before)
        self.now += 2
        self.poll(elapsed='50.0')
        self.assertEqual(self.saves, before + 1)

    def test_does_not_save_without_resume(self):
        settings(self.p)['RESUME'] = 'OFF'
        self.poll()
        self.poll(state='pause')
        self.now += 1000
        self.poll(state='play')
        self.assertEqual(self.saves, 0)

    def test_forgets_the_position_when_the_last_song_ended(self):
        self.poll(songid='2', file='album/02.mp3', elapsed='199.9', nextsong=None)
        self.poll(state='stop')
        s = settings(self.p)
        for key in ('CURRENTFILENAME', 'CURRENTSONGPOS', 'ELAPSED'):
            self.assertNotIn(key, s)
        self.assertEqual(s['RESUME'], 'ON')
        self.p.music_player_status.save_to_json.assert_called()

    def test_keeps_the_position_when_stopped_in_the_middle_of_the_last_song(self):
        self.poll(songid='2', file='album/02.mp3', elapsed='60.0', nextsong=None)
        self.poll(state='stop')
        self.assertEqual(settings(self.p)['ELAPSED'], '60.0')

    def test_keeps_the_position_when_stopped_at_the_end_of_a_song_with_more_to_come(self):
        self.poll(elapsed='199.9', nextsong='2')
        self.poll(state='stop')
        self.assertEqual(settings(self.p)['ELAPSED'], '199.9')

    def test_stale_values_of_an_earlier_poll_do_not_count(self):
        # The song before had a next song. The last one shows no 'nextsong', MPD's status is not merged for this
        self.poll(elapsed='10.0', nextsong='2')
        self.poll(songid='2', file='album/02.mp3', elapsed='199.9', nextsong=None)
        self.poll(state='stop')
        self.assertNotIn('CURRENTFILENAME', settings(self.p))

    def test_album_playback_does_not_touch_the_folder_status(self):
        self.poll(elapsed='42.5')
        self.p.play_album('Artist', 'Album')
        self.poll(songid='9', file='other/09.mp3', elapsed='5.0')
        s = settings(self.p)
        self.assertEqual((s['CURRENTFILENAME'], s['ELAPSED']), ('album/01.mp3', '42.5'))

    def test_single_song_playback_does_not_touch_the_folder_status(self):
        self.poll(elapsed='42.5')
        self.p.play_single('other/09.mp3')
        self.poll(songid='9', file='other/09.mp3', elapsed='5.0')
        self.assertEqual(settings(self.p)['CURRENTFILENAME'], 'album/01.mp3')

    def test_no_saving_while_a_backend_is_active(self):
        self.p._backend = object()
        self.poll()
        self.poll(state='pause')
        self.assertEqual(self.saves, 0)
