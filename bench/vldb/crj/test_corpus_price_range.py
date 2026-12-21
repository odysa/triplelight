"""Cross-check the price game without using its sorting or row-generation logic."""
from copy import deepcopy
from fractions import Fraction as F
import gzip
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from random import Random
import unittest

from corpus_pack import digest, encoded
import corpus_price_game as game
import corpus_price_tables as tables
from corpus_price_range import Panel, strongest
import corpus_v3_offline as offline


def explicit(bounds, values):
    result = {}
    for mask in product((0, 1), repeat=len(bounds)):
        denom = sum(x[i] for x, i in zip(bounds.values(), mask))
        result["".join(map(str, mask))] = F(sum(v[i] for v, i in zip(values.values(), mask)), denom)
    return result


class Prices(unittest.TestCase):
    def test_every_assignment_for_small_panels(self):
        bounds = dict(x=(2, 5), y=(3, 4), z=(1, 6))
        for increments in product(((0, 0), (1, 2), (4, 1), (5, 7), (F(1, 7), F(4, 7))), repeat=3):
            values = {k: (x+a, y+b) for (k, (x, y)), (a, b) in zip(bounds.items(), increments)}
            ratio, witness = strongest(bounds, values)
            expected = explicit(bounds, values)
            self.assertEqual(ratio, max(expected.values()))
            self.assertEqual(ratio, expected[witness])

    def test_mixed_solution_against_full_matrix(self):
        random = Random(33)
        nontrivial = 0
        for _ in range(48):
            bounds = {str(i): (random.randrange(1, 5), random.randrange(5, 10)) for i in range(4)}
            offers = {q: {a: (x + random.randrange(6), y + random.randrange(6)) for a in ("a", "b", "c")}
                      for q, (x, y) in bounds.items()}
            panel = Panel(bounds, offers, False)
            fit = panel.study()["independent"]
            matrix = {a: explicit(bounds, {q: r[a] for q, r in offers.items()}) for a in panel.arms}
            full = {a: list(row.values()) for a, row in matrix.items()}
            expected = game.solve(list(matrix["a"]), full)
            self.assertEqual(fit["mixed"]["ratio"], expected["ratio"])
            self.assertEqual(fit["scores"], {a: max(row) for a, row in full.items()})
            game.verify(list(matrix["a"]), full, fit["mixed"]["weights"], fit["mixed"]["certificate"],
                        fit["mixed"]["ratio"])
            nontrivial += len(fit["constraints"]) > 2 and len(fit["mixed"]["weights"]) > 1
        self.assertGreater(nontrivial, 0)

    def test_single_price_can_miss_the_worst_assignment(self):
        # Offline (E,U)={(1,1),(4,1)}. Arm={(4,1),(4,4)}. Finite prices from 1 to 16.
        panel = Panel(dict(x=(2, 17), y=(5, 20)), dict(x=dict(A=(5, 20)), y=dict(A=(8, 68))), False)
        self.assertEqual({s: t["mixed"]["ratio"] for s, t in panel.study().items()},
                         dict(common=F(88, 37), independent=F(73, 22), arbitrary=F(68, 20)))
        self.assertEqual(panel.solve("independent")["mixed"]["certificate"], {"01": 1})
        unlimited = Panel(dict(x=(1, 1), y=(4, 1)), dict(x=dict(A=(4, 1)), y=dict(A=(4, 4))), True)
        self.assertEqual({s: t["mixed"]["ratio"] for s, t in unlimited.study().items()},
                         dict(common=F(5, 2), independent=4, arbitrary=4))

    def test_omitted_ties_and_no_leakage(self):
        # Both fit the first query exactly. Ties select the first arm on the second query.
        rows = dict(x=dict(A=(1, 3), B=(1, 3)), y=dict(A=(5, 8), B=(1, 3)))
        panel = Panel(dict(x=(1, 3), y=(1, 3)), rows, False)
        held = panel.holdout()
        self.assertEqual(held["arbitrary"]["pure"]["ratio"], 5)
        self.assertEqual(held["arbitrary"]["pure"]["attainable_extrema"], [1, 5])
        changed = deepcopy(rows)
        changed["y"]["A"] = (100, 101)
        next_scores = Panel(panel.bounds, changed, False).holdout()
        for scope in held:
            for kind in ("pure", "mixed"):
                self.assertEqual(held[scope][kind]["choices"]["y"], next_scores[scope][kind]["choices"]["y"])
        self.assertIsNone(Panel(dict(x=(1, 3)), dict(x=rows["x"]), False).holdout())

    def test_malformed_endpoints_and_weights(self):
        with self.assertRaises(ValueError):
            Panel(dict(x=(3, 3)), dict(x=dict(A=(4, 5))), False)
        with self.assertRaises(ValueError):
            Panel(dict(x=(1, 2)), dict(x=dict(A=(1, 1))), False)
        with self.assertRaises(ValueError):
            Panel(dict(x=(1, 2)), dict(x=dict(A=(1, 3))), False).assess(dict(x=dict(A=F(1, 2))))
        with self.assertRaises(ValueError):
            strongest(dict(x=(1, 2)), dict(y=(1, 2)))


class Anchors(unittest.TestCase):
    def test_offline_endpoints_and_all_assignments(self):
        for model, cases in offline.reference().items():
            observed = {q: {a: offline.price_points(w["events"], w["items"])
                            for a, w in v["predictions"].items()} for q, v in cases.items()}
            balances = {q: r["opt"] for q, r in cases.items()}
            result = offline.compare(observed, balances)
            optimum = (410929, 478316, 652060, 1188887) if model == "paired" else (409593, 477158, 650838, 1188863)
            self.assertEqual(tuple(result["total"].values()), (*optimum, 38149))
            copied = offline.exact(result)
            self.assertEqual(len(list(tables.anchors(copied))), 5)
            self.assertEqual(len(list(tables.ranges(copied))), 6)
            finite = result["ranges"]["unit_to_sixteen"]["fitted"]
            bounds = {q: (o["1"], o["16"]) for q, o in balances.items()}
            for arm, info in result["ratios"].items():
                values = {q: (v[arm]["1"], v[arm]["16"]) for q, v in observed.items()}
                independent = max(explicit(bounds, values).values())
                self.assertEqual(finite["independent"]["scores"][arm], independent)
                self.assertLessEqual(info["aggregate"]["4"], finite["common"]["scores"][arm])

    def test_changed_predictions_and_noncompletions_are_excluded(self):
        arm = "weighted4-paired"
        q, ref = next(iter(offline.reference()["paired"].items()))
        prediction = ref["predictions"]["weighted4"]
        actual = dict(ref["shape"], **prediction, eligible=True)
        job = dict(pricing=dict(totals={arm: dict(selected=[q])}),
                   arms={arm: dict(normalized={q: dict(batches=[actual])})})
        self.assertEqual(offline.match(job, arm, q, ref, prediction), (actual, None))
        for key in (*offline.SHAPE, *offline.COUNTERS, "dual", "funded"):
            actual[key] += 1
            self.assertEqual(offline.match(job, arm, q, ref, prediction), (None, {key: [actual[key]-1, actual[key]]}))
            actual[key] -= 1
        job["pricing"] = dict(totals={arm: dict(selected=[])}, excluded={arm: {q: "timeout"}})
        self.assertEqual(offline.match(job, arm, q, ref, prediction), (None, "timeout"))

    def test_price_tables_bind_uncompressed_receipts_and_each_source(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            packs = {}
            for tag in tables.TAGS:
                raw = encoded(dict(tag=tag))
                (folder / (tag + ".json.gz")).write_bytes(gzip.compress(raw))
                packs[tag] = digest(raw)
            train = encoded({})
            key = digest(train)
            receipts = dict(training={}, transfer=dict(training_sha256=key, wd2_sha256=packs),
                            risk=dict(plan_sha256="x", packs_sha256=packs),
                            offline=dict(plan_sha256="x", packs_sha256=packs, panels=dict.fromkeys(tables.TAGS, key),
                                         reports={key: {}}))
            for k, v in receipts.items():
                (folder / (k + ".json")).write_bytes(encoded(v))
            hashes, _, _, _ = tables.sources(folder)
            self.assertEqual(hashes["training"], key)
            (folder / "training.json").write_bytes(encoded(dict(tie="changed")))
            with self.assertRaisesRegex(ValueError, "different training"):
                tables.sources(folder)
            (folder / "training.json").write_bytes(train)
            (folder / (tag + ".json.gz")).write_bytes(gzip.compress(encoded(dict(tag=tag, changed=True))))
            with self.assertRaisesRegex(ValueError, "changed pack"):
                tables.sources(folder)


if __name__ == "__main__":
    unittest.main()
