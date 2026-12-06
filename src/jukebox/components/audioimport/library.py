"""
Shared helpers of the audio import: names, folders and free space of the music library

Names are checked strictly: no path tricks, only known audio file extensions, and a finished file must be readable as
audio.
"""
import logging
import os
import shutil
from pathlib import Path, PurePosixPath
from typing import Callable, Optional

logger = logging.getLogger('jb.audioimport')

ALLOWED_EXTENSIONS = ('.mp3', '.m4a', '.aac', '.ogg', '.oga', '.opus', '.flac', '.wav', '.wma')
#: Free space that must remain after an import
RESERVED_FREE_BYTES = 100 * 1024 * 1024
MAX_DEPTH = 3


class UploadError(Exception):
    """The upload cannot be accepted. The message is meant for the user"""


def clean_filename(name: str) -> str:
    """Check an uploaded file name and reduce it to a plain file name"""
    name = os.path.basename((name or '').replace('\\', '/')).strip()
    name = ''.join(c for c in name if c.isprintable())
    if not name or name.startswith('.') or len(name) > 200:
        raise UploadError(f"Invalid file name: '{name}'")
    if Path(name).suffix.lower() not in ALLOWED_EXTENSIONS:
        raise UploadError(f"Not an audio file type that is accepted ({', '.join(ALLOWED_EXTENSIONS)}): '{name}'")
    return name


def clean_folder(folder: str) -> PurePosixPath:
    """Check a folder given relative to the music library: no absolute paths, no '..', no hidden or odd names"""
    folder = (folder or '').strip().replace('\\', '/')
    path = PurePosixPath(folder)
    if not folder or path.is_absolute() or len(path.parts) > MAX_DEPTH:
        raise UploadError(f"Invalid folder: '{folder}'")
    for part in path.parts:
        if part in ('.', '..') or part.startswith('.') or len(part) > 100 or not part.isprintable():
            raise UploadError(f"Invalid folder: '{folder}'")
    return path


def unique_path(directory: Path, name: str) -> Path:
    """``directory/name``, or with a number added to the name if that file exists. Never overwrites"""
    target = directory / name
    stem, suffix = Path(name).stem, Path(name).suffix
    counter = 1
    while target.exists():
        target = directory / f"{stem} ({counter}){suffix}"
        counter += 1
    return target


def is_audio(path: Path) -> bool:
    """True if the file can be read as audio. The extension of the file name must be the real one"""
    import mutagen
    try:
        return mutagen.File(str(path)) is not None
    except Exception as e:  # noqa: BLE001 - mutagen raises many kinds of errors for files that are not what they claim
        logger.info(f"Could not read '{path.name}': {e.__class__.__name__}: {e}")
        return False


def library_root(library_path: Callable[[], Optional[str]]) -> Path:
    """The music library folder. Fails with a message for the user if it is not known or does not exist"""
    path = library_path()
    if not path:
        raise UploadError("The music library path is not known")
    root = Path(path).expanduser()
    if not root.is_dir():
        raise UploadError("The music library folder does not exist")
    return root


def destination_dir(root: Path, folder: PurePosixPath) -> Path:
    """The folder as path inside the library. Fails if it would leave the library (symbolic links)"""
    directory = root / Path(*folder.parts)
    if not str(directory.resolve()).startswith(str(root.resolve()) + os.sep):
        raise UploadError(f"Invalid folder: '{folder}'")
    return directory


def tmp_dir(root: Path, tmp_path: Optional[str] = None) -> Path:
    """Where unfinished files are kept: ``tmp_path``, by default ``upload_tmp`` next to the music library"""
    tmp = Path(tmp_path).expanduser() if tmp_path else root.resolve().parent / 'upload_tmp'
    tmp.mkdir(parents=True, exist_ok=True)
    return tmp


def check_free_space(root: Path, size: int) -> None:
    """Fails if less than the reserve would remain free after ``size`` more bytes"""
    if shutil.disk_usage(root).free - size < RESERVED_FREE_BYTES:
        raise UploadError("Not enough free space on the Jukebox")
