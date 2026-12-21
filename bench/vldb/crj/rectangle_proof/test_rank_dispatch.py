"""Exercise the native accounting reconstruction on mixed-sign reference fixtures."""
from itertools import chain
import unittest

from .activation import evaluate as fixed
from .contact_traces import _prepare
from .live_checks import _instances
from .price_checks import _additional
from .probe_traces import _Replay
from .rank_dispatch import MASKED, replay
from .rank_units import ORDERS
from .ranked import evaluate


class RankDispatch(unittest.TestCase):
    def test_rank_controls_and_full_cell_replay(self):
        cases = 0
        for family, g, a, b, plus, inverse, model in chain(_instances(), _additional()):
            if not (model == "meeting" and plus and a and b and g.known):
                continue
            # Keep both seeded families and all unbalanced grid plans.
            if family == "grid" and len(a) == len(b):
                continue
            left = [(s, i + 2) for i, s in enumerate(a)]
            right = [(t, i + 1) for i, t in enumerate(b)]
            closure = g.closure(a, True, inverse)
            scalar = sum(x * y for s, x in left for t, y in right if t in closure[s])
            transpose = len(a) < len(b)
            rows, columns = (b, a) if transpose else (a, b)
            modes = {**ORDERS, **{name: ORDERS["bits"] for name in MASKED}}
            for policy, rule in modes.items():
                with self.subTest(family=family, case=cases, policy=policy):
                    job = _Replay(g, inverse, transpose)
                    _prepare(job, rows, columns, lambda s, t: (t, s) if transpose else (s, t), True)
                    _, decisions, stats = replay(job, rows, columns, closure, policy)
                    events, visits = [], []
                    opts = dict(inverse=inverse, trace=events, decisions=visits)
                    if policy == "double":
                        trial = fixed(g, left, right, threshold=1, pivots=2, **opts)
                    else:
                        trial = evaluate(g, left, right, **opts, **rule)
                    self.assertEqual(trial.count, scalar)
                    self.assertEqual(visits, [(key[job.row], key[job.anchor], value)
                                              for _, *key, _, value in decisions])
                    projection = [(int("fr".index(role) != job.row), root, v, end)
                                  for _, _, _, role, root, _, v, end in job.events]
                    self.assertEqual(projection, events)
                    for field in ("closed_columns", "closed_rows", "negative_pairs", "future_pairs",
                                  "replaced_pairs", "forward_pairs", "paid", "promotions"):
                        self.assertEqual(stats["contact_" + field], getattr(trial, field))
            cases += 1
        self.assertEqual(cases, 2116)
