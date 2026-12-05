import request from '../../../utils/request';
import { uploadFile } from './upload-file';

// An explicit factory: automocking would load the real module, which opens a socket connection
jest.mock('../../../utils/request', () => ({ __esModule: true, default: jest.fn() }));

const commands = () => request.mock.calls.map(([command]) => command);

const fileOf = (text, name = 'song.mp3') => new File([text], name, { type: 'audio/mpeg' });

describe('uploadFile', () => {
  beforeEach(() => {
    request.mockReset();
  });

  const answerLikeTheJukebox = ({ chunkError, finishError } = {}) => {
    request.mockImplementation(async (command) => {
      switch (command) {
        case 'uploadBegin':
          return { result: { upload_id: 'abc', chunk_size: 4 } };
        case 'uploadChunk':
          return chunkError ? { error: new Error(chunkError) } : { result: { received: 1 } };
        case 'uploadFinish':
          return finishError
            ? { error: new Error(finishError) }
            : { result: { folder: 'Kinder', filename: 'song.mp3' } };
        default:
          return { result: null };
      }
    });
  };

  it('sends the file in pieces, in order, as base64', async () => {
    answerLikeTheJukebox();
    const progress = [];

    const result = await uploadFile(fileOf('0123456789'), 'Kinder', { onProgress: (p) => progress.push(p) });

    expect(result).toEqual({ aborted: false, folder: 'Kinder', filename: 'song.mp3' });
    expect(commands()).toEqual(['uploadBegin', 'uploadChunk', 'uploadChunk', 'uploadChunk', 'uploadFinish']);
    expect(request).toHaveBeenNthCalledWith(1, 'uploadBegin', { folder: 'Kinder', filename: 'song.mp3', size: 10 });
    const chunks = request.mock.calls.filter(([command]) => command === 'uploadChunk').map(([, kwargs]) => kwargs);
    expect(chunks.map(({ index }) => index)).toEqual([0, 1, 2]);
    expect(chunks.every(({ upload_id: id }) => id === 'abc')).toBe(true);
    expect(chunks.map(({ data }) => atob(data)).join('')).toBe('0123456789');
    expect(chunks.map(({ data }) => atob(data))).toEqual(['0123', '4567', '89']);
    expect(progress).toEqual([0.4, 0.8, 1]);
  });

  it('keeps binary data intact', async () => {
    answerLikeTheJukebox();
    const bytes = new Uint8Array([0, 255, 128, 10]);

    await uploadFile(new File([bytes], 'x.mp3'), 'A');

    const { data } = request.mock.calls.find(([command]) => command === 'uploadChunk')[1];
    expect(Array.from(atob(data), (c) => c.charCodeAt(0))).toEqual([0, 255, 128, 10]);
  });

  it('throws the message of the Jukebox if it refuses to start and does not abort', async () => {
    request.mockResolvedValueOnce({ error: new Error('UploadError: Not enough free space on the Jukebox') });

    await expect(uploadFile(fileOf('abc'), 'A')).rejects.toThrow('Not enough free space');
    expect(commands()).toEqual(['uploadBegin']);
  });

  it('aborts the upload at the Jukebox if a piece fails', async () => {
    answerLikeTheJukebox({ chunkError: 'UploadError: Unexpected piece' });

    await expect(uploadFile(fileOf('0123456789'), 'A')).rejects.toThrow('Unexpected piece');
    expect(commands()).toEqual(['uploadBegin', 'uploadChunk', 'uploadAbort']);
    expect(request).toHaveBeenLastCalledWith('uploadAbort', { upload_id: 'abc' });
  });

  it('aborts the upload at the Jukebox if the file is refused at the end', async () => {
    answerLikeTheJukebox({ finishError: "UploadError: 'song.mp3' is not a readable audio file" });

    await expect(uploadFile(fileOf('abcd'), 'A')).rejects.toThrow('not a readable audio file');
    expect(commands()).toEqual(['uploadBegin', 'uploadChunk', 'uploadFinish', 'uploadAbort']);
  });

  it('stops when aborted and tells the Jukebox', async () => {
    answerLikeTheJukebox();
    let pieces = 0;

    const result = await uploadFile(fileOf('0123456789'), 'A', {
      onProgress: () => { pieces += 1; },
      isAborted: () => pieces >= 1,
    });

    expect(result).toEqual({ aborted: true });
    expect(commands()).toEqual(['uploadBegin', 'uploadChunk', 'uploadAbort']);
  });
});
