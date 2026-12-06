"""
Minimal D-Bus client for the AVRCP media players BlueZ exposes (``org.bluez.MediaPlayer1``)

When a phone is connected to the Jukebox as Bluetooth speaker (A2DP), BlueZ offers the phone's player as
``MediaPlayer1`` object. It reports what is playing and accepts Play, Pause, Next, ... This module talks to it with the
pure Python D-Bus library ``jeepney``, so nothing needs to be compiled on the Raspberry Pi.
"""
import logging
import threading
from typing import Any, Dict, Optional

logger = logging.getLogger('jb.playerbluetooth')

BLUEZ = 'org.bluez'
IFACE_PLAYER = 'org.bluez.MediaPlayer1'
IFACE_DEVICE = 'org.bluez.Device1'
IFACE_PROPS = 'org.freedesktop.DBus.Properties'
IFACE_OBJMAN = 'org.freedesktop.DBus.ObjectManager'
IFACE_ADAPTER = 'org.bluez.Adapter1'
IFACE_AGENT_MANAGER = 'org.bluez.AgentManager1'


class BluezError(Exception):
    """BlueZ or the D-Bus connection is not available, or a call failed"""


def unwrap(value: Any) -> Any:
    """Strip the D-Bus variant wrappers ``(signature, value)`` that jeepney leaves in dicts of type ``a{sv}``"""
    if isinstance(value, dict):
        return {k: unwrap(v) for k, v in value.items()}
    if isinstance(value, tuple) and len(value) == 2 and isinstance(value[0], str):
        return unwrap(value[1])
    if isinstance(value, (list, tuple)):
        return [unwrap(v) for v in value]
    return value


class BluezMediaClient:
    """
    Reads and controls the Bluetooth media players known to BlueZ

    :param bus: ``'SYSTEM'`` (default, where BlueZ lives) or a D-Bus address (for tests)
    :param timeout: Seconds to wait for a reply
    """

    def __init__(self, bus: str = 'SYSTEM', timeout: float = 2.0):
        self._bus = bus
        self._timeout = timeout
        self._conn = None
        self._lock = threading.RLock()

    def close(self) -> None:
        with self._lock:
            conn, self._conn = self._conn, None
        if conn is not None:
            try:
                conn.close()
            except Exception:  # noqa: BLE001 - closing is best effort
                pass

    def _connection(self):
        if self._conn is None:
            try:
                from jeepney.io.blocking import open_dbus_connection
                self._conn = open_dbus_connection(bus=self._bus)
            except Exception as e:
                raise BluezError(f"Cannot connect to D-Bus: {e.__class__.__name__}: {e}") from e
        return self._conn

    def _call(self, address, method: str, signature: Optional[str] = None, body: tuple = ()):
        from jeepney import HeaderFields, MessageType, new_method_call
        with self._lock:
            conn = self._connection()
            try:
                reply = conn.send_and_get_reply(new_method_call(address, method, signature, body),
                                                timeout=self._timeout)
            except Exception as e:
                self.close()  # Reconnect on the next call
                raise BluezError(f"D-Bus call {method} failed: {e.__class__.__name__}: {e}") from e
        if reply.header.message_type == MessageType.error:
            name = reply.header.fields.get(HeaderFields.error_name, 'error')
            raise BluezError(f"D-Bus call {method} returned {name}: {reply.body}")
        return reply.body

    def _objects(self) -> Dict[str, Dict[str, Dict[str, Any]]]:
        from jeepney import DBusAddress
        address = DBusAddress('/', bus_name=BLUEZ, interface=IFACE_OBJMAN)
        body = self._call(address, 'GetManagedObjects')
        return unwrap(body[0]) if body else {}

    @staticmethod
    def _players_from(objects: Dict[str, Dict[str, Dict[str, Any]]]) -> Dict[str, Dict[str, Any]]:
        result = {}
        for path, interfaces in objects.items():
            if IFACE_PLAYER not in interfaces:
                continue
            props = dict(interfaces[IFACE_PLAYER])
            device = interfaces.get(IFACE_DEVICE) or objects.get(props.get('Device'), {}).get(IFACE_DEVICE, {})
            props['DeviceName'] = device.get('Alias') or device.get('Name') or ''
            result[path] = props
        return result

    def players(self) -> Dict[str, Dict[str, Any]]:
        """
        All Bluetooth media players currently known to BlueZ

        :return: ``{object_path: properties}``. The properties are those of ``MediaPlayer1`` (Status, Track, Position,
            Shuffle, Repeat, ...) plus ``DeviceName``, the alias of the connected device
        """
        return self._players_from(self._objects())

    def snapshot(self):
        """
        The media players (see :meth:`players`) and the connected devices, from one request

        :return: Tuple of ``players`` and ``connected``, with ``connected`` as ``{object_path: device name}``
        """
        objects = self._objects()
        connected = {}
        for path, interfaces in objects.items():
            device = interfaces.get(IFACE_DEVICE)
            if device and device.get('Connected'):
                connected[path] = device.get('Alias') or device.get('Name') or path
        return self._players_from(objects), connected

    def devices(self) -> Dict[str, Dict[str, Any]]:
        """All Bluetooth devices known to BlueZ: ``{object_path: Device1 properties}``"""
        return {path: ifaces[IFACE_DEVICE] for path, ifaces in self._objects().items() if IFACE_DEVICE in ifaces}

    def adapters(self) -> Dict[str, Dict[str, Any]]:
        """All Bluetooth adapters (controllers): ``{object_path: Adapter1 properties}``"""
        return {path: ifaces[IFACE_ADAPTER] for path, ifaces in self._objects().items() if IFACE_ADAPTER in ifaces}

    def set_object_property(self, path: str, interface: str, name: str, signature: str, value: Any) -> None:
        """Set a property of any BlueZ object, e.g. ``Discoverable`` of an adapter or ``Trusted`` of a device"""
        from jeepney import DBusAddress
        self._call(DBusAddress(path, bus_name=BLUEZ, interface=IFACE_PROPS), 'Set', 'ssv',
                   (interface, name, (signature, value)))

    def register_agent(self, agent_path: str, capability: str = 'NoInputNoOutput') -> None:
        """Register an object on this connection as default pairing agent. See :meth:`receive` and :meth:`reply`"""
        from jeepney import DBusAddress
        manager = DBusAddress('/org/bluez', bus_name=BLUEZ, interface=IFACE_AGENT_MANAGER)
        self._call(manager, 'RegisterAgent', 'os', (agent_path, capability))
        self._call(manager, 'RequestDefaultAgent', 'o', (agent_path,))

    def unregister_agent(self, agent_path: str) -> None:
        from jeepney import DBusAddress
        self._call(DBusAddress('/org/bluez', bus_name=BLUEZ, interface=IFACE_AGENT_MANAGER), 'UnregisterAgent', 'o',
                   (agent_path,))

    def receive(self, timeout: float):
        """Wait for the next incoming message (e.g. a call to our agent). None if nothing arrives within ``timeout``"""
        with self._lock:
            conn = self._connection()
        try:
            return conn.receive(timeout=timeout)
        except TimeoutError:
            return None
        except Exception as e:
            self.close()
            raise BluezError(f"D-Bus receive failed: {e.__class__.__name__}: {e}") from e

    def reply(self, message, error_name: Optional[str] = None) -> None:
        """Answer a method call we received: empty success reply, or the given D-Bus error"""
        from jeepney import new_error, new_method_return
        answer = new_error(message, error_name) if error_name else new_method_return(message)
        with self._lock:
            self._connection().send_message(answer)

    def command(self, path: str, method: str) -> None:
        """Call a MediaPlayer1 method without arguments: Play, Pause, Stop, Next, Previous"""
        from jeepney import DBusAddress
        self._call(DBusAddress(path, bus_name=BLUEZ, interface=IFACE_PLAYER), method)

    def set_property(self, path: str, name: str, value: str) -> None:
        """Set a string property of the player, e.g. Shuffle or Repeat"""
        from jeepney import DBusAddress
        self._call(DBusAddress(path, bus_name=BLUEZ, interface=IFACE_PROPS), 'Set', 'ssv',
                   (IFACE_PLAYER, name, ('s', value)))
