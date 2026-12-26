"""Compare every reported interval to full, untruncated prefix enumeration."""
import copy
from io import BytesIO
from itertools import product
import json
import unittest
from unittest.mock import patch

from ...wdbench.prepare import digest
from ..oracle.graph import Graph, LimitExceeded
from ..oracle.replay import simulate
from ..prefixes.measure import demand_identity
from ..prefixes.refine import Budget
from . import panel
from .examples import profiles
from .tape import inspect
from .test_budget import enumerate_all


def example(policy):
    graph = Graph(range(1, 11), [(1, 3), (2, 3), (3, 4), (7, 5), (8, 5), (9, 5), (10, 6)])
    return simulate(graph, [(1, 5), (2, 6)], True, False, policy)


class Finite(unittest.TestCase):
    def test_known_cells_buy_more_alternatives(self):
        for policy in ("paired", "meeting"):
            trace = example(policy)
            receipt = inspect(trace, caps=(6, 7, 8))
            self.assertEqual((receipt["events"], receipt["cells"]), (16, 15))
            self.assertEqual(receipt["additional_cached_deliveries"], 2)
            low, medium, high = receipt["budgets"]
            self.assertEqual(low["status"], "infeasible")
            self.assertEqual(medium["status"], "exact")
            self.assertEqual(medium["plans"], {"cached": (10, 7)})
            self.assertEqual((high["status"], high["upper_events"]), ("exact", 8))
            stopped = inspect(trace, caps=(7,), budget=Budget(extra_events=0))
            self.assertTrue(stopped["stopped_at_extra_limit"])
            self.assertEqual(stopped["budgets"][0]["status"], "unknown")

    def test_full_completions_sandwiched(self):
        rows = list(product((1, 2), repeat=2))
        for mask, inverse, plus in product(range(16), (False, True), (False, True)):
            graph = Graph((1, 2), [edge for i, edge in enumerate(rows) if mask >> i & 1])
            tapes, batch = profiles(graph, rows, inverse=inverse, plus=plus)
            for mode, cert in (("paired", batch.one_sided), ("meeting", batch.meeting)):
                points = set(enumerate_all(tapes, cert))
                trace = simulate(graph, rows, plus, inverse, mode)
                receipt = inspect(trace, caps=range(len(trace["events"]) + 1))
                for row in receipt["budgets"]:
                    feasible = [e for e, u in points if u <= row["cap"]]
                    if row["status"] == "infeasible":
                        self.assertFalse(feasible)
                    if feasible:
                        self.assertLessEqual(row["lower_events"], min(feasible))
                    for point in row.get("plans", {}).values():
                        self.assertIn(point, points)
                        self.assertLessEqual(point[1], row["cap"])
                    if row["status"] == "exact":
                        self.assertEqual(row["upper_events"], min(feasible))

    def test_refuse_malformed_or_oversized(self):
        trace = example("meeting")
        for field, value in ((0, 42), (5, 0), (7, True)):
            bad = copy.deepcopy(trace)
            bad["events"][0][field] = value
            with self.assertRaises(ValueError):
                inspect(bad)
        bad = copy.deepcopy(trace)
        bad["events"][14][6] = 99
        with self.assertRaisesRegex(ValueError, "inconsistent posting"):
            inspect(bad)
        for budget in (Budget(events=15), Budget(pairs=1), Budget(intersections=0)):
            with self.assertRaises(LimitExceeded):
                inspect(trace, budget=budget)

    def test_panel_preserves_denominator_without_ids(self):
        # The subset verifier's own tests cover the actual pins. Here a
        # simulated successful audit lets the adapter exercise synthetic bytes.
        record = json.dumps(example("paired")).encode() + b"\n"
        sample = dict(offset=0, records=1, bytes=len(record))
        raw = [dict(case=k, crj_tape=sample) for k in ("eligible", "oversized", "missing")]
        request = dict(status="ok", evidence="identical_transcript", trace_sha256=digest(record), opt=8,
                       demand_sha256=demand_identity(example("paired")),
                       pairs=2, events=16)
        requests = [dict(request, id=row["case"]) for row in raw]
        requests[1]["events"] = 100000
        requests[2]["evidence"] = "omitted"
        manifest = dict(panel="crj", strategy="paired", private_bytes_checked=True, requests=requests)
        with patch.object(panel.subset, "audit", return_value=manifest), \
                patch.object(panel.subset, "load", return_value=({}, raw)):
            report = panel.audit(None, BytesIO(record))
            self.assertEqual(report["inspections"], dict(priced=1, trace_limit=1, outside_verified_tapes=1))
            self.assertNotIn("lengths", json.dumps(report))
            with self.assertRaisesRegex(ValueError, "changed transcript"):
                panel.audit(None, BytesIO(b"!" + record[1:]))
            requests[1]["events"] = 16
            report = panel.audit(None, BytesIO(record), expanded=True)
            self.assertEqual(report["inspection_limits"]["extra_events"], 500000)
            self.assertEqual(report["inspection_limits"]["bytes"], 128 << 20)
            self.assertEqual(report["inspections"], dict(priced=2, outside_verified_tapes=1))
