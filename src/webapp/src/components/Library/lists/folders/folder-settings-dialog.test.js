import React from 'react';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import request from '../../../../utils/request';
import FolderSettingsDialog from './folder-settings-dialog';

// An explicit factory: automocking would load the real module, which opens a socket connection
jest.mock('../../../../utils/request', () => ({ __esModule: true, default: jest.fn() }));

// react-i18next without initialization returns the translation keys
jest.mock('react-i18next', () => ({
  useTranslation: () => ({ t: (key, options) => (options ? `${key} ${JSON.stringify(options)}` : key) }),
}));

const CONFIG = { resume: false, shuffle: true, loop: false, single: false };
const label = (name) => `library.folders.settings.${name}`;

describe('FolderSettingsDialog', () => {
  beforeEach(() => request.mockReset());

  it('shows the settings of the folder', async () => {
    request.mockResolvedValue({ result: CONFIG });
    render(<FolderSettingsDialog folder="Album" open onClose={jest.fn()} />);

    expect(await screen.findByRole('checkbox', { name: label('shuffle') })).toBeChecked();
    expect(request).toHaveBeenCalledWith('getFolderConfig', { folder: 'Album' });
    ['resume', 'loop', 'single'].forEach((name) => {
      expect(screen.getByRole('checkbox', { name: label(name) })).not.toBeChecked();
    });
  });

  it('saves a changed setting at once and shows the result', async () => {
    request
      .mockResolvedValueOnce({ result: CONFIG })
      .mockResolvedValueOnce({ result: { ...CONFIG, resume: true } });
    render(<FolderSettingsDialog folder="Album" open onClose={jest.fn()} />);

    await userEvent.click(await screen.findByRole('checkbox', { name: label('resume') }));

    await waitFor(() => expect(request).toHaveBeenCalledWith('setFolderConfig', { folder: 'Album', resume: true }));
    await waitFor(() => expect(screen.getByRole('checkbox', { name: label('resume') })).toBeChecked());
  });

  it('turns a setting off', async () => {
    request
      .mockResolvedValueOnce({ result: CONFIG })
      .mockResolvedValueOnce({ result: { ...CONFIG, shuffle: false } });
    render(<FolderSettingsDialog folder="Album" open onClose={jest.fn()} />);

    await userEvent.click(await screen.findByRole('checkbox', { name: label('shuffle') }));

    await waitFor(() => expect(request).toHaveBeenCalledWith('setFolderConfig', { folder: 'Album', shuffle: false }));
  });

  it('keeps the old setting and shows the error if saving fails', async () => {
    request
      .mockResolvedValueOnce({ result: CONFIG })
      .mockResolvedValueOnce({ error: 'ValueError: A folder is required' });
    render(<FolderSettingsDialog folder="Album" open onClose={jest.fn()} />);

    await userEvent.click(await screen.findByRole('checkbox', { name: label('loop') }));

    expect(await screen.findByText(/A folder is required/)).toBeInTheDocument();
    expect(screen.getByRole('checkbox', { name: label('loop') })).not.toBeChecked();
  });

  it('shows the error if the settings cannot be loaded', async () => {
    request.mockResolvedValue({ error: 'NameError: not available' });
    render(<FolderSettingsDialog folder="Album" open onClose={jest.fn()} />);

    expect(await screen.findByText('NameError: not available')).toBeInTheDocument();
    expect(screen.queryByRole('checkbox')).not.toBeInTheDocument();
  });

  it('loads nothing while closed', () => {
    render(<FolderSettingsDialog folder="Album" open={false} onClose={jest.fn()} />);
    expect(request).not.toHaveBeenCalled();
  });

  it('closes', async () => {
    request.mockResolvedValue({ result: CONFIG });
    const onClose = jest.fn();
    render(<FolderSettingsDialog folder="Album" open onClose={onClose} />);

    await userEvent.click(await screen.findByRole('button', { name: label('close') }));
    expect(onClose).toHaveBeenCalled();
  });
});
