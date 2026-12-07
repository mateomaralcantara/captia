import unittest, tempfile, json
from unittest.mock import patch
from captia_publisher import Publisher, stamp

class LaunchPendingTests(unittest.TestCase):
    def test_recovery(self):
        with tempfile.TemporaryDirectory() as root:
            p=Publisher(root)
            with p.conn() as c:
                c.execute("INSERT INTO campaigns(id,name,config,status,created) VALUES(?,?,?,?,?)",('c','existing',json.dumps(dict(start=stamp(),frequency=1,facebook_public=True)),'paused',stamp()))
                for a in range(5):
                    c.execute("INSERT INTO accounts(id,platform,remote_id,name,secret) VALUES(?,?,?,?,?)",(str(a),'youtube' if a==0 else 'facebook',str(a),str(a),b'x'*30))
                    for m in range(7):
                        status='uploaded' if a==0 and m==0 else 'review' if m==0 else 'scheduled'
                        err='Meta rechazó la solicitud (HTTP 401); verifica permisos y cuenta' if status=='review' else None
                        c.execute("INSERT INTO tasks(id,campaign,account,media,fingerprint,title,description,tags,status,remote_id,error) VALUES(?,?,?,?,?,?,?,?,?,?,?)",(f'{a}-{m}','c',str(a),str(m),str(m),'original','original','[]',status,'remote' if status=='uploaded' else None,err))
            with patch('captia_publisher.protect',return_value=b'x'*30),patch('captia_publisher.FB.graph',side_effect=[{'id':str(a)} for a in range(1,5)]),patch.object(p,'yt'):
                result=p.action('launch_pending',dict(id='c',revision=0,confirmed=True))
            self.assertEqual(result,dict(scheduled=34,recovered_401=4,blocked_accounts=[]))
            with p.conn() as c:
                self.assertEqual(c.execute("SELECT count(*) FROM tasks WHERE status='scheduled'").fetchone()[0],34)
                self.assertEqual(c.execute("SELECT remote_id FROM tasks WHERE id='0-0'").fetchone()[0],'remote')
            self.assertEqual(len(list(p.data.glob('publisher-backup-*.sqlite3'))),1)
