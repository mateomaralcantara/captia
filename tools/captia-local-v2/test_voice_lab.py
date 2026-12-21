import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave

import captia_voice_lab as lab


def wav(seconds, amplitude=100):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setparams((1, 2, lab.RATE, 0, "NONE", ""))
        w.writeframes(amplitude.to_bytes(2, "little", signed=True) * (seconds * lab.RATE))
    return buf.getvalue()


class VoiceLabTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)

    def configure(self, script):
        (self.path / "evaluate.py").write_text(script, encoding="utf-8")
        (self.path / "avg_model.pt").touch()
        (self.path / "config.yaml").touch()
        (self.path / "voice-lab.json").write_text(json.dumps(dict(
            python=sys.executable, engine=str(self.path), model=str(self.path))), encoding="utf-8")

    def test_missing_model(self):
        self.assertFalse(lab.status(self.path)["configured"])
        with self.assertRaisesRegex(ValueError, "sin configurar"):
            lab.extract(self.path, wav(3), wav(1))

    def test_invalid_inputs(self):
        for ref, mix in [(wav(2), wav(1)), (b"bad", wav(1)), (wav(3), wav(1)[:-5])]:
            with self.assertRaises(ValueError):
                lab.extract(self.path, ref, mix)

    def test_engine_contract_and_cleanup(self):
        # Fake executable verifies the interface only, not speaker isolation.
        self.configure("""
import argparse, pathlib, wave
p=argparse.ArgumentParser()
for k in ['pretrain','mixture','enroll','output']: p.add_argument('--'+k,required=True)
a=p.parse_args()
assert pathlib.Path(a.pretrain,'avg_model.pt').exists()
with wave.open(a.mixture,'rb') as f:
    params=f.getparams()
with wave.open(a.output,'wb') as f:
    f.setparams(params)
    f.writeframes(b'\\x01\\x00'*params.nframes)
""")
        self.assertTrue(lab.status(self.path)["configured"])
        result, ms = lab.extract(self.path, wav(3), wav(2))
        self.assertEqual(result, wav(2, 1))
        self.assertGreaterEqual(ms, 0)
        self.assertFalse(lab.LOCK.locked())

    def test_failure_does_not_return_original(self):
        self.configure("raise SystemExit(1)")
        with self.assertRaisesRegex(ValueError, "no produjo"):
            lab.extract(self.path, wav(3), wav(1))
        self.assertFalse(lab.LOCK.locked())

    def test_rejects_identical_output(self):
        self.configure("""
import sys, shutil
shutil.copyfile(sys.argv[sys.argv.index('--mixture')+1],sys.argv[sys.argv.index('--output')+1])
""")
        with self.assertRaisesRegex(ValueError, "exactamente"):
            lab.extract(self.path, wav(3), wav(1))

    def test_busy_rejected(self):
        self.configure("raise SystemExit(1)")
        lab.LOCK.acquire()
        try:
            with self.assertRaisesRegex(ValueError, "activa"):
                lab.extract(self.path, wav(3), wav(1))
        finally:
            lab.LOCK.release()

    def test_timeout(self):
        self.configure("raise SystemExit(1)")
        import subprocess
        with patch.object(lab.subprocess, "run", side_effect=subprocess.TimeoutExpired("engine", 180)):
            with self.assertRaisesRegex(ValueError, "180 segundos"):
                lab.extract(self.path, wav(3), wav(1))
        self.assertFalse(lab.LOCK.locked())
