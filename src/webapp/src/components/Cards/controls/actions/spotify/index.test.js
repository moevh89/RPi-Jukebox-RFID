import React from 'react';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import request from '../../../../../utils/request';
import { buildActionData, findActionByCommand, getArgsValues } from '../../../utils';
import SelectSpotify from './index';
import { isSpotifyLink } from './utils';

// An explicit factory: automocking would load the real module, which opens a socket connection
jest.mock('../../../../../utils/request', () => ({ __esModule: true, default: jest.fn() }));

// react-i18next without initialization returns the translation keys
jest.mock('react-i18next', () => ({
  useTranslation: () => ({ t: (key, options) => (options ? `${key} ${JSON.stringify(options)}` : key) }),
}));

const PLAYLISTS = [
  { name: 'Bedtime', uri: 'spotify:playlist:111', owner: 'Me', tracks: 12, image: 'http://img/1' },
  { name: 'Car songs', uri: 'spotify:playlist:222', owner: 'Anna', tracks: 1, image: '' },
];

describe('isSpotifyLink', () => {
  it.each([
    'spotify:playlist:37i9dQZF1DXcBWIGoYBM5M',
    'spotify:track:abc123',
    'https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M?si=xyz',
    'https://open.spotify.com/intl-de/album/abc123',
    '  spotify:show:abc  ',
  ])('accepts %s', (text) => expect(isSpotifyLink(text)).toBe(true));

  it.each([
    '', undefined, 'spotify:user:foo', 'http://example.com/playlist/abc', 'some/folder', 'spotify:playlist:',
  ])('refuses %s', (text) => expect(isSpotifyLink(text)).toBe(false));
});

describe('card action data for Spotify', () => {
  it('maps the uri to the command argument and back', () => {
    expect(findActionByCommand('play_spotify')).toBe('spotify');
    // As loaded when an existing card is edited: args come as list
    const actionData = buildActionData('spotify', 'play_spotify', ['spotify:playlist:111']);
    expect(getArgsValues(actionData)).toEqual(['spotify:playlist:111']);
  });
});

describe('SelectSpotify', () => {
  const handleActionDataChange = jest.fn();
  const renderSelect = (actionData = buildActionData('spotify')) => render(
    <SelectSpotify actionData={actionData} handleActionDataChange={handleActionDataChange} />
  );

  beforeEach(() => {
    request.mockReset();
    handleActionDataChange.mockReset();
  });

  it('shows that nothing is selected yet', () => {
    renderSelect();
    expect(screen.getByText('cards.controls.actions.spotify.nothing-selected')).toBeInTheDocument();
  });

  it('shows the selected content of an existing card', () => {
    renderSelect(buildActionData('spotify', 'play_spotify', ['spotify:playlist:111']));
    expect(screen.getByText(/cards.controls.actions.spotify.selected.*spotify:playlist:111/)).toBeInTheDocument();
  });

  it('lists the playlists and selects one', async () => {
    request.mockResolvedValue({ result: PLAYLISTS });
    renderSelect();

    await userEvent.click(screen.getByRole('button', { name: /select-playlist/ }));

    const dialog = await screen.findByRole('dialog');
    expect(request).toHaveBeenCalledWith('spotifyPlaylists');
    expect(await within(dialog).findByText('Bedtime')).toBeInTheDocument();
    expect(within(dialog).getByText(/Me · .*tracks.*12/)).toBeInTheDocument();

    await userEvent.click(within(dialog).getByText('Car songs'));

    expect(handleActionDataChange).toHaveBeenCalledWith('spotify', 'play_spotify', { uri: 'spotify:playlist:222' });
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  });

  it('shows the error if the playlists cannot be loaded', async () => {
    request.mockResolvedValue({ error: 'SpotifyError: Spotify is not set up (enable it and log in)' });
    renderSelect();

    await userEvent.click(screen.getByRole('button', { name: /select-playlist/ }));

    expect(await screen.findByText(/Spotify is not set up/)).toBeInTheDocument();
    expect(handleActionDataChange).not.toHaveBeenCalled();
  });

  it('tells if there are no playlists', async () => {
    request.mockResolvedValue({ result: [] });
    renderSelect();

    await userEvent.click(screen.getByRole('button', { name: /select-playlist/ }));

    expect(await screen.findByText('cards.controls.actions.spotify.no-playlists')).toBeInTheDocument();
  });

  it('uses a pasted link and refuses other text', async () => {
    renderSelect();
    const input = screen.getByLabelText('cards.controls.actions.spotify.link');
    const use = screen.getByRole('button', { name: 'cards.controls.actions.spotify.use-link' });

    await userEvent.type(input, 'not a link');
    expect(screen.getByText('cards.controls.actions.spotify.link-invalid')).toBeInTheDocument();
    expect(use).toBeDisabled();

    await userEvent.clear(input);
    await userEvent.type(input, '  https://open.spotify.com/album/abc123  ');
    expect(use).toBeEnabled();
    await userEvent.click(use);

    expect(handleActionDataChange).toHaveBeenCalledWith(
      'spotify', 'play_spotify', { uri: 'https://open.spotify.com/album/abc123' });
  });
});
