"""Check the frozen selection, typed comparisons and censored results."""

from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from factor_panel import MEMORY, WORK, expected_document
from factor_scope import digest
from factor_verified import (EXTRA_FIELDS, GROUPS, MODES, Job, check, cohort, pressure,
                             registration, replay, schedule, summarize, work_bound)


def jobs():
    for i in range(88):
        yield Job(f"mirror{i}".encode(), i, "typed" if i < 77 else "blank", "single", 1, 2)


def solution(query, count, arm):
    data = json.dumps(expected_document(count), sort_keys=True).encode()
    plan = dict.fromkeys(set(WORK) | EXTRA_FIELDS[arm], 0)
    plan.update(descriptor_bytes=64, components=1, seeks=2, counts=1)
    memory = dict.fromkeys(MEMORY, 0)
    memory["peak_reserved_bytes"] = 64
    return dict(start=1, request=1, aborted=False, query=digest(query), plan=plan, memory=memory,
                status="ok", body=digest(data), typed=digest(data))


class Verified(unittest.TestCase):
    def test_rotation_and_reference_separation(self):
        cases = list(jobs())
        assigned = list(schedule(cases))
        self.assertEqual(len(assigned), 16)
        for j in cases:
            modes = [m for _, m, batch in assigned if j in batch]
            self.assertEqual(sorted(modes), sorted(MODES))
        frozen = registration(cases)
        self.assertEqual(frozen["scheduled"], 352)
        self.assertEqual(frozen["cohorts"]["typed"], cohort(cases[:77]))
        self.assertEqual(frozen["cohorts"]["blank"], cohort(cases[77:]))
        self.assertNotEqual(registration(cases[::-1])["schedule"], frozen["schedule"])
        self.assertEqual(set(frozen["cohorts"]), set(GROUPS))

    def test_reject_wrong_typed_answer_and_ledger(self):
        job = next(jobs())
        row = solution(job.query, job.count, "joined")
        check("joined", [job], [row])
        for changed in [dict(typed="0"*64), dict(memory=dict(row["memory"], peak_reserved_bytes=63)),
                        dict(plan=dict(row["plan"], extra=0)), dict(plan=dict(row["plan"], heads_refused=2))]:
            with self.assertRaises(ValueError):
                check("joined", [job], [dict(row, **changed)])

    def test_missing_arms_never_count_as_ties(self):
        job = next(jobs())
        rows = {(job, m): solution(job.query, job.count, m) for m in MODES}
        rows[job, "exceptions"] = dict(query=digest(job.query), status="window")
        check("exceptions", [job], [rows[job, "exceptions"]])
        rows[job, "race"].update(status="mismatch", plan=None, invalid_trace=True)
        rows[job, "race"].pop("typed")
        check("race", [job], [rows[job, "race"]])
        group = summarize([job], rows)
        self.assertEqual(group["checked"], dict(incomplete=1))
        self.assertEqual(group["comparisons"], {})
        self.assertEqual(group["pairwise"]["direct"]["equal"], 1)
        self.assertEqual(group["pairwise"]["exceptions"], dict(incomplete=1))
        self.assertEqual(group["modes"]["race"]["invalid_trace"], 1)
        self.assertEqual(group["modes"]["race"]["outcomes"], dict(mismatch=1))

    def test_reject_impossible_competitive_counts(self):
        job = Job(b"accepted", 9, "typed", "joined", 2, 4)
        plans = {m: solution(job.query, job.count, m)["plan"] for m in MODES}
        plans["joined"].update(intersections=1, joined=1, sources=1)
        self.assertEqual(work_bound(job, plans), "joined")
        for arm, bad in [("joined", dict(counts=2)), ("race", dict(counts=100))]:
            invalid = deepcopy(plans)
            invalid[arm].update(bad)
            with self.assertRaises(ValueError):
                work_bound(job, invalid)

    def test_pressure_stops_before_a_new_start(self):
        self.assertEqual(pressure(Path("."), 0), "window")
        with patch("factor_verified.shutil.disk_usage") as usage:
            usage.return_value.free = 1 << 30
            self.assertEqual(pressure(Path("."), float("inf")), "space")

    def test_private_replay_rejects_changed_answer(self):
        job = next(jobs())
        body = json.dumps(expected_document(job.count), sort_keys=True).encode()
        row = solution(job.query, job.count, "joined")
        row.pop("memory")
        row["plan"] = None
        raw = dict(reply=dict(status="ok", id_rows=1), body=body.hex(), trace="")
        with TemporaryDirectory() as folder:
            path = Path(folder) / "0.json"
            path.write_text(json.dumps(raw))
            replay(path.parent, "joined", [job], [row])
            path.write_text(json.dumps(dict(raw, body=b"{}".hex())))
            with self.assertRaises(ValueError):
                replay(path.parent, "joined", [job], [row])

    def test_registration_and_published_partitions(self):
        path = Path(__file__).resolve().parents[2] / "results/optional-verified"
        schedule_record = (path / "schedule.json").read_bytes()
        public = (path / "report.json").read_bytes()
        self.assertEqual(digest(schedule_record), "c15dcbe4a2a469f9206e0a1a778cdeada41c3532bdde695721574c16ed31326a")
        self.assertEqual(digest(public), "da01c822c9859453762211b413086f098c298673ac21f6cce64c1f7f5d39d335")
        record = json.loads(public)
        self.assertEqual(record["frozen"], json.loads(schedule_record))
        outcomes = Counter()
        for group, report in record["groups"].items():
            all_rows = report["all"]
            assigned = all_rows["assigned"]
            self.assertEqual(assigned, record["frozen"]["cohorts"][group]["assigned"])
            parts = [report[s] for s in ("single", "multiple", "joined")]
            for name in ("assigned", "rows"):
                self.assertEqual(sum(r[name] for r in parts), all_rows[name])
            for mode in MODES:
                arm = all_rows["modes"][mode]
                outcomes.update(arm["outcomes"])
                self.assertEqual(sum(arm["outcomes"].values()), assigned)
                self.assertEqual(sum(arm["transitions_to_joined"].values()), assigned)
                for name in ("outcomes", "work", "memory", "transitions_to_joined"):
                    expected = Counter()
                    for part in parts:
                        expected.update(part["modes"][mode][name])
                    self.assertEqual(Counter(arm[name]), expected)
                for name in ("traced", "recorded", "invalid_trace"):
                    self.assertEqual(arm[name], sum(r["modes"][mode][name] for r in parts))
            for pair in all_rows["pairwise"].values():
                self.assertEqual(sum(pair.get(k, 0) for k in ("fewer", "equal", "more", "incomplete")), assigned)
            self.assertEqual(sum(all_rows["checked"].values()), assigned)
        self.assertEqual(outcomes, dict(ok=348, timeout=4))
