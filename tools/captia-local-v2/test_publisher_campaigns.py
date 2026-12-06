import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from datetime import timedelta
import hashlib
import unittest

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from captia_publisher import Publisher, stamp, now


class PublisherCampaignTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.clip = self.root / "clip.mp4"
        self.clip.write_bytes(b"fixture clip")
        self.publisher = Publisher(self.root / "data", lookup=lambda kind, key: {
            "kind": "clip", "name": "fixture", "duration": 10,
        } if kind == "media" and key == "clip-1" else None,
            media_path=lambda item: self.clip)
        self.campaign = "campaign-1"
        self.account = "account-1"
        with self.publisher.conn() as db:
            db.execute("INSERT INTO accounts(id,platform,remote_id,name) VALUES(?,?,?,?)",
                       (self.account, "facebook", "page-1", "Fixture"))
            config = {"start": stamp(now()), "frequency": 1, "media": ["clip-1"],
                      "accounts": [self.account], "privacy": "private"}
            db.execute("INSERT INTO campaigns(id,name,config,status,created) VALUES(?,?,?,?,?)",
                       (self.campaign, "Fixture", json.dumps(config), "approved", stamp()))
            db.execute("INSERT INTO tasks(id,campaign,account,media,fingerprint,title,description,tags,status,due) VALUES(?,?,?,?,?,?,?,?,?,?)",
                       ("pending-1", self.campaign, self.account, "clip-1", "hash", "Title", "Description", "[]", "scheduled", stamp(now())))

    def tearDown(self):
        self.temp.cleanup()

    def test_pause_preserves_schedule_and_worker_does_not_claim_it(self):
        sent = []
        self.publisher.dispatch = lambda task: sent.append(task["id"])
        self.publisher.action("pause", {"id": self.campaign})
        self.assertFalse(self.publisher.tick())
        self.assertEqual(sent, [])
        with self.publisher.conn() as db:
            self.assertEqual(db.execute("SELECT status FROM tasks WHERE id='pending-1'").fetchone()[0], "scheduled")
            self.assertEqual(db.execute("SELECT status FROM campaigns WHERE id=?", (self.campaign,)).fetchone()[0], "paused")
        self.publisher.action("resume", {"id": self.campaign})
        self.assertTrue(self.publisher.tick())
        self.assertEqual(sent, ["pending-1"])

    def test_remote_id_prevents_automatic_upload_after_resume(self):
        sent = []
        self.publisher.dispatch = lambda task: sent.append(task["id"])
        with self.publisher.conn() as db:
            db.execute("UPDATE tasks SET remote_id='fixture-video' WHERE id='pending-1'")
        self.publisher.action("pause", {"id": self.campaign})
        self.publisher.action("resume", {"id": self.campaign})
        self.assertFalse(self.publisher.tick())
        self.assertEqual(sent, [])
        self.publisher.recover()
        with self.publisher.conn() as db:
            row = db.execute("SELECT status,remote_id FROM tasks WHERE id='pending-1'").fetchone()
            self.assertEqual(tuple(row), ("review", "fixture-video"))

    def test_edit_pending_and_reject_completed_or_stale_revision(self):
        self.publisher.action("edit", {"id": "pending-1", "title": "New", "description": "Updated", "tags": ["tag"], "revision": 0})
        with self.assertRaisesRegex(ValueError, "Conflicto"):
            self.publisher.action("edit", {"id": "pending-1", "title": "Old", "description": "", "tags": [], "revision": 0})
        with self.publisher.conn() as db:
            db.execute("UPDATE tasks SET status='uploaded' WHERE id='pending-1'")
        with self.assertRaisesRegex(ValueError, "completada"):
            self.publisher.action("edit", {"id": "pending-1", "title": "No", "description": "", "tags": []})

    def test_duplicate_campaign_is_draft_and_excludes_completed_tasks(self):
        with self.publisher.conn() as db:
            db.execute("INSERT INTO tasks(id,campaign,account,media,fingerprint,title,description,tags,status) VALUES(?,?,?,?,?,?,?,?,?)",
                       ("done-1", self.campaign, self.account, "clip-done", "done", "Done", "", "[]", "uploaded"))
        copied = self.publisher.action("duplicate", {"id": self.campaign})
        with self.publisher.conn() as db:
            campaign = db.execute("SELECT status FROM campaigns WHERE id=?", (copied["id"],)).fetchone()[0]
            tasks = db.execute("SELECT status FROM tasks WHERE campaign=?", (copied["id"],)).fetchall()
        self.assertEqual(campaign, "draft")
        self.assertEqual([row[0] for row in tasks], ["draft"])

    def test_reassign_and_reschedule_pending_task(self):
        with self.publisher.conn() as db:
            db.execute("INSERT INTO accounts(id,platform,remote_id,name) VALUES('account-2','instagram','page-2','Fixture 2')")
        self.publisher.action("task_reassign", {"id": "pending-1", "account": "account-2", "media": "clip-1"})
        due = stamp(now() + timedelta(days=3))
        self.publisher.action("task_reschedule", {"id": "pending-1", "due": due})
        with self.publisher.conn() as db:
            task = db.execute("SELECT account,media,fingerprint,status,due FROM tasks WHERE id='pending-1'").fetchone()
        self.assertEqual(tuple(task), ("account-2", "clip-1", hashlib.sha256(b"fixture clip").hexdigest(), "scheduled", due))

    def test_campaign_edit_uses_revision_and_reschedules_only_pending(self):
        start = stamp(now() + timedelta(days=5))
        result = self.publisher.action("campaign_edit", {
            "id": self.campaign, "name": "Updated", "frequency": 2, "start": start, "revision": 0,
        })
        self.assertTrue(result["saved"])
        with self.publisher.conn() as db:
            campaign = db.execute("SELECT name,revision,config FROM campaigns WHERE id=?", (self.campaign,)).fetchone()
            task = db.execute("SELECT status,due FROM tasks WHERE id='pending-1'").fetchone()
        self.assertEqual(campaign[0:2], ("Updated", 1))
        self.assertEqual(json.loads(campaign[2])["frequency"], 2)
        self.assertEqual(task[0], "scheduled")
        self.assertEqual(task[1], start)

    def test_interrupted_upload_requires_review_and_is_never_replayed_automatically(self):
        sent = []
        self.publisher.dispatch = lambda task: sent.append(task["id"])
        with self.publisher.conn() as db:
            db.execute("UPDATE tasks SET status='uploading' WHERE id='pending-1'")
        self.publisher.recover()
        with self.publisher.conn() as db:
            self.assertEqual(db.execute("SELECT status FROM tasks WHERE id='pending-1'").fetchone()[0], "review")
        self.assertFalse(self.publisher.tick())
        self.assertEqual(sent, [])


if __name__ == "__main__":
    unittest.main()
