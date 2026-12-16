import json
import sqlite3
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import captia_monseo as m
from monseo_backup import copy_database

ROOT = Path(__file__).resolve().parent
REG = json.loads((ROOT / "monseo-agents.json").read_text("utf8"))


class TestEngine(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name)
        self.e = m.Engine(self.data, REG, worker=False)
        self.profile = {
            "platform": "youtube",
            "name": "Perfil",
            "niche": "Arte",
            "goal": "Aprender",
            "language": "es",
        }
        self.ch = self.e.action("channel", self.profile)["id"]
        src = self.act(
            "source",
            url="https://example.org",
            notes="Datos",
            title="Test",
            authorized=True,
        )
        self.op = self.act(
            "opportunity",
            source=src,
            topic="Arte",
            confidence=10,
            relevance=10,
            urgency=8,
            feasibility=9,
        )

    def act(self, action, **kw):
        return self.e.action(action, dict(channel=self.ch, **kw))["id"]

    def plan(self, mode="local", priority=1):
        return self.act("mission", opportunity=self.op, mode=mode, priority=priority)

    def tasks(self):
        return self.e.snapshot()["tasks"][::-1]

    def test_registry_capacity(self):
        start = time.perf_counter()
        for platform, count in zip(
            ["youtube", "facebook", "instagram", "tiktok", "press"],
            [49, 50, 50, 50, 20],
        ):
            for _ in range(count):
                self.e.action("channel", {**self.profile, "platform": platform})
        s = self.e.snapshot()
        self.assertEqual(
            (len(s["families"]), len(s["agents"]), len(s["channels"])), (30, 150, 220)
        )
        self.assertEqual(sum(bool(x["tools"]) for x in s["agents"]), 41)
        print("220 perfiles + snapshot (s)", round(time.perf_counter() - start, 3))

    def test_supervision(self):
        self.plan("supervised")
        for i in range(3):
            self.assertTrue(self.e.once())
            self.assertFalse(self.e.once())
            t = self.tasks()[i]
            self.assertEqual(t["status"], "done")
            self.act("review", id=t["id"], decision="approved")
        self.assertEqual(json.loads(t["output"])["title_length"], 4)

    def test_cancel_priority(self):
        self.plan()
        self.plan(priority=2)
        self.e.once()
        self.assertEqual(self.tasks()[3]["status"], "done")
        self.act("cancel", id=self.tasks()[0]["id"])
        self.assertEqual([x["status"] for x in self.tasks()[:3]], ["cancelled"] * 3)

    def test_parallel(self):
        self.e.workers = 2
        for _ in range(3):
            self.plan()
        gate = threading.Barrier(3, timeout=5)
        release = threading.Event()
        original = self.e.execute

        def run(task):
            gate.wait()
            release.wait(5)
            return original(task)

        with patch.object(self.e, "execute", run), ThreadPoolExecutor(2) as pool:
            futures = [pool.submit(self.e.once) for _ in range(2)]
            gate.wait()
            self.assertFalse(self.e.once())
            release.set()
            for f in futures:
                self.assertTrue(f.result())
        self.assertEqual(sum(t["status"] == "done" for t in self.tasks()), 2)

    def test_recovery(self):
        self.plan()
        with self.e.db() as c:
            c.execute(
                "UPDATE tasks SET status='running',tool='local_draft' WHERE tool='rank'"
            )
        backup = self.data / "backup.db"
        copy_database(self.e.path, backup)
        with self.assertRaises(FileExistsError):
            copy_database(self.e.path, backup)
        folder = self.data / "restore"
        (folder / "monseo").mkdir(parents=True)
        copy_database(backup, folder / "monseo/monseo.sqlite3")
        self.e = m.Engine(folder, REG, worker=False)
        self.assertEqual(self.tasks()[0]["status"], "review")
        self.act("retry", id=self.tasks()[0]["id"])
        with self.e.db() as c:
            self.assertEqual(
                c.execute(
                    "SELECT status FROM tasks WHERE tool='local_draft'"
                ).fetchone()[0],
                "queued",
            )

    def test_migrate(self):
        with self.e.db() as c:
            c.execute("PRAGMA user_version=1")
        self.e = m.Engine(self.data, REG, worker=False)
        self.assertEqual(len(list(self.e.path.parent.glob("pre-v2-*.sqlite3"))), 1)
        self.plan()
        with self.e.db() as c:
            c.execute("UPDATE tasks SET status='running',attempt=1 WHERE tool='rank'")
        self.e = m.Engine(self.data, REG, worker=False)
        self.assertTrue(self.e.once())
        self.assertEqual(self.tasks()[0]["attempt"], 2)

    def test_calendar(self):
        self.plan()
        while self.e.once():
            pass
        task = self.tasks()[1]["id"]
        args = {
            "task": task,
            "slot": "2099-01-01T12:15",
            "campaign": "Arte",
            "priority": 1,
        }
        with self.assertRaises(ValueError):
            self.act("reserve", **args)
        self.act("review", id=task, decision="approved")
        key = self.act("reserve", **args)
        with self.assertRaises(sqlite3.IntegrityError):
            self.act("reserve", **args)
        report = {
            "reservation": key,
            "origin": "Fixture",
            "report": json.dumps(
                [
                    {"date": "2020-01-01", "views": 8, "shares": 1},
                    {"date": "2020-01-02", "views": 2},
                ]
            ),
        }
        with self.assertRaises(ValueError):
            self.act("report", **report)
        other = self.e.action("channel", self.profile)["id"]
        with self.assertRaises(ValueError):
            self.e.action("report", dict(channel=other, authorized=True, **report))
        self.act("report", authorized=True, **report)
        src = self.act(
            "source",
            url="https://example.org/2",
            title="Otra",
            notes="Más datos",
            authorized=True,
        )
        self.op = self.act(
            "opportunity",
            source=src,
            topic="Segundo",
            confidence=8,
            relevance=9,
            urgency=5,
            feasibility=7,
        )
        self.plan()
        while self.e.once():
            pass
        second = self.tasks()[-2]["id"]
        self.act("review", id=second, decision="approved")
        key2 = self.act(
            "reserve", task=second, slot="2099-01-01T14:15", campaign="Arte", priority=1
        )
        self.act("report", authorized=True, **{**report, "reservation": key2})
        groups = m.ops.campaign_summary
        with self.e.db() as c:
            self.assertTrue(all(g["pieces"] == 2 for g in groups(c, self.ch)))
        self.assertTrue(any("alert" in x for x in self.e.snapshot()["insights"]))
        for tool in (
            "share_history",
            "declines",
            "experiment_history",
            "campaign_summary",
        ):
            self.act("enqueue", tool=tool, request_id=tool, authorized=True)
            self.e.once()
            task = self.tasks()[-1]
            self.assertEqual(task["status"], "done", task["error"])
            if tool == "campaign_summary":
                self.assertEqual(
                    sum(
                        g["total"]
                        for g in json.loads(task["output"])["groups"]
                        if g["metric"] == "views"
                    ),
                    20,
                )
            if tool == "share_history":
                self.assertEqual(json.loads(task["output"])["median"], 125)

    def test_stop(self):
        self.plan()
        self.e.action("stop", {"enabled": True})
        self.assertFalse(self.e.once())
        with self.assertRaises(ValueError):
            self.plan()

    def test_radar(self):
        with self.assertRaises(ValueError):
            self.act("enqueue", tool="radar", geo="//", request_id="1")
        self.act("enqueue", tool="radar", geo="DO", request_id="2")
        with patch("urllib.request.build_opener") as build:
            build.return_value.open.return_value.__enter__.return_value.read.return_value = b"<rss><channel><item><title>Arte</title></item></channel></rss>"
            self.e.once()
        self.assertEqual(
            json.loads(self.tasks()[0]["output"])["tendencias"][0]["tema"], "Arte"
        )

    def test_receipts(self):
        raw = {
            "tasks": [
                {
                    "metrics": json.dumps(
                        {"checked": "today", "viewCount": "5", "secret": "private"}
                    ),
                    "config": "private",
                }
            ]
        }
        receipts = list(m.ops.receipts(raw))
        self.assertEqual(receipts[0]["viewCount"], "5")
        self.assertNotIn("private", str(receipts))

    def test_markets(self):
        for n, (geo, title) in enumerate([("US", "One"), ("DO", "Two"), ("US", "Two")]):
            with self.e.db() as c:
                c.execute("UPDATE tasks SET created='2000-01-01'")
            self.act("enqueue", tool="radar", geo=geo, request_id=str(n))
            with patch.object(
                self.e,
                "execute",
                return_value={
                    "tendencias": [{"tema": title}],
                    "consulta": str(n),
                    "url": geo,
                },
            ):
                self.e.once()
        for tool in ["geography", "emerging"]:
            self.act(
                "enqueue",
                tool=tool,
                geo="US",
                other="DO",
                authorized=True,
                request_id=tool,
            )
            self.e.once()
            result = json.loads(self.tasks()[-1]["output"])
            self.assertEqual(
                result["shared" if tool == "geography" else "only_first"], ["Two"]
            )

    def test_reconciliation(self):
        self.e.publisher = lambda: {
            "tasks": [
                {
                    "id": "a",
                    "campaign": "c",
                    "status": "uploaded",
                    "platform": "youtube",
                },
                {
                    "id": "b",
                    "campaign": "c",
                    "status": "review",
                    "platform": "facebook",
                },
            ]
        }
        self.act(
            "enqueue",
            tool="receipt_check",
            campaign="c",
            authorized=True,
            request_id="r",
        )
        self.e.once()
        result = json.loads(self.tasks()[-1]["output"])
        self.assertEqual(result["missing_checks"], ["a"])
        self.assertEqual(result["review"], [])

    def test_probe(self):
        import subprocess

        folder = self.data / "media"
        folder.mkdir()
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=size=128x192:duration=1",
                "-threads",
                "1",
                str(folder / "clip.mp4"),
            ],
            check=True,
        )
        self.e.media = lambda: [
            {"id": "a", "file": "clip.mp4", "height": 192, "width": 128}
        ]
        self.e.lock = threading.Lock()
        self.act(
            "enqueue", tool="video_probe", media="a", authorized=True, request_id="p"
        )
        self.e.once()
        t = self.tasks()[-1]
        self.assertEqual(t["status"], "done", t["error"])
        self.assertTrue(json.loads(t["output"])["portrait"])
        with self.assertRaises(ValueError):
            m.ops.inspect_video(self.e, "../a")
