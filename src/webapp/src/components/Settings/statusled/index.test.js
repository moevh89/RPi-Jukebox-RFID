import React from 'react';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import request from '../../../utils/request';
import SettingsStatusLed from './index';

// An explicit factory: automocking would load the real module, which opens a socket connection
jest.mock('../../../utils/request', () => ({ __esModule: true, default: jest.fn() }));

// react-i18next without initialization returns the translation keys
jest.mock('react-i18next', () => ({
  useTranslation: () => ({ t: (key, options) => (options ? `${key} ${JSON.stringify(options)}` : key) }),
}));

const ON = { available: true, muted: false, pulsing: false };
const OFF = { available: true, muted: true, pulsing: false };

describe('SettingsStatusLed', () => {
  beforeEach(() => {
    request.mockReset();
  });

  it('shows the switch, not set', async () => {
    request.mockResolvedValue({ result: ON });
    render(<SettingsStatusLed />);

    const toggle = await screen.findByRole('checkbox', { name: 'settings.statusled.off' });
    expect(toggle).not.toBeChecked();
    expect(request).toHaveBeenCalledWith('statusLedStatus', undefined);
  });

  it('switches the LED off and shows the new state', async () => {
    request.mockResolvedValueOnce({ result: ON }).mockResolvedValueOnce({ result: OFF });
    render(<SettingsStatusLed />);

    await userEvent.click(await screen.findByRole('checkbox', { name: 'settings.statusled.off' }));

    expect(request).toHaveBeenCalledWith('statusLedSetOff', { off: true });
    expect(await screen.findByRole('checkbox', { name: 'settings.statusled.off' })).toBeChecked();
  });

  it('switches the LED on again', async () => {
    request.mockResolvedValueOnce({ result: OFF }).mockResolvedValueOnce({ result: ON });
    render(<SettingsStatusLed />);

    await userEvent.click(await screen.findByRole('checkbox', { name: 'settings.statusled.off' }));

    expect(request).toHaveBeenCalledWith('statusLedSetOff', { off: false });
    expect(await screen.findByRole('checkbox', { name: 'settings.statusled.off' })).not.toBeChecked();
  });

  it('shows nothing on a box without status LED', async () => {
    request.mockResolvedValue({ result: { available: false, muted: false, pulsing: false } });
    const { container } = render(<SettingsStatusLed />);

    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(container).toBeEmptyDOMElement();
  });

  it('shows an error if the call fails', async () => {
    request.mockResolvedValue({ error: new Error('boom') });
    render(<SettingsStatusLed />);

    expect(await screen.findByText(/settings\.statusled\.unavailable.*boom/)).toBeInTheDocument();
  });
});
