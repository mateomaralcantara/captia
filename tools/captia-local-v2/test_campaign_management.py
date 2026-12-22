import tempfile
import unittest
from captia_publisher import Publisher, date, stamp

class CampaignManagementTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.p=Publisher(self.tmp.name)
        with self.p.conn() as c:
            c.execute("INSERT INTO accounts(id,platform,remote_id,name,secret) VALUES('a','facebook','page','Page',?)",(b'credential',))
    def seed(self,status='draft',task='draft',remote=None):
        with self.p.conn() as c:
            c.execute("INSERT INTO campaigns(id,name,config,status,created) VALUES('c','Name','{}',?,?)",(status,stamp()))
            c.execute("INSERT INTO tasks(id,campaign,account,media,fingerprint,title,description,tags,status,remote_id) VALUES('t','c','a','m','hash','title','','[]',?,?)",(task,remote))
    def act(self,op,revision=0,confirmed=True):
        return self.p.action('campaign_'+op,dict(id='c',revision=revision,confirmed=confirmed))
    def test_delete_draft(self):
        self.seed()
        with self.assertRaises(ValueError): self.act('delete',confirmed=False)
        with self.assertRaises(ValueError): self.act('delete',revision=2)
        self.assertTrue(self.act('delete')['deleted'])
        state=self.p.state()
        self.assertEqual(state['campaigns'],[])
        self.assertEqual(state['tasks'],[])
        self.assertTrue(state['accounts'][0]['credentials_stored'])
    def test_archive_preserves_remote_history(self):
        self.seed('approved','uploaded','remote')
        with self.p.conn() as c:
            c.execute("INSERT INTO tasks(id,campaign,account,media,fingerprint,title,description,tags,status) VALUES('t2','c','a','m2','hash2','title','','[]','scheduled')")
        self.assertEqual(self.act('archive')['cancelled_pending'],1)
        state=self.p.state()
        self.assertEqual(state['campaigns'][0]['status'],'archived')
        self.assertEqual({x['status'] for x in state['tasks']},{'uploaded','cancelled'})
        with self.assertRaises(ValueError): self.act('delete',revision=1)
        self.assertFalse(self.p.tick())
    def test_block_active_and_uncertain(self):
        self.seed('approved','uploading')
        for op in ('cancel','archive','delete'):
            with self.assertRaises(ValueError): self.act(op)
        with self.p.conn() as c: c.execute("UPDATE tasks SET status='review' WHERE id='t'")
        self.act('archive')
        with self.assertRaises(ValueError): self.act('delete',revision=1)
    def test_cancel_queued_and_no_resume(self):
        self.seed('queued','draft')
        self.act('cancel')
        self.assertFalse(self.p.tick())
        with self.assertRaises(ValueError): self.p.action('resume',{'id':'c'})
        self.assertTrue(self.act('delete',revision=1)['deleted'])

    def test_intensive_reschedules_paused_campaign_without_reopening_history(self):
        self.seed('paused','uploaded','remote')
        with self.p.conn() as c:
            c.execute("""UPDATE campaigns SET config='{"facebook_public":true}' WHERE id='c'""")
            c.executemany("""INSERT INTO tasks(id,campaign,account,media,fingerprint,title,description,tags,status,due)
                VALUES(?,'c','a',?,?,'title','','[]',?,?)""",[
                ('first','m1','hash1','scheduled','2025-01-01T00:00:00+00:00'),
                ('second','m2','hash2','scheduled','2025-01-02T00:00:00+00:00'),
                ('uncertain','m3','hash3','review','2025-01-03T00:00:00+00:00'),
            ])
        before={t['id']:t for t in self.p.state()['tasks']}
        result=self.p.action('intensive',dict(id='c',revision=0,start=stamp()))
        self.assertEqual(result['rescheduled'],2)
        state=self.p.state()
        tasks={t['id']:t for t in state['tasks']}
        self.assertEqual(tasks.keys(),before.keys())
        self.assertEqual(tasks['t'],before['t'])
        self.assertEqual(tasks['uncertain'],before['uncertain'])
        self.assertEqual(state['campaigns'][0]['status'],'paused')
        self.assertEqual((date(tasks['second']['due'])-date(tasks['first']['due'])).total_seconds(),60)
        self.assertFalse(self.p.intensive_tick())

if __name__=='__main__': unittest.main()
