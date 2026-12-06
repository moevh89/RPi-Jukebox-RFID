""" Tests for the BlueZ client and the pairing mode against a fake BlueZ on a private D-Bus daemon
"""
import os
import sys
import time
import unittest
from unittest.mock import MagicMock

sys.modules['jukebox.publishing'] = MagicMock()
sys.path.insert(0, os.path.dirname(__file__))

import jukebox.plugs as plugs  # noqa: E402

plugs.finalize = lambda f: f
plugs.atexit = lambda f: f

from jeepney import MessageType  # noqa: E402
from jeepney.io.blocking import open_dbus_connection  # noqa: E402

from components.playerbluetooth.bluez import BluezError, BluezMediaClient  # noqa: E402
from components.playerbluetooth.pairing import AGENT_PATH, BluetoothPairing  # noqa: E402
from fake_bluez import ADAPTER, DEVICE, PLAYER, FakeBluez, PrivateBus, dbus_available  # noqa: E402


@unittest.skipUnless(dbus_available(), "dbus-daemon not installed")
class DBusTestCase(unittest.TestCase):
    def setUp(self):
        self.bus = PrivateBus()
        self.addCleanup(self.bus.stop)
        self.bluez = FakeBluez(self.bus.address)
        self.bluez.start()
        self.addCleanup(self.bluez.stop)
        self.client = BluezMediaClient(bus=self.bus.address)
        self.addCleanup(self.client.close)


class TestClient(DBusTestCase):
    def test_players(self):
        players = self.client.players()
        self.assertEqual(list(players), [PLAYER])
        props = players[PLAYER]
        self.assertEqual(props['Status'], 'paused')
        self.assertEqual(props['Track'], {'Title': 'Song', 'Artist': 'Artist', 'Duration': 200000})
        self.assertEqual(props['DeviceName'], 'Pixel 8')

    def test_snapshot_gives_players_and_connected_devices(self):
        players, connected = self.client.snapshot()
        self.assertEqual(list(players), [PLAYER])
        self.assertEqual(connected, {DEVICE: 'Pixel 8'})
        self.bluez.device['Connected'] = ('b', False)
        self.assertEqual(self.client.snapshot()[1], {})

    def test_no_player(self):
        self.bluez.has_player = False
        self.assertEqual(self.client.players(), {})

    def test_command_changes_status(self):
        self.client.command(PLAYER, 'Play')
        self.assertEqual(self.client.players()[PLAYER]['Status'], 'playing')
        self.client.command(PLAYER, 'Pause')
        self.assertEqual(self.client.players()[PLAYER]['Status'], 'paused')

    def test_set_property(self):
        self.client.set_property(PLAYER, 'Shuffle', 'alltracks')
        self.assertEqual(self.client.players()[PLAYER]['Shuffle'], 'alltracks')

    def test_error_reply_raises(self):
        with self.assertRaises(BluezError):
            self.client.set_property('/nowhere', 'Shuffle', 'off')

    def test_adapters_and_devices(self):
        self.assertEqual(list(self.client.adapters()), [ADAPTER])
        self.assertEqual(self.client.devices()[DEVICE]['Alias'], 'Pixel 8')

    def test_no_bus_raises(self):
        client = BluezMediaClient(bus='unix:path=/nonexistent/socket')
        with self.assertRaises(BluezError):
            client.players()

    def test_reconnects_after_bus_loss(self):
        self.client.players()
        self.client.close()
        self.assertEqual(list(self.client.players()), [PLAYER])


class TestPairing(DBusTestCase):
    def setUp(self):
        super().setUp()
        self.pairing = BluetoothPairing(self.client, client_factory=lambda: BluezMediaClient(bus=self.bus.address))
        self.addCleanup(self.pairing.stop_pairing)
        self.peer = open_dbus_connection(bus=self.bus.address)
        self.addCleanup(self.peer.close)

    def wait_for(self, condition, seconds=5):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if condition():
                return True
            time.sleep(0.05)
        return False

    def test_rpc_methods_are_tagged_as_plugin_callable(self):
        # Without the tag the Web App gets "not tagged as plugin callable"
        for name in ('start_pairing', 'stop_pairing', 'pairing_status'):
            self.assertTrue(getattr(getattr(self.pairing, name), 'plugs_callable', False), name)

    def test_start_makes_adapter_visible_and_registers_agent(self):
        status = self.pairing.start_pairing(60)
        self.assertTrue(status['active'])
        self.assertTrue(0 < status['seconds_left'] <= 60)
        self.assertEqual(self.bluez.adapter['Discoverable'][1], True)
        self.assertEqual(self.bluez.adapter['Pairable'][1], True)
        self.assertEqual(self.bluez.adapter['DiscoverableTimeout'][1], 60)
        self.assertEqual(self.bluez.agent[1], AGENT_PATH)
        self.assertIn(('/org/bluez', 'org.bluez.AgentManager1', 'RequestDefaultAgent', (AGENT_PATH,)),
                      self.bluez.calls)

    def test_sound_when_pairing_mode_starts_but_not_when_extended(self):
        started = MagicMock()
        self.pairing._on_started = started
        self.pairing.start_pairing(60)
        started.assert_called_once()
        self.pairing.start_pairing(60)
        started.assert_called_once()

    def test_no_sound_if_pairing_mode_cannot_start(self):
        started = MagicMock()
        client = BluezMediaClient(bus='unix:path=/nonexistent/socket')
        pairing = BluetoothPairing(client, client_factory=lambda: BluezMediaClient(bus='unix:path=/nonexistent/socket'),
                                   on_started=started)
        with self.assertRaises(BluezError):
            pairing.start_pairing(60)
        started.assert_not_called()

    def test_failing_sound_does_not_break_pairing_mode(self):
        self.pairing._on_started = MagicMock(side_effect=RuntimeError('no sound card'))
        self.assertTrue(self.pairing.start_pairing(60)['active'])

    def test_stopped_hook_runs_after_stop_and_after_timeout_but_not_before(self):
        stopped = MagicMock()
        self.pairing._on_stopped = stopped
        self.pairing.start_pairing(60)
        stopped.assert_not_called()
        self.pairing.stop_pairing()
        self.assertTrue(self.wait_for(lambda: stopped.call_count == 1))
        now = [100.0]
        self.pairing._clock = lambda: now[0]
        self.pairing.start_pairing(60)
        now[0] += 61
        self.assertTrue(self.wait_for(lambda: stopped.call_count == 2))

    def test_failing_stopped_hook_does_not_break_cleanup(self):
        self.pairing._on_stopped = MagicMock(side_effect=RuntimeError('no led'))
        self.pairing.start_pairing(60)
        self.pairing.stop_pairing()
        self.assertEqual(self.bluez.adapter['Discoverable'][1], False)

    def test_stop_restores_everything(self):
        self.pairing.start_pairing(60)
        status = self.pairing.stop_pairing()
        self.assertEqual(status, {'active': False, 'seconds_left': 0})
        self.assertEqual(self.bluez.adapter['Discoverable'][1], False)
        self.assertEqual(self.bluez.adapter['Pairable'][1], False)  # was off before
        self.assertEqual(self.bluez.adapter['DiscoverableTimeout'][1], 180)
        self.assertEqual(self.bluez.adapter['PairableTimeout'][1], 0)
        self.assertIsNone(self.bluez.agent)

    def test_ends_by_itself(self):
        now = [100.0]
        self.pairing._clock = lambda: now[0]
        self.pairing.start_pairing(60)
        now[0] += 61
        self.assertTrue(self.wait_for(lambda: not self.pairing.pairing_status()['active']))
        self.assertTrue(self.wait_for(lambda: self.bluez.agent is None))
        self.assertEqual(self.bluez.adapter['Discoverable'][1], False)

    def test_agent_accepts_pairing_and_service_authorization(self):
        self.pairing.start_pairing(60)
        reply = self.bluez.call_agent(self.peer, 'RequestConfirmation', 'ou', (DEVICE, 572928))
        self.assertEqual(reply.header.message_type, MessageType.method_return)
        reply = self.bluez.call_agent(self.peer, 'AuthorizeService', 'os', (DEVICE, '0000110d-0000-1000-8000'))
        self.assertEqual(reply.header.message_type, MessageType.method_return)

    def test_agent_rejects_pin_requests(self):
        self.pairing.start_pairing(60)
        reply = self.bluez.call_agent(self.peer, 'RequestPinCode', 'o', (DEVICE,))
        self.assertEqual(reply.header.message_type, MessageType.error)

    def test_newly_paired_device_is_trusted(self):
        self.pairing.start_pairing(60)
        self.bluez.new_device = {'Alias': ('s', 'New phone'), 'Paired': ('b', True), 'Trusted': ('b', False)}
        self.assertTrue(self.wait_for(lambda: self.bluez.new_device['Trusted'][1]))

    def test_device_paired_before_is_not_touched(self):
        self.bluez.device['Trusted'] = ('b', False)
        self.pairing.start_pairing(60)
        time.sleep(1.5)
        self.assertFalse(self.bluez.device['Trusted'][1])

    def test_start_twice_extends_time(self):
        now = [100.0]
        self.pairing._clock = lambda: now[0]
        self.pairing.start_pairing(30)
        now[0] += 20
        status = self.pairing.start_pairing(30)
        self.assertEqual(status['seconds_left'], 30)
        self.assertEqual(sum(1 for c in self.bluez.calls if c[2] == 'RegisterAgent'), 1)

    def test_timeout_is_limited(self):
        self.assertLessEqual(self.pairing.start_pairing(100000)['seconds_left'], 600)

    def test_unavailable_bluez_raises_and_stays_inactive(self):
        client = BluezMediaClient(bus='unix:path=/nonexistent/socket')
        pairing = BluetoothPairing(client, client_factory=lambda: BluezMediaClient(bus='unix:path=/nonexistent/socket'))
        with self.assertRaises(BluezError):
            pairing.start_pairing(60)
        self.assertFalse(pairing.pairing_status()['active'])


if __name__ == '__main__':
    unittest.main()
