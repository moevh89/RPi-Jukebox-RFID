""" Tests for the Spotify player backend (Web API mocked)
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

from components.playerspotify.backend import (  # noqa: E402
    SpotifyBackend, SpotifyError, SpotifyRateLimited, map_playback_to_status, parse_spotify_uri,
    retry_after_seconds, _LOST_POLLS_LIMIT)

DEVICE = {'id': 'dev123', 'name': 'Phoniebox'}


def playback(is_playing=True, device='Phoniebox', shuffle=False, repeat='off'):
    return {
        'is_playing': is_playing, 'progress_ms': 12500, 'shuffle_state': shuffle, 'repeat_state': repeat,
        'device': {'name': device},
        'item': {'name': 'Song', 'uri': 'spotify:track:abc', 'id': 'abc', 'duration_ms': 200000,
                 'artists': [{'name': 'A'}, {'name': 'B'}],
                 'album': {'name': 'Album', 'images': [{'url': 'http://cover'}]}},
    }


class TestUriParsing(unittest.TestCase):
    def test_uri(self):
        self.assertEqual(parse_spotify_uri('spotify:playlist:37i9dQZF1DX'), ('playlist', 'spotify:playlist:37i9dQZF1DX'))

    def test_url(self):
        self.assertEqual(parse_spotify_uri('https://open.spotify.com/album/4aawyAB9vmqN3uQ7FjRGTy?si=xyz'),
                         ('album', 'spotify:album:4aawyAB9vmqN3uQ7FjRGTy'))
        self.assertEqual(parse_spotify_uri('https://open.spotify.com/intl-de/track/abc123')[0], 'track')

    def test_invalid(self):
        for text in ['', None, 'spotify:user:foo', 'http://example.com/album/abc', 'folder/name']:
            with self.assertRaises(ValueError):
                parse_spotify_uri(text)


class TestStatusMapping(unittest.TestCase):
    def test_none_is_stop(self):
        self.assertEqual(map_playback_to_status(None), {'state': 'stop'})

    def test_mapping(self):
        s = map_playback_to_status(playback(shuffle=True, repeat='track'))
        self.assertEqual((s['state'], s['title'], s['artist'], s['album']), ('play', 'Song', 'A, B', 'Album'))
        self.assertEqual((s['elapsed'], s['duration']), (12.5, 200.0))
        self.assertEqual((s['random'], s['repeat'], s['single']), ('1', '1', '1'))
        self.assertEqual(s['coverart'], 'http://cover')
        self.assertEqual(map_playback_to_status(playback(is_playing=False))['state'], 'pause')

    def test_repeat_context_is_not_single(self):
        s = map_playback_to_status(playback(repeat='context'))
        self.assertEqual((s['repeat'], s['single']), ('1', '0'))


class BackendTestCase(unittest.TestCase):
    def setUp(self):
        self.sp = MagicMock()
        self.sp.devices.return_value = {'devices': [{'id': 'other', 'name': 'Phone'}, DEVICE]}
        self.player = MagicMock()
        self.publish = MagicMock()
        self.backend = SpotifyBackend(self.sp, 'Phoniebox', self.player, self.publish)
        self.player.active_backend = self.backend


class TestControl(BackendTestCase):
    def test_play_playlist_as_context_and_take_over(self):
        self.backend.play_uri('spotify:playlist:abc')
        self.sp.start_playback.assert_called_once_with(device_id='dev123', context_uri='spotify:playlist:abc')
        self.player.backend_started.assert_called_once_with(self.backend)

    def test_play_track_as_single_uri(self):
        self.backend.play_uri('https://open.spotify.com/track/abc')
        self.sp.start_playback.assert_called_once_with(device_id='dev123', uris=['spotify:track:abc'])

    def test_play_failure_does_not_take_over(self):
        self.sp.start_playback.side_effect = RuntimeError('boom')
        self.backend.play_uri('spotify:album:abc')
        self.player.backend_started.assert_not_called()

    def test_device_not_found(self):
        self.sp.devices.return_value = {'devices': [{'id': 'other', 'name': 'Phone'}]}
        self.backend.play_uri('spotify:album:abc')
        self.sp.start_playback.assert_not_called()
        self.player.backend_started.assert_not_called()

    def test_invalid_uri_raises(self):
        with self.assertRaises(ValueError):
            self.backend.play_uri('some/folder')

    def test_device_id_cached_and_reset_on_error(self):
        self.backend.next()
        self.backend.prev()
        self.assertEqual(self.sp.devices.call_count, 1)
        self.sp.next_track.side_effect = RuntimeError('device gone')
        self.backend.next()
        self.backend.prev()
        self.assertEqual(self.sp.devices.call_count, 2)

    def test_transport(self):
        b = self.backend
        b.next()
        b.prev()
        b.seek(12.5)
        b.pause(1)
        b.pause(0)
        b.stop()
        self.sp.next_track.assert_called_once_with(device_id='dev123')
        self.sp.previous_track.assert_called_once_with(device_id='dev123')
        self.sp.seek_track.assert_called_once_with(12500, device_id='dev123')
        self.assertEqual(self.sp.pause_playback.call_count, 2)
        self.sp.start_playback.assert_called_once_with(device_id='dev123')

    def test_toggle_uses_last_status(self):
        self.backend._last_status = {'state': 'play'}
        self.backend.toggle()
        self.sp.pause_playback.assert_called_once()
        self.backend._last_status = {'state': 'pause'}
        self.backend.toggle()
        self.sp.start_playback.assert_called_once()

    def test_shuffle(self):
        self.backend.shuffle('enable')
        self.sp.shuffle.assert_called_with(True, device_id='dev123')
        self.backend._last_status = {'random': '1'}
        self.backend.shuffle('toggle')
        self.sp.shuffle.assert_called_with(False, device_id='dev123')
        self.sp.shuffle.reset_mock()
        self.backend.shuffle('nonsense')
        self.sp.shuffle.assert_not_called()

    def test_repeat_toggle_cycle(self):
        cycle = [({'repeat': '0', 'single': '0'}, 'context'),
                 ({'repeat': '1', 'single': '0'}, 'track'),
                 ({'repeat': '1', 'single': '1'}, 'off')]
        for status, expected in cycle:
            self.backend._last_status = status
            self.backend.repeat('toggle')
            self.sp.repeat.assert_called_with(expected, device_id='dev123')
        self.backend.repeat('disable')
        self.sp.repeat.assert_called_with('off', device_id='dev123')


class TestPolling(BackendTestCase):
    def test_publishes_status_while_active(self):
        self.sp.current_playback.return_value = playback()
        self.backend.poll_status()
        topic, payload = self.publish.call_args[0]
        self.assertEqual((topic, payload['title']), ('playerstatus', 'Song'))
        self.assertEqual(self.backend.playerstatus()['state'], 'play')

    def test_inactive_does_not_call_api_if_takeover_is_off(self):
        self.player.active_backend = None
        self.backend = SpotifyBackend(self.sp, 'Phoniebox', self.player, self.publish, idle_poll_interval=0)
        self.player.active_backend = None
        self.backend.poll_status()
        self.sp.current_playback.assert_not_called()
        self.publish.assert_not_called()

    def test_api_error_keeps_control(self):
        self.sp.current_playback.side_effect = RuntimeError('network')
        for _ in range(_LOST_POLLS_LIMIT + 1):
            self.backend.poll_status()
        self.player.backend_stopped.assert_not_called()

    def test_hands_back_control_after_repeated_loss(self):
        self.sp.current_playback.return_value = None
        for _ in range(_LOST_POLLS_LIMIT - 1):
            self.backend.poll_status()
        self.player.backend_stopped.assert_not_called()
        self.backend.poll_status()
        self.player.backend_stopped.assert_called_once_with(self.backend)
        self.publish.assert_not_called()

    def test_other_device_counts_as_lost_and_recovers(self):
        self.sp.current_playback.return_value = playback(device='Phone')
        self.backend.poll_status()
        self.backend.poll_status()
        self.sp.current_playback.return_value = playback()
        self.backend.poll_status()
        for _ in range(_LOST_POLLS_LIMIT - 1):
            self.sp.current_playback.return_value = playback(device='Phone')
            self.backend.poll_status()
        self.player.backend_stopped.assert_not_called()


class TestWithoutClient(BackendTestCase):
    def setUp(self):
        super().setUp()
        self.backend.set_client(None)

    def test_not_ready(self):
        self.assertFalse(self.backend.is_ready)
        self.assertIsNone(self.backend.device_visible())

    def test_play_uri_does_nothing(self):
        self.backend.play_uri('spotify:playlist:abc')
        self.sp.start_playback.assert_not_called()
        self.player.backend_started.assert_not_called()

    def test_commands_and_polling_do_not_raise(self):
        for call in (self.backend.play, self.backend.stop, self.backend.next, self.backend.prev, self.backend.toggle,
                     self.backend.poll_status, lambda: self.backend.seek(3), lambda: self.backend.shuffle('enable'),
                     lambda: self.backend.repeat('disable')):
            call()
        self.sp.current_playback.assert_not_called()


class TestSetup(BackendTestCase):
    def test_set_client_makes_ready_and_forgets_device(self):
        self.backend.next()
        self.assertEqual(self.sp.devices.call_count, 1)
        new_sp = MagicMock()
        new_sp.devices.return_value = {'devices': [DEVICE]}
        self.backend.set_client(new_sp)
        self.assertTrue(self.backend.is_ready)
        self.backend.next()
        self.assertEqual(new_sp.devices.call_count, 1)

    def test_device_visible(self):
        self.assertTrue(self.backend.device_visible())
        self.sp.devices.return_value = {'devices': []}
        self.assertFalse(self.backend.device_visible())
        self.sp.devices.side_effect = RuntimeError('network')
        self.assertIsNone(self.backend.device_visible())

    def test_release_stops_and_hands_back_control_if_active(self):
        self.backend.release()
        self.sp.pause_playback.assert_called_once_with(device_id='dev123')
        self.player.backend_stopped.assert_called_once_with(self.backend)

    def test_release_does_nothing_if_mpd_is_in_control(self):
        self.player.active_backend = None
        self.backend.release()
        self.sp.pause_playback.assert_not_called()
        self.player.backend_stopped.assert_not_called()


class TestListPlaylists(BackendTestCase):
    @staticmethod
    def item(n, **extra):
        return {'name': f'List {n}', 'uri': f'spotify:playlist:{n}', 'owner': {'display_name': 'Me'},
                'tracks': {'total': n}, 'images': [{'url': f'http://img/{n}'}], **extra}

    def test_maps_fields(self):
        self.sp.current_user_playlists.return_value = {'items': [self.item(3)], 'next': None}
        self.assertEqual(self.backend.list_playlists(), [
            {'name': 'List 3', 'uri': 'spotify:playlist:3', 'owner': 'Me', 'tracks': 3, 'image': 'http://img/3'}])

    def test_pages_are_followed(self):
        pages = [{'items': [self.item(i) for i in range(50)], 'next': 'x'},
                 {'items': [self.item(i) for i in range(50, 60)], 'next': None}]
        self.sp.current_user_playlists.side_effect = pages
        result = self.backend.list_playlists()
        self.assertEqual(len(result), 60)
        self.assertEqual([c.kwargs['offset'] for c in self.sp.current_user_playlists.call_args_list], [0, 50])

    def test_empty_entries_and_missing_fields_are_tolerated(self):
        bare = {'name': 'Bare', 'uri': 'spotify:playlist:bare'}
        self.sp.current_user_playlists.return_value = {'items': [None, {'name': 'no uri'}, bare], 'next': None}
        self.assertEqual(self.backend.list_playlists(),
                         [{'name': 'Bare', 'uri': 'spotify:playlist:bare', 'owner': '', 'tracks': None, 'image': ''}])

    def test_track_count_under_other_key(self):
        self.sp.current_user_playlists.return_value = {'items': [self.item(2, tracks=None, items={'total': 7})],
                                                       'next': None}
        self.assertEqual(self.backend.list_playlists()[0]['tracks'], 7)

    def test_endless_paging_is_capped(self):
        self.sp.current_user_playlists.side_effect = lambda limit, offset: {
            'items': [self.item(offset + i) for i in range(limit)], 'next': 'more'}
        self.assertEqual(len(self.backend.list_playlists()), 500)

    def test_not_set_up(self):
        self.backend.set_client(None)
        with self.assertRaises(SpotifyError):
            self.backend.list_playlists()

    def test_is_callable_through_rpc(self):
        self.assertTrue(getattr(SpotifyBackend.list_playlists, 'plugs_callable', False))


class TestSecondSwipe(BackendTestCase):
    def setUp(self):
        super().setUp()
        self.player.handle_second_swipe.return_value = True

    def test_same_content_while_active_is_second_swipe(self):
        self.backend.play_uri('spotify:playlist:abc')
        self.sp.start_playback.reset_mock()
        self.backend.play_uri('https://open.spotify.com/playlist/abc?si=x')  # a link to the same content
        self.player.handle_second_swipe.assert_called_once_with(stopped=False)
        self.sp.start_playback.assert_not_called()
        self.assertEqual(self.player.backend_started.call_count, 1)

    def test_first_swipe_never_asks(self):
        self.backend.play_uri('spotify:playlist:abc')
        self.player.handle_second_swipe.assert_not_called()

    def test_player_can_refuse_the_second_swipe(self):
        self.backend.play_uri('spotify:playlist:abc')
        self.player.handle_second_swipe.return_value = False
        self.backend.play_uri('spotify:playlist:abc')
        self.assertEqual(self.sp.start_playback.call_count, 2)

    def test_other_content_is_first_swipe(self):
        self.backend.play_uri('spotify:playlist:abc')
        self.backend.play_uri('spotify:playlist:other')
        self.player.handle_second_swipe.assert_not_called()
        self.assertEqual(self.sp.start_playback.call_count, 2)

    def test_same_kind_but_other_id_and_same_id_other_kind(self):
        self.backend.play_uri('spotify:album:abc')
        self.backend.play_uri('spotify:playlist:abc')
        self.player.handle_second_swipe.assert_not_called()

    def test_not_a_second_swipe_if_mpd_took_over_in_between(self):
        self.backend.play_uri('spotify:playlist:abc')
        self.player.active_backend = None  # MPD played something else, Spotify was stopped
        self.backend.play_uri('spotify:playlist:abc')
        self.player.handle_second_swipe.assert_not_called()
        self.assertEqual(self.sp.start_playback.call_count, 2)

    def test_failed_start_is_not_remembered(self):
        self.sp.start_playback.side_effect = RuntimeError('boom')
        self.backend.play_uri('spotify:playlist:abc')
        self.sp.start_playback.side_effect = None
        self.backend.play_uri('spotify:playlist:abc')
        self.player.handle_second_swipe.assert_not_called()

    def test_released_or_lost_session_forgets_content(self):
        self.backend.play_uri('spotify:playlist:abc')
        self.backend.release()
        self.player.active_backend = self.backend
        self.backend.play_uri('spotify:playlist:abc')
        self.player.handle_second_swipe.assert_not_called()

    def test_restart_starts_last_content_again(self):
        self.backend.play_uri('spotify:playlist:abc')
        self.backend.restart()
        self.assertEqual(self.sp.start_playback.call_args_list[-1].kwargs,
                         {'device_id': 'dev123', 'context_uri': 'spotify:playlist:abc'})
        self.backend.play_uri('spotify:track:t1')
        self.backend.restart()
        self.assertEqual(self.sp.start_playback.call_args_list[-1].kwargs,
                         {'device_id': 'dev123', 'uris': ['spotify:track:t1']})

    def test_restart_without_content_does_nothing(self):
        self.backend.restart()
        self.sp.start_playback.assert_not_called()


if __name__ == '__main__':
    unittest.main()


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class RateLimitError(Exception):
    """Looks like spotipy.SpotifyException"""
    def __init__(self, retry_after=None):
        self.http_status = 429
        self.headers = {} if retry_after is None else {'Retry-After': str(retry_after)}


class TestRateLimit(BackendTestCase):
    def setUp(self):
        super().setUp()
        self.clock = FakeClock()
        self.backend = SpotifyBackend(self.sp, 'Phoniebox', self.player, self.publish, clock=self.clock)
        self.player.active_backend = self.backend

    def test_retry_after_seconds(self):
        self.assertEqual(retry_after_seconds(RateLimitError(17)), 17)
        self.assertEqual(retry_after_seconds(RateLimitError()), 30)
        self.assertEqual(retry_after_seconds(RateLimitError(0)), 1)
        error = RateLimitError()
        error.headers = {'Retry-After': 'soon'}
        self.assertEqual(retry_after_seconds(error), 30)
        self.assertIsNone(retry_after_seconds(ValueError('x')))
        error = RateLimitError()
        error.http_status = 500
        self.assertIsNone(retry_after_seconds(error))

    def test_poll_rate_limited_pauses_polling(self):
        self.sp.current_playback.side_effect = RateLimitError(60)
        self.backend.poll_status()
        self.assertEqual(self.sp.current_playback.call_count, 1)
        self.assertAlmostEqual(self.backend.rate_limit_pause(), 60)

        for _ in range(5):
            self.backend.poll_status()
        self.assertEqual(self.sp.current_playback.call_count, 1)

        # The pause does not count as lost playback, control stays with Spotify
        self.player.backend_stopped.assert_not_called()

    def test_polling_resumes_after_the_pause(self):
        self.sp.current_playback.side_effect = RateLimitError(60)
        self.backend.poll_status()
        self.clock.now += 61
        self.sp.current_playback.side_effect = None
        self.sp.current_playback.return_value = playback()
        self.backend.poll_status()
        self.assertEqual(self.sp.current_playback.call_count, 2)
        self.assertEqual(self.backend.rate_limit_pause(), 0)
        self.publish.assert_called()

    def test_commands_send_no_request_while_paused(self):
        self.sp.current_playback.side_effect = RateLimitError(60)
        self.backend.poll_status()
        self.backend.pause()
        self.backend.next()
        self.sp.pause_playback.assert_not_called()
        self.sp.next_track.assert_not_called()
        self.sp.devices.assert_not_called()

    def test_play_uri_while_paused_does_not_take_over(self):
        self.sp.current_playback.side_effect = RateLimitError(60)
        self.backend.poll_status()
        self.backend.play_uri('spotify:playlist:abc')
        self.sp.start_playback.assert_not_called()
        self.player.backend_started.assert_not_called()

    def test_rate_limited_command_starts_a_pause(self):
        self.sp.pause_playback.side_effect = RateLimitError(20)
        self.backend.pause()
        self.assertAlmostEqual(self.backend.rate_limit_pause(), 20)

    def test_rate_limited_start_starts_a_pause(self):
        self.sp.start_playback.side_effect = RateLimitError(20)
        self.backend.play_uri('spotify:playlist:abc')
        self.assertAlmostEqual(self.backend.rate_limit_pause(), 20)
        self.player.backend_started.assert_not_called()

    def test_other_errors_start_no_pause(self):
        self.sp.current_playback.side_effect = ConnectionError('down')
        self.backend.poll_status()
        self.assertEqual(self.backend.rate_limit_pause(), 0)
        self.backend.poll_status()
        self.assertEqual(self.sp.current_playback.call_count, 2)

    def test_list_playlists_raises_while_paused(self):
        self.sp.current_user_playlists.side_effect = RateLimitError(40)
        with self.assertRaises(RateLimitError):
            self.backend.list_playlists()
        with self.assertRaises(SpotifyRateLimited):
            self.backend.list_playlists()
        self.assertEqual(self.sp.current_user_playlists.call_count, 1)

    def test_device_visible_is_unknown_while_paused(self):
        self.sp.devices.side_effect = RateLimitError(40)
        self.assertIsNone(self.backend.device_visible())
        self.sp.devices.side_effect = None
        self.assertIsNone(self.backend.device_visible())
        self.assertEqual(self.sp.devices.call_count, 1)

    def test_new_client_clears_the_pause(self):
        self.sp.current_playback.side_effect = RateLimitError(60)
        self.backend.poll_status()
        self.backend.set_client(self.sp)
        self.assertEqual(self.backend.rate_limit_pause(), 0)


class TestTakeover(BackendTestCase):
    """Spotify was started on our device from outside, e.g. in the Spotify app"""
    def setUp(self):
        super().setUp()
        self.clock = FakeClock()
        self.backend = SpotifyBackend(self.sp, 'Phoniebox', self.player, self.publish, clock=self.clock,
                                      idle_poll_interval=5)
        self.player.active_backend = None

    def test_takes_over_playing_music_on_our_device(self):
        self.sp.current_playback.return_value = playback()
        self.backend.poll_status()
        self.player.backend_started.assert_called_once_with(self.backend)
        topic, payload = self.publish.call_args[0]
        self.assertEqual((topic, payload['title'], payload['state']), ('playerstatus', 'Song', 'play'))
        self.assertEqual(self.backend.playerstatus()['title'], 'Song')

    def test_leaves_paused_music_alone(self):
        self.sp.current_playback.return_value = playback(is_playing=False)
        self.backend.poll_status()
        self.player.backend_started.assert_not_called()

    def test_leaves_other_devices_alone(self):
        self.sp.current_playback.return_value = playback(device='Phone')
        self.backend.poll_status()
        self.player.backend_started.assert_not_called()

    def test_nothing_playing(self):
        self.sp.current_playback.return_value = None
        self.backend.poll_status()
        self.player.backend_started.assert_not_called()

    def test_checks_only_once_per_interval(self):
        self.sp.current_playback.return_value = None
        self.backend.poll_status()
        self.clock.now += 2
        self.backend.poll_status()
        self.assertEqual(self.sp.current_playback.call_count, 1)
        self.clock.now += 3
        self.backend.poll_status()
        self.assertEqual(self.sp.current_playback.call_count, 2)

    def test_forgets_what_was_started_by_card(self):
        self.backend._last_content = ('playlist', 'spotify:playlist:abc')
        self.sp.current_playback.return_value = playback()
        self.backend.poll_status()
        self.assertIsNone(self.backend._last_content)

    def test_no_check_without_player_plugin(self):
        backend = SpotifyBackend(self.sp, 'Phoniebox', None, self.publish, clock=self.clock)
        backend.poll_status()
        self.sp.current_playback.assert_not_called()

    def test_no_check_while_rate_limited(self):
        self.sp.current_playback.side_effect = RateLimitError(60)
        self.backend.poll_status()
        self.clock.now += 10
        self.backend.poll_status()
        self.assertEqual(self.sp.current_playback.call_count, 1)

    def test_error_does_not_take_over(self):
        self.sp.current_playback.side_effect = RuntimeError('network')
        self.backend.poll_status()
        self.player.backend_started.assert_not_called()

    def test_does_not_take_back_what_it_stopped_itself(self):
        # MPD starts a card and stops Spotify: Spotify may still report 'playing' for a moment
        self.backend.stop()
        self.sp.current_playback.return_value = playback()
        self.backend.poll_status()
        self.clock.now += 5
        self.backend.poll_status()
        self.player.backend_started.assert_not_called()
        self.sp.current_playback.assert_not_called()

    def test_takes_over_again_after_the_cooldown(self):
        self.backend.stop()
        self.clock.now += 15.1
        self.sp.current_playback.return_value = playback()
        self.backend.poll_status()
        self.player.backend_started.assert_called_once_with(self.backend)

    def test_cooldown_is_configurable_and_can_be_off(self):
        backend = SpotifyBackend(self.sp, 'Phoniebox', self.player, self.publish, clock=self.clock,
                                 idle_poll_interval=5, takeover_cooldown=0)
        backend.stop()
        self.sp.current_playback.return_value = playback()
        backend.poll_status()
        self.player.backend_started.assert_called_once_with(backend)

    def test_pause_does_not_start_the_cooldown(self):
        self.backend.pause(1)
        self.sp.current_playback.return_value = playback()
        self.backend.poll_status()
        self.player.backend_started.assert_called_once_with(self.backend)

    def test_card_swipe_after_takeover_is_a_first_swipe(self):
        self.sp.current_playback.return_value = playback()
        self.backend.poll_status()
        self.player.active_backend = self.backend
        self.backend.play_uri('spotify:playlist:abc')
        self.player.handle_second_swipe.assert_not_called()
        self.sp.start_playback.assert_called_once()
