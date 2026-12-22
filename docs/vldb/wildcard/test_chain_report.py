"""Audit incomplete controls, typed outputs, independent sizes and blocked assignments."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from . import chain_receipts as audit, chain_report as report, charge, experiment
from .test_experiment import costly
from ..output_limits.costs import Proof
from budget_report import FIELDS
from factor_diagnostic import write
from factor_panel import expected_document
from factor_scope import digest


def expected(n):
    return json.dumps(expected_document(n)).encode().hex()


def evidence(n=4):
    return audit.bounds(Proof("prior", n, False), 0, dict(lower=3, upper=6, cells=[0, 3]))


def job(binary=0):
    return experiment.Job("synthetic", b"original", binary, 1, 0, False, False)


def work(mode):
    if mode == "chain":
        return costly(6, 0)
    direct = 0 if mode == "chain-reverse" else 4
    return dict(costly(direct, 5), reverse_finished=1, owners=1, heavy=1, parents=1, qualified=1)


def trace(mode):
    head = charge.PREFIX + b"patterns=0 in=1 out=1 us=1 "
    fields = dict(work(mode), policy=experiment.POLICIES[mode], packed=int(mode == "packed"), outcome="accepted")
    return head + " ".join(f"{name}={n}" for name, n in fields.items()).encode() + b"\n"


class Bounds(unittest.TestCase):
    def test_independent_sources(self):
        interval = evidence(None)
        self.assertEqual(interval.judge(3), "consistent")
        self.assertEqual(interval.judge(4), "consistent")
        self.assertEqual(interval.judge(7), "contradiction")
        self.assertEqual(evidence().judge(4), "exact")
        self.assertEqual(evidence().judge(3), "contradiction")
        self.assertEqual(evidence().compare(job(), work("chain")), "unit_counts")
        self.assertEqual(evidence().compare(job(1), work("chain")), "weighted_support")
        self.assertEqual(evidence().compare(job(), dict(work("chain"), tail=3)), "different_tail")
        self.assertEqual(evidence().compare(job(1), dict(work("chain"), missing=1)), "different_support")
        self.assertEqual(evidence().compare(job(), dict(work("chain"), edges=2)), "different_mass")
        for n in (2, 7):
            with self.assertRaises(ValueError):
                evidence(n)
        with self.assertRaises(ValueError):
            audit.bounds(Proof("prior", 4, False), 0, additional=3)
        with self.assertRaises(ValueError):
            audit.bounds(Proof("prior", 4, False), 5)

    def test_only_full_canonical_integers(self):
        reply = dict(status="ok", id_rows=1)
        for k, name in [(4, "exact"), (3, "contradiction")]:
            self.assertEqual(audit.outcome(reply, "complete", expected(k), evidence()), (name, k))
        for key in (True, 0, 2, None):
            self.assertEqual(audit.outcome(dict(reply, id_rows=key), "complete", expected(4), evidence())[0],
                             "wrong_scalar")
        self.assertEqual(audit.outcome(reply, "failed", expected(4), evidence())[0], "unavailable")
        for n in ("04", -1, 1 << 64):
            self.assertEqual(audit.outcome(reply, "complete", expected(n), evidence())[0], "wrong_scalar")
        record = dict(status="storage_error")
        self.assertEqual(audit.overflow(record, evidence()), "contradiction")
        self.assertEqual(audit.overflow(record, audit.Bound("floor", 1 << 64, None, None)), "proved")
        self.assertEqual(audit.overflow(record, audit.Bound("floor", 0, None, None)), "unverified")

    def test_changes_in_root_source(self):
        row = dict(selection="accepted", logical=work("chain-race"))
        altered = dict(row, logical=dict(row["logical"], counts=20))
        self.assertEqual(report.packed_check(row, altered), "different")
        altered["logical"].update(root_requests=1, root_keys=2)
        self.assertEqual(report.packed_check(row, altered), "accepted")
        altered["logical"]["parents"] += 1
        self.assertEqual(report.packed_check(row, altered), "different")
        self.assertEqual(report.packed_check(row, {}), "partial")


def capture(folder, stop=False):
    """A complete, small private protocol with two optional stages."""
    phases = {name: dict(controls=list(modes), attempts=len(modes)) for name, modes in experiment.STAGES.items()}
    plan = dict(worker="a" * 40, store="b" * 64, triples=12, phases=phases)
    write(folder / "schedule.json", plan)
    worker = dict(revision=plan["worker"], sha256="3" * 64)
    source = dict(triples=12, manifest=plan["store"])
    summary = {}
    for name, modes in experiment.STAGES.items():
        if stop and name != "primary":
            summary[name] = dict(blocked="incomplete", assigned=len(modes))
            continue
        group = folder / name
        group.mkdir()
        write(group / "schedule.json", experiment.stage(plan, name))
        write(group / "complete.json", dict(worker=worker, source=source))
        counts = {"ok": len(modes)} if not stop else {"ok": 1, "window": 2}
        for i, mode in enumerate(modes):
            path = group / f"{i:03}"
            packet = dict(query=digest(job().query), mode=mode)
            if stop and i > 0:
                write(path.with_suffix(".json"), dict(packet, reply=dict(status="window")))
                continue
            path.mkdir()
            (path / "trace").write_bytes(trace(mode) if mode != "off" else b"")
            report = dict.fromkeys(FIELDS, 0)
            report.update(v=1, request=1, admitted_bytes=100, peak_reserved_bytes=100, limit_bytes=1 << 30,
                          force_rows=None, saturated=False)
            (path / "budget-1").write_text(json.dumps(report))
            reply = dict(status="ok", id_rows=1)
            write(path.with_suffix(".json"), dict(packet, reply=reply, shutdown="complete",
                                                  body=expected(4), samples=[[10, 11], None, [12, 11]]))
        summary[name] = dict(blocked=None, assigned=len(modes), statuses=counts)
    write(folder / "complete.json", dict(worker=worker, phases=summary))
    return plan


class Replay(unittest.TestCase):
    def test_full_and_truncated(self):
        roster = [job()]
        refs = {job().key: evidence()}
        with TemporaryDirectory() as d:
            location = Path(d)
            plan = capture(location)
            _, lookup = report.restore(location, roster, plan, refs)
            result = report.summarize(roster, refs, lookup)
            self.assertEqual(result["probes"]["prices"]["exact"]["race"], 19)
            self.assertEqual(result["probes"]["packed"], {"unrequested": 1})
            self.assertEqual(result["all_modes"], {"exact": 1})
            self.assertEqual(result["modes"]["chain"]["process"]["growth_rss"]["median"], 2)
            self.assertEqual(result["modes"]["chain"]["support"], {"unit_counts": 1})
            (location / "primary/001/trace").write_bytes(charge.PREFIX)
            _, lookup = report.restore(location, roster, plan, refs)
            result = report.summarize(roster, refs, lookup)
            self.assertEqual(result["probes"]["comparisons"], {"incomplete": 1})
            self.assertEqual(result["modes"]["chain-reverse"]["selections"], {"invalid_trace": 1})
            with self.assertRaises(ValueError):
                report.restore(location, [experiment.Job("synthetic", b"bad", 0, 1, 0, False, False)], plan, refs)

    def test_stop_preserves_all_assignments(self):
        roster = [job()]
        refs = {job().key: evidence()}
        with TemporaryDirectory() as d:
            path = Path(d)
            plan = capture(path, stop=True)
            _, lookup = report.restore(path, roster, plan, refs)
            data = report.summarize(roster, refs, lookup)
            self.assertEqual(len(lookup), 5)
            self.assertEqual(data["all_modes"], {"incomplete": 1})
            self.assertEqual(data["modes"]["packed"]["outcomes"], {"blocked_incomplete": 1})
            (path / "packed").mkdir()
            with self.assertRaises(ValueError):
                report.restore(path, roster, plan, refs)
