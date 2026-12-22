"""Retain failed attempts and distinguish projected masses from exact sizes."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from . import assignments, diagnosis as d
from .test_assignments import generated
from .test_coefficients import LINE, ITEM
from ..wildcard.chain_receipts import Bound
from factor_diagnostic import encoded, write
from factor_panel import expected_document
from factor_scope import digest


def body(n):
    return encoded(expected_document(n))


class Reconciliation(unittest.TestCase):
    def test_type_and_range(self):
        for n in (0, 1 << 64, 1 << 83, (1 << 128) - 1):
            self.assertEqual(d.scalar(body(n)), n)
        for n in (-1, 1 << 128, "05", "+1", "3.1"):
            self.assertIsNone(d.scalar(body(n)))
        self.assertIsNone(d.scalar(body(0).replace(b"#integer", b"#int")))

    def test_coefficients_and_scalar(self):
        bounds = Bound("interval", 9, 45, dict(cells=[0, 1, 1, 1], lower=9, upper=45))
        packet = dict(query=digest(ITEM.query), mode="chains", reply=dict(status="ok", id_rows=1),
                      shutdown="complete", body=body(29).hex(), samples=[])
        with TemporaryDirectory() as path, patch.object(d.experiment, "memory", return_value={"peak_reserved_bytes": 80}):
            root = Path(path)
            trace = root / "trace"
            trace.write_bytes(LINE)
            def check():
                return d.verify(root, "chains", ITEM, packet, bounds, {ITEM.key: (3, 5)}, {})
            row = check()
            self.assertEqual(row["selection"], "accepted")
            self.assertEqual(row["answer"], "consistent")
            self.assertEqual(row["correction"], 20)
            packet["body"] = body(28).hex()
            self.assertEqual(check()["answer"], "contradiction")
            trace.write_bytes(LINE + b"\n" + LINE)
            self.assertEqual(check()["selection"], "invalid_trace")
            packet["shutdown"] = "failed"
            self.assertEqual(check()["answer"], "unavailable")

    def test_propagate_early_cutoff(self):
        groups = generated()
        plan = assignments.lock(groups, "0" * 40)
        refs = {j.key: Bound("floor", 1, None, None) for items in groups.values() for j in items}
        phases = {k: dict(blocked="window", assigned=2 * len(v)) for k, v in groups.items()}
        record = dict(worker=dict(revision="0" * 40, sha256="f" * 64), phases=phases)
        with TemporaryDirectory() as path:
            root = Path(path)
            write(root / "schedule.json", plan)
            write(root / "complete.json", record)
            _, rows = d.replay(root, plan, groups, refs, {}, {})
            self.assertEqual(len(rows), 146)
            self.assertEqual({r["status"] for r in rows.values()}, {"blocked_window"})
            for key, items in groups.items():
                summary = d.summarize(key, items, rows, refs)
                self.assertEqual(summary["paired"]["agreement"], {"incomplete": len(items)})
            for label in ("space", "incomplete", "removed"):
                phases["multiple"]["blocked"] = label
                (root / "complete.json").write_bytes(encoded(record))
                with self.assertRaises(ValueError):
                    d.replay(root, plan, groups, refs, {}, {})
