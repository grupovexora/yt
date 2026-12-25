"""Pruebas HTTP locales, sin conexión externa ni datos del usuario."""
import http.client, subprocess, threading, tempfile, unittest, json
from pathlib import Path
import server as app

class Checks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.old=app.secret
        cls.previous=app.auto
        app.auto=True
        app.secret='test-only-'+'x'*24
        cls.api=app.ThreadingHTTPServer(('127.0.0.1',0),app.Handler)
        threading.Thread(target=cls.api.serve_forever,daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.api.shutdown()
        cls.api.server_close()
        app.secret=cls.old
        app.auto=cls.previous

    def request(self,path,data=b'',**headers):
        c=http.client.HTTPConnection(*self.api.server_address,timeout=30)
        c.request('POST',path,data,{'X-Player':'3','Cookie':'play_session='+app.ticket(),**headers})
        r=c.getresponse()
        result=r.status,r.read()
        c.close()
        return result

    def test_access(self):
        self.assertEqual(self.request('/health',**{'Cookie':'play_session=invalid'})[0],401)
        self.assertEqual(self.request('/health')[0],200)

    def test_session(self):
        c=http.client.HTTPConnection(*self.api.server_address)
        c.request('POST','/session',b'',{'X-Player':'3'})
        r=c.getresponse()
        cookie=r.getheader('Set-Cookie')
        self.assertEqual(r.status,200)
        self.assertIn('HttpOnly',cookie)
        self.assertIn('Secure',cookie)
        self.assertNotIn(app.secret,cookie+r.read().decode())
        self.assertEqual(self.request('/health',Cookie=cookie.split(';')[0])[0],200)
        c.close()
        app.auto=False
        try: self.assertEqual(self.request('/session')[0],503)
        finally: app.auto=True

    def test_links(self):
        for prefix in ['https://youtu.be/','https://www.youtube.com/shorts/','https://youtube.com/watch?v=']:
            self.assertEqual(app.parse(prefix+'abcdefghijk'),'abcdefghijk')
        with self.assertRaises(ValueError):app.parse('https://example.org/watch?v=abcdefghijk')

    def test_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            src=Path(tmp)/'test.mp4'
            subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=size=640x360:duration=3','-f','lavfi','-i','anullsrc','-shortest','-c:v','libx264','-c:a','aac',str(src)],check=True)
            for kind,q in [('mp4','240'),('mp3','320')]:
                h={'X-Video':'local','X-Format':kind,'X-Quality':q,'X-Start':'500','X-End':'2000'}
                status,data=self.request('/make',src.read_bytes(),**h)
                self.assertEqual(status,200)
                out=Path(tmp)/('cut.'+kind)
                out.write_bytes(data)
                result=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(out)]))['streams'][0]
                self.assertAlmostEqual(float(result['duration']),1.5,delta=.08)
                if kind=='mp4':self.assertEqual(result['height'],240)
                else:self.assertEqual(int(result['bit_rate']),320000)
                h['X-End']='250'
                self.assertEqual(self.request('/make',**h)[0],400)

if __name__=='__main__': unittest.main()
