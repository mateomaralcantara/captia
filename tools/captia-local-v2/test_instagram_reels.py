import unittest
from unittest.mock import patch
import instagram_reels as IG
import facebook_reels as FB

class InstagramTests(unittest.TestCase):
    def test_accounts(self):
        token='a'*30
        permissions=[{'permission':p,'status':'granted'} for p in ('instagram_basic','instagram_content_publish','pages_read_engagement','pages_show_list')]
        with patch.object(FB,'pages',return_value=[('1','Page',token)]), patch.object(FB,'graph',side_effect=[{'data':permissions},{'instagram_business_account':{'id':'2','username':'user'}}]):
            self.assertEqual(IG.accounts(token),[('2','user',token)])
    def test_publish(self):
        with patch.object(FB,'graph',side_effect=[{'status_code':'FINISHED'},{'id':'3'}]) as graph:
            self.assertEqual(IG.publish('a'*30,'2','4'),'3')
            self.assertEqual(graph.call_count,2)
    def test_error_never_publishes(self):
        with patch.object(FB,'graph',return_value={'status_code':'ERROR'}) as graph:
            with self.assertRaises(RuntimeError): IG.publish('a'*30,'2','4')
            graph.assert_called_once()
    def test_untrusted_upload_host(self):
        with patch.object(IG,'identity'), patch.object(FB,'graph',return_value={'id':'4','uri':'https://example.org/ig-api-upload/4'}):
            with self.assertRaises(RuntimeError): IG.start('a'*30,'2','caption')

if __name__=='__main__': unittest.main()
