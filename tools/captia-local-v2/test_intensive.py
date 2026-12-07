import unittest, tempfile, json, threading
from datetime import timedelta
from captia_publisher import Publisher, now, stamp, date

class IntensiveTests(unittest.TestCase):
    def test_existing_draft_and_parallel_round(self):
        with tempfile.TemporaryDirectory() as root:
            p=Publisher(root)
            with p.conn() as c:
                for a in range(5):
                    c.execute("INSERT INTO accounts(id,platform,remote_id,name,secret) VALUES(?,?,?,?,?)",(str(a),'facebook',str(a),str(a),b'mock'))
                cfg=dict(start=stamp(now()),frequency=1,facebook_public=True)
                c.execute("INSERT INTO campaigns(id,name,config,status,created) VALUES(?,?,?,?,?)",('c','existing',json.dumps(cfg),'draft',stamp()))
                for m in range(7):
                    for a in range(5):
                        c.execute("INSERT INTO tasks(id,campaign,account,media,fingerprint,title,description,tags,status) VALUES(?,?,?,?,?,?,?,?,?)",(f'{a}-{m}','c',str(a),str(m),str(m),'original','original','[]','draft'))
            p.action('intensive',dict(id='c',revision=0,start=stamp(now())))
            self.assertEqual(p.approve(dict(id='c',confirmed=True)),dict(scheduled=35,duplicates=0))
            with p.conn() as c:
                rows=c.execute("SELECT * FROM tasks WHERE account='0' ORDER BY due").fetchall()
                self.assertEqual(len(rows),7)
                self.assertTrue(all((date(b['due'])-date(a['due'])).total_seconds()==60 for a,b in zip(rows,rows[1:])))
                self.assertEqual(rows[0]['title'],'original')
            barrier=threading.Barrier(5); seen=[]
            def dispatch(t):
                barrier.wait(timeout=5)
                seen.append(t['account'])
                with p.conn() as c:
                    c.execute("UPDATE tasks SET status='uploaded',finished=? WHERE id=?",(stamp(),t['id']))
            p.dispatch=dispatch
            self.assertTrue(p.tick())
            self.assertEqual(set(seen),set(map(str,range(5))))
            self.assertFalse(p.tick())
            with p.conn() as c:
                self.assertEqual(c.execute("SELECT count(*) FROM tasks WHERE status='scheduled'").fetchone()[0],30)
