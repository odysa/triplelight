"""Physical closure, bounded negative scans and acyclic verdict citations."""
from copy import deepcopy
import unittest

from ..oracle.graph import Graph, offline
from .relay import CITED, PACE, WINDOW, run
from .relay_dispatch import BUILDS, WORKERS, compare, read_ledger, report, validate_predictions
from .report import RESULTS, lines


class Frontiers(unittest.TestCase):
    def check_both_directions(self, graph, rows, mode):
        truth = offline(graph, rows, True, False).decisions
        counts, observed = run(graph, rows, True, False, mode)
        self.assertEqual(truth, observed)
        reverse, transposed = run(graph, [(t, s) for s, t in rows], True, True, mode)
        self.assertEqual(truth, {(t, s): value for (s, t), value in transposed.items()})
        return counts, reverse

    def test_positive_citation_after_meeting(self):
        # 0 -> 1 -> 2 -> 3. First demand meets at 2. Reverse blockers
        # delay the next ordinary meeting long enough to cite that answer.
        edges = [(0, 1), (1, 2), (2, 3)] + [(v, 3) for v in range(4, 12)]
        g = Graph(range(12), edges)
        for mode in ("cited4", "cited16"):
            for c in self.check_both_directions(g, [(1, 3), (0, 3)], mode):
                self.assertEqual((c.citation_yes, c.relayed, c.rounds), (1, 1, 3))
            for c in self.check_both_directions(g, [(0, 3), (1, 3)], mode):
                self.assertEqual(c.citation_yes, 0)
                self.assertGreater(c.unopened_misses, 0)

    def test_negative_citation_after_guard(self):
        # Root 2 exhausts, allowing 1's remaining exit to be sealed.
        # 1 never exhausts, but its earlier verdict can now seal 0.
        edges = [(0, 1), (1, 2)] + [(v, 3) for v in range(5, 15)]
        g = Graph(range(15), edges)
        for mode in ("cited4", "cited16"):
            for c in self.check_both_directions(g, [(2, 4), (1, 3), (0, 3)], mode):
                self.assertEqual((c.citation_no, c.sealed, c.rounds), (1, 2, 5))

    def test_a_truncated_frontier_cannot_prove_a_negative(self):
        for mode, width in (WINDOW | CITED).items():
            hidden, t = 4*width+6, 4*width+7
            edges = [(0, v) for v in range(1, width+1)] + [(0, hidden), (hidden, t)]
            edges += [(v, t) for v in range(width+1, hidden)]
            g = Graph(range(t+1), edges)
            rows = [(v, v) for v in range(1, width+1)] + [(0, t)]
            for c in self.check_both_directions(g, rows, mode):
                self.assertEqual(c.rounds, 3*width+3)
                self.assertEqual(c.events, 2*c.rounds+c.assisted)
                self.assertLessEqual(c.assisted*PACE.get(mode, 1), c.exposures)


class Dispatch(unittest.TestCase):
    folder = RESULTS / "relay"

    def test_complete_workers(self):
        totals = report(self.folder)
        self.assertEqual(set(totals), {m for _, modes in WORKERS.values() for m in modes}
                         | {f"skip-{m}" for m in CITED})
        self.assertEqual(totals["guarded"]["events"], 345052)
        for m in CITED:
            self.assertEqual(totals[m]["events"], totals[f"skip-{m}"]["events"])
            self.assertEqual(totals[m]["citation_miss"] - totals[f"skip-{m}"]["citation_miss"],
                             totals[m]["unopened_misses"])

    def test_forecasts_are_exact_and_public(self):
        rows = lines(self.folder / "predictions.jsonl")
        with self.assertRaises(ValueError):
            validate_predictions(rows[:-1])
        for key in ("sources", "unopened_misses"):
            altered = deepcopy(rows)
            p = next(row["predictions"]["cited4"] for row in altered if row["model"] == "meeting")
            p[key] += 10**9
            with self.assertRaises(ValueError):
                validate_predictions(altered)
        for arm in BUILDS:
            ledger = read_ledger(self.folder / f"{arm}.jsonl")
            for field in ("sources", "relayed", "rounds", "typed", "local_path"):
                altered = deepcopy(ledger)
                row = altered["runs"][0]
                if field == "typed":
                    row[field][0] += 1
                else:
                    row[field] = row.get(field, 0)+1
                with self.assertRaises(ValueError):
                    compare(arm, altered, rows)
