"""
Upload of audio files into the music library, in chunks over the normal RPC connection of the Web App

A file is sent in pieces of a few hundred kilobytes (``begin``, many times ``chunk``, ``finish``). That way no extra
port or web server configuration is needed, and the RPC server is never blocked for long by one big request.

Everything lands in a folder inside the music library. Names are checked strictly: no path tricks, only known audio
file extensions, and a finished file must be readable as audio.
"""
import base64
import logging
import os
import shutil
import threading
import time
import uuid
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Dict, List, Optional

import jukebox.plugs as plugs

from .library import (MAX_DEPTH, UploadError, check_free_space, clean_filename, clean_folder, destination_dir, is_audio,
                      library_root, tmp_dir, unique_path)

logger = logging.getLogger('jb.audioimport')

#: Largest piece (decoded) accepted by ``chunk``
MAX_CHUNK_BYTES = 1024 * 1024
#: Piece size the Web App is asked to use
CHUNK_BYTES = 256 * 1024
MAX_PARALLEL_UPLOADS = 3
#: An upload that got no data for this long is given up and its temporary file removed
STALE_AFTER_SECONDS = 3600


class AudioUpload:
    """
    :param library_path: Function returning the path of the music library
    :param on_added: Called after a file was added, e.g. to let MPD update its database
    :param tmp_path: Where unfinished uploads are kept. Default: ``upload_tmp`` next to the music library
    :param max_file_bytes: Largest accepted file
    :param clock: Time source in seconds, replaceable for tests
    """

    def __init__(self, library_path: Callable[[], Optional[str]], on_added: Optional[Callable[[], None]] = None,
                 tmp_path: Optional[str] = None, max_file_bytes: int = 500 * 1024 * 1024,
                 clock: Callable[[], float] = time.monotonic):
        self._library_path = library_path
        self._on_added = on_added
        self._tmp_path = tmp_path
        self._max_file_bytes = max_file_bytes
        self._clock = clock
        self._lock = threading.RLock()
        self._uploads: Dict[str, Dict[str, Any]] = {}

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _root(self) -> Path:
        return library_root(self._library_path)

    def _tmp_dir(self, root: Path) -> Path:
        return tmp_dir(root, self._tmp_path)

    def _destination_dir(self, root: Path, folder: PurePosixPath) -> Path:
        return destination_dir(root, folder)

    def _drop(self, upload_id: str) -> None:
        """Forget an upload and delete its temporary file"""
        upload = self._uploads.pop(upload_id, None)
        if upload is not None:
            try:
                upload['tmp_file'].unlink()
            except FileNotFoundError:
                pass
            except OSError as e:
                logger.warning(f"Could not remove {upload['tmp_file']}: {e}")

    def _drop_stale(self) -> None:
        now = self._clock()
        for upload_id, upload in list(self._uploads.items()):
            if now - upload['last_activity'] > STALE_AFTER_SECONDS:
                logger.info(f"Upload of '{upload['filename']}' timed out")
                self._drop(upload_id)

    def _get(self, upload_id: str) -> Dict[str, Any]:
        upload = self._uploads.get(upload_id)
        if upload is None:
            raise UploadError("Unknown upload. It may have timed out")
        return upload

    # ------------------------------------------------------------------
    # RPC interface
    # ------------------------------------------------------------------
    @plugs.tag
    def list_folders(self) -> List[str]:
        """Existing folders of the music library (relative paths, up to three levels), sorted"""
        root = self._root()
        folders = []
        for base, dirs, _files in os.walk(root):
            dirs[:] = sorted(d for d in dirs if not d.startswith('.'))
            depth = len(Path(base).relative_to(root).parts)
            if depth >= MAX_DEPTH:
                dirs[:] = []
            if depth >= 1:
                folders.append(Path(base).relative_to(root).as_posix())
        return sorted(folders, key=str.lower)

    @plugs.tag
    def begin(self, folder: str, filename: str, size: int) -> Dict[str, Any]:
        """
        Announce an upload

        :param folder: Target folder inside the music library. It is created if it does not exist
        :param filename: Name of the file
        :param size: Size of the file in bytes
        :return: ``{'upload_id': ..., 'chunk_size': bytes}``: send the data in pieces of at most that size with ``chunk``
        """
        folder_path = clean_folder(folder)
        filename = clean_filename(filename)
        size = int(size)
        if size <= 0:
            raise UploadError("The file is empty")
        if size > self._max_file_bytes:
            raise UploadError(f"The file is too large (limit: {self._max_file_bytes // (1024 * 1024)} MB)")
        root = self._root()
        self._destination_dir(root, folder_path)
        check_free_space(root, size)
        with self._lock:
            self._drop_stale()
            if len(self._uploads) >= MAX_PARALLEL_UPLOADS:
                raise UploadError("Too many uploads at the same time")
            upload_id = uuid.uuid4().hex
            tmp_file = self._tmp_dir(root) / f"{upload_id}.part"
            tmp_file.touch()
            self._uploads[upload_id] = {
                'folder': folder_path, 'filename': filename, 'size': size, 'received': 0, 'next_index': 0,
                'tmp_file': tmp_file, 'last_activity': self._clock(),
            }
        logger.info(f"Upload of '{filename}' ({size} bytes) into '{folder_path}' started")
        return {'upload_id': upload_id, 'chunk_size': CHUNK_BYTES}

    @plugs.tag
    def chunk(self, upload_id: str, index: int, data: str) -> Dict[str, Any]:
        """Add the next piece (base64 encoded) of an upload. Pieces must come in order, starting with index 0"""
        try:
            raw = base64.b64decode(data, validate=True)
        except ValueError as e:
            raise UploadError("The data is not valid base64") from e
        if len(raw) > MAX_CHUNK_BYTES:
            raise UploadError("The piece is too large")
        with self._lock:
            upload = self._get(upload_id)
            if int(index) != upload['next_index']:
                raise UploadError(f"Unexpected piece {index}, expected {upload['next_index']}")
            if upload['received'] + len(raw) > upload['size']:
                self._drop(upload_id)
                raise UploadError("More data than announced")
            with open(upload['tmp_file'], 'ab') as f:
                f.write(raw)
            upload['received'] += len(raw)
            upload['next_index'] += 1
            upload['last_activity'] = self._clock()
            return {'received': upload['received']}

    @plugs.tag
    def finish(self, upload_id: str) -> Dict[str, str]:
        """Complete an upload: check the file and move it into its folder"""
        with self._lock:
            upload = self._get(upload_id)
            if upload['received'] != upload['size']:
                received, size = upload['received'], upload['size']
                self._drop(upload_id)
                raise UploadError(f"Incomplete: {received} of {size} bytes received")
            # The temporary file has no extension: mutagen needs the real one to recognise some formats
            checked = upload['tmp_file'].with_name(upload['tmp_file'].name + Path(upload['filename']).suffix)
            upload['tmp_file'].rename(checked)
            upload['tmp_file'] = checked
            if not is_audio(checked):
                filename = upload['filename']
                self._drop(upload_id)
                raise UploadError(f"'{filename}' is not a readable audio file")
            root = self._root()
            directory = self._destination_dir(root, upload['folder'])
            directory.mkdir(parents=True, exist_ok=True)
            target = unique_path(directory, upload['filename'])
            shutil.move(str(upload['tmp_file']), str(target))
            os.chmod(target, 0o666)
            self._uploads.pop(upload_id)
        logger.info(f"Uploaded '{target}'")
        if self._on_added is not None:
            try:
                self._on_added()
            except Exception as e:  # noqa: BLE001 - the file is there, the library update is only a convenience
                logger.error(f"Library update after upload failed: {e.__class__.__name__}: {e}")
        return {'folder': upload['folder'].as_posix(), 'filename': target.name}

    @plugs.tag
    def abort(self, upload_id: str) -> None:
        """Cancel an upload and remove what was received so far"""
        with self._lock:
            self._drop(upload_id)
