"""
Pairing mode: make the Jukebox visible and let a phone pair with it for a limited time

BlueZ only accepts a pairing request if a pairing agent is registered. This module registers a simple agent
(capability NoInputNoOutput, i.e. no PIN, it accepts) for the duration of the pairing mode only, makes the adapter
discoverable and pairable, and marks devices that pair meanwhile as trusted so they can reconnect on their own later.
Afterwards everything is restored. Outside of the pairing mode nobody can pair with the Jukebox.
"""
import logging
import threading
import time
from typing import Any, Callable, Dict, Optional, Set

import jukebox.plugs as plugs
from .bluez import BluezError, BluezMediaClient, IFACE_ADAPTER, IFACE_DEVICE

logger = logging.getLogger('jb.playerbluetooth')

AGENT_PATH = '/de/phoniebox/pairing_agent'
IFACE_AGENT = 'org.bluez.Agent1'
#: Agent calls that are answered with 'yes'. Everything else is rejected
_ACCEPTED = ('RequestConfirmation', 'RequestAuthorization', 'AuthorizeService')
_HOUSEKEEPING = ('Release', 'Cancel')
DEFAULT_TIMEOUT = 180
MAX_TIMEOUT = 600


class BluetoothPairing:
    """
    :param client: Client for the normal BlueZ calls (shared with the player backend)
    :param client_factory: Creates the client with the own connection for the agent, which receives calls from BlueZ
    :param clock: Time source in seconds, replaceable for tests
    :param on_started: Called when the pairing mode was switched on (not when it is only extended)
    :param on_stopped: Called when the pairing mode is over, whatever the reason (time is up, stopped, error)
    """

    def __init__(self, client: BluezMediaClient, client_factory: Callable[[], BluezMediaClient] = BluezMediaClient,
                 clock: Callable[[], float] = time.monotonic, on_started: Optional[Callable[[], None]] = None,
                 on_stopped: Optional[Callable[[], None]] = None):
        self._client = client
        self._client_factory = client_factory
        self._clock = clock
        self._on_started = on_started
        self._on_stopped = on_stopped
        self._lock = threading.RLock()
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._deadline = 0.0

    # ------------------------------------------------------------------
    # RPC interface
    # ------------------------------------------------------------------
    @plugs.tag
    def start_pairing(self, timeout: int = DEFAULT_TIMEOUT) -> Dict[str, Any]:
        """
        Switch on the pairing mode: the Jukebox is visible and pairable for ``timeout`` seconds

        Calling it again while active restarts the time.
        """
        timeout = max(10, min(int(timeout), MAX_TIMEOUT))
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                self._deadline = self._clock() + timeout
                self._adapter_timeouts(timeout)
                return self.pairing_status()
            agent_client = self._client_factory()
            try:
                adapter, restore = self._open(agent_client, timeout)
            except BluezError:
                agent_client.close()
                raise
            self._stop_event.clear()
            self._deadline = self._clock() + timeout
            paired_before = {path for path, props in self._client.devices().items() if props.get('Paired')}
            self._thread = threading.Thread(target=self._run, name='bluetooth_pairing', daemon=True,
                                            args=(agent_client, adapter, restore, paired_before))
            self._thread.start()
        logger.info(f"Bluetooth pairing mode on for {timeout} s")
        if self._on_started is not None:
            try:
                self._on_started()
            except Exception as e:  # noqa: BLE001 - the pairing mode is on, the notification is only a convenience
                logger.error(f"Notification about the pairing mode failed: {e.__class__.__name__}: {e}")
        return self.pairing_status()

    @plugs.tag
    def stop_pairing(self) -> Dict[str, Any]:
        """Switch the pairing mode off before its time is up"""
        thread = self._thread
        if thread is not None and thread.is_alive():
            self._stop_event.set()
            thread.join(timeout=5)
        return self.pairing_status()

    @plugs.tag
    def pairing_status(self) -> Dict[str, Any]:
        """``{'active': bool, 'seconds_left': int}``"""
        thread = self._thread
        active = thread is not None and thread.is_alive() and not self._stop_event.is_set()
        left = max(0, int(self._deadline - self._clock() + 0.999)) if active else 0
        return {'active': active, 'seconds_left': left}

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------
    def _adapter_timeouts(self, timeout: int) -> None:
        for path in self._client.adapters():
            self._client.set_object_property(path, IFACE_ADAPTER, 'DiscoverableTimeout', 'u', timeout)
            self._client.set_object_property(path, IFACE_ADAPTER, 'PairableTimeout', 'u', timeout)

    def _open(self, agent_client: BluezMediaClient, timeout: int):
        adapters = self._client.adapters()
        if not adapters:
            raise BluezError("No Bluetooth adapter found")
        adapter = next(iter(adapters))
        restore = {name: adapters[adapter].get(name) for name in ('Pairable', 'Discoverable',
                                                                  'DiscoverableTimeout', 'PairableTimeout')}
        agent_client.register_agent(AGENT_PATH, 'NoInputNoOutput')
        try:
            for name, value in (('DiscoverableTimeout', timeout), ('PairableTimeout', timeout)):
                self._client.set_object_property(adapter, IFACE_ADAPTER, name, 'u', value)
            for name in ('Pairable', 'Discoverable'):
                self._client.set_object_property(adapter, IFACE_ADAPTER, name, 'b', True)
        except BluezError:
            agent_client.unregister_agent(AGENT_PATH)
            raise
        return adapter, restore

    def _handle(self, agent_client: BluezMediaClient, message) -> None:
        from jeepney import HeaderFields, MessageType
        fields = message.header.fields
        if message.header.message_type != MessageType.method_call or fields.get(HeaderFields.path) != AGENT_PATH:
            return
        member = fields.get(HeaderFields.member)
        if member in _ACCEPTED or member in _HOUSEKEEPING:
            agent_client.reply(message)
            if member in _ACCEPTED:
                logger.info(f"Bluetooth pairing: accepted {member}")
        else:
            agent_client.reply(message, 'org.bluez.Error.Rejected')

    def _trust_new_devices(self, paired_before: Set[str]) -> None:
        for path, props in self._client.devices().items():
            if props.get('Paired') and not props.get('Trusted') and path not in paired_before:
                logger.info(f"Bluetooth pairing: trusting '{props.get('Alias', path)}'")
                self._client.set_object_property(path, IFACE_DEVICE, 'Trusted', 'b', True)

    def _run(self, agent_client: BluezMediaClient, adapter: str, restore: Dict[str, Any],
             paired_before: Set[str]) -> None:
        try:
            while not self._stop_event.is_set() and self._clock() < self._deadline:
                message = agent_client.receive(timeout=1.0)
                if message is not None:
                    self._handle(agent_client, message)
                self._trust_new_devices(paired_before)
        except BluezError as e:
            logger.error(f"Bluetooth pairing mode aborted: {e}")
        finally:
            self._stop_event.set()
            self._close(agent_client, adapter, restore)
            logger.info("Bluetooth pairing mode off")
            if self._on_stopped is not None:
                try:
                    self._on_stopped()
                except Exception as e:  # noqa: BLE001 - only a notification
                    logger.error(f"Notification about the end of the pairing mode failed: {e.__class__.__name__}: {e}")

    def _close(self, agent_client: BluezMediaClient, adapter: str, restore: Dict[str, Any]) -> None:
        # Best effort: each step on its own, so a failing one does not leave the others undone
        steps = [(lambda: self._client.set_object_property(adapter, IFACE_ADAPTER, 'Discoverable', 'b', False))]
        steps.append(lambda: self._client.set_object_property(adapter, IFACE_ADAPTER, 'Pairable', 'b',
                                                              bool(restore.get('Pairable'))))
        for name in ('DiscoverableTimeout', 'PairableTimeout'):
            if restore.get(name) is not None:
                steps.append(lambda n=name: self._client.set_object_property(adapter, IFACE_ADAPTER, n, 'u',
                                                                             restore[n]))
        steps.append(lambda: agent_client.unregister_agent(AGENT_PATH))
        for step in steps:
            try:
                step()
            except BluezError as e:
                logger.warning(f"Bluetooth pairing cleanup: {e}")
        agent_client.close()
