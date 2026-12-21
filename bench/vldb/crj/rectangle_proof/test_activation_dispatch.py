"""Cross-check the explicit activation tracer against the implicit reference."""
from itertools import chain
import unittest

from .activation import evaluate
from .activation_dispatch import replay
from .contact_traces import _prepare
from .live_checks import _instances
from .price_checks import _additional
from .probe_traces import _Replay


class ActivationDispatch(unittest.TestCase):
    def test_positive_and_negative_skips_at_their_actual_ordinal(self):
        runs = 0
        for family, graph, a, b, plus, inverse, model in chain(_instances(), _additional()):
            if not (plus and model == "meeting" and a and b and graph.known):
                continue
            left = [(s, i + 2) for i, s in enumerate(a)]
            right = [(t, i + 1) for i, t in enumerate(b)]
            closure = graph.closure(a, True, inverse)
            expected = sum(x * y for s, x in left for t, y in right if t in closure[s])
            transpose = len(a) < len(b)
            rows, columns = (b, a) if transpose else (a, b)
            for policy in ("frontier", "pivot"):
                with self.subTest(family=family, case=runs, policy=policy):
                    job = _Replay(graph, inverse, transpose)
                    _prepare(job, rows, columns, lambda s, t: (t, s) if transpose else (s, t), True)
                    _, decisions, counters = replay(job, rows, columns, closure, policy)
                    events, visits = [], []
                    result = evaluate(graph, left, right, inverse=inverse, threshold=1,
                                      pivots=int(policy == "pivot"), trace=events, decisions=visits)
                    self.assertEqual(expected, result.count)
                    actual = [(key[job.row], key[job.anchor], value) for _, *key, _, value in decisions]
                    self.assertEqual(visits, actual)
                    projected = [(int("fr".index(tag) != job.row), root, v, done)
                                 for _, _, _, tag, root, _, v, done in job.events]
                    self.assertEqual(events, projected)
                    self.assertEqual(counters["ordinal_checks"], result.scanned)
                    for field in counters.keys() - {"ordinal_checks", "jump_bytes", "index_bytes", "jump_limited"}:
                        self.assertEqual(counters[field], getattr(result, field), field)
                runs += 1
        self.assertEqual(runs, 8328)
