""" A minimal fake of BlueZ on a private D-Bus daemon, for the tests of the D-Bus client and the pairing mode
"""
import shutil
import subprocess
import threading

from jeepney import DBusAddress, HeaderFields, MessageType, new_error, new_method_call, new_method_return
from jeepney.bus_messages import message_bus
from jeepney.io.blocking import open_dbus_connection

ADAPTER = '/org/bluez/hci0'
DEVICE = '/org/bluez/hci0/dev_94_45_60_B0_CA_71'
PLAYER = DEVICE + '/player0'
NEW_DEVICE = '/org/bluez/hci0/dev_11_22_33_44_55_66'


def dbus_available() -> bool:
    return shutil.which('dbus-daemon') is not None


class PrivateBus:
    """A private session bus daemon"""

    def __init__(self):
        self.proc = subprocess.Popen(['dbus-daemon', '--session', '--nofork', '--print-address'],
                                     stdout=subprocess.PIPE, text=True)
        self.address = self.proc.stdout.readline().strip()

    def stop(self):
        self.proc.terminate()
        self.proc.wait(timeout=5)


class FakeBluez(threading.Thread):
    """Answers the calls of the Jukebox like BlueZ. Its state is plain attributes, so tests can set and read it"""

    def __init__(self, address):
        super().__init__(daemon=True)
        self.address = address
        self.conn = open_dbus_connection(bus=address)
        reply = self.conn.send_and_get_reply(new_method_call(message_bus, 'RequestName', 'su', ('org.bluez', 0)))
        assert reply.body[0] == 1, reply.body
        self.running = True
        self.calls = []
        self.agent = None  # (sender, path)
        self.adapter = {'Pairable': ('b', False), 'Discoverable': ('b', False),
                        'DiscoverableTimeout': ('u', 180), 'PairableTimeout': ('u', 0)}
        self.device = {'Alias': ('s', 'Pixel 8'), 'Paired': ('b', True), 'Trusted': ('b', True),
                       'Connected': ('b', True)}
        self.new_device = None
        self.player = {'Status': ('s', 'paused'), 'Position': ('u', 1000), 'Shuffle': ('s', 'off'),
                       'Repeat': ('s', 'off'), 'Device': ('o', DEVICE),
                       'Track': ('a{sv}', {'Title': ('s', 'Song'), 'Artist': ('s', 'Artist'),
                                           'Duration': ('u', 200000)})}
        self.has_player = True

    def objects(self):
        objects = {ADAPTER: {'org.bluez.Adapter1': dict(self.adapter)},
                   DEVICE: {'org.bluez.Device1': dict(self.device)}}
        if self.has_player:
            objects[PLAYER] = {'org.bluez.MediaPlayer1': dict(self.player)}
        if self.new_device is not None:
            objects[NEW_DEVICE] = {'org.bluez.Device1': dict(self.new_device)}
        return objects

    def run(self):
        while self.running:
            try:
                msg = self.conn.receive(timeout=0.2)
            except TimeoutError:
                continue
            except Exception:  # connection closed
                return
            if msg.header.message_type == MessageType.method_call:
                self.dispatch(msg)

    def dispatch(self, msg):
        fields = msg.header.fields
        path, iface, member = (fields.get(HeaderFields.path), fields.get(HeaderFields.interface),
                               fields.get(HeaderFields.member))
        self.calls.append((path, iface, member, msg.body))
        if member == 'GetManagedObjects':
            self.conn.send_message(new_method_return(msg, 'a{oa{sa{sv}}}', (self.objects(),)))
        elif iface == 'org.bluez.MediaPlayer1':
            status = {'Play': 'playing', 'Pause': 'paused', 'Stop': 'stopped'}.get(member)
            if status:
                self.player['Status'] = ('s', status)
            self.conn.send_message(new_method_return(msg))
        elif iface == 'org.freedesktop.DBus.Properties' and member == 'Set':
            target_iface, name, (sig, value) = msg.body
            target = {ADAPTER: self.adapter, PLAYER: self.player, DEVICE: self.device,
                      NEW_DEVICE: self.new_device}.get(path)
            if target is None:
                self.conn.send_message(new_error(msg, 'org.freedesktop.DBus.Error.UnknownObject'))
            else:
                target[name] = (sig, value)
                self.conn.send_message(new_method_return(msg))
        elif iface == 'org.bluez.AgentManager1':
            if member == 'RegisterAgent':
                self.agent = (fields.get(HeaderFields.sender), msg.body[0])
            elif member == 'UnregisterAgent':
                self.agent = None
            self.conn.send_message(new_method_return(msg))
        else:
            self.conn.send_message(new_error(msg, 'org.freedesktop.DBus.Error.UnknownMethod'))

    def call_agent(self, peer, member, signature=None, body=()):
        """Call our agent like BlueZ does during pairing. Returns the reply message"""
        sender, path = self.agent
        address = DBusAddress(path, bus_name=sender, interface='org.bluez.Agent1')
        return peer.send_and_get_reply(new_method_call(address, member, signature, body), timeout=3)

    def stop(self):
        self.running = False
        self.join(timeout=3)
        self.conn.close()
