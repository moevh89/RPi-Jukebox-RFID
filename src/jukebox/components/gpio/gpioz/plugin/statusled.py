# RPi-Jukebox-RFID Version 3
# Copyright (c) See file LICENSE in project root folder
"""
Control of the status LED beyond on/off of the service state

The status LED shows that the Jukebox is running. On top of that it can be

* switched off temporarily (:meth:`StatusLedControl.set_muted`), e.g. for the night. This is not stored: after a restart
  the LED is on again,
* pulsed (:meth:`StatusLedControl.set_pulsing`), e.g. while the Bluetooth pairing mode is on. Pulsing wins over
  switched off, so the signal is visible in any case. Afterwards the LED returns to its previous state.
"""
import threading


class StatusLedControl:
    """
    :param device: The output device (LED, PWMLED or RGBLED) the status callback was registered for
    """

    def __init__(self, device):
        self._device = device
        self._lock = threading.RLock()
        self._service_state = 0
        self._muted = False
        self._pulsing = False

    def set_service_state(self, state: int) -> None:
        """State of the service: 1 running (on), 0 stopped (off), more than 1 flash once"""
        with self._lock:
            self._service_state = state
            if state > 1 and not (self._muted or self._pulsing):
                self._device.flash(on_time=0.1, off_time=0.1, n=1, background=True)
                return
            self._apply()

    def set_muted(self, muted: bool) -> None:
        with self._lock:
            self._muted = bool(muted)
            self._apply()

    def set_pulsing(self, pulsing: bool) -> None:
        with self._lock:
            self._pulsing = bool(pulsing)
            self._apply()

    def status(self) -> dict:
        with self._lock:
            return {'muted': self._muted, 'pulsing': self._pulsing}

    def _apply(self) -> None:
        if self._pulsing and self._service_state > 0:
            pulse = getattr(self._device, 'pulse', None) or self._device.blink
            pulse(background=True)
        elif self._muted or self._service_state < 1:
            self._device.off()
        else:
            self._device.on()
