import unittest, tempfile, hashlib, json
from pathlib import Path
from unittest.mock import patch
from captia_publisher import Publisher, stamp
import facebook_reels as FB

class FacebookTests(unittest.TestCase):
    def test_pages(self):
        token='a'*30
        grants={'data':[{'permission':permission,'status':'granted'} for permission in FB.REELS_PERMISSIONS]}
        with patch.object(FB,'graph',side_effect=[grants,{'data':[{'id':'123','name':'Page','tasks':['CREATE_CONTENT'],'access_token':token},{'id':'444','tasks':[]}]},{'id':'123','name':'Page'}]) as graph:
            self.assertEqual(FB.pages(token),[('123','Page',token)])
            self.assertEqual(graph.call_args_list[0].args,('me/permissions',token))

    def test_meta_error_preserves_only_numeric_diagnostics(self):
        error=FB.graph_error(401,{'error':{'code':190,'error_subcode':463,'message':'credential'}})
        self.assertIn('HTTP 401, code=190, error_subcode=463',str(error))
        self.assertNotIn('credential',str(error))
        self.assertNotIn('error_subcode',str(FB.graph_error(400,{'error':{'code':100}})))
    def test_dispatch_and_legacy(self):
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/'clip.mp4'; path.write_bytes(b'clip')
            legacy_path=Path(root)/'legacy.mp4'; legacy_path.write_bytes(b'legacy')
            files={'old':legacy_path,'new':path}
            pub=Publisher(root,lambda _,mid:files[mid],lambda file:file)
            pub.account('facebook','123','Page',b'encrypted')
            aid=pub.state()['accounts'][0]['id']
            with pub.conn() as c:
                for cid,public in [('old',False),('new',True)]:
                    c.execute("INSERT INTO campaigns(id,name,config,status,created) VALUES(?,?,?,?,?)",(cid,cid,json.dumps({'facebook_public':public}),'approved',stamp()))
                    c.execute("INSERT INTO tasks(id,campaign,account,media,fingerprint,title,description,tags,status) VALUES(?,?,?,?,?,?,?,?,?)",(cid,cid,aid,cid,hashlib.sha256(files[cid].read_bytes()).hexdigest(),'Title','Description','[]','uploading'))
                old=c.execute("SELECT * FROM tasks WHERE id='old'").fetchone()
                new=c.execute("SELECT * FROM tasks WHERE id='new'").fetchone()
            with patch('captia_publisher.protect',return_value=b'a'*30), patch('captia_publisher.require_live_publication'), patch.object(FB,'start',return_value='456') as start, patch.object(FB,'upload'), patch.object(FB,'finish'), patch.object(FB,'graph',return_value={'id':'123'}), patch.object(FB,'status',return_value={'id':'456','permalink_url':'/reel/456/','status':{'video_status':'ready','publishing_phase':{'status':'complete'}}}):
                pub.dispatch(old); start.assert_not_called()
                pub.dispatch(new); start.assert_called_once()
            tasks={t['id']:t for t in pub.state()['tasks']}
            self.assertEqual(tasks['old']['status'],'manual_ready')
            self.assertEqual(tasks['new']['status'],'uploaded')
            self.assertEqual(tasks['new']['remote_id'],'456')
            self.assertEqual(tasks['new']['remote_url'],'https://www.facebook.com/reel/456/')
            self.assertNotIn('secret',pub.state()['accounts'][0])
    def test_remote_id_prevents_retry(self):
        with tempfile.TemporaryDirectory() as root:
            pub=Publisher(root)
            with pub.conn() as c:
                c.execute("INSERT INTO tasks(id,campaign,account,media,fingerprint,title,description,tags,status,remote_id) VALUES('x','c','a','m','f','t','d','[]','scheduled','123')")
                task=c.execute("SELECT * FROM tasks").fetchone()
            with self.assertRaises(RuntimeError): pub.dispatch(task)

if __name__=='__main__': unittest.main()

