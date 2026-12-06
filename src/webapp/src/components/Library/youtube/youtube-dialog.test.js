import React from 'react';
import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import request from '../../../utils/request';
import YoutubeDialog, { POLL_INTERVAL_MS } from './youtube-dialog';

// An explicit factory: automocking would load the real module, which opens a socket connection
jest.mock('../../../utils/request', () => ({ __esModule: true, default: jest.fn() }));

// react-i18next without initialization returns the translation keys
jest.mock('react-i18next', () => ({
  useTranslation: () => ({ t: (key, options) => (options ? `${key} ${JSON.stringify(options)}` : key) }),
}));

const INFO = { available: true, ytdlp: '2026.11.23', ffmpeg: true, format: 'mp3', max_duration_minutes: 180 };
const IDLE = { id: '', state: 'idle', percent: 0, title: '', filename: '', folder: '', error: '' };
const job = (changes) => ({
  id: 'j1', state: 'downloading', percent: 0, title: '', filename: '', folder: 'Neu', error: '', url: 'u', ...changes,
});

// Answers like the Jukebox. `statuses` are the answers to the status requests, one after the other (the last repeats)
const jukebox = ({ info = INFO, latest = IDLE, start = job(), statuses = [], cancel = job({ state: 'cancelled' }) } = {}) => {
  const queue = [...statuses];
  let firstStatus = true;
  request.mockImplementation(async (command, kwargs) => {
    switch (command) {
      case 'uploadListFolders': return { result: ['Kinder'] };
      case 'youtubeInfo': return { result: info };
      case 'youtubeStart': return start instanceof Error ? { error: start } : { result: start };
      case 'youtubeCancel': return { result: cancel };
      case 'youtubeStatus':
        if (!kwargs?.job_id && firstStatus) {
          firstStatus = false;
          return { result: latest };
        }
        return { result: queue.length > 1 ? queue.shift() : queue[0] };
      default: return { error: new Error(`unexpected ${command}`) };
    }
  });
};

const commands = () => request.mock.calls.map(([command]) => command);
const link = () => screen.getByLabelText('library.youtube.link');
const folder = () => screen.getByLabelText('library.upload.folder');
const convertButton = () => screen.getByRole('button', { name: 'library.youtube.start' });
const fill = async (user, url = '  https://youtu.be/abc  ', dir = '  Neu ') => {
  await user.type(link(), url);
  await user.type(folder(), dir);
};

const renderDialog = async () => {
  const onClose = jest.fn();
  render(<YoutubeDialog open onClose={onClose} />);
  await waitFor(() => expect(commands()).toContain('youtubeInfo'));
  return onClose;
};

describe('YoutubeDialog', () => {
  beforeEach(() => {
    request.mockReset();
  });

  afterEach(() => {
    jest.useRealTimers();
  });

  it('warns if yt-dlp is not installed and does not allow converting', async () => {
    jukebox({ info: { ...INFO, available: false, ytdlp: null } });
    await renderDialog();
    const user = userEvent.setup();
    await fill(user);

    expect(await screen.findByText('library.youtube.no-ytdlp')).toBeInTheDocument();
    expect(convertButton()).toBeDisabled();
  });

  it('warns if ffmpeg is missing', async () => {
    jukebox({ info: { ...INFO, available: false, ffmpeg: false } });
    await renderDialog();

    expect(await screen.findByText('library.youtube.no-ffmpeg')).toBeInTheDocument();
  });

  it('needs a link and a folder', async () => {
    jukebox();
    await renderDialog();
    const user = userEvent.setup();
    expect(convertButton()).toBeDisabled();

    await user.type(link(), 'https://youtu.be/abc');
    expect(convertButton()).toBeDisabled();

    await user.type(folder(), 'Neu');
    expect(convertButton()).toBeEnabled();
  });

  it('converts: shows download, conversion and the result', async () => {
    jest.useFakeTimers();
    const user = userEvent.setup({ advanceTimers: jest.advanceTimersByTime });
    jukebox({
      start: job({ percent: 5 }),
      statuses: [
        job({ percent: 60, title: 'Song' }),
        job({ state: 'converting', percent: 100, title: 'Song' }),
        job({ state: 'done', percent: 100, title: 'Song', filename: 'Song.mp3' }),
      ],
    });
    await renderDialog();
    await fill(user);

    await user.click(convertButton());

    expect(request).toHaveBeenCalledWith('youtubeStart', { url: 'https://youtu.be/abc', folder: 'Neu' });
    expect(await screen.findByText(/library\.youtube\.downloading/)).toBeInTheDocument();
    expect(screen.getByRole('progressbar')).toHaveAttribute('aria-valuenow', '5');
    expect(convertButton()).toBeDisabled();

    await act(async () => { jest.advanceTimersByTime(POLL_INTERVAL_MS); });
    expect(await screen.findByText(/library\.youtube\.downloading: Song/)).toBeInTheDocument();
    expect(screen.getByRole('progressbar')).toHaveAttribute('aria-valuenow', '60');

    await act(async () => { jest.advanceTimersByTime(POLL_INTERVAL_MS); });
    expect(await screen.findByText(/library\.youtube\.converting: Song/)).toBeInTheDocument();
    expect(screen.getByRole('progressbar')).not.toHaveAttribute('aria-valuenow');

    await act(async () => { jest.advanceTimersByTime(POLL_INTERVAL_MS); });
    expect(await screen.findByText(/library\.youtube\.done.*Song\.mp3.*Neu/)).toBeInTheDocument();
    expect(screen.queryByRole('progressbar')).not.toBeInTheDocument();
    expect(request).toHaveBeenCalledWith('youtubeStatus', { job_id: 'j1' });

    // No more polling when finished
    const calls = request.mock.calls.length;
    await act(async () => { jest.advanceTimersByTime(10 * POLL_INTERVAL_MS); });
    expect(request.mock.calls.length).toBe(calls);
  });

  it('shows the reason if the Jukebox refuses the link', async () => {
    jukebox({ start: new Error('YoutubeError: This is not a YouTube link') });
    await renderDialog();
    const user = userEvent.setup();
    await fill(user, 'https://evil.com/x');

    await user.click(convertButton());

    expect(await screen.findByText(/This is not a YouTube link/)).toBeInTheDocument();
    expect(convertButton()).toBeEnabled();
  });

  it('shows the reason if the conversion fails', async () => {
    jest.useFakeTimers();
    const user = userEvent.setup({ advanceTimers: jest.advanceTimersByTime });
    jukebox({ statuses: [job({ state: 'error', error: 'ERROR: Video unavailable' })] });
    await renderDialog();
    await fill(user);
    await user.click(convertButton());

    await act(async () => { jest.advanceTimersByTime(POLL_INTERVAL_MS); });

    expect(await screen.findByText(/library\.youtube\.failed.*Video unavailable/)).toBeInTheDocument();
    expect(convertButton()).toBeEnabled();
  });

  it('stops a running conversion', async () => {
    jukebox();
    await renderDialog();
    const user = userEvent.setup();
    await fill(user);
    await user.click(convertButton());

    await user.click(await screen.findByRole('button', { name: 'library.youtube.cancel' }));

    expect(request).toHaveBeenCalledWith('youtubeCancel', { job_id: 'j1' });
    expect(await screen.findByText('library.youtube.cancelled')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'library.youtube.cancel' })).not.toBeInTheDocument();
  });

  it('shows a conversion that is still running from before', async () => {
    jukebox({ latest: job({ state: 'converting', title: 'Alt' }) });
    await renderDialog();

    expect(await screen.findByText(/library\.youtube\.converting: Alt/)).toBeInTheDocument();
    expect(convertButton()).toBeDisabled();
  });

  it('does not show an old finished conversion', async () => {
    jukebox({ latest: job({ state: 'done', filename: 'Alt.mp3' }) });
    await renderDialog();
    await waitFor(() => expect(request).toHaveBeenCalledWith('youtubeStatus'));

    expect(screen.queryByText(/Alt\.mp3/)).not.toBeInTheDocument();
  });

  it('closes without stopping the conversion', async () => {
    jukebox({ latest: job() });
    const onClose = await renderDialog();
    await screen.findByText(/library\.youtube\.downloading/);

    await userEvent.click(screen.getByRole('button', { name: 'library.youtube.close' }));

    expect(onClose).toHaveBeenCalled();
    expect(commands()).not.toContain('youtubeCancel');
  });
});
