"""Pair window arms with copied cursors and verify the historical traces."""

import gzip
from collections import Counter
from hashlib import sha256

from . import linear, physical
from .linear_inputs import ARTIFACTS
from .linear_model import ARMS, DELIVERIES, fixtures
from .validate import prove
from .window_model import DEEP, EXTRA, SHALLOW, predict_deep, predictions, settings


class Traces:
    def __init__(self, stream, prior):
        self.stream = stream
        self.prior = prior
        self.count = 0
        self.controls = 0
        self.hash = sha256()
        self.totals = {d: {} for d in DELIVERIES}
        self.pairs = {}
        self.worst = {}

    def observe(self, key, archived):
        raw = self.stream.readline()
        self.hash.update(raw)
        self.count += 1
        old, reads, dirs = raw.rstrip(b"\n").rsplit(b"\t", 2)
        old += b"\n"
        if archived:
            prove(old == self.prior.readline(), f"changed baseline {key}")
            self.controls += 1
        row = linear.parse(old) if len(key) == 4 else physical.parse(old)
        prove(tuple(row[k] for k in list(row)[: len(key)]) == key, "incorrect ticket order")
        for name, value in zip(EXTRA, (reads, dirs), strict=True):
            row[name] = int(value)
            prove(0 <= row[name] < 1 << 64, "invalid window counter")
        prove(row["reads"] <= row["work"], "owner-read bound")
        n = max(0, row["vertices"] - 1)
        w = max(0, row["batches"] - 1)
        prove(row["reads"] <= row["leading"] + n, "non-anchor reads")
        prove(row["directory"] <= 2 * w + 19, "directory bound")
        mode, arm = key[-2:]
        totals = self.totals[mode].setdefault(arm, Counter())
        totals.update({k: row[k] for k in ("work", "peak", "frontier", "scratch", "materialized", *EXTRA)})
        totals[row["status"]] += 1
        totals[row["decision"]] += 1
        if mode == "ids" and arm.startswith("window-"):
            for field in EXTRA:
                record = self.worst.get(field)
                if record is None or row[field] > record[0]:
                    self.worst[field] = [row[field], list(key)]
        return row

    def compare(self, label, rows):
        for arm, r in rows.items():
            if not arm.startswith("window-"):
                continue
            base = rows[arm[7:]]
            pair = self.pairs.setdefault(label, {}).setdefault(arm, Counter())
            linear.compare(pair, r, base)
            # Separate sensitivity to pricing each extra owner read and
            # descriptor inspection as one unit. No runtime interpretation.
            penalty = r["reads"] + r["directory"]
            for field in EXTRA:
                pair[field] += r[field]
            pair["extra_steps"] += penalty
            saved = base["scratch"] - r["scratch"]
            for units, scale in ((1, 8), (1, 1), (8, 1)):
                pair[f"above_{units}_{scale}"] += int(scale * penalty > units * saved)
            if base["decision"] in {"Empty", "Witness"}:
                prove(r["decision"] == base["decision"], "lost a complete proof")
            prove(r["status"] == "ok" or base["status"] != "ok", "lost completed answer")

    def finish(self, tickets):
        prove(not self.prior.readline() and not self.stream.readline(), "unexpected trailing data")
        prove(self.count == tickets, "wrong ticket denominator")
        return dict(
            tickets=tickets,
            archived_matches=self.controls,
            sha256=self.hash.hexdigest(),
            totals=self.totals,
            ids_pairs=self.pairs,
            worst_ids=self.worst,
        )


def verify_deep(stream, tickets):
    with gzip.open(ARTIFACTS / "linear.tsv.gz", "rb") as prior:
        events = Traces(stream, prior)
        for i, case in enumerate(fixtures()):
            original = {row[0] for row in case.settings()}
            for policy, quota, vertices, work in settings(case):
                expected = {
                    arm: predict_deep(case, arm, quota, vertices, work)
                    for arm in DEEP
                    if policy not in original or arm not in ARMS
                }
                for mode in DELIVERIES:
                    rows = {}
                    for arm in DEEP:
                        key = (i, policy, mode, arm)
                        row = events.observe(key, arm not in expected)
                        want = expected.get(arm, dict(reads=0, directory=0))
                        try:
                            linear.check(row, want, quota, rows.get("off"))
                        except ValueError as exc:
                            raise ValueError(f"deep ticket {key}") from exc
                        rows[arm] = row
                    if mode == "ids":
                        events.compare(policy, rows)
        return events.finish(tickets)


def verify_shallow(stream, tickets):
    with gzip.open(ARTIFACTS / "physical.tsv.gz", "rb") as prior:
        events = Traces(stream, prior)
        for i, (_, case) in enumerate(physical.corpus()):
            expected = dict(predictions(case))
            for mode in DELIVERIES:
                rows = {}
                for arm in SHALLOW:
                    key = (i, mode, arm)
                    row = events.observe(key, arm in physical.ARMS)
                    try:
                        physical.check(row, expected[arm])
                    except ValueError as exc:
                        raise ValueError(f"shallow ticket {key}") from exc
                    if arm.startswith("window-"):
                        base = rows[arm[7:]]
                        prove(row["work"] == base["work"], "window changed charged storage work")
                        prove(row["peak"] <= base["peak"], "larger peak on same completed walk")
                    rows[arm] = row
                if mode == "ids":
                    events.compare("all", rows)
        return events.finish(tickets)
