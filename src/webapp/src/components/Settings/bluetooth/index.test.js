import React from 'react';
import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import request from '../../../utils/request';
import SettingsBluetooth from './index';

// An explicit factory: automocking would load the real module, which opens a socket connection
jest.mock('../../../utils/request', () => ({ __esModule: true, default: jest.fn() }));

// react-i18next without initialization returns the translation keys
jest.mock('react-i18next', () => ({
  useTranslation: () => ({ t: (key, options) => (options ? `${key} ${JSON.stringify(options)}` : key) }),
}));

const INACTIVE = { active: false, seconds_left: 0 };
const ACTIVE = { active: true, seconds_left: 170 };

describe('SettingsBluetooth', () => {
  beforeEach(() => {
    request.mockReset();
  });

  afterEach(() => {
    jest.useRealTimers();
  });

  it('offers to start the pairing mode', async () => {
    request.mockResolvedValue({ result: INACTIVE });
    render(<SettingsBluetooth />);

    expect(await screen.findByRole('button', { name: 'settings.bluetooth.start' })).toBeInTheDocument();
    expect(request).toHaveBeenCalledWith('bluetoothPairingStatus');
    expect(screen.queryByRole('button', { name: 'settings.bluetooth.stop' })).not.toBeInTheDocument();
  });

  it('starts the pairing mode and shows the time left', async () => {
    request
      .mockResolvedValueOnce({ result: INACTIVE })
      .mockResolvedValueOnce({ result: ACTIVE });
    render(<SettingsBluetooth />);

    await userEvent.click(await screen.findByRole('button', { name: 'settings.bluetooth.start' }));

    expect(request).toHaveBeenCalledWith('bluetoothStartPairing');
    expect(await screen.findByText(/settings\.bluetooth\.active.*170/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'settings.bluetooth.stop' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'settings.bluetooth.start' })).not.toBeInTheDocument();
  });

  it('stops the pairing mode', async () => {
    request
      .mockResolvedValueOnce({ result: ACTIVE })
      .mockResolvedValueOnce({ result: INACTIVE });
    render(<SettingsBluetooth />);

    await userEvent.click(await screen.findByRole('button', { name: 'settings.bluetooth.stop' }));

    expect(request).toHaveBeenCalledWith('bluetoothStopPairing');
    expect(await screen.findByRole('button', { name: 'settings.bluetooth.start' })).toBeInTheDocument();
  });

  it('follows the countdown and notices when the pairing mode ended by itself', async () => {
    jest.useFakeTimers();
    request
      .mockResolvedValueOnce({ result: ACTIVE })
      .mockResolvedValueOnce({ result: { active: true, seconds_left: 168 } })
      .mockResolvedValueOnce({ result: INACTIVE });
    render(<SettingsBluetooth />);

    expect(await screen.findByText(/settings\.bluetooth\.active.*170/)).toBeInTheDocument();
    await act(async () => { jest.advanceTimersByTime(2000); });
    expect(await screen.findByText(/settings\.bluetooth\.active.*168/)).toBeInTheDocument();
    await act(async () => { jest.advanceTimersByTime(2000); });
    expect(await screen.findByRole('button', { name: 'settings.bluetooth.start' })).toBeInTheDocument();

    // No more polling once the pairing mode is off
    const calls = request.mock.calls.length;
    await act(async () => { jest.advanceTimersByTime(10000); });
    expect(request.mock.calls.length).toBe(calls);
  });

  it('shows the error if Bluetooth control is not available', async () => {
    request.mockResolvedValue({ error: 'ClientError: Plugin not found' });
    render(<SettingsBluetooth />);

    expect(await screen.findByText(/settings\.bluetooth\.unavailable.*Plugin not found/)).toBeInTheDocument();
    // Starting is still offered, so a later try works after the problem is fixed
    expect(screen.getByRole('button', { name: 'settings.bluetooth.start' })).toBeInTheDocument();
  });

  it('shows the error if starting fails', async () => {
    request
      .mockResolvedValueOnce({ result: INACTIVE })
      .mockResolvedValueOnce({ error: 'BluezError: No Bluetooth adapter found' });
    render(<SettingsBluetooth />);

    await userEvent.click(await screen.findByRole('button', { name: 'settings.bluetooth.start' }));

    await waitFor(() => expect(screen.getByText(/No Bluetooth adapter found/)).toBeInTheDocument());
    expect(screen.getByRole('button', { name: 'settings.bluetooth.start' })).toBeInTheDocument();
  });
});
