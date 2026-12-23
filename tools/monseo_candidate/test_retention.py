import datetime as dt
import unittest
import test_monseo as fixture
from retention import rotate

class Policy(unittest.TestCase):
    def test_cycle(self):
        f = fixture.TestEngine()
        f.setUp()
        self.addCleanup(f.doCleanups)
        f.plan()
        f.e.once()
        policy = dict(active_days=7, archive_days=30)
        now = dt.datetime.now(dt.timezone.utc)
        def run(days):
            with f.e.db() as c:
                return rotate(c, policy, now+dt.timedelta(days=days))
        self.assertEqual(run(1),(0,0))
        self.assertEqual(run(8),(1,0))
        self.assertEqual(run(9),(0,0))
        with f.e.db() as c:
            self.assertTrue(c.execute("SELECT body FROM memory_archive").fetchone()[0])
        self.assertEqual(run(39),(0,1))
        self.assertTrue(f.tasks())
        policy["archive_days"]=0
        with self.assertRaises(ValueError): run(40)
