"""Check the frozen selection, typed comparisons and censored results."""

from copy import deepcopy
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from factor_panel import MEMORY, WORK, expected_document
from factor_scope import digest
from factor_verified import (EXTRA_FIELDS, GROUPS, MODES, Job, check, cohort, pressure,
                             registration, schedule, summarize, work_bound)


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
