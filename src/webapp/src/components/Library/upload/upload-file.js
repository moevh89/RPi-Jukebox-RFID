import request from '../../../utils/request';

const errorText = (error) => (error && error.message) || String(error);

// The data of a file piece as base64 text
const toBase64 = (blob) => new Promise((resolve, reject) => {
  const reader = new FileReader();
  reader.onload = () => resolve(String(reader.result).split(',')[1] || '');
  reader.onerror = () => reject(reader.error);
  reader.readAsDataURL(blob);
});

/**
 * Upload one file into a folder of the music library, in pieces
 *
 * @param {File} file
 * @param {string} folder Target folder, relative to the music library. Created if missing
 * @param {object} options
 * @param {function} options.onProgress Called with a value between 0 and 1
 * @param {function} options.isAborted Checked before each piece. If true, the upload is cancelled
 * @returns {Promise<{aborted: boolean, folder?: string, filename?: string}>}
 * @throws {Error} with the message of the Jukebox if the upload fails
 */
export const uploadFile = async (file, folder, { onProgress = () => {}, isAborted = () => false } = {}) => {
  const begin = await request('uploadBegin', { folder, filename: file.name, size: file.size });
  if (begin.error) {
    throw new Error(errorText(begin.error));
  }
  const { upload_id: uploadId, chunk_size: chunkSize } = begin.result;

  try {
    let index = 0;
    for (let start = 0; start < file.size; start += chunkSize) {
      if (isAborted()) {
        await request('uploadAbort', { upload_id: uploadId });
        return { aborted: true };
      }
      const data = await toBase64(file.slice(start, start + chunkSize));
      const { error } = await request('uploadChunk', { upload_id: uploadId, index, data });
      if (error) {
        throw new Error(errorText(error));
      }
      index += 1;
      onProgress(Math.min(file.size, start + chunkSize) / file.size);
    }
    const { result, error } = await request('uploadFinish', { upload_id: uploadId });
    if (error) {
      throw new Error(errorText(error));
    }
    return { aborted: false, ...result };
  } catch (error) {
    // Clean up what the Jukebox received so far (it ignores unknown uploads)
    await request('uploadAbort', { upload_id: uploadId });
    throw error;
  }
};
