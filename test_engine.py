import unittest, tempfile, json, zipfile
from pathlib import Path
from unittest.mock import patch
import pretty_midi as pm
import engine

class EngineTests(unittest.TestCase):
    def test_midi(self):
        opts={'mode':'quick','bpm':140,'threshold':.5,'quantize':16,'strength':100,'velocity':80,'mix':{'mix':{'volume':91,'pan':70}}}
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            with patch('engine.decode',return_value=2),patch('engine.pitched',return_value=[pm.Note(100,60,.12,.3),pm.Note(90,64,.45,.7)]):
                result=engine.convert(p/'test.mp3',p,opts,lambda *_:None)
            mid=pm.PrettyMIDI(str(p/'output/LUNARIS_Multitrack.mid'))
            self.assertAlmostEqual(mid.get_tempo_changes()[1][0],140,places=2)
            self.assertEqual(len(mid.instruments[0].notes),2)
            self.assertEqual(mid.instruments[0].notes[0].velocity,80)
            self.assertEqual({c.number:c.value for c in mid.instruments[0].control_changes},{7:91,10:70})
            self.assertEqual(result['tracks'][0]['notes'],2)
            with zipfile.ZipFile(p/'output/LUNARIS_MIDI_Pack.zip') as z:self.assertIn('mix.mid',z.namelist())
    def test_drums_channel(self):
        opts={'quantize':0,'strength':0,'velocity':100,'mix':{}}
        ins=engine.build_track('drums',[pm.Note(100,36,0,.1)],140,opts)
        self.assertTrue(ins.is_drum)
    def test_api(self):
        from fastapi.testclient import TestClient
        import app
        with TestClient(app.app) as c:
            self.assertEqual(c.get('/').status_code,200)
            self.assertEqual(c.get('/api/config').status_code,200)
            self.assertEqual(c.post('/api/jobs',files={'audio':('bad.txt',b'a')},data={'settings':json.dumps({'mode':'quick'})}).status_code,400)
            self.assertEqual(c.post('/api/jobs',files={'audio':('song.mp3',b'a')},data={'settings':json.dumps({'mode':'quick','bpm':900})}).status_code,400)
if __name__=='__main__':unittest.main()
