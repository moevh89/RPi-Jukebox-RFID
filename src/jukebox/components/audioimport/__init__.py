# RPi-Jukebox-RFID Version 3
# Copyright (c) See file LICENSE in project root folder

"""
Bring audio into the music library

``audioimport.upload``: upload audio files from the Web App into a folder of the music library.

Switch it off with ``audioimport.upload.enable: false``. The size limit is ``audioimport.upload.max_file_mb``.
"""

import logging
from typing import Optional

import components.player
import jukebox.cfghandler
import jukebox.plugs as plugs

from .upload import AudioUpload

logger = logging.getLogger('jb.audioimport')
cfg = jukebox.cfghandler.get_handler('jukebox')

upload: Optional[AudioUpload] = None


def _update_library():
    """Let MPD notice new files"""
    if plugs.exists('player', 'ctrl'):
        plugs.get('player', 'ctrl').update()


@plugs.finalize
def finalize():
    global upload

    package = plugs.loaded_as(__name__)
    if cfg.setndefault('audioimport', 'upload', 'enable', value=True):
        max_file_mb = cfg.setndefault('audioimport', 'upload', 'max_file_mb', value=500)
        upload = AudioUpload(components.player.get_music_library_path, on_added=_update_library,
                             max_file_bytes=int(max_file_mb) * 1024 * 1024)
        plugs.register(upload, name='upload', package=package)
    else:
        logger.info("Audio upload is switched off")
