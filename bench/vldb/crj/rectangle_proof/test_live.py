"""Exercise live-anchor skips, grouping, fallthrough and checked arithmetic."""
import unittest

from .contact_traces import _certificate, _exceptions, _prepare
from .live_checks import verify
from .probe_traces import _Replay
from .reserve import evaluate
from .walks import Snapshot


class LiveAnchors(unittest.TestCase):
    def test_untouched_star_row_and_inverse_closure(self):
        graph = Snapshot(range(4), [(v, 1) for v in range(4)])
        a, b, c, eligible, exact = verify(graph, (0, 1, 2, 3), (1, 3), False, True, "direct")
        self.assertTrue(eligible)
        self.assertFalse(a.certified)
        self.assertEqual((b.count, b.unopened, b.explicit, b.events), (22, 1, 0, 6))
        self.assertEqual((c.count, c.unopened, c.explicit, c.events), (22, 1, 0, 6))
        self.assertEqual(exact, 4)

    def test_reverse_hits_charge_once_per_column(self):
        graph = Snapshot(range(6), [(4, 0), (4, 1)])
        rows, columns = (2, 3, 4), (0, 1)
        source = [(s, 5) for s in rows]
        target = [(0, 2), (1, 3)]
        result = evaluate(graph, source, target, policy="live", model="meeting")
        self.assertEqual((result.unopened, result.count, result.explicit), (1, 25, 0))

        def pair(s, t):
            return s, t

        worker = _Replay(graph, False, False)
        stats = _prepare(worker, rows, columns, pair, True)
        self.assertEqual(stats, dict(visits=2, retired=0, unopened=1, reverse_pairs=2))
        self.assertTrue(_certificate(worker, rows, columns, pair, True)[0])
        self.assertEqual(_exceptions(worker, rows, columns, pair), [])

    def test_grouping_can_increase_purchases(self):
        # Case 4230, the first loss on the three-vertex grid.
        mask = 4230 // 30
        graph = Snapshot(range(3), [divmod(i, 3) for i in range(9) if mask >> i & 1])
        _, live, grouped, _, optimum = verify(graph, tuple(range(3)), tuple(range(3)),
                                              True, False, "direct")
        self.assertEqual((optimum, live.events, grouped.events), (16, 26, 28))
        self.assertEqual((live.explicit, grouped.explicit), (9, 5))

    def test_group_credit_after_exclusions_and_budget_failure(self):
        graph = Snapshot(range(6), [(0, 2), (2, 3), (4, 5)])
        source = [(0, 1)]
        target = [(3, 7), (5, (1 << 64) - 1)]
        run = evaluate(graph, source, target, policy="groups", model="meeting", transpose=True)
        self.assertEqual(run.count, 7)
        run = evaluate(graph, source, target, policy="groups", model="meeting", transpose=True, budget=2)
        self.assertEqual((run.failure, run.count), ("budget", None))
        graph = Snapshot(range(6), [(0, 2), (2, 3), (2, 5)])
        run = evaluate(graph, source, target, policy="groups", model="meeting", transpose=True)
        self.assertEqual((run.failure, run.count), ("overflow", None))
