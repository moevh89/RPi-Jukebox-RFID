""" Tests for the Bluetooth player backend (BlueZ replaced by a fake client)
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

from components.playerbluetooth.backend import BluetoothBackend, map_player_to_status, _LOST_POLLS_LIMIT  # noqa: E402
from components.playerbluetooth.bluez import BluezError  # noqa: E402

PATH = '/org/bluez/hci0/dev_94_45_60_B0_CA_71/player0'


def player(status='playing', **extra):
    props = {'Status': status, 'Position': 12500, 'Shuffle': 'off', 'Repeat': 'off', 'DeviceName': 'Pixel 8',
             'Track': {'Title': 'Song', 'Artist': 'Artist', 'Album': 'Album', 'Duration': 200000}}
    props.update(extra)
    return props


class FakeClient:
    def __init__(self):
        self.current = {}
        self.connected = {}
        self.calls = []
        self.error = None

    def players(self):
        if self.error:
            raise self.error
        return dict(self.current)

    def snapshot(self):
        return self.players(), dict(self.connected)

    def command(self, path, method):
        if self.error:
            raise self.error
        self.calls.append((path, method))

    def set_property(self, path, name, value):
        self.calls.append((path, name, value))


class FakePlayerCtrl:
    """Mimics the part of PlayerMPD the backend uses"""

    def __init__(self):
        self.active_backend = None

    def backend_started(self, backend):
        self.active_backend = backend

    def backend_stopped(self, backend):
        if self.active_backend is backend:
            self.active_backend = None


class Base(unittest.TestCase):
    def setUp(self):
        self.client = FakeClient()
        self.ctrl = FakePlayerCtrl()
        self.publish = MagicMock()
        self.now = 1000.0
        self.on_connected = MagicMock()
        self.backend = BluetoothBackend(self.client, self.ctrl, self.publish, clock=lambda: self.now,
                                        takeover_cooldown=5.0, on_connected=self.on_connected)

    def activate(self):
        self.client.current = {PATH: player()}
        self.backend.poll_status()
        self.assertIs(self.ctrl.active_backend, self.backend)
        self.publish.reset_mock()


class TestMapping(unittest.TestCase):
    def test_none_is_stop(self):
        self.assertEqual(map_player_to_status(None), {'state': 'stop'})

    def test_playing(self):
        s = map_player_to_status(player())
        self.assertEqual((s['state'], s['title'], s['artist'], s['album']), ('play', 'Song', 'Artist', 'Album'))
        self.assertEqual((s['elapsed'], s['duration']), (12.5, 200.0))
        self.assertEqual((s['source'], s['device']), ('bluetooth', 'Pixel 8'))

    def test_states(self):
        self.assertEqual(map_player_to_status(player('paused'))['state'], 'pause')
        self.assertEqual(map_player_to_status(player('stopped'))['state'], 'stop')
        self.assertEqual(map_player_to_status(player('error'))['state'], 'stop')
        self.assertEqual(map_player_to_status(player('forward-seek'))['state'], 'play')

    def test_flags(self):
        s = map_player_to_status(player(Shuffle='alltracks', Repeat='singletrack'))
        self.assertEqual((s['random'], s['repeat'], s['single']), ('1', '1', '1'))
        s = map_player_to_status(player(Repeat='alltracks'))
        self.assertEqual((s['random'], s['repeat'], s['single']), ('0', '1', '0'))

    def test_missing_track_info(self):
        s = map_player_to_status({'Status': 'playing'})
        self.assertEqual((s['title'], s['duration'], s['elapsed']), ('', 0, 0))


class TestTakeover(Base):
    def test_phone_starts_playing_takes_over(self):
        self.client.current = {PATH: player()}
        self.backend.poll_status()
        self.assertIs(self.ctrl.active_backend, self.backend)
        self.publish.assert_called_once()
        self.assertEqual(self.publish.call_args[0][0], 'playerstatus')
        self.assertEqual(self.backend.playerstatus()['title'], 'Song')

    def test_paused_phone_is_left_alone(self):
        self.client.current = {PATH: player('paused')}
        self.backend.poll_status()
        self.assertIsNone(self.ctrl.active_backend)
        self.publish.assert_not_called()

    def test_no_player(self):
        self.backend.poll_status()
        self.assertIsNone(self.ctrl.active_backend)

    def test_bluez_unavailable_is_harmless(self):
        self.client.error = BluezError("no bus")
        self.backend.poll_status()
        self.backend.poll_status()
        self.assertIsNone(self.ctrl.active_backend)

    def test_start_after_pause_takes_over_again(self):
        self.client.current = {PATH: player('paused')}
        self.backend.poll_status()
        self.client.current = {PATH: player('playing')}
        self.backend.poll_status()
        self.assertIs(self.ctrl.active_backend, self.backend)

    def test_phone_that_keeps_playing_after_our_stop_is_not_taken_over_again(self):
        self.activate()
        self.ctrl.active_backend = None  # MPD took over
        self.backend.stop()
        self.client.current = {PATH: player('playing')}  # status lags behind
        self.backend.poll_status()
        self.assertIsNone(self.ctrl.active_backend)
        # even long after the cooldown: it never went through 'paused' in between
        self.now += 60
        self.backend.poll_status()
        self.assertIsNone(self.ctrl.active_backend)

    def test_cooldown_blocks_even_a_new_start(self):
        self.activate()
        self.ctrl.active_backend = None
        self.backend.stop()
        self.client.current = {PATH: player('paused')}
        self.backend.poll_status()
        self.client.current = {PATH: player('playing')}
        self.backend.poll_status()  # within the cooldown
        self.assertIsNone(self.ctrl.active_backend)
        self.now += 10
        self.client.current = {PATH: player('paused')}
        self.backend.poll_status()
        self.client.current = {PATH: player('playing')}
        self.backend.poll_status()
        self.assertIs(self.ctrl.active_backend, self.backend)

    def test_without_player_ctrl_nothing_happens(self):
        backend = BluetoothBackend(self.client, None, self.publish)
        self.client.current = {PATH: player()}
        backend.poll_status()
        self.publish.assert_not_called()


PHONE = '/org/bluez/hci0/dev_94_45_60_B0_CA_71'


class TestConnectionNotice(Base):
    def test_first_look_only_takes_note(self):
        self.client.connected = {PHONE: 'Pixel 8'}
        self.backend.poll_status()
        self.on_connected.assert_not_called()

    def test_new_device_is_announced_once(self):
        self.backend.poll_status()
        self.client.connected = {PHONE: 'Pixel 8'}
        self.backend.poll_status()
        self.backend.poll_status()
        self.on_connected.assert_called_once_with('Pixel 8')

    def test_reconnect_is_announced_again(self):
        self.backend.poll_status()
        self.client.connected = {PHONE: 'Pixel 8'}
        self.backend.poll_status()
        self.client.connected = {}
        self.backend.poll_status()
        self.client.connected = {PHONE: 'Pixel 8'}
        self.backend.poll_status()
        self.assertEqual(self.on_connected.call_count, 2)

    def test_disconnect_is_silent(self):
        self.client.connected = {PHONE: 'Pixel 8'}
        self.backend.poll_status()
        self.client.connected = {}
        self.backend.poll_status()
        self.on_connected.assert_not_called()

    def test_two_devices_at_once_give_one_notice(self):
        self.backend.poll_status()
        self.client.connected = {PHONE: 'Pixel 8', '/dev2': 'Kopfhörer'}
        self.backend.poll_status()
        self.on_connected.assert_called_once()

    def test_bluez_glitch_does_not_announce_the_device_again(self):
        self.client.connected = {PHONE: 'Pixel 8'}
        self.backend.poll_status()
        self.client.error = BluezError("glitch")
        self.backend.poll_status()
        self.client.error = None
        self.backend.poll_status()
        self.on_connected.assert_not_called()

    def test_failing_notice_does_not_stop_polling(self):
        self.on_connected.side_effect = RuntimeError('no sound card')
        self.backend.poll_status()
        self.client.connected = {PHONE: 'Pixel 8'}
        self.client.current = {PATH: player()}
        self.backend.poll_status()
        self.assertIs(self.ctrl.active_backend, self.backend)

    def test_without_notice_function_nothing_happens(self):
        backend = BluetoothBackend(self.client, self.ctrl, self.publish)
        backend.poll_status()
        self.client.connected = {PHONE: 'Pixel 8'}
        backend.poll_status()


class TestActive(Base):
    def test_status_is_published(self):
        self.activate()
        self.client.current = {PATH: player('paused', Position=30000)}
        self.backend.poll_status()
        status = self.publish.call_args[0][1]
        self.assertEqual((status['state'], status['elapsed']), ('pause', 30.0))

    def test_paused_phone_keeps_control(self):
        self.activate()
        self.client.current = {PATH: player('paused')}
        self.backend.poll_status()
        self.assertIs(self.ctrl.active_backend, self.backend)

    def test_control_returns_to_mpd_when_phone_disappears(self):
        self.activate()
        self.client.current = {}
        for _ in range(_LOST_POLLS_LIMIT - 1):
            self.backend.poll_status()
            self.assertIs(self.ctrl.active_backend, self.backend)
        self.backend.poll_status()
        self.assertIsNone(self.ctrl.active_backend)
        self.assertEqual(self.backend.playerstatus(), {'state': 'stop'})

    def test_short_gap_is_tolerated(self):
        self.activate()
        self.client.current = {}
        self.backend.poll_status()
        self.client.current = {PATH: player()}
        self.backend.poll_status()
        self.client.current = {}
        self.backend.poll_status()
        self.assertIs(self.ctrl.active_backend, self.backend)

    def test_after_release_a_new_start_takes_over(self):
        self.activate()
        self.client.current = {}
        for _ in range(_LOST_POLLS_LIMIT):
            self.backend.poll_status()
        self.client.current = {PATH: player()}
        self.backend.poll_status()
        self.assertIs(self.ctrl.active_backend, self.backend)


class TestCommands(Base):
    def test_transport(self):
        self.activate()
        self.backend.play()
        self.backend.next()
        self.backend.prev()
        self.backend.pause()
        self.backend.pause(0)
        self.backend.restart()
        self.assertEqual([c[1] for c in self.client.calls],
                         ['Play', 'Next', 'Previous', 'Pause', 'Play', 'Previous'])
        self.assertTrue(all(c[0] == PATH for c in self.client.calls))

    def test_toggle_follows_state(self):
        self.activate()
        self.backend.toggle()
        self.client.current = {PATH: player('paused')}
        self.backend.poll_status()
        self.backend.toggle()
        self.assertEqual([c[1] for c in self.client.calls], ['Pause', 'Play'])

    def test_stop_pauses_phone(self):
        self.activate()
        self.backend.stop()
        self.assertEqual(self.client.calls, [(PATH, 'Pause')])
        self.assertEqual(self.backend.playerstatus(), {'state': 'stop'})

    def test_command_without_known_path_looks_it_up(self):
        self.client.current = {PATH: player('paused')}
        self.backend.play()
        self.assertEqual(self.client.calls, [(PATH, 'Play')])

    def test_command_without_phone_does_not_raise(self):
        self.backend.next()
        self.assertEqual(self.client.calls, [])

    def test_bluez_error_does_not_raise(self):
        self.activate()
        self.client.error = BluezError("boom")
        self.backend.next()
        self.backend.stop()

    def test_seek_unsupported(self):
        self.activate()
        self.backend.seek(30)
        self.assertEqual(self.client.calls, [])

    def test_shuffle(self):
        self.activate()
        self.backend.shuffle('toggle')
        self.backend.shuffle('disable')
        self.backend.shuffle('enable')
        self.backend.shuffle('nonsense')
        self.assertEqual([c[1:] for c in self.client.calls],
                         [('Shuffle', 'alltracks'), ('Shuffle', 'off'), ('Shuffle', 'alltracks')])

    def test_repeat_toggle_cycle(self):
        self.client.current = {PATH: player(Repeat='alltracks')}
        self.backend.poll_status()
        self.backend.repeat('toggle')
        self.client.current = {PATH: player(Repeat='singletrack')}
        self.backend.poll_status()
        self.backend.repeat('toggle')
        self.assertEqual([c[1:] for c in self.client.calls], [('Repeat', 'singletrack'), ('Repeat', 'off')])

    def test_repeat_options(self):
        self.activate()
        for option in ('enable_repeat', 'enable_repeat_single', 'disable', 'toggle_repeat', 'toggle_repeat_single'):
            self.backend.repeat(option)
        self.assertEqual([c[2] for c in self.client.calls],
                         ['alltracks', 'singletrack', 'off', 'alltracks', 'singletrack'])


if __name__ == '__main__':
    unittest.main()
