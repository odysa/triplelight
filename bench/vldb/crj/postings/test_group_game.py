"""Independent checks of sparse and reverse-sign placement bounds."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from . import group_effect, group_game, group_locations as panel, mask_locations as old


class ChargedGroups(unittest.TestCase):
    def test_price_moves_the_uniform_optimum_to_the_other_endpoint(self):
        for fixed in (True, False):
            # Whole groups cost 24 probes and 24 word reads in aggregate.
            # A partial trial costs 30 probes and 22 reads.
            for price, total in [(1, 48), (5, 140)]:
                case = 3, (2, 2, 2), 1, price, fixed
                regret, whole, partial = group_game.prediction(*case)
                self.assertEqual(whole < partial, price == 1)
                self.assertEqual(min(whole, partial), total)
                for resident in (1, None):
                    self.assertEqual(group_game.optimum(*case, resident), (regret, total))

    def test_sparse_incumbent_and_counterexample_to_forced_exhaustion(self):
        sparse = 4, (3, 0, 3, 3), 0, 1, False
        regret, whole, _ = group_game.prediction(*sparse)
        self.assertEqual(group_game.optimum(*sparse, 1), (regret, whole))
        # With one more probe, paid reads of just three incumbent
        # words can fit. The strict forcing premise is essential.
        with self.assertRaises(ValueError):
            group_game.prediction(4, (3, 0, 3, 3), 1, 1, False)
        with self.assertRaises(ValueError):
            group_game.prediction(4, (4, 3, 2), 0, 1, True)

    def test_closed_form_sums_and_worst_cases_match_every_registered_rank(self):
        for m in panel.PANEL.sizes:
            count, _, _, _, credit = panel.parameters(m)
            worst, full, limited = group_game.prediction(30, count, credit, 1, True)
            costs = [0, 0, 0]
            maximum = [0, 0, 0]
            for _, n, i in panel.PANEL.locations():
                if n != m:
                    continue
                metrics, ranks = panel.ranks(m, i)
                if m in old.SIZES:
                    inherited, controls = old.ranks(m, i)
                    self.assertEqual(metrics, inherited)
                    self.assertEqual(ranks[:2], [controls[0], controls[-1]])
                for j, charge in enumerate(ranks):
                    costs[j] += sum(charge)
                    maximum[j] = max(maximum[j], sum(charge)-sum(ranks[0]))
            self.assertEqual(costs[1:], [limited, full])
            self.assertEqual(maximum[1:], [worst, worst])
            self.assertLess(full, limited)

    def test_unmodified_old_control_and_changed_counters(self):
        path = panel.DIRECTORY / "locations.jsonl"
        report = group_effect.effects(path)
        self.assertEqual(report["32"]["worst_regression"]["additional"], 479)
        raw = path.read_bytes().splitlines(keepends=True)
        sample = json.loads(raw[1])
        with TemporaryDirectory() as root:
            altered = Path(root) / "attempts.jsonl"
            for field in ("ordered", "trace", "probes"):
                row = dict(sample)
                if field == "probes":
                    row[field] = [*sample[field][:2], [1, 1]]
                else:
                    row[field] = "0"*64
                altered.write_bytes(raw[0]+json.dumps(row).encode()+b"\n"+b"".join(raw[2:]))
                with self.assertRaises(ValueError):
                    group_effect.effects(altered)
