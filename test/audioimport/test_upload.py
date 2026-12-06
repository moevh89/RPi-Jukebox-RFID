""" Tests for the upload of audio files into the music library
"""
import base64
import io
import os
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import MagicMock, patch

# zmq is hard to install for CI (see issue #2050): mock the publisher
sys.modules['jukebox.publishing'] = MagicMock()

import jukebox.plugs as plugs  # noqa: E402

# Do not try to register the plugin package on import
plugs.finalize = lambda f: f
plugs.atexit = lambda f: f

from components.audioimport.library import UploadError, clean_filename, clean_folder, unique_path  # noqa: E402
from components.audioimport.upload import AudioUpload, MAX_PARALLEL_UPLOADS, STALE_AFTER_SECONDS  # noqa: E402


def wav_bytes(seconds=0.1):
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(b'\x00\x00' * int(8000 * seconds))
    return buf.getvalue()


def b64(raw):
    return base64.b64encode(raw).decode()


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.root = Path(self.dir.name) / 'audiofolders'
        self.root.mkdir()
        self.now = 1000.0
        self.added = MagicMock()
        self.upload = AudioUpload(lambda: str(self.root), on_added=self.added, clock=lambda: self.now)

    def send(self, folder, name, data, piece=40):
        """Upload ``data`` in pieces of ``piece`` bytes. Returns the result of finish"""
        upload_id = self.upload.begin(folder, name, len(data))['upload_id']
        for index, start in enumerate(range(0, len(data), piece)):
            self.upload.chunk(upload_id, index, b64(data[start:start + piece]))
        return self.upload.finish(upload_id)

    def tmp_files(self):
        tmp = self.root.parent / 'upload_tmp'
        return list(tmp.iterdir()) if tmp.exists() else []


class TestNames(unittest.TestCase):
    def test_filename_ok(self):
        self.assertEqual(clean_filename('01 Song.MP3'), '01 Song.MP3')
        self.assertEqual(clean_filename('Äpfel & Birnen.flac'), 'Äpfel & Birnen.flac')

    def test_filename_reduced_to_base_name(self):
        self.assertEqual(clean_filename('../../etc/x.mp3'), 'x.mp3')
        self.assertEqual(clean_filename('C:\\music\\x.mp3'), 'x.mp3')

    def test_filename_rejected(self):
        for name in ('', '.mp3', '.hidden.mp3', 'virus.exe', 'noext', 'a.mp3.sh', 'x' * 300 + '.mp3', '..', None):
            with self.assertRaises(UploadError, msg=name):
                clean_filename(name)

    def test_folder_ok(self):
        self.assertEqual(clean_folder('Kinder').as_posix(), 'Kinder')
        self.assertEqual(clean_folder('Kinder/Lieder').as_posix(), 'Kinder/Lieder')
        self.assertEqual(clean_folder(' Hörspiel Folge 1 ').as_posix(), 'Hörspiel Folge 1')
        self.assertEqual(clean_folder('a/./b').as_posix(), 'a/b')  # harmless: simplified

    def test_folder_rejected(self):
        for folder in ('', '   ', '..', '../x', 'a/../../b', '/etc', '.hidden', 'a/.hidden', 'a/b/c/d', None):
            with self.assertRaises(UploadError, msg=folder):
                clean_folder(folder)

    def test_unique_path(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            self.assertEqual(unique_path(d, 'a.mp3'), d / 'a.mp3')
            (d / 'a.mp3').touch()
            self.assertEqual(unique_path(d, 'a.mp3'), d / 'a (1).mp3')
            (d / 'a (1).mp3').touch()
            self.assertEqual(unique_path(d, 'a.mp3'), d / 'a (2).mp3')


class TestUpload(Base):
    def test_upload_into_new_folder(self):
        data = wav_bytes()
        result = self.send('Neu/Ordner', 'song.wav', data)
        self.assertEqual(result, {'folder': 'Neu/Ordner', 'filename': 'song.wav'})
        self.assertEqual((self.root / 'Neu' / 'Ordner' / 'song.wav').read_bytes(), data)
        self.assertEqual(self.tmp_files(), [])
        self.added.assert_called_once()

    def test_upload_into_existing_folder_keeps_other_files(self):
        (self.root / 'Alt').mkdir()
        (self.root / 'Alt' / 'old.mp3').write_bytes(b'old')
        self.send('Alt', 'new.wav', wav_bytes())
        self.assertEqual((self.root / 'Alt' / 'old.mp3').read_bytes(), b'old')
        self.assertTrue((self.root / 'Alt' / 'new.wav').exists())

    def test_never_overwrites(self):
        first, second = wav_bytes(0.1), wav_bytes(0.2)
        self.send('A', 'song.wav', first)
        result = self.send('A', 'song.wav', second)
        self.assertEqual(result['filename'], 'song (1).wav')
        self.assertEqual((self.root / 'A' / 'song.wav').read_bytes(), first)
        self.assertEqual((self.root / 'A' / 'song (1).wav').read_bytes(), second)

    def test_begin_returns_chunk_size(self):
        info = self.upload.begin('A', 'song.wav', 100)
        self.assertGreater(info['chunk_size'], 0)
        self.assertTrue(info['upload_id'])

    def test_path_traversal_is_refused_and_writes_nothing(self):
        with self.assertRaises(UploadError):
            self.upload.begin('../evil', 'song.wav', 10)
        with self.assertRaises(UploadError):
            self.upload.begin('/tmp', 'song.wav', 10)
        self.assertEqual(self.tmp_files(), [])
        self.assertEqual(os.listdir(self.root), [])

    def test_symlink_out_of_library_is_refused(self):
        outside = Path(self.dir.name) / 'outside'
        outside.mkdir()
        (self.root / 'link').symlink_to(outside)
        with self.assertRaises(UploadError):
            self.upload.begin('link', 'song.wav', 10)
        with self.assertRaises(UploadError):
            self.upload.begin('link/sub', 'song.wav', 10)

    def test_wrong_extension_refused(self):
        with self.assertRaises(UploadError):
            self.upload.begin('A', 'script.sh', 10)

    def test_empty_and_too_large_refused(self):
        with self.assertRaises(UploadError):
            self.upload.begin('A', 'song.wav', 0)
        small = AudioUpload(lambda: str(self.root), max_file_bytes=1000)
        with self.assertRaises(UploadError):
            small.begin('A', 'song.wav', 1001)

    def test_not_enough_disk_space_refused(self):
        usage = MagicMock(free=50 * 1024 * 1024)
        with patch('components.audioimport.library.shutil.disk_usage', return_value=usage):
            with self.assertRaises(UploadError) as ctx:
                self.upload.begin('A', 'song.wav', 1000)
        self.assertIn('free space', str(ctx.exception))

    def test_invalid_audio_is_rejected_and_removed(self):
        with self.assertRaises(UploadError) as ctx:
            self.send('A', 'fake.mp3', b'this is not audio at all' * 10)
        self.assertIn('not a readable audio file', str(ctx.exception))
        self.assertFalse((self.root / 'A').exists())
        self.assertEqual(self.tmp_files(), [])
        self.added.assert_not_called()

    def test_pieces_must_come_in_order(self):
        upload_id = self.upload.begin('A', 'song.wav', 100)['upload_id']
        with self.assertRaises(UploadError):
            self.upload.chunk(upload_id, 1, b64(b'x' * 10))

    def test_more_data_than_announced_aborts(self):
        upload_id = self.upload.begin('A', 'song.wav', 10)['upload_id']
        with self.assertRaises(UploadError):
            self.upload.chunk(upload_id, 0, b64(b'x' * 11))
        self.assertEqual(self.tmp_files(), [])
        with self.assertRaises(UploadError):
            self.upload.chunk(upload_id, 0, b64(b'x'))

    def test_incomplete_upload_cannot_finish(self):
        upload_id = self.upload.begin('A', 'song.wav', 100)['upload_id']
        self.upload.chunk(upload_id, 0, b64(b'x' * 10))
        with self.assertRaises(UploadError):
            self.upload.finish(upload_id)
        self.assertEqual(self.tmp_files(), [])

    def test_bad_base64_and_oversized_piece(self):
        upload_id = self.upload.begin('A', 'song.wav', 10 * 1024 * 1024)['upload_id']
        with self.assertRaises(UploadError):
            self.upload.chunk(upload_id, 0, '***not base64***')
        with self.assertRaises(UploadError):
            self.upload.chunk(upload_id, 0, b64(b'x' * (1024 * 1024 + 1)))

    def test_unknown_upload_id(self):
        for call in (lambda: self.upload.chunk('nope', 0, b64(b'x')), lambda: self.upload.finish('nope')):
            with self.assertRaises(UploadError):
                call()
        self.upload.abort('nope')  # harmless

    def test_abort_removes_temporary_file(self):
        upload_id = self.upload.begin('A', 'song.wav', 100)['upload_id']
        self.upload.chunk(upload_id, 0, b64(b'x' * 10))
        self.assertEqual(len(self.tmp_files()), 1)
        self.upload.abort(upload_id)
        self.assertEqual(self.tmp_files(), [])
        with self.assertRaises(UploadError):
            self.upload.chunk(upload_id, 1, b64(b'x'))

    def test_parallel_limit(self):
        for _ in range(MAX_PARALLEL_UPLOADS):
            self.upload.begin('A', 'song.wav', 100)
        with self.assertRaises(UploadError):
            self.upload.begin('A', 'song.wav', 100)

    def test_stale_uploads_are_cleaned_up(self):
        for _ in range(MAX_PARALLEL_UPLOADS):
            self.upload.begin('A', 'song.wav', 100)
        self.now += STALE_AFTER_SECONDS + 1
        self.upload.begin('A', 'song.wav', 100)
        self.assertEqual(len(self.tmp_files()), 1)

    def test_failing_library_update_does_not_fail_the_upload(self):
        self.added.side_effect = RuntimeError('mpd down')
        result = self.send('A', 'song.wav', wav_bytes())
        self.assertEqual(result['filename'], 'song.wav')

    def test_library_path_unknown_or_missing(self):
        with self.assertRaises(UploadError):
            AudioUpload(lambda: None).begin('A', 'song.wav', 10)
        with self.assertRaises(UploadError):
            AudioUpload(lambda: '/nonexistent/library').begin('A', 'song.wav', 10)

    def test_tmp_path_can_be_configured(self):
        tmp = Path(self.dir.name) / 'mytmp'
        upload = AudioUpload(lambda: str(self.root), tmp_path=str(tmp))
        upload.begin('A', 'song.wav', 10)
        self.assertEqual(len(list(tmp.iterdir())), 1)


class TestListFolders(Base):
    def test_lists_folders_and_skips_hidden_and_deep(self):
        for p in ('B', 'a', 'a/sub', 'a/sub/deep', 'a/sub/deep/deeper', '.hidden', 'a/.cache'):
            (self.root / p).mkdir(parents=True)
        (self.root / 'file.mp3').touch()
        self.assertEqual(self.upload.list_folders(), ['a', 'a/sub', 'a/sub/deep', 'B'])

    def test_empty_library(self):
        self.assertEqual(self.upload.list_folders(), [])


class TestRpcTags(Base):
    def test_rpc_methods_are_tagged_as_plugin_callable(self):
        for name in ('list_folders', 'begin', 'chunk', 'finish', 'abort'):
            self.assertTrue(getattr(getattr(self.upload, name), 'plugs_callable', False), name)


if __name__ == '__main__':
    unittest.main()
