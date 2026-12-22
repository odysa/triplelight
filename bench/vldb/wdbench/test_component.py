"""Public controls and tamper checks. No WDBench graph is opened."""

from collections import Counter, defaultdict
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import io
import json
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from component_driver import METRICS, exchange, header
from component_plan import (
    ARMS,
    BYTES,
    CAP,
    RESULTS,
    STORE,
    digest,
    fixtures,
    registration,
    stamp,
    tickets,
)
from component_report import frames, inspect, summary, totals, typed_fixture
from component_verify import check_public
from run import check_body


def scan_fixture(f):
    # A materialized graph oracle over the generated RDF labels. Follow
    # predecessor sets to a fixed point and preserve leading-edge bags.
    index = defaultdict(set)
    for row in f.graph().decode().splitlines():
        s, p, o, dot = row.split()
        if dot != ".":
            raise ValueError("malformed generated input")
        index[p[5:-1]].add((s[5:-1], o[5:-1]))
    closure = {"v0"}
    while (larger := closure | {x for x, y in index["q"] if y in closure}) != closure:
        closure = larger
    centers = [c for c, x in index["p"] if x in closure] if f.pattern != "direct" else list(closure)
    leaves = defaultdict(list)
    for c, x in index["l"]:
        leaves[c].append(x)
    return [
        (c, leaf, z)
        for c in centers
        if (c, "A") in index["f"] and ("B", c) in index["h"]
        for leaf in leaves[c]
        for s, z in index["g"]
        if s == "s"
    ]


def document(rows):
    names = ["x", "leaf", "z"]
    bindings = [
        {key: {"type": "uri", "value": "urn:" + value} for key, value in zip(names, row, strict=True)}
        for row in rows
    ]
    return json.dumps({"head": {"vars": names}, "results": {"bindings": bindings}}).encode()


def stub():
    return dict(
        status="ok",
        decision="empty",
        validation="ok",
        rows=0,
        size=100,
        typed=typed_fixture(next(fixtures())),
        metrics=dict.fromkeys(METRICS, 0) | dict(vertices=1, work=2, lookups=1, closure=1),
    )


class Component(unittest.TestCase):
    def test_grid_balance_and_independent_synthetic_answers(self):
        plan = registration()
        self.assertEqual(plan, json.loads((RESULTS / "plan.json").read_bytes()))
        self.assertEqual((plan["real_attempts"], plan["synthetic_attempts"]), (160, 352))
        for n, reps in [(20, 1), (22, 2)]:
            grid = list(tickets(n, reps))
            self.assertEqual(len(set(grid)), 8 * n * reps)
            for i in range(n):
                self.assertEqual(Counter(t[3] for t in grid if t[1] == i), dict.fromkeys(ARMS, 2 * reps))
        for f in fixtures():
            known = scan_fixture(f)
            self.assertEqual(sorted(known), sorted(f.answer()))
            verified = check_body(document(known), {"x", "leaf", "z"}, CAP, len(known))
            self.assertEqual(verified["typed"], typed_fixture(f))

    def test_partial_and_malformed_frames(self):
        text = b"SELECT * WHERE { }"
        row = stub()
        body = document([])
        fields = " ".join(str(row["metrics"][k]) for k in METRICS)
        frame = f"ok 0 {len(body)} empty {fields}\n".encode()
        for reply in [
            frame[:-1],
            b"ok 0 0 empty\n",
            frame.replace(b"ok", b"timeout"),
            frame.replace(b"ok 0", b"ok -1"),
        ]:
            with self.assertRaises(ValueError):
                header(reply)
        for payload in [body, body[:-1]]:
            proc = SimpleNamespace(stdin=io.BytesIO(), stdout=io.BytesIO(frame + payload))
            if payload == body:
                r = exchange(proc, "ids", "aligned", text, {"x", "leaf", "z"})
                self.assertEqual(r["typed"], row["typed"])
            else:
                with self.assertRaises(ValueError):
                    exchange(proc, "ids", "aligned", text, {"x", "leaf", "z"})

    def test_every_ledger_boundary_is_checked(self):
        row = stub()
        self.assertFalse(inspect(row, "aligned"))
        self.assertTrue(inspect(row, "off"))
        for k, v in [
            ("work", 65537),
            ("vertices", 4097),
            ("frontier", 25),
            ("peak", BYTES + 1),
            ("saturated", 1),
            ("reserved", 1),
            ("spill", 1),
            ("live", 1),
            ("materialized", 1),
        ]:
            bad = deepcopy(row)
            bad["metrics"][k] = v
            self.assertTrue(inspect(bad, "aligned"), k)
        for decision in ["vertex_limit", "work_limit", "aborted"]:
            self.assertTrue(inspect(row | dict(decision=decision), "tiny"))

    def test_real_pool_masks_small_values_and_maxima(self):
        rows = [stub() for _ in range(3)]
        self.assertIsNone(totals(rows[:2], True)["totals"]["work"])
        self.assertEqual(totals(rows, True)["totals"]["work"], 4)
        self.assertEqual(totals(rows, False)["totals"]["work"], 6)
        self.assertTrue(all(v is None for v in totals(rows, True)["maxima"].values()))

    def test_refusal_coverage_and_reordering(self):
        # Deliberately simulate a fully unavailable worker. Retain all
        # 160 tickets, including unattempted calls, and validate totals.
        plan = registration()
        source = []
        for group, n in plan["groups"].items():
            source.extend((SimpleNamespace(query=b"synthetic"), group, []) for _ in range(n))
        rows = [
            dict(
                status="disk_guard",
                ticket=list(t),
                cohort=source[t[1]][1],
                opening=f"{i:064x}",
                query=digest(b"synthetic"),
            )
            for i, t in enumerate(tickets(20, 1))
        ]
        meta = dict(
            plan=stamp(plan),
            worker="f" * 40,
            runner="e" * 40,
            binary="a" * 64,
            store_before=STORE,
            store_after=STORE,
        )
        raw = dict(metadata=meta, samples=rows, processes=[])
        result = summary(raw, source)
        check_public(result)
        result["cells"]["controls/ids/off"]["tickets"] -= 1
        with self.assertRaises(ValueError):
            check_public(result)
        rows[0], rows[1] = rows[1], rows[0]
        with self.assertRaises(ValueError):
            frames(raw, source)


if __name__ == "__main__":
    unittest.main()
