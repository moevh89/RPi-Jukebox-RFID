import React from 'react';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import request from '../../../utils/request';
import SettingsSpotify from './index';

// An explicit factory: automocking would load the real module, which opens a socket connection
jest.mock('../../../utils/request', () => ({ __esModule: true, default: jest.fn() }));

// react-i18next without initialization returns the translation keys
jest.mock('react-i18next', () => ({
  useTranslation: () => ({ t: (key) => key }),
}));

const status = (overrides = {}) => ({
  enabled: false,
  client_id: '',
  redirect_uri: 'http://127.0.0.1:8888/callback',
  device_name: 'Phoniebox',
  state: 'disabled',
  reason: '',
  device_found: null,
  ...overrides,
});

describe('SettingsSpotify', () => {
  beforeEach(() => {
    request.mockReset();
  });

  it('shows the status after loading', async () => {
    request.mockResolvedValue({ result: status() });
    render(<SettingsSpotify />);

    expect(await screen.findByText('settings.spotify.state.disabled')).toBeInTheDocument();
    expect(request).toHaveBeenCalledWith('spotifyStatus', undefined);
    // No login section without Client ID
    expect(screen.queryByText('settings.spotify.login.title')).not.toBeInTheDocument();
  });

  it('shows an error if the status cannot be loaded', async () => {
    request.mockResolvedValue({ error: 'NameError: Package not registered' });
    render(<SettingsSpotify />);

    expect(await screen.findByText('NameError: Package not registered')).toBeInTheDocument();
  });

  it('enables Spotify', async () => {
    request
      .mockResolvedValueOnce({ result: status() })
      .mockResolvedValueOnce({ result: status({ enabled: true, state: 'no_client_id' }) });
    render(<SettingsSpotify />);

    await userEvent.click(await screen.findByRole('checkbox', { name: 'settings.spotify.enable' }));

    await waitFor(() => expect(request).toHaveBeenCalledWith('spotifySetSettings', { enable: true }));
    expect(await screen.findByText('settings.spotify.state.no_client_id')).toBeInTheDocument();
  });

  it('saves a trimmed Client ID only if it changed', async () => {
    request
      .mockResolvedValueOnce({ result: status({ enabled: true, state: 'no_client_id' }) })
      .mockResolvedValueOnce({ result: status({ enabled: true, client_id: 'abc123', state: 'login_required' }) });
    render(<SettingsSpotify />);

    const save = await screen.findByRole('button', { name: 'settings.spotify.save' });
    expect(save).toBeDisabled();

    await userEvent.type(screen.getByLabelText('settings.spotify.client-id'), '  abc123 ');
    expect(save).toBeEnabled();
    await userEvent.click(save);

    await waitFor(() => expect(request).toHaveBeenCalledWith('spotifySetSettings', { client_id: 'abc123' }));
    expect(await screen.findByText('settings.spotify.state.login_required')).toBeInTheDocument();
  });

  it('walks through the login', async () => {
    const loginRequired = status({ enabled: true, client_id: 'abc123', state: 'login_required' });
    request
      .mockResolvedValueOnce({ result: loginRequired })
      .mockResolvedValueOnce({ result: 'https://accounts.spotify.com/authorize?x=1' })
      .mockResolvedValueOnce({ result: status({ enabled: true, client_id: 'abc123', state: 'ready' }) });
    render(<SettingsSpotify />);

    await userEvent.click(await screen.findByRole('button', { name: 'settings.spotify.login.start' }));

    const link = await screen.findByRole('link', { name: 'settings.spotify.login.open' });
    expect(link).toHaveAttribute('href', 'https://accounts.spotify.com/authorize?x=1');
    expect(link).toHaveAttribute('target', '_blank');

    const finish = screen.getByRole('button', { name: 'settings.spotify.login.finish' });
    expect(finish).toBeDisabled();
    await userEvent.type(screen.getByLabelText('settings.spotify.login.address'),
      'http://127.0.0.1:8888/callback?code=xyz');
    await userEvent.click(finish);

    await waitFor(() => expect(request).toHaveBeenCalledWith(
      'spotifyFinishLogin', { redirected_url: 'http://127.0.0.1:8888/callback?code=xyz' }));
    expect(await screen.findByText('settings.spotify.state.ready')).toBeInTheDocument();
    expect(screen.queryByLabelText('settings.spotify.login.address')).not.toBeInTheDocument();
  });

  it('shows the error of a failed login and stays on the login form', async () => {
    request
      .mockResolvedValueOnce({ result: status({ enabled: true, client_id: 'abc123', state: 'login_required' }) })
      .mockResolvedValueOnce({ result: 'https://accounts.spotify.com/authorize?x=1' })
      .mockResolvedValueOnce({ error: 'ValueError: No authorization code found' });
    render(<SettingsSpotify />);

    await userEvent.click(await screen.findByRole('button', { name: 'settings.spotify.login.start' }));
    await userEvent.type(await screen.findByLabelText('settings.spotify.login.address'), 'nonsense');
    await userEvent.click(screen.getByRole('button', { name: 'settings.spotify.login.finish' }));

    expect(await screen.findByText('ValueError: No authorization code found')).toBeInTheDocument();
    expect(screen.getByLabelText('settings.spotify.login.address')).toBeInTheDocument();
  });

  it('reports the playback device when ready', async () => {
    request.mockResolvedValue({
      result: status({ enabled: true, client_id: 'abc123', state: 'ready', device_found: false }),
    });
    render(<SettingsSpotify />);

    expect(await screen.findByText(/settings.spotify.device-not-found/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'settings.spotify.login.logout' })).toBeInTheDocument();
  });
});
