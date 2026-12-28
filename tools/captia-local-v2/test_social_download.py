import os
import shutil
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import captia_social_download as social
import clipper_bridge as bridge
import clip_library as library
from captia_link import LinkCapture, source_url


class SocialDownloadTests(unittest.TestCase):
    def test_supported_and_spoofed_urls(self):
        for host in ('www.youtube.com/watch?v=x', 'www.facebook.com/reel/1',
                     'www.instagram.com/reel/1', 'vm.tiktok.com/1',
                     'x.com/user/status/1', 'vimeo.com/123'):
            self.assertTrue(social.social_url('https://' + host)[1])
        for url in ('http://youtube.com/watch?v=x', 'https://youtube.com.evil.test/1',
                    'https://evil.test/youtube.com/1', 'https://user@youtube.com/watch?v=x',
                    'https://youtube.com:444/watch?v=x', 'https://127.0.0.1/1',
                    'https://youtube.com/', 'https://youtube.com/watch?v=x#fragment'):
            with self.subTest(url=url), self.assertRaises(ValueError):
                social.social_url(url)
        with self.assertRaises(ValueError):
            source_url('https://youtube.com/watch?v=x')

    def test_safe_diagnostics_do_not_expose_urls(self):
        secret = 'https://example.test/private?token=SECRET'
        reason = social.download_reason('ERROR: HTTP Error 403: Forbidden ' + secret)
        self.assertIn('rechazó', reason)
        self.assertNotIn(secret, reason)
        self.assertIn('formato MP4', social.download_reason('Requested format is not available'))
        self.assertIn('verificación', social.download_reason('Sign in to confirm'))
        self.assertIn('limitando', social.download_reason('HTTP Error 429'))

    def test_command_is_public_video_only(self):
        args = social.command('https://www.youtube.com/watch?v=x', 'ffmpeg', Path('/tmp'), 720)
        for option in ('--ignore-config', '--no-cookies', '--no-cookies-from-browser',
                       '--no-playlist', '--max-filesize'):
            self.assertIn(option, args)
        self.assertIn('height<=720', args[args.index('-f') + 1])
        self.assertEqual(args[-2], '--')
        for option in ('--netrc', '-n', '--no-netrc', '--netrc-cmd', '--netrc-location', '--username', '--password', '--allow-unplayable-formats'):
            self.assertNotIn(option, args)
        with self.assertRaises(ValueError):
            social.command('https://youtu.be/x', 'ffmpeg', Path('/tmp'), 2160)

    @unittest.skipUnless(social.available(), 'yt-dlp no instalado')
    def test_real_cli_accepts_arguments_offline(self):
        with tempfile.TemporaryDirectory() as folder:
            args = social.command('https://youtu.be/mock', 'ffmpeg', Path(folder), 720)
            # Parse the exact options but never send a URL or download anything.
            result = subprocess.run(args[:-2] + ['--version'], capture_output=True, text=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(result.stdout.strip())

    def test_download_finalizes_only_after_probe(self):
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root)
            final = folder / 'final.mp4'
            def fake_popen(args, **kwargs):
                path = Path(args[args.index('-o') + 1].replace('%(ext)s', 'mp4'))
                path.write_bytes(b'test-data')
                class Process:
                    returncode = 0
                    def poll(self): return 0
                return Process()
            with patch.object(social.subprocess, 'Popen', side_effect=fake_popen):
                info = social.download('https://youtu.be/x', 'ffmpeg', folder, final, 720,
                                       threading.Event(), lambda p: {'duration': 2}, lambda x: None)
                self.assertEqual(info, {'duration': 2})
                self.assertEqual(final.read_bytes(), b'test-data')
                self.assertEqual(list(folder.iterdir()), [final])
                final.unlink()
                with self.assertRaises(ValueError):
                    social.download('https://youtu.be/x', 'ffmpeg', folder, final, 720,
                                    threading.Event(), lambda p: (_ for _ in ()).throw(ValueError('bad')), lambda x: None)
                self.assertFalse(final.exists())
                self.assertEqual(list(folder.iterdir()), [])

    def test_worker_registers_shared_original(self):
        with tempfile.TemporaryDirectory() as root:
            base = Path(root)
            (base / 'Videos').mkdir()
            media = {}
            updates = lambda j, **kw: j.update(kw)
            link = LinkCapture(base, 'ffmpeg', 'ffprobe', None, updates,
                               lambda kind, key: media.get(key), lambda: [],
                               lambda kind, obj: media.update({obj['id']: obj}),
                               None, None, None, lambda: 'now', threading.RLock())
            job = {'id': 'id', 'name': 'Video', 'height': 720, 'platform': 'YouTube'}
            def fake_download(url, ffmpeg, folder, final, height, stop, probe, progress):
                final.write_bytes(b'video')
                return {'duration': 12, 'width': 1280, 'height': 720}
            with patch.object(social, 'download', side_effect=fake_download):
                link.work_social(job, 'https://youtu.be/x', None)
            self.assertEqual(job['status'], 'done')
            self.assertEqual(media['id']['kind'], 'original')
            self.assertEqual(media['id']['storage'], 'clipper')
            self.assertEqual(media['id']['file'], 'Videos/id.mp4')
            self.assertNotIn('url', job)

class SecondaryStorageTests(unittest.TestCase):
    def test_select_and_resolve(self):
        with tempfile.TemporaryDirectory() as tmp:
            primary=Path(tmp)/'E'; secondary=Path(tmp)/'F'
            primary.mkdir(); secondary.mkdir()
            with patch.dict(os.environ,{'CAPTIA_CLIPPER_SECONDARY_HOME':str(secondary)}), patch.object(bridge,'BASE',primary):
                def usage(path):
                    free=100 if Path(path).is_relative_to(primary) else 1000
                    return shutil._ntuple_diskusage(2000,2000-free,free)
                with patch.object(bridge.shutil,'disk_usage',side_effect=usage):
                    self.assertEqual(bridge.choose_original_storage('auto',200),('clipper_f',secondary/'Videos'))
                    self.assertEqual(bridge.choose_original_storage('auto',50),('clipper',primary/'Videos'))
                    self.assertEqual(bridge.choose_original_storage('clipper_f',50),('clipper_f',secondary/'Videos'))
                    with self.assertRaises(ValueError): bridge.choose_original_storage('clipper',200)
                    with self.assertRaises(ValueError): bridge.choose_original_storage('auto',2000)
                    with self.assertRaises(ValueError): bridge.choose_original_storage('../other',1)
                record={'storage':'clipper_f','file':'Videos/example.mp4'}
                self.assertEqual(library.media_path(record,primary,primary),secondary/'Videos/example.mp4')
                with self.assertRaises(ValueError): bridge.original_media_path('clipper_f','../escape.mp4')

    def test_worker_registers_secondary(self):
        with tempfile.TemporaryDirectory() as tmp:
            primary=Path(tmp)/'E'; secondary=Path(tmp)/'F'
            (secondary/'Videos').mkdir(parents=True)
            media={}
            link=LinkCapture(primary,'ffmpeg','ffprobe',None,lambda j,**kw:j.update(kw),
                             lambda kind,key:media.get(key),lambda:[],
                             lambda kind,obj:media.update({obj['id']:obj}),None,None,None,
                             lambda:'now',threading.RLock())
            job={'id':'id','name':'Video','height':720,'platform':'YouTube','destination':'clipper_f'}
            def fake_download(url,ffmpeg,folder,final,height,stop,probe,progress):
                self.assertEqual(folder,secondary/'Videos')
                final.write_bytes(b'video')
                return {'duration':12}
            with patch.dict(os.environ,{'CAPTIA_CLIPPER_SECONDARY_HOME':str(secondary)}), patch.object(social,'download',side_effect=fake_download):
                link.work_social(job,'https://youtu.be/x',None)
            self.assertEqual(job['status'],'done')
            self.assertEqual(media['id']['storage'],'clipper_f')
            self.assertTrue((secondary/'Videos/id.mp4').is_file())
            self.assertFalse(primary.exists())

if __name__ == '__main__':
    unittest.main()
