import json
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Event
import unittest
from unittest.mock import patch

from operation_environment import require_live_publication
from operation_queue import LostLease, OperationQueue
from operation_worker import run_worker


class ContinuityTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "operations.sqlite"
        self.now = 1000
        self.queue = OperationQueue(self.path, lambda: self.now)

    def test_release_drain_and_rollback(self):
        previous = self.queue.enqueue("render", "1", "campaign/1", {})
        candidate = self.queue.enqueue("render", "2", "campaign/2", {})
        unrelated = self.queue.enqueue("other", "1", "other/1", {})
        self.assertEqual(self.queue.claim("other", "1")["id"], unrelated)
        drain = Event()

        def run_old(job, _):
            self.assertEqual(job["id"], previous)
            self.assertIsNone(self.queue.claim("render", "2"))
            self.assertEqual(self.queue.status(unrelated)["status"], "running")
            drain.set()
            return {"artifact": "first.mp4"}

        run_worker(self.queue, "render", "1", run_old, drain)
        self.assertEqual(self.queue.status(previous)["status"], "done")
        self.assertIsNone(self.queue.claim("render", "1"))
        self.assertEqual(self.queue.claim("render", "2")["id"], candidate)

    def test_process_exit_recovers_checkpoint_and_fences_old_lease(self):
        job_id = self.queue.enqueue("render", "1", "render/1", {})
        worker = subprocess.run(
            [sys.executable, "-B", "-c", """
import os, sys
from operation_queue import OperationQueue
queue = OperationQueue(sys.argv[1], lambda: 1000)
job = queue.claim("render", "1", ttl=10)
queue.checkpoint(job["id"], job["lease"], {"segment": 4})
print(job["lease"], flush=True)
os._exit(17)
""", str(self.path)],
            cwd=Path(__file__).resolve().parent, capture_output=True, text=True, check=False,
        )
        self.assertEqual(worker.returncode, 17, worker.stderr)
        old_lease = worker.stdout.strip()
        self.now += 10
        self.assertIsNone(self.queue.claim("render", "1"))
        self.now += 5
        job = self.queue.claim("render", "1")
        self.assertEqual(json.loads(job["checkpoint"]), {"segment": 4})
        self.assertEqual(job["attempt"], 2)
        with self.assertRaises(LostLease):
            self.queue.complete(job_id, old_lease)
        self.queue.complete(job_id, job["lease"])
        self.assertEqual(self.queue.status(job_id)["status"], "done")

    def test_uncertain_publication_is_never_automatically_replayed(self):
        job_id = self.queue.enqueue("publish", "1", "account/clip", {})
        job = self.queue.claim("publish", "1", ttl=10)
        self.queue.begin_external(job_id, job["lease"])
        with self.assertRaises(ValueError):
            self.queue.begin_external(job_id, job["lease"])
        self.now += 100
        self.assertIsNone(self.queue.claim("publish", "1"))
        self.assertEqual(self.queue.enqueue("publish", "2", "account/clip", {}), job_id)
        self.assertEqual(self.queue.status(job_id)["status"], "review")

    def test_heartbeat_backoff_and_attempt_limit(self):
        job_id = self.queue.enqueue("render", "1", "render/1", {}, max_attempts=2)
        job = self.queue.claim("render", "1", ttl=10)
        self.now += 5
        self.queue.heartbeat(job_id, job["lease"], ttl=10)
        self.now += 5
        self.assertEqual(self.queue.recover(), 0)
        self.queue.fail(job_id, job["lease"], "temporary")
        self.assertIsNone(self.queue.claim("render", "1"))
        self.now += 5
        retry = self.queue.claim("render", "1")
        self.queue.fail(job_id, retry["lease"], "temporary")
        self.assertEqual(self.queue.status(job_id)["status"], "failed")

    def test_staging_and_development_block_remote_publication(self):
        for environment in ("development", "staging", "preview", "typo"):
            with self.subTest(environment=environment):
                with patch.dict("os.environ", CAPTIA_ENVIRONMENT=environment):
                    with self.assertRaises(ValueError):
                        require_live_publication()
