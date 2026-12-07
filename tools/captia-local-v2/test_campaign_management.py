import tempfile
import unittest
from captia_publisher import Publisher, stamp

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

if __name__=='__main__': unittest.main()
