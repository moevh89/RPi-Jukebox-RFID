# RPi-Jukebox-RFID Version 3
# Copyright (c) See file LICENSE in project root folder
import importlib.util
from pathlib import Path
from unittest.mock import MagicMock

# statusled.py has no dependencies: load it directly, the plugin package would pull in the whole Jukebox
_path = Path(__file__).resolve().parents[2] / 'src/jukebox/components/gpio/gpioz/plugin/statusled.py'
_spec = importlib.util.spec_from_file_location('statusled_under_test', _path)
_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_module)
StatusLedControl = _module.StatusLedControl


def make():
    device = MagicMock()
    return device, StatusLedControl(device)


def last(device):
    return device.method_calls[-1][0]


def test_service_state_on_off_and_flash():
    device, c = make()
    c.set_service_state(1)
    assert last(device) == 'on'
    c.set_service_state(2)
    assert last(device) == 'flash'
    c.set_service_state(0)
    assert last(device) == 'off'


def test_muted_switches_off_and_back_on():
    device, c = make()
    c.set_service_state(1)
    c.set_muted(True)
    assert last(device) == 'off'
    assert c.status() == {'muted': True, 'pulsing': False}
    c.set_muted(False)
    assert last(device) == 'on'


def test_muted_before_service_start_stays_off():
    device, c = make()
    c.set_muted(True)
    c.set_service_state(1)
    assert last(device) == 'off'


def test_pulse_wins_over_muted_and_returns_to_previous_state():
    device, c = make()
    c.set_service_state(1)
    c.set_muted(True)
    c.set_pulsing(True)
    assert last(device) == 'pulse'
    c.set_pulsing(False)
    assert last(device) == 'off'
    c.set_muted(False)
    c.set_pulsing(True)
    c.set_pulsing(False)
    assert last(device) == 'on'


def test_pulse_stops_when_service_stops():
    device, c = make()
    c.set_service_state(1)
    c.set_pulsing(True)
    c.set_service_state(0)
    assert last(device) == 'off'


def test_flash_is_not_shown_while_muted():
    device, c = make()
    c.set_muted(True)
    device.reset_mock()
    c.set_service_state(2)
    assert 'flash' not in [m[0] for m in device.method_calls]


def test_device_without_pulse_blinks():
    device = MagicMock(spec=['on', 'off', 'blink', 'flash'])
    c = StatusLedControl(device)
    c.set_service_state(1)
    c.set_pulsing(True)
    device.blink.assert_called_once_with(background=True)
