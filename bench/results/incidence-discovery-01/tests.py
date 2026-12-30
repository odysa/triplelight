"""Small synthetic checks. No WDBench text, engine or dataset required."""

import itertools
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analysis
import observed
import screen


class Syntax(unittest.TestCase):
    def test_ports(self):
        for left, right in itertools.product("VF", repeat=2):
            direct = "visible" if left == right == "V" else "anchored"
            head = "connector" if left == "V" else "anchored"
            tail = "connector" if right == "V" else "anchored"
            for expr, expected in [
                ("P+", set()),
                ("!P", set()),
                ("P*", {direct}),
                ("(P*|P?)", {direct}),
                ("(P/P*)", {tail}),
                ("(P*/P)", {head}),
                ("^(P*/P)", {tail}),
                ("^(P/P?)", {head}),
                ("P*/P|P/P?", {head, tail}),
                ("((P/P?)/P)", {"connector"}),
                ("((P|P)/P)*", {direct}),
            ]:
                self.assertEqual(screen.marks(expr, left, right), expected, (expr, left, right))

    def test_unknown_forms(self):
        for expr in ("P#", "((P)", "P)/P(", "P/", "|P", "P||P"):
            with self.assertRaises(ValueError):
                screen.marks(expr, "V", "V")

    def test_wildcard_priority(self):
        q = screen.features("V V F . OPTIONAL { V (P8/(P8)*) V . }")
        self.assertTrue(q.wildcard and q.connector)
        self.assertEqual(q.label, "variable_predicate")
        self.assertEqual(q.mentions, (2,))
        self.assertEqual(screen.features("V (P1/P2*) F").label, "other_nullable")
        self.assertEqual(screen.features("F (P1/P2*) V").label, "open_nullable")
        self.assertEqual(screen.features("V !P1 V").label, "other")

    def test_projection(self):
        forms = [screen.features(x) for x in ("F V V", "V (P1/P1/P2) V")]
        raw = screen.encode(forms)
        self.assertEqual(screen.decode(raw, 2), forms)
        for wrong in (raw.replace(b"2,1", b"1,2"), raw.replace(b"\n2\t", b"\n1\t"), raw[:-1]):
            with self.assertRaises(ValueError):
                screen.decode(wrong, 2)


class Accounting(unittest.TestCase):
    def test_frame_bound(self):
        sizes = [101, 89, 30, 11]
        for k in range(1, 5):
            for weights in itertools.combinations_with_replacement([1, 2, 3], k):
                for repeat in (False, True):
                    brute = max(
                        sum(s * (w if repeat else 1) for s, w in zip(order, weights, strict=True))
                        for order in itertools.permutations(sizes, k)
                    )
                    self.assertEqual(
                        analysis.envelope(sizes, sorted(weights, reverse=True), repeat), brute
                    )

    @staticmethod
    def sample(value):
        return {k: value for k in ("rss_bytes", "anon_bytes", "io_read_bytes", "rchar_bytes")}

    def test_process_boundary(self):
        ok = dict(
            issued=True, start=1, delivery_unknown=False, guard=None, status="ok", aborted=False
        )
        rows = [
            dict(ok, memory=self.sample(500)),
            dict(
                ok,
                memory=None,
                status="client_timeout",
                wire_status="client_timeout",
                aborted=True,
                native_ns=None,
            ),
            dict(ok, start=2, memory=self.sample(80)),
        ]
        sweep = dict(
            segments=[
                dict(
                    start=1,
                    ready=True,
                    ready_memory=self.sample(12),
                    last_memory=self.sample(704),
                    reason="client_timeout",
                ),
                dict(start=2, ready=True, ready_memory=self.sample(19)),
            ]
        )
        events = observed.windows(sweep, rows)
        self.assertEqual([x["reads"] for x in events], [488, 204, 61])
        self.assertEqual(events[-1]["state"], "after_client_timeout")
        for change in (dict(start=1), dict(memory=self.sample(3))):
            with self.assertRaises(ValueError):
                observed.windows(sweep, [*rows[:2], rows[2] | change])
        with self.assertRaises(ValueError):
            observed.windows(sweep, [rows[0], rows[1] | dict(native_ns=3), rows[2]])

    def test_missing_terminal_sample(self):
        sweep = dict(
            segments=[
                dict(
                    start=1,
                    ready=True,
                    ready_memory=self.sample(5),
                    last_memory=None,
                    reason="transport_error",
                )
            ]
        )
        stop = dict(start=1, issued=True, memory=None, status="transport_error", aborted=True)
        tail = dict(status="unissued", issued=False)
        events = observed.windows(sweep, [stop, tail], partial=True)
        self.assertNotIn("reads", events[0])
        with self.assertRaises(ValueError):
            observed.windows(sweep, [stop, tail, stop], partial=True)


if __name__ == "__main__":
    unittest.main()
