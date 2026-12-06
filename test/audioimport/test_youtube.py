""" Tests for the YouTube conversion (yt-dlp replaced by a script that behaves like it)
"""
import json
import os
import stat
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

# zmq is hard to install for CI (see issue #2050): mock the publisher
sys.modules['jukebox.publishing'] = MagicMock()

import jukebox.plugs as plugs  # noqa: E402

# Do not try to register the plugin package on import
plugs.finalize = lambda f: f
plugs.atexit = lambda f: f

from components.audioimport import youtube as yt  # noqa: E402
from components.audioimport.library import UploadError  # noqa: E402
from components.audioimport.youtube import YoutubeError, YoutubeImport, check_url, find_ytdlp  # noqa: E402

# The fake yt-dlp. The video id of the link chooses what it does: ok, fail, nofile, bad, hidden, slow
FAKE = textwrap.dedent('''\
    #!{python}
    import json, os, struct, sys, time, wave
    args = sys.argv[1:]
    if os.environ.get('FAKE_YTDLP_ARGS'):
        json.dump(args, open(os.environ['FAKE_YTDLP_ARGS'], 'w'))
    if '--version' in args:
        print('2026.01.01')
        sys.exit(0)
    mode = args[-1].split('v=')[-1]
    template = args[args.index('-o') + 1]
    fmt = args[args.index('--audio-format') + 1]
    folder = os.path.dirname(template)
    title = 'Test Title'
    def out(line):
        print(line, flush=True)
    def write_wav(path):
        with wave.open(path, 'wb') as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000)
            w.writeframes(b'\\x00\\x00' * 800)
    out('[youtube] Extracting URL')
    if mode == 'fail':
        out('ERROR: [youtube] abc: Video unavailable')
        sys.exit(1)
    out(f'[download] Destination: {{folder}}/{{title}}.webm')
    out('[download]  42.0% of 4.46MiB at 1.95MiB/s ETA 00:01')
    if mode == 'slow':
        time.sleep(60)
    out('[download] 100% of 4.46MiB in 00:00:02')
    if mode == 'nofile':
        sys.exit(0)
    out(f'[ExtractAudio] Destination: {{folder}}/{{title}}.{{fmt}}')
    if mode == 'bad':
        open(f'{{folder}}/{{title}}.{{fmt}}', 'wb').write(b'not audio' * 100)
    elif mode == 'hidden':
        write_wav(f'{{folder}}/.hidden.{{fmt}}')
    else:
        write_wav(f'{{folder}}/{{title}}.{{fmt}}')
''')

OK = 'https://www.youtube.com/watch?v=ok'


def url(mode):
    return f'https://www.youtube.com/watch?v={mode}'


class TestCheckUrl(unittest.TestCase):
    def test_accepted(self):
        for link in ('https://www.youtube.com/watch?v=vC-R_olORhU', 'https://youtu.be/vC-R_olORhU?t=3',
                     'https://music.youtube.com/watch?v=abc', 'https://m.youtube.com/watch?v=abc',
                     'https://YouTube.com/watch?v=abc', '  https://youtu.be/abc  '):
            self.assertEqual(check_url(link), link.strip())

    def test_rejected(self):
        for link in ('', None, 'youtube.com/watch?v=abc', 'http://www.youtube.com/watch?v=abc',
                     'https://evil.com/watch?v=abc', 'https://www.youtube.com.evil.com/watch?v=abc',
                     'https://evil.com/?u=https://www.youtube.com/', 'https://user:pw@www.youtube.com/watch?v=a',
                     'https://user@www.youtube.com/watch?v=a', '--exec=rm', 'file:///etc/passwd',
                     'ftp://www.youtube.com/x', 'https://www.youtube.com/watch?v=a\nb',
                     'https://www.youtube.com/' + 'a' * 400):
            with self.assertRaises(YoutubeError, msg=link):
                check_url(link)


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        base = Path(self.dir.name)
        self.root = base / 'audiofolders'
        self.root.mkdir()
        self.fake = base / 'fake-yt-dlp'
        self.fake.write_text(FAKE.format(python=sys.executable))
        self.fake.chmod(self.fake.stat().st_mode | stat.S_IXUSR)
        self.args_file = base / 'args.json'
        os.environ['FAKE_YTDLP_ARGS'] = str(self.args_file)
        self.addCleanup(os.environ.pop, 'FAKE_YTDLP_ARGS', None)
        which = patch.object(yt.shutil, 'which', side_effect=lambda name: '/usr/bin/ffmpeg' if name == 'ffmpeg' else None)
        which.start()
        self.addCleanup(which.stop)
        self.added = MagicMock()
        self.yt = self.make()

    def make(self, **kwargs):
        options = dict(ytdlp_path=str(self.fake), audio_format='wav', on_added=self.added)
        options.update(kwargs)
        return YoutubeImport(lambda: str(self.root), **options)

    def tmp_entries(self):
        tmp = self.root.parent / 'upload_tmp'
        return list(tmp.iterdir()) if tmp.exists() else []

    def wait_for_state(self, states, seconds=15):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            status = self.yt.status()
            if status['state'] in states:
                return status
            time.sleep(0.02)
        self.fail(f"Still '{self.yt.status()['state']}' after {seconds} s")

    def convert(self, link=OK, folder='Neu'):
        self.yt.start(link, folder)
        return self.wait_for_state(('done', 'error', 'cancelled'))


class TestConversion(Base):
    def test_success_adds_file_and_cleans_up(self):
        status = self.convert()
        self.assertEqual((status['state'], status['error']), ('done', ''))
        self.assertEqual((status['title'], status['filename'], status['folder']), ('Test Title', 'Test Title.wav', 'Neu'))
        self.assertEqual(status['percent'], 100.0)
        self.assertTrue((self.root / 'Neu' / 'Test Title.wav').is_file())
        self.assertEqual(self.tmp_entries(), [])
        self.added.assert_called_once()

    def test_command_line(self):
        self.convert(OK)
        args = json.loads(self.args_file.read_text())
        for flag in ('--ignore-config', '--no-playlist', '-x', '--embed-metadata'):
            self.assertIn(flag, args)
        self.assertEqual(args[args.index('--playlist-items') + 1], '1')
        self.assertEqual(args[args.index('--audio-format') + 1], 'wav')
        self.assertEqual(args[-2:], ['--', OK])  # the link comes last and cannot be taken for an option
        self.assertEqual('!is_live & duration<=10800', args[args.index('--match-filter') + 1])  # no live streams
        self.assertNotIn('--js-runtimes', args)
        self.assertTrue(args[args.index('-o') + 1].startswith(str(self.root.parent / 'upload_tmp')))

    def test_js_runtime_and_extra_args_are_passed(self):
        self.yt = self.make(js_runtime='node', extra_args=['--no-mtime'], max_duration_minutes=10)
        self.convert()
        args = json.loads(self.args_file.read_text())
        self.assertEqual(args[args.index('--js-runtimes') + 1], 'node')
        self.assertIn('--no-mtime', args)
        self.assertIn('duration<=600', args[args.index('--match-filter') + 1])

    def test_same_title_twice_never_overwrites(self):
        self.convert()
        status = self.convert()
        self.assertEqual(status['filename'], 'Test Title (1).wav')
        self.assertEqual(sorted(p.name for p in (self.root / 'Neu').iterdir()), ['Test Title (1).wav', 'Test Title.wav'])

    def test_progress_is_reported_while_running(self):
        self.yt.start(url('slow'), 'Neu')
        end = time.monotonic() + 15
        status = self.yt.status()
        while status['percent'] < 42 and time.monotonic() < end:
            time.sleep(0.02)
            status = self.yt.status()
        self.assertEqual((status['state'], status['percent'], status['title']), ('downloading', 42.0, 'Test Title'))
        self.yt.cancel(status['id'])
        self.wait_for_state(('cancelled',))

    def test_failure_reports_the_error_of_yt_dlp(self):
        status = self.convert(url('fail'))
        self.assertEqual(status['state'], 'error')
        self.assertIn('Video unavailable', status['error'])
        self.assertFalse((self.root / 'Neu').exists())
        self.assertEqual(self.tmp_entries(), [])
        self.added.assert_not_called()

    def test_nothing_downloaded_is_an_error(self):
        status = self.convert(url('nofile'))
        self.assertEqual(status['state'], 'error')
        self.assertIn('Nothing was downloaded', status['error'])

    def test_unreadable_result_is_refused_and_not_added(self):
        status = self.convert(url('bad'))
        self.assertEqual(status['state'], 'error')
        self.assertIn('not a readable audio file', status['error'])
        self.assertFalse((self.root / 'Neu').exists())
        self.assertEqual(self.tmp_entries(), [])

    def test_leading_dots_of_the_title_are_removed(self):
        # A hidden file would not show up in the library
        status = self.convert(url('hidden'))
        self.assertEqual((status['state'], status['filename']), ('done', 'hidden.wav'))
        self.assertEqual([p.name for p in (self.root / 'Neu').iterdir()], ['hidden.wav'])

    def test_cancelled_before_the_process_starts_never_starts_it(self):
        job = {'id': 'j1', 'state': 'downloading', 'percent': 0.0, 'title': '', 'filename': '', 'error': '', 'url': OK,
               'folder': 'Neu', 'cancelled': True, 'log': []}
        tmp = Path(self.dir.name) / 'tmp_j1'
        tmp.mkdir()
        self.yt._run(job, ['/nonexistent/would-fail-if-started'], tmp, Path('Neu'))
        self.assertEqual((job['state'], job['error']), ('cancelled', ''))

    def test_failing_library_update_does_not_fail_the_job(self):
        self.added.side_effect = RuntimeError('mpd down')
        self.assertEqual(self.convert()['state'], 'done')

    def test_cancel_stops_the_process_and_adds_nothing(self):
        job = self.yt.start(url('slow'), 'Neu')
        self.assertEqual(self.yt.cancel(job['id'])['id'], job['id'])
        status = self.wait_for_state(('cancelled', 'error', 'done'))
        self.assertEqual(status['state'], 'cancelled')
        self.assertFalse((self.root / 'Neu').exists())
        self.assertEqual(self.tmp_entries(), [])
        self.added.assert_not_called()

    def test_too_long_conversion_is_stopped(self):
        self.yt._max_job_seconds = 1
        status = self.convert(url('slow'))
        self.assertEqual(status['state'], 'error')
        self.assertIn('too long', status['error'])
        self.assertEqual(self.tmp_entries(), [])

    def test_only_one_conversion_at_a_time(self):
        job = self.yt.start(url('slow'), 'Neu')
        with self.assertRaises(YoutubeError) as ctx:
            self.yt.start(OK, 'Neu')
        self.assertIn('still running', str(ctx.exception))
        self.yt.cancel(job['id'])
        self.wait_for_state(('cancelled',))
        self.assertEqual(self.convert()['state'], 'done')  # free again


class TestRefusals(Base):
    def test_invalid_link_starts_nothing(self):
        with self.assertRaises(YoutubeError):
            self.yt.start('https://evil.com/x', 'Neu')
        self.assertEqual(self.yt.status()['state'], 'idle')
        self.assertFalse(self.args_file.exists())

    def test_invalid_folder_starts_nothing(self):
        for folder in ('../evil', '/etc', '', '.hidden'):
            with self.assertRaises(UploadError, msg=folder):
                self.yt.start(OK, folder)
        self.assertFalse(self.args_file.exists())

    def test_symlink_out_of_library_is_refused(self):
        outside = Path(self.dir.name) / 'outside'
        outside.mkdir()
        (self.root / 'link').symlink_to(outside)
        with self.assertRaises(YoutubeError):
            self.yt.start(OK, 'link/sub')

    def test_no_yt_dlp(self):
        with patch.object(yt, 'find_ytdlp', return_value=None):
            with self.assertRaises(YoutubeError) as ctx:
                self.yt.start(OK, 'Neu')
        self.assertIn('yt-dlp is not installed', str(ctx.exception))

    def test_no_ffmpeg(self):
        with patch.object(yt.shutil, 'which', return_value=None):
            with self.assertRaises(YoutubeError) as ctx:
                self.yt.start(OK, 'Neu')
        self.assertIn('ffmpeg', str(ctx.exception))

    def test_not_enough_free_space(self):
        with patch('components.audioimport.library.shutil.disk_usage', return_value=MagicMock(free=10)):
            with self.assertRaises(YoutubeError) as ctx:
                self.yt.start(OK, 'Neu')
        self.assertIn('free space', str(ctx.exception))

    def test_library_unknown(self):
        yt_no_library = YoutubeImport(lambda: None, ytdlp_path=str(self.fake))
        with self.assertRaises(YoutubeError):
            yt_no_library.start(OK, 'Neu')


class TestStatus(Base):
    def test_idle_without_conversion(self):
        self.assertEqual(self.yt.status()['state'], 'idle')

    def test_latest_or_chosen_conversion(self):
        first = self.yt.start(OK, 'A')
        self.wait_for_state(('done',))
        second = self.yt.start(OK, 'B')
        self.wait_for_state(('done',))
        self.assertEqual(self.yt.status()['id'], second['id'])
        self.assertEqual(self.yt.status(first['id'])['folder'], 'A')

    def test_unknown_conversion(self):
        with self.assertRaises(YoutubeError):
            self.yt.status('nope')
        with self.assertRaises(YoutubeError):
            self.yt.cancel('nope')

    def test_status_hides_internals(self):
        status = self.convert()
        self.assertEqual(sorted(status), ['error', 'filename', 'folder', 'id', 'percent', 'state', 'title', 'url'])

    def test_old_conversions_are_forgotten(self):
        for _ in range(yt.KEEP_JOBS + 3):
            self.convert()
        self.assertLessEqual(len(self.yt._jobs), yt.KEEP_JOBS)


class TestInfo(Base):
    def test_available(self):
        self.assertEqual(self.yt.info(), {'available': True, 'ytdlp': '2026.01.01', 'ffmpeg': True, 'format': 'wav',
                                          'max_duration_minutes': 180})

    def test_without_ffmpeg(self):
        with patch.object(yt.shutil, 'which', return_value=None):
            info = self.make().info()
        self.assertEqual((info['available'], info['ffmpeg']), (False, False))

    def test_without_yt_dlp(self):
        with patch.object(yt, 'find_ytdlp', return_value=None):
            info = self.make().info()
        self.assertEqual((info['available'], info['ytdlp']), (False, None))

    def test_yt_dlp_that_does_not_run(self):
        broken = Path(self.dir.name) / 'broken'
        broken.write_text('#!/nonexistent/interpreter\n')
        broken.chmod(0o755)
        info = self.make(ytdlp_path=str(broken)).info()
        self.assertEqual((info['available'], info['ytdlp']), (False, None))

    def test_result_is_cached_for_a_minute(self):
        now = [100.0]
        converter = self.make(clock=lambda: now[0])
        with patch.object(yt.subprocess, 'run', wraps=yt.subprocess.run) as run:
            converter.info()
            converter.info()
            self.assertEqual(run.call_count, 1)
            now[0] += 61
            converter.info()
            self.assertEqual(run.call_count, 2)


class TestFindYtdlp(unittest.TestCase):
    def test_configured_path(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'yt-dlp'
            path.write_text('x')
            path.chmod(0o755)
            self.assertEqual(find_ytdlp(str(path)), str(path))
            path.chmod(0o644)  # not executable
            with patch.object(yt.shutil, 'which', return_value=None), \
                    patch.object(yt, 'default_candidates', return_value=[]):
                self.assertIsNone(find_ytdlp(str(path)))

    def test_falls_back_to_path_and_known_places(self):
        with tempfile.TemporaryDirectory() as d:
            known = Path(d) / 'yt-dlp_linux_armv7l'
            known.write_text('x')
            known.chmod(0o755)
            with patch.object(yt.shutil, 'which', return_value=None), \
                    patch.object(yt, 'default_candidates', return_value=[str(Path(d) / 'yt-dlp'), str(known)]):
                self.assertEqual(find_ytdlp(''), str(known))
            with patch.object(yt.shutil, 'which', return_value=str(known)), \
                    patch.object(yt, 'default_candidates', return_value=[]):
                self.assertEqual(find_ytdlp(''), str(known))

    def test_nothing_found(self):
        with patch.object(yt.shutil, 'which', return_value=None), patch.object(yt, 'default_candidates', return_value=[]):
            self.assertIsNone(find_ytdlp(''))

    def test_default_places_are_in_shared_tools(self):
        for candidate in yt.default_candidates():
            self.assertIn(os.path.join('shared', 'tools', 'yt-dlp'), candidate)


class TestRpcTags(Base):
    def test_rpc_methods_are_tagged_as_plugin_callable(self):
        for name in ('info', 'start', 'status', 'cancel'):
            self.assertTrue(getattr(getattr(self.yt, name), 'plugs_callable', False), name)


if __name__ == '__main__':
    unittest.main()
