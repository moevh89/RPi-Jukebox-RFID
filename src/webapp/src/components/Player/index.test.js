import React from 'react';
import { render, waitFor } from '@testing-library/react';

import PlayerContext from '../../context/player/context';
import AppSettingsContext from '../../context/appsettings/context';
import request from '../../utils/request';
import Player from './index';

// An explicit factory: automocking would load the real module, which opens a socket connection
jest.mock('../../utils/request', () => ({ __esModule: true, default: jest.fn() }));
jest.mock('./cover', () => ({ __esModule: true, default: ({ coverImage }) => <div data-testid="cover">{coverImage}</div> }));
jest.mock('./controls', () => ({ __esModule: true, default: () => null }));
jest.mock('./display', () => ({ __esModule: true, default: () => null }));
jest.mock('./seekbar', () => ({ __esModule: true, default: () => null }));
jest.mock('./volume', () => ({ __esModule: true, default: () => null }));

const renderPlayer = (playerstatus, show_covers = true) => render(
  <AppSettingsContext.Provider value={{ settings: { show_covers } }}>
    <PlayerContext.Provider value={{ state: { playerstatus } }}>
      <Player />
    </PlayerContext.Provider>
  </AppSettingsContext.Provider>
);

describe('Player cover', () => {
  beforeEach(() => request.mockReset());

  it('uses the cover URL of the status for Spotify without asking the cover cache', async () => {
    const { getByTestId } = renderPlayer({ file: 'spotify:track:1', coverart: 'https://i.scdn.co/image/abc' });
    await waitFor(() => expect(getByTestId('cover')).toHaveTextContent('https://i.scdn.co/image/abc'));
    expect(request).not.toHaveBeenCalled();
  });

  it('asks the cover cache for local files', async () => {
    request.mockResolvedValue({ result: 'abc.jpg' });
    const { getByTestId } = renderPlayer({ file: 'Album/01.mp3' });
    await waitFor(() => expect(getByTestId('cover')).toHaveTextContent('/cover-cache/abc.jpg'));
    expect(request).toHaveBeenCalledWith('getSingleCoverArt', { song_url: 'Album/01.mp3' });
  });

  it('shows no cover if covers are switched off', () => {
    const { getByTestId } = renderPlayer({ file: 'spotify:track:1', coverart: 'https://i.scdn.co/image/abc' }, false);
    expect(getByTestId('cover')).toBeEmptyDOMElement();
    expect(request).not.toHaveBeenCalled();
  });
});
