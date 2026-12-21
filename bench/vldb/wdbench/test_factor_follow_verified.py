"""A point read replaces a seek only when the old cursor would match."""

from copy import deepcopy
from pathlib import Path
import json
import unittest

from factor_follow_verified import MODES, REVISION, summarize, verify
from factor_scope import digest
from factor_verified import Job, check, registration, schedule
from test_factor_verified import jobs, solution

FOLDER = Path(__file__).resolve().parents[2] / "results/optional-follow-verified"


def attempted(n=2):
    job = Job(b"accepted", 9, "typed", "joined" if n == 2 else "multiple", n, n + 3)
    rows = {(job, m): solution(job.query, job.count, m) for m in MODES}
    plans = {m: rows[job, m]["plan"] for m in MODES}
    counts = 14 if n == 2 else 9
    plans["direct"].update(seeks=5, counts=counts + 4)
    for m in ("joined", "follow"):
        plans[m].update(intersections=1, unions=1, sources=2, aliases=1, repeated=8, meetings=4)
        if n == 2:
            plans[m].update(joined=1, live=4, base_probes=11)
    plans["joined"].update(seeks=13, counts=counts)
    plans["follow"].update(seeks=7, counts=counts, point_reads=6, point_hits=6,
                           credits=8 if n == 1 else 0)
    return job, rows, plans


class Verified(unittest.TestCase):
    def test_all_modes_once_with_rotated_first(self):
        mirrors = list(jobs())
        runs = list(schedule(mirrors, MODES))
        self.assertEqual(len(runs), 9)
        self.assertEqual([m for _, m, _ in runs[::3]], list(MODES))
        self.assertEqual([len(batch) for _, _, batch in runs[::3]], [30, 29, 29])
        for job in mirrors:
            self.assertEqual(sorted(m for _, m, batch in runs if job in batch), sorted(MODES))
        old, new = registration(mirrors), registration(mirrors, MODES, REVISION)
        self.assertEqual(new["scheduled"], 264)
        self.assertNotEqual(new["schedule"], old["schedule"])
        for key in ("limits", "cohorts", "references", "manifest", "store", "triples"):
            self.assertEqual(new[key], old[key])

    def test_positive_point_can_observe_degree_without_seek(self):
        job, rows, plans = attempted()
        for mode in MODES:
            check(mode, [job], [rows[job, mode]])
        self.assertEqual(plans["follow"]["seeks"], 7)
        self.assertEqual(verify(job, plans), "joined")
        for invalid in (dict(point_hits=7), dict(point_reads=15), dict(repeated=14)):
            bad = dict(rows[job, "follow"], plan=dict(plans["follow"], **invalid))
            with self.assertRaises(ValueError):
                check("follow", [job], [bad])

    def test_attempts_need_credits_or_prior_matches(self):
        for n in (1, 2):
            job, _, plans = attempted(n)
            self.assertEqual(verify(job, plans), job.shape)
            altered = deepcopy(plans)
            altered["follow"].update(point_reads=21, counts=plans["follow"]["counts"] + 15)
            with self.assertRaises(ValueError):
                verify(job, altered)
            unjustified = deepcopy(plans)
            unjustified["follow"]["counts"] += 1
            with self.assertRaises(ValueError):
                verify(job, unjustified)

    def test_transitions_preserve_censored_cases(self):
        job, rows, _ = attempted()
        result = summarize([job], rows)
        self.assertEqual(result["versus_direct"], dict(more_to_fewer=1))
        self.assertEqual(result["complete_work"], dict(direct=23, joined=27, follow=21, with_attempts=1))
        rows[job, "follow"] = dict(query=digest(job.query), status="window")
        result = summarize([job], rows)
        self.assertFalse(result["complete_work"])
        self.assertEqual(result["checked"], dict(incomplete=1))
        self.assertEqual(result["pairwise"]["joined_vs_direct"]["more"], 1)
        for key in ("follow_vs_joined", "follow_vs_direct"):
            self.assertEqual(result["pairwise"][key], dict(incomplete=1))

    def test_frozen_order_and_references(self):
        schedule_record = (FOLDER / "schedule.json").read_bytes()
        self.assertEqual(digest(schedule_record), "275d5425ef60349855e3251bf6819d4551230ea98c9afd851116dbc6732e7d83")
        previous = json.loads((FOLDER.parent / "optional-verified/schedule.json").read_bytes())
        record = json.loads(schedule_record)
        self.assertEqual(record["controls"], list(MODES))
        self.assertEqual(record["worker"], REVISION)
        self.assertEqual(record["scheduled"], 264)
        for key in ("cohorts", "limits", "manifest", "references", "store", "triples"):
            self.assertEqual(record[key], previous[key])
