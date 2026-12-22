import shutil
import subprocess
import tempfile
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace

from studio_music import CATEGORIES, FORMATS, Music, metadata


def rights():
    return dict(category='emocional',mood='Calma',basis='original',title='Señal de prueba',
                author='Generador de pruebas',source='FFmpeg lavfi sine',license='Señal original sin muestras',
                attribution='Generada por el ensayo',commercial=True,monetization=True,confirmed=True)


class MusicTests(unittest.TestCase):
    def test_permissions(self):
        for key in rights():
            incomplete=rights()
            del incomplete[key]
            with self.assertRaises(ValueError):
                metadata(incomplete)
        for key in ('commercial','monetization','confirmed'):
            with self.assertRaises(ValueError):
                metadata(dict(rights(),**{key:False}))

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg local requerido')
    def test_index_and_formats(self):
        with tempfile.TemporaryDirectory() as tmp:
            state={'studio_assets':[]}
            def add(key,item):
                state[key].append(item)
                return item
            studio=SimpleNamespace(root=Path(tmp),state=state,add=add,uid=lambda:uuid.uuid4().hex,
                now=lambda:0,ffmpeg=shutil.which('ffmpeg'),ffprobe=shutil.which('ffprobe'),
                lookup=lambda key,i:next(a for a in state[key] if a['id']==i),
                update=lambda item,**changes:item.update(changes))
            music=Music(studio)
            for ext in FORMATS:
                src=Path(tmp)/('tone'+ext)
                subprocess.check_call([studio.ffmpeg,'-v','error','-f','lavfi','-i','sine=d=1',str(src)])
                for category in CATEGORIES:
                    shutil.copyfile(src,music.inbox/category/src.name)
            index=music.action('music-index',{})['pending']
            self.assertEqual(len(index),30)
            self.assertEqual(state['studio_assets'],[])
            for entry in index:
                if entry['category']!='emocional': continue
                a=music.action('music-admit',dict(key=entry['key'],music=rights()))
                self.assertTrue((music.library/a['file']).is_file())
                self.assertAlmostEqual(a['duration'],1,delta=.12)
                self.assertTrue((music.inbox/'emocional'/entry['name']).is_file())
                music.action('music-edit',dict(id=a['id'],favorite=True,archived=True))
                self.assertTrue(a['favorite'] and a['archived'])
            self.assertEqual(len(Music(studio).pending()),25)
            self.assertEqual(len(state['studio_assets']),5)


if __name__=='__main__':
    unittest.main()
