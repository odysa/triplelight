"""Mutation checks at the boundaries of the frozen projection campaign."""

from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from check_trials import inspect
from project_calls import compare, projection, check_joint
from project_cases import check_schedule, jobs, name, resolve
from project_ledger import check_agreement, members, read, restore, transfer
from project_metrics import cold, matched
from trials import checksum


ARCHIVE = Path(__file__).resolve().parents[2] / "results/crj-projection/ledger.json.gz"


class ProjectLedgerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        restore(ARCHIVE, cls.root)
        cls.job = next(job for job in jobs() if job[:3] == ("joint", "combined", "ids"))
        _, cls.rows = inspect(cls.root / name(cls.job), resolve=resolve)

    def test_original_transfer_is_complete(self):
        files = members(self.root)
        self.assertEqual(len(files), 468)
        transfer(files)
        del files[name(self.job) + "/samples.jsonl"]
        with self.assertRaisesRegex(ValueError, "checksum"):
            transfer(files)

    def test_registration_and_assignment(self):
        campaign = read(self.root / "campaign.json")
        check_schedule(campaign)
        self.assertEqual(Counter(job[2] for job in jobs()), {"http": 23, "ids": 23})
        campaign["binaries"]["release"]["ids"] = campaign["binaries"]["main"]["ids"]
        with self.assertRaisesRegex(ValueError, "reused"):
            check_schedule(campaign)
        campaign["schedule"].pop()
        with self.assertRaisesRegex(ValueError, "registration"):
            check_schedule(campaign)
        with self.assertRaisesRegex(ValueError, "unregistered"):
            resolve("matched+carry")

    def test_reordered_workers_even_with_recomputed_digest(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            root = self.root / name(self.job)
            receipt = read(root / "complete.json")
            for key in receipt["digests"]:
                (folder / key).write_bytes((root / key).read_bytes())
            target = folder / "samples.jsonl"
            lines = target.read_bytes().splitlines(keepends=True)
            lines[1], lines[0] = lines[0], lines[1]
            target.write_bytes(b"".join(lines))
            receipt["digests"][target.name] = checksum(target)
            (folder / "complete.json").write_text(json.dumps(receipt))
            with self.assertRaisesRegex(ValueError, "reordered"):
                inspect(folder, resolve=resolve)

    def test_joint_cover_and_projection(self):
        arm = "matched+project-carry"
        batch = self.rows[arm][0]["batches"][0]
        control = self.rows["matched+control"][0]["batches"][0]
        compare(control, batch, "project-carry", joint=True)
        plan = {"cover": (1, 0), "matched": (1, 1)}, 1
        check_joint(batch, arm, batch, plan)
        with self.assertRaisesRegex(ValueError, "role counts"):
            check_joint(dict(batch, opened_forward=0), arm, batch, plan)
        for change in (dict(demand_sha256="f" * 64), dict(seeks=0), dict(peak_bytes=0)):
            with self.assertRaises(ValueError):
                compare(control, batch | change, "project-carry", joint=True)
        projection(batch, "combined")
        with self.assertRaisesRegex(ValueError, "no OSP donor"):
            projection(batch, "adaptive")
        with self.assertRaisesRegex(ValueError, "unfunded"):
            projection(dict(batch, project_fallback=1), "combined")

    def test_surface_and_layout_agreement(self):
        row = self.rows["matched+project-carry"][0]
        batch = row["batches"][0]
        physical, logical = {}, {}

        def submit(layout, **change):
            data = {row["arm"]: [dict(row, batches=[batch | change])]}
            check_agreement(data, "joint", layout, 32, physical, logical)

        submit("combined")
        submit("combined", scheduler_ns=0)
        with self.assertRaisesRegex(ValueError, "interface"):
            submit("combined", project_shared=0)
        with self.assertRaisesRegex(ValueError, "layout"):
            submit("control", edges=0)

    def test_incomplete_warmup_and_nonempty_cache(self):
        unit = dict(id="q", status="ok", repeat=0, wall_ns=1_000_000, start=1, worker=1)
        first = dict(unit, repeat=-1, startup_ns=12_000_000, resident_bytes=[4096, 0])
        self.assertFalse(matched({"left": [first, unit], "right": [dict(first, status="timeout"), unit]}))
        data = {"left": [first, unit], "right": [dict(first, resident_bytes=[4096] * 3), unit]}
        rows = list(cold({("cold", "control", "http", "cache", 32): data}))
        self.assertEqual([r[7] for r in rows], [0, 0])
        self.assertEqual(rows[1][4], 1)
