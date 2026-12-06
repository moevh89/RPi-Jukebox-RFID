"""
Convert the audio of a YouTube video into a file of the music library

The program ``yt-dlp`` downloads the video into a temporary folder and ``ffmpeg`` (called by yt-dlp) converts it into
an audio file. The result is moved into a folder of the music library, the temporary folder is deleted.

One conversion runs at a time. It runs in the background: the Web App starts it and asks for the status.
"""
import collections
import logging
import os
import re
import shutil
import signal
import subprocess
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence
from urllib.parse import urlparse

import jukebox.plugs as plugs

from .library import (UploadError, check_free_space, clean_filename, clean_folder, destination_dir, is_audio,
                      library_root, tmp_dir, unique_path)

logger = logging.getLogger('jb.audioimport')

ALLOWED_HOSTS = ('youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com', 'youtu.be')
#: Free space needed on top of the reserve of the upload, for the download and the converted file
WORKING_SPACE_BYTES = 300 * 1024 * 1024
MAX_URL_LENGTH = 300
KEEP_JOBS = 20
LOG_LINES = 40
_PERCENT = re.compile(r'\[download\]\s+(\d+(?:\.\d+)?)%')
_DESTINATION = re.compile(r'\[download\] Destination: (.+)$')


class YoutubeError(Exception):
    """The conversion cannot be started. The message is meant for the user"""


def check_url(url: str) -> str:
    """Accept only plain https links to YouTube, so nothing else can be fetched or smuggled onto the command line"""
    url = (url or '').strip()
    parsed = urlparse(url)
    if (not url or len(url) > MAX_URL_LENGTH or not url.isprintable() or parsed.scheme != 'https'
            or (parsed.hostname or '').lower() not in ALLOWED_HOSTS or parsed.username or parsed.password):
        raise YoutubeError("This is not a YouTube link (https://www.youtube.com/watch?v=... or https://youtu.be/...)")
    return url


def default_candidates() -> List[str]:
    """Places where yt-dlp is looked for, in this order (after a configured path)"""
    shared = Path(__file__).resolve().parents[4] / 'shared' / 'tools' / 'yt-dlp'
    names = ('yt-dlp', 'yt-dlp_linux_armv7l', 'yt-dlp_linux_aarch64', 'yt-dlp_linux')
    return [str(shared / name) for name in names]


def find_ytdlp(configured: str = '') -> Optional[str]:
    """Path of an executable yt-dlp: the configured one, one in the PATH, or one in ``shared/tools/yt-dlp``"""
    candidates = []
    if configured:
        candidates.append(os.path.expanduser(configured))
    on_path = shutil.which('yt-dlp')
    if on_path:
        candidates.append(on_path)
    candidates.extend(default_candidates())
    for candidate in candidates:
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return None


class YoutubeImport:
    """
    :param library_path: Function returning the path of the music library
    :param on_added: Called after a file was added, e.g. to let MPD update its database
    :param ytdlp_path: Path of yt-dlp. Empty: look for it (see :func:`find_ytdlp`)
    :param audio_format: Format of the result (mp3, m4a, opus, flac, wav, ...)
    :param audio_quality: yt-dlp audio quality: 0 (best) to 10 (worst)
    :param js_runtime: Value for yt-dlp's ``--js-runtimes``, e.g. ``node``. Empty: not passed
    :param max_duration_minutes: Longer videos (and live streams) are refused
    :param max_job_minutes: A conversion that takes longer is stopped
    :param extra_args: More arguments for yt-dlp
    :param tmp_path: Where temporary files go. Default: ``upload_tmp`` next to the music library
    """

    def __init__(self, library_path: Callable[[], Optional[str]], on_added: Optional[Callable[[], None]] = None,
                 ytdlp_path: str = '', audio_format: str = 'mp3', audio_quality: str = '0', js_runtime: str = '',
                 max_duration_minutes: int = 180, max_job_minutes: int = 30, extra_args: Sequence[str] = (),
                 tmp_path: Optional[str] = None, clock: Callable[[], float] = time.monotonic):
        self._library_path = library_path
        self._on_added = on_added
        self._ytdlp_path = ytdlp_path
        self._format = audio_format
        self._quality = str(audio_quality)
        self._js_runtime = js_runtime
        self._max_duration_minutes = int(max_duration_minutes)
        self._max_job_seconds = int(max_job_minutes) * 60
        self._extra_args = list(extra_args)
        self._tmp_path = tmp_path
        self._clock = clock
        self._lock = threading.RLock()
        self._jobs: 'collections.OrderedDict[str, Dict[str, Any]]' = collections.OrderedDict()
        self._processes: Dict[str, subprocess.Popen] = {}
        self._info_cache: Optional[Dict[str, Any]] = None
        self._info_time = 0.0

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _public(job: Dict[str, Any]) -> Dict[str, Any]:
        keys = ('id', 'state', 'percent', 'title', 'filename', 'folder', 'error', 'url')
        return {key: job[key] for key in keys}

    def _active(self) -> Optional[Dict[str, Any]]:
        for job in self._jobs.values():
            if job['state'] in ('downloading', 'converting'):
                return job
        return None

    def _command(self, ytdlp: str, tmp: Path, url: str) -> List[str]:
        command = [ytdlp, '--ignore-config', '--no-playlist', '--playlist-items', '1', '--newline', '--no-colors',
                   '--match-filter', f"!is_live & duration<={self._max_duration_minutes * 60}",
                   '-x', '--audio-format', self._format, '--audio-quality', self._quality, '--embed-metadata',
                   '--trim-filenames', '150', '-o', str(tmp / '%(title)s.%(ext)s')]
        if self._js_runtime:
            command += ['--js-runtimes', self._js_runtime]
        command += self._extra_args
        return command + ['--', url]

    # ------------------------------------------------------------------
    # RPC interface
    # ------------------------------------------------------------------
    @plugs.tag
    def info(self) -> Dict[str, Any]:
        """
        Whether the conversion can work on this Jukebox

        :return: ``{'available': bool, 'ytdlp': version or None, 'ffmpeg': bool, 'format': ...}``
        """
        now = self._clock()
        if self._info_cache is not None and now - self._info_time < 60:
            return dict(self._info_cache)
        path = find_ytdlp(self._ytdlp_path)
        version = None
        if path:
            try:
                version = subprocess.run([path, '--ignore-config', '--version'], capture_output=True, text=True,
                                         timeout=30).stdout.strip() or None
            except (OSError, subprocess.SubprocessError) as e:
                logger.warning(f"yt-dlp does not run: {e.__class__.__name__}: {e}")
        ffmpeg = shutil.which('ffmpeg') is not None
        result = {'available': bool(version and ffmpeg), 'ytdlp': version, 'ffmpeg': ffmpeg, 'format': self._format,
                  'max_duration_minutes': self._max_duration_minutes}
        self._info_cache, self._info_time = result, now
        return dict(result)

    @plugs.tag
    def start(self, url: str, folder: str) -> Dict[str, Any]:
        """
        Start converting a YouTube video into a file in ``folder`` of the music library (created if missing)

        :return: The job, see :meth:`status`
        """
        url = check_url(url)
        folder_path = clean_folder(folder)
        try:
            root = library_root(self._library_path)
            destination_dir(root, folder_path)
            check_free_space(root, WORKING_SPACE_BYTES)
        except UploadError as e:
            raise YoutubeError(str(e)) from e
        ytdlp = find_ytdlp(self._ytdlp_path)
        if ytdlp is None:
            raise YoutubeError("yt-dlp is not installed on the Jukebox (run ./run_update_yt_dlp.sh)")
        if shutil.which('ffmpeg') is None:
            raise YoutubeError("ffmpeg is not installed on the Jukebox (sudo apt install ffmpeg)")
        with self._lock:
            if self._active() is not None:
                raise YoutubeError("Another conversion is still running")
            job_id = uuid.uuid4().hex
            job = {'id': job_id, 'state': 'downloading', 'percent': 0.0, 'title': '', 'filename': '', 'error': '',
                   'url': url, 'folder': folder_path.as_posix(), 'cancelled': False,
                   'log': collections.deque(maxlen=LOG_LINES)}
            self._jobs[job_id] = job
            while len(self._jobs) > KEEP_JOBS:
                self._jobs.popitem(last=False)
            tmp = tmp_dir(root, self._tmp_path) / f"yt_{job_id}"
            tmp.mkdir()
            threading.Thread(target=self._run, name='youtube_import', daemon=True,
                             args=(job, self._command(ytdlp, tmp, url), tmp, folder_path)).start()
        logger.info(f"YouTube conversion started: {url} -> '{folder_path}'")
        return self._public(job)

    @plugs.tag
    def status(self, job_id: Optional[str] = None) -> Dict[str, Any]:
        """
        State of a conversion, the latest one if no ``job_id`` is given

        :return: ``{'id', 'state', 'percent', 'title', 'filename', 'folder', 'error', 'url'}``. ``state`` is one of
            ``downloading``, ``converting``, ``done``, ``error``, ``cancelled`` or ``idle`` (no conversion yet)
        """
        with self._lock:
            if job_id is None:
                job = next(reversed(self._jobs.values()), None)
            else:
                job = self._jobs.get(job_id)
                if job is None:
                    raise YoutubeError("Unknown conversion")
            if job is None:
                return {'id': '', 'state': 'idle', 'percent': 0.0, 'title': '', 'filename': '', 'folder': '',
                        'error': '', 'url': ''}
            return self._public(job)

    @plugs.tag
    def cancel(self, job_id: str) -> Dict[str, Any]:
        """Stop a running conversion. Nothing is added to the library"""
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                raise YoutubeError("Unknown conversion")
            if job['state'] in ('downloading', 'converting'):
                job['cancelled'] = True
                self._kill(job_id)
            return self._public(job)

    # ------------------------------------------------------------------
    # Background work
    # ------------------------------------------------------------------
    def _kill(self, job_id: str) -> None:
        process = self._processes.get(job_id)
        if process is None or process.poll() is not None:
            return
        try:
            os.killpg(os.getpgid(process.pid), signal.SIGTERM)
        except (OSError, ProcessLookupError):
            process.terminate()

    def _read_output(self, job: Dict[str, Any], process: subprocess.Popen) -> None:
        for line in process.stdout:
            line = line.rstrip()
            if not line:
                continue
            with self._lock:
                job['log'].append(line)
                match = _PERCENT.search(line)
                if match:
                    job['percent'] = float(match.group(1))
                destination = _DESTINATION.search(line)
                if destination:
                    job['title'] = os.path.splitext(os.path.basename(destination.group(1)))[0]
                if line.startswith('[ExtractAudio]') or line.startswith('[Metadata]'):
                    job['state'] = 'converting'
                    job['percent'] = 100.0

    def _finish(self, job: Dict[str, Any], tmp: Path, folder: Path) -> str:
        """Move the converted file into the library. Returns its file name"""
        # Not glob: it skips file names that begin with a dot, and a video title can
        results = sorted((p for p in tmp.iterdir() if p.suffix.lower() == f".{self._format.lower()}"),
                         key=lambda p: p.stat().st_mtime)
        if not results:
            raise YoutubeError("Nothing was downloaded. The video may be a live stream, too long or unavailable")
        source = results[0]
        name = source.name.lstrip('. ')
        try:
            name = clean_filename(name)
        except UploadError:
            name = f"youtube_{job['id'][:8]}.{self._format}"
        if not is_audio(source):
            raise YoutubeError("The converted file is not a readable audio file")
        root = library_root(self._library_path)
        directory = destination_dir(root, folder)
        directory.mkdir(parents=True, exist_ok=True)
        target = unique_path(directory, name)
        shutil.move(str(source), str(target))
        os.chmod(target, 0o666)
        return target.name

    def _run(self, job: Dict[str, Any], command: List[str], tmp: Path, folder: Path) -> None:
        job_id = job['id']
        timer = None
        try:
            if job['cancelled']:  # Cancelled before it even started
                self._set(job, 'cancelled')
                return
            process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                       errors='replace', bufsize=1, start_new_session=True, stdin=subprocess.DEVNULL)
            with self._lock:
                self._processes[job_id] = process
                if job['cancelled']:  # Cancelled while the process was starting
                    self._kill(job_id)
            timer = threading.Timer(self._max_job_seconds, self._timeout, args=(job_id,))
            timer.start()
            self._read_output(job, process)
            code = process.wait()
            if job['cancelled']:
                self._set(job, 'cancelled')
            elif job.get('timed_out'):
                self._set(job, 'error', "The conversion took too long and was stopped")
            elif code != 0:
                errors = [line for line in job['log'] if line.startswith('ERROR')]
                self._set(job, 'error', (errors or list(job['log']) or [f"yt-dlp failed (exit code {code})"])[-1])
            else:
                filename = self._finish(job, tmp, folder)
                with self._lock:
                    job['filename'] = filename
                self._set(job, 'done')
                logger.info(f"YouTube conversion finished: '{folder}/{filename}'")
                if self._on_added is not None:
                    try:
                        self._on_added()
                    except Exception as e:  # noqa: BLE001 - the file is there, the library update is a convenience
                        logger.error(f"Library update after YouTube conversion failed: {e.__class__.__name__}: {e}")
        except Exception as e:  # noqa: BLE001 - whatever goes wrong must end up in the job, not kill the thread
            logger.error(f"YouTube conversion failed: {e.__class__.__name__}: {e}")
            self._set(job, 'error', str(e) if isinstance(e, YoutubeError) else f"{e.__class__.__name__}: {e}")
        finally:
            if timer is not None:
                timer.cancel()
            self._processes.pop(job_id, None)
            shutil.rmtree(tmp, ignore_errors=True)

    def _timeout(self, job_id: str) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is not None:
                job['timed_out'] = True
            self._kill(job_id)

    def _set(self, job: Dict[str, Any], state: str, error: str = '') -> None:
        with self._lock:
            job['state'] = state
            job['error'] = error
            if state == 'done':
                job['percent'] = 100.0
