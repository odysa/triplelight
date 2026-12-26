"""Small archived arithmetic checks and generated tapes. No private graph."""

from io import BytesIO
import json
import unittest
from unittest.mock import patch

from ..oracle.cut import minimum
from ..oracle.graph import Cursor, Graph, offline
from ..oracle.replay import simulate
from ..postings.cut import minimum as cell_minimum
from ..postings.model import Prices as Weights, run
from . import prices, subset, test_subset
from .measure import demand_identity


def synthetic(arm):
    # Two distinct sources share a dead cycle. The reverse cursor has
    # enough work to let both forward searches enter it. Include a real
    # return to the seed and a long positive path with an interior meeting.
    graph = Graph(range(1, 20), [(1, 3), (2, 3), (3, 4), (4, 3), *[(i, i + 1) for i in range(5, 18)]])
    demands = [(1, 18), (2, 18), (3, 3), (5, 18), (1, 4), (19, 19)]
    trace = simulate(graph, demands, True, False, arm)
    raw = json.dumps(trace, separators=(",", ":")).encode() + b"\n"
    expected = offline(graph, demands, True, False)
    constraints = expected.meeting if arm == "meeting" else expected.one_sided
    opt = minimum(constraints).cost
    memo = run(graph, demands, True, False, meeting=arm == "meeting", advance=False).stats()
    fields = dict(id="c2rpqs/125", rows=6, pairs=6, sources=5, targets=4,
                  trace_sha256=prices.digest(raw), demand_sha256=demand_identity(trace))
    streams = {}
    for role, roots, adj in zip("fr", zip(*demands), graph.orient(False), strict=True):
        for root in set(roots):
            cursor = Cursor(root, adj)
            stream = streams[role, root] = []
            previous = None
            while not cursor.done:
                stream.append((role, cursor.pending[0], previous))
                previous = cursor.step()
    bills = {}
    for label, (a, b) in prices.PRICES.items():
        best = cell_minimum(streams, constraints, Weights(alpha=a, beta=b))
        bills[label] = prices.score(a * memo["items"] + b * memo["events"], best.cost)
    entry = dict(fields, prices=bills, memo={k: memo[k] for k in prices.METERS})
    item = dict(offset=2, bytes=len(raw), records=1, sha256=fields["trace_sha256"])
    return raw, item, dict(fields, opt=opt), entry


class Prices(unittest.TestCase):
    def test_pinned_prices_for_both_models(self):
        report = prices.historical()
        self.assertFalse(report["private_bytes_checked"])
        for policy, events, cells, opts in (
            ("paired", 668034, 218097, (410929, 38149, 478316, 652060, 1188887)),
            ("meeting", 666578, 217989, (409593, 38149, 477158, 650838, 1188863)),
        ):
            row = report["strategies"][policy]
            self.assertEqual(row["requests"], 10)
            for (name, (a, b)), opt in zip(prices.PRICES.items(), opts, strict=True):
                self.assertEqual(row["prices"][name], prices.score(a * cells + b * events, opt))
            self.assertLessEqual(events, 2 * opts[0])
            self.assertGreater(cells, 5 * opts[1])
            self.assertGreater(events + 4 * cells, 2 * opts[3])
            small = report["sensitivity_excluding_143"][policy]
            self.assertEqual(small["requests"], 9)
            self.assertEqual(small["worst_common_price_ratio"], small["prices"]["cells"]["ratio"])
            self.assertLess(small["prices"]["cells"]["paid"], 2 * small["prices"]["cells"]["historical_opt"])

    def test_equal_tape_does_not_identify_the_query(self):
        for arm in ("paired", "meeting"):
            old = subset.certified(arm)
            a, b = old["c2rpqs/125"], old["c2rpqs/132"]
            for field in ("trace_sha256", "demand_sha256"):
                self.assertEqual(a[field], b[field])
            self.assertNotEqual(a["typed"], b["typed"])
            self.assertNotEqual(a["rows"], b["rows"])
            row = next(r for r in map(json.loads, (prices.CUTS / "wdbench.jsonl").read_bytes().splitlines())
                       if r["id"] == a["id"] and r["model"] == arm)
            with self.assertRaisesRegex(ValueError, "different posting"):
                prices.join(b, row, "cells")
            with self.assertRaisesRegex(ValueError, "open posting"):
                prices.join(a, dict(row, bound=dict(row["bound"], exact=False)), "cells")
            with self.assertRaisesRegex(ValueError, "different posting"):
                prices.join(a, dict(row, demand_sha256="0" * 64), "cells")

    def test_replay_matches_graph_cursors_including_empty_lists_and_cycles(self):
        for arm in ("paired", "meeting"):
            raw, item, request, entry = synthetic(arm)
            self.assertGreater(entry["memo"]["reused"], 0)
            stream = BytesIO(b"x\n" + raw)
            prices.replay(stream, item, request, arm, entry)
            with self.assertRaisesRegex(ValueError, "different event bytes"):
                prices.replay(BytesIO(b"x\n" + raw[:-2] + b" \n"), item, request, arm, entry)
            with self.assertRaisesRegex(ValueError, "different ordered demand"):
                prices.replay(stream, item, dict(request, demand_sha256="0" * 64), arm,
                              dict(entry, demand_sha256="0" * 64))
            with self.assertRaisesRegex(ValueError, "different posting replay"):
                prices.replay(stream, item, request, arm, dict(entry, memo={}))
            with self.assertRaisesRegex(ValueError, "wrong request"):
                prices.replay(stream, item, dict(request, opt=request["opt"] + 1), arm, entry)

    def test_cross_policy_denominator_can_be_arbitrarily_small(self):
        for n in (0, 3, 30):
            s, t, v = 2, 3, 1
            graph = Graph(range(1, 4 + 2 * n), [(s, v), (v, t), *[(s, 4 + i) for i in range(n)],
                                                  *[(4 + n + i, t) for i in range(n)]])
            exact = offline(graph, [(s, t)], True, False)
            self.assertEqual(minimum(exact.meeting).cost, 2)
            self.assertEqual(minimum(exact.one_sided).cost, n + 3)
            for arm, work in (("paired", 2 * (n + 3)), ("meeting", 2)):
                events = simulate(graph, [(s, t)], True, False, arm)["events"]
                self.assertEqual(prices.recount(events)["events"], work)

    def test_events_cannot_skip_an_end_or_the_second_half_of_a_round(self):
        events = simulate(Graph([1, 2], []), [(1, 2)], True, False, "paired")["events"]
        self.assertEqual(prices.recount(events)["items"], 2)
        with self.assertRaisesRegex(ValueError, "incomplete paired round"):
            prices.recount(events[:1])
        events[1][-1] = False
        with self.assertRaisesRegex(ValueError, "inconsistent exhaustion"):
            prices.recount(events)

    def test_no_panel_ratio_with_missing_or_different_records(self):
        fixture = test_subset.Subset()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        for i, row in enumerate(fixture.rows):
            row["crj_tape"].update(offset=i * 3, bytes=3, sha256=prices.digest(b"{}\n"))
        for i, reason in enumerate(("capacity", "unsupported")):
            row = fixture.rows[i]
            row["trace"]["batches"][0].update(reason=reason, fallback=i == 0, eligible=i == 0)
            test_subset.sign(row)
        fixture.rows[2]["crj_tape"]["batches"][0]["trace_omitted"] = True
        fixture.write()
        with self.assertRaisesRegex(ValueError, "private tape"):
            prices.audit(fixture.path, None)
        result = prices.audit(fixture.path, BytesIO(b"{}\n" * 10))
        self.assertEqual(result["evidence"], dict(declined=1, no_single_batch=1, omitted=1, different_transcript=7))
        self.assertEqual(result["requests"][0]["dispatch_reasons"], {"capacity": 1})
        self.assertEqual(result["requests"][1]["dispatch_reasons"], {"unsupported": 1})
        self.assertTrue(all(r["counterfactual"] is None for r in result["requests"]))
        self.assertIsNone(result["counterfactual"]["full_panel"])
        self.assertIsNone(result["counterfactual"]["matched"]["prices"])

    def test_capped_answer_keeps_only_operator_evidence(self):
        fixture = test_subset.Subset()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        raw, item, request, entry = synthetic("paired")
        # Swap only the two archive providers. Use a real W2 ledger,
        # signature, record range and event bytes throughout the check.
        key = request["id"]
        historical = subset.certified("paired")
        old = historical[key]
        old.update({k: entry[k] for k in prices.SHAPE})
        old.update({k: entry["memo"][k] for k in ("events", "edges", "rounds")})
        old["bound"].update(work=old["events"], lower=request["opt"], upper=request["opt"],
                            positive=3, ratio=entry["prices"]["events"]["ratio"])
        offset = 0
        for row in fixture.rows:
            tape = row["crj_tape"]
            if row["case"] != key:
                tape.update(offset=offset, bytes=0, records=0, sha256=prices.digest(b""))
                tape["batches"][0]["trace_omitted"] = True
                continue
            tape.update(item, offset=offset)
            offset += len(raw)
            row["trace"]["batches"][0].update({k: old[k] for k in subset.COUNTS})
            row.update(status="oversized_rows", id_rows=fixture.meta["max_rows"] + 1)
            del row["typed"], row["bytes"]
            test_subset.sign(row)
        fixture.write()
        with (patch.object(subset, "certified", return_value=historical),
              patch.object(prices, "catalog", return_value={("paired", key): entry})):
            result = prices.audit(fixture.path, BytesIO(raw))
        self.assertIsNone(result["counterfactual"]["full_panel"])
        self.assertEqual(result["counterfactual"]["matched"]["requests"], 1)
        self.assertEqual(result["counterfactual"]["matched_with_verified_answer"]["requests"], 0)
