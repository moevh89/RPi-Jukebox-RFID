import React from 'react';
import { MemoryRouter } from 'react-router-dom';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import request from '../../../../utils/request';
import FolderListItem from './folder-list-item';

// An explicit factory: automocking would load the real module, which opens a socket connection
jest.mock('../../../../utils/request', () => ({ __esModule: true, default: jest.fn() }));

// react-i18next without initialization returns the translation keys
jest.mock('react-i18next', () => ({
  useTranslation: () => ({ t: (key, options) => (options ? `${key} ${JSON.stringify(options)}` : key) }),
}));

const renderItem = (folder) => render(
  <MemoryRouter>
    <FolderListItem folder={folder} isSelecting={false} registerMusicToCard={jest.fn()} />
  </MemoryRouter>
);

describe('FolderListItem', () => {
  beforeEach(() => {
    request.mockReset();
    request.mockResolvedValue({ result: { resume: false, shuffle: false, loop: false, single: false } });
  });

  it('opens the playback settings of a directory', async () => {
    renderItem({ type: 'directory', name: 'Album', relpath: 'Kids/Album' });

    await userEvent.click(screen.getByRole('button', { name: 'library.folders.settings.settings-label' }));

    expect(await screen.findByText('library.folders.settings.title')).toBeInTheDocument();
    expect(request).toHaveBeenCalledWith('getFolderConfig', { folder: 'Kids/Album' });
    // Opening the settings does not play the folder
    expect(request).not.toHaveBeenCalledWith('play_folder', expect.anything());
  });

  it('offers no folder settings for a file', () => {
    renderItem({ type: 'file', name: 'song.mp3', relpath: 'Kids/song.mp3' });
    expect(screen.queryByRole('button', { name: 'library.folders.settings.settings-label' })).not.toBeInTheDocument();
  });
});
