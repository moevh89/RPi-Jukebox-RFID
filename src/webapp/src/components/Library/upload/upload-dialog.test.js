import React from 'react';
import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import request from '../../../utils/request';
import { uploadFile } from './upload-file';
import UploadDialog from './upload-dialog';

// An explicit factory: automocking would load the real module, which opens a socket connection
jest.mock('../../../utils/request', () => ({ __esModule: true, default: jest.fn() }));
jest.mock('./upload-file', () => ({ uploadFile: jest.fn() }));

// react-i18next without initialization returns the translation keys
jest.mock('react-i18next', () => ({
  useTranslation: () => ({ t: (key, options) => (options ? `${key} ${JSON.stringify(options)}` : key) }),
}));

const file = (name) => new File(['data'], name, { type: 'audio/mpeg' });

const renderDialog = async (props = {}) => {
  const onClose = jest.fn();
  render(<UploadDialog open onClose={onClose} {...props} />);
  await waitFor(() => expect(request).toHaveBeenCalledWith('uploadListFolders'));
  return onClose;
};

const chooseFiles = (...files) => userEvent.upload(screen.getByTestId('upload-input'), files);
const typeFolder = (text) => userEvent.type(screen.getByLabelText('library.upload.folder'), text);
const uploadButton = () => screen.getByRole('button', { name: 'library.upload.start' });

describe('UploadDialog', () => {
  beforeEach(() => {
    request.mockReset();
    uploadFile.mockReset();
    request.mockResolvedValue({ result: ['Kinder', 'Hörspiel'] });
  });

  it('can only upload with a folder and files', async () => {
    await renderDialog();
    expect(uploadButton()).toBeDisabled();

    await typeFolder('Neu');
    expect(uploadButton()).toBeDisabled();

    await chooseFiles(file('a.mp3'));
    expect(uploadButton()).toBeEnabled();
    expect(screen.getByText('a.mp3')).toBeInTheDocument();
  });

  it('offers the existing folders', async () => {
    await renderDialog();
    await userEvent.click(screen.getByLabelText('library.upload.folder'));

    expect(await screen.findByRole('option', { name: 'Kinder' })).toBeInTheDocument();
    expect(screen.getByRole('option', { name: 'Hörspiel' })).toBeInTheDocument();
  });

  it('still works if the folder list cannot be loaded', async () => {
    request.mockResolvedValue({ error: new Error('no connection') });
    await renderDialog();

    await typeFolder('Neu');
    await chooseFiles(file('a.mp3'));
    expect(uploadButton()).toBeEnabled();
  });

  it('uploads all files one after the other into the folder and reports it', async () => {
    uploadFile.mockImplementation(async (f) => ({ aborted: false, folder: 'Neu', filename: f.name }));
    await renderDialog();
    await typeFolder('  Neu ');
    await chooseFiles(file('a.mp3'), file('b.mp3'));

    await userEvent.click(uploadButton());

    await waitFor(() => expect(uploadFile).toHaveBeenCalledTimes(2));
    expect(uploadFile.mock.calls.map(([f, folder]) => [f.name, folder])).toEqual([['a.mp3', 'Neu'], ['b.mp3', 'Neu']]);
    expect(await screen.findByText(/library\.upload\.done.*"count":2/)).toBeInTheDocument();
    expect(screen.getAllByText(/library\.upload\.status\.done/)).toHaveLength(2);
  });

  it('shows the reason for a failed file and carries on with the next one', async () => {
    uploadFile
      .mockRejectedValueOnce(new Error("UploadError: 'a.mp3' is not a readable audio file"))
      .mockResolvedValueOnce({ aborted: false, folder: 'Neu', filename: 'b.mp3' });
    await renderDialog();
    await typeFolder('Neu');
    await chooseFiles(file('a.mp3'), file('b.mp3'));

    await userEvent.click(uploadButton());

    expect(await screen.findByText(/library\.upload\.status\.error.*not a readable audio file/)).toBeInTheDocument();
    await waitFor(() => expect(uploadFile).toHaveBeenCalledTimes(2));
    expect(await screen.findByText(/library\.upload\.done.*"count":1/)).toBeInTheDocument();
  });

  it('cancels the running upload and skips the remaining files', async () => {
    let release;
    uploadFile.mockImplementationOnce((f, folder, { isAborted }) => new Promise((resolve) => {
      release = () => resolve({ aborted: isAborted() });
    }));
    await renderDialog();
    await typeFolder('Neu');
    await chooseFiles(file('a.mp3'), file('b.mp3'), file('c.mp3'));
    await userEvent.click(uploadButton());
    await waitFor(() => expect(uploadFile).toHaveBeenCalledTimes(1));

    await userEvent.click(screen.getByRole('button', { name: 'library.upload.cancel' }));
    await act(async () => { release(); });

    await waitFor(() => expect(screen.getAllByText('library.upload.status.aborted')).toHaveLength(3));
    expect(uploadFile).toHaveBeenCalledTimes(1);
    expect(screen.getByRole('button', { name: 'library.upload.close' })).toBeInTheDocument();
  });

  it('closes', async () => {
    const onClose = await renderDialog();
    await userEvent.click(screen.getByRole('button', { name: 'library.upload.close' }));
    expect(onClose).toHaveBeenCalled();
  });
});
