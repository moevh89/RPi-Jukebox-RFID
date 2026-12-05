import React from 'react';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import request from '../../utils/request';
import SettingsSecondSwipe from './secondswipe';

// An explicit factory: automocking would load the real module, which opens a socket connection
jest.mock('../../utils/request', () => ({ __esModule: true, default: jest.fn() }));

// react-i18next without initialization returns the translation keys
jest.mock('react-i18next', () => ({
  useTranslation: () => ({ t: (key, options) => (options ? `${key} ${JSON.stringify(options)}` : key) }),
}));

const OPTIONS = ['restart', 'toggle', 'skip', 'ignore', 'replay_if_stopped'];

describe('SettingsSecondSwipe', () => {
  beforeEach(() => {
    request.mockReset();
  });

  it('shows the options with the current one selected', async () => {
    request.mockResolvedValue({ result: { option: 'toggle', options: OPTIONS } });
    render(<SettingsSecondSwipe />);

    expect(await screen.findByRole('radio', { name: 'settings.secondswipe.toggle' })).toBeChecked();
    expect(request).toHaveBeenCalledWith('getSecondSwipe', undefined);
    OPTIONS.forEach((option) => {
      expect(screen.getByRole('radio', { name: `settings.secondswipe.${option}` })).toBeInTheDocument();
    });
    expect(screen.getByRole('radio', { name: 'settings.secondswipe.skip' })).not.toBeChecked();
  });

  it('sets the chosen option', async () => {
    request
      .mockResolvedValueOnce({ result: { option: 'toggle', options: OPTIONS } })
      .mockResolvedValueOnce({ result: { option: 'ignore', options: OPTIONS } });
    render(<SettingsSecondSwipe />);

    await userEvent.click(await screen.findByRole('radio', { name: 'settings.secondswipe.ignore' }));

    await waitFor(() => expect(request).toHaveBeenCalledWith('setSecondSwipe', { option: 'ignore' }));
    await waitFor(() => expect(screen.getByRole('radio', { name: 'settings.secondswipe.ignore' })).toBeChecked());
  });

  it('keeps the old option and shows the error if saving fails', async () => {
    request
      .mockResolvedValueOnce({ result: { option: 'toggle', options: OPTIONS } })
      .mockResolvedValueOnce({ error: 'ValueError: Second swipe option must be one of ...' });
    render(<SettingsSecondSwipe />);

    await userEvent.click(await screen.findByRole('radio', { name: 'settings.secondswipe.skip' }));

    expect(await screen.findByText(/Second swipe option must be one of/)).toBeInTheDocument();
    expect(screen.getByRole('radio', { name: 'settings.secondswipe.toggle' })).toBeChecked();
  });

  it('points out a value that can only be set in the configuration file', async () => {
    request.mockResolvedValue({ result: { option: 'custom', options: OPTIONS } });
    render(<SettingsSecondSwipe />);

    expect(await screen.findByText(/settings.secondswipe.other.*custom/)).toBeInTheDocument();
    OPTIONS.forEach((option) => {
      expect(screen.getByRole('radio', { name: `settings.secondswipe.${option}` })).not.toBeChecked();
    });
  });

  it('shows the error if the options cannot be loaded', async () => {
    request.mockResolvedValue({ error: 'NameError: Plugin object not registered' });
    render(<SettingsSecondSwipe />);

    expect(await screen.findByText('NameError: Plugin object not registered')).toBeInTheDocument();
    expect(screen.queryByRole('radio')).not.toBeInTheDocument();
  });
});
