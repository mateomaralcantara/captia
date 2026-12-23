import tempfile
from pathlib import Path
import unittest
from update_runtime import install


class Rollback(unittest.TestCase):
    def test_failed_health(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, target, backup = [Path(tmp)/n for n in ('source','target','backup')]
            for p in (source,target,backup):
                p.mkdir()
            (target/'server.py').write_bytes(b'old')
            (target/'state.json').write_bytes(b'keep')
            for n in ('server.py','new.py'):
                (source/n).write_bytes(b'new')

            def fail():
                self.assertEqual((target/'server.py').read_bytes(), b'new')
                raise RuntimeError('probe failed')

            with self.assertRaisesRegex(RuntimeError,'probe failed'):
                install([Path('server.py'),Path('new.py')],source,target,backup,fail,lambda revert: revert())
            self.assertEqual((target/'server.py').read_bytes(),b'old')
            self.assertEqual((target/'state.json').read_bytes(),b'keep')
            self.assertFalse((target/'new.py').exists())
            self.assertEqual((backup/'previous/server.py').read_bytes(),b'old')


if __name__=='__main__':
    unittest.main()
