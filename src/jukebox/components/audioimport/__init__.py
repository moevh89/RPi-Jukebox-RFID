# RPi-Jukebox-RFID Version 3
# Copyright (c) See file LICENSE in project root folder

"""
Bring audio into the music library

``audioimport.upload``: upload audio files from the Web App into a folder of the music library.

``audioimport.youtube``: convert the audio of a YouTube video into a file of the music library. Needs ``yt-dlp`` (see
``run_update_yt_dlp.sh``) and ``ffmpeg``.

Switch them off with ``audioimport.upload.enable: false`` and ``audioimport.youtube.enable: false``. The size limit of
the upload is ``audioimport.upload.max_file_mb``.
"""

import logging
from typing import Optional

import components.player
import jukebox.cfghandler
import jukebox.plugs as plugs

from .upload import AudioUpload
from .youtube import YoutubeImport

logger = logging.getLogger('jb.audioimport')
cfg = jukebox.cfghandler.get_handler('jukebox')

# Not named like the modules upload and youtube: the package attribute would hide the module
upload_plugin: Optional[AudioUpload] = None
youtube_plugin: Optional[YoutubeImport] = None


def _update_library():
    """Let MPD notice new files"""
    if plugs.exists('player', 'ctrl'):
        plugs.get('player', 'ctrl').update()


@plugs.finalize
def finalize():
    global upload_plugin, youtube_plugin

    package = plugs.loaded_as(__name__)
    if cfg.setndefault('audioimport', 'upload', 'enable', value=True):
        max_file_mb = cfg.setndefault('audioimport', 'upload', 'max_file_mb', value=500)
        upload_plugin = AudioUpload(components.player.get_music_library_path, on_added=_update_library,
                                    max_file_bytes=int(max_file_mb) * 1024 * 1024)
        plugs.register(upload_plugin, name='upload', package=package)
    else:
        logger.info("Audio upload is switched off")

    if cfg.setndefault('audioimport', 'youtube', 'enable', value=True):
        def setting(name, value):
            return cfg.setndefault('audioimport', 'youtube', name, value=value)

        youtube_plugin = YoutubeImport(components.player.get_music_library_path, on_added=_update_library,
                                       ytdlp_path=setting('ytdlp_path', ''), audio_format=setting('audio_format', 'mp3'),
                                       audio_quality=setting('audio_quality', '0'), js_runtime=setting('js_runtime', ''),
                                       max_duration_minutes=setting('max_duration_minutes', 180),
                                       max_job_minutes=setting('max_job_minutes', 30))
        plugs.register(youtube_plugin, name='youtube', package=package)
    else:
        logger.info("YouTube conversion is switched off")
