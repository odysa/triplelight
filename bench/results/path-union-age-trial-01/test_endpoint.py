"""Exhaust endpoint scans and exercise the verifier with generated markers only."""

from itertools import product
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import restore
from endpoint import audit


class Tests(unittest.TestCase):
    def test_ends(self):
        sets = [{2 + i for i in range(3) if mask & (1 << i)} for mask in range(8)]
        for values in product(sets, repeat=4):
            columns = dict(zip(product("so", range(2)), values))
            for rev in (False, True):
                calls, ids = audit.trial(columns, rev)
                at = {}
                for key, bound, result in calls:
                    data = columns[key[0], "pq".index(key[1])]
                    self.assertIsNotNone(at.get(key, 0))
                    self.assertLess(at.get(key, 0), bound)
                    self.assertEqual(result, min((x for x in data if x >= bound), default=None))
                    at[key] = result
                if ids and ids[-1] == 4:
                    self.assertIsNone(at["sp"])
                    self.assertIsNone(at["sq"])

    def test_materialization(self):
        with tempfile.TemporaryDirectory() as tmp:
            kit = Path(tmp) / "kit"
            restore.restore("H", kit)
            with self.assertRaises(FileExistsError):
                restore.restore("E", kit)
            (kit / "predictions.json").write_bytes(b"{}")
            with self.assertRaises(ValueError):
                audit.costs(kit)
            with self.assertRaises(ValueError):
                restore.checked(kit / "SHA256SUMS", restore.ROOTS["E"])

    def test_mutations(self):
        preds, totals, _ = audit.costs(restore.HERE / "common")
        rows = []
        for api, arm, name in product(("http", "ids"), "GE", preds):
            pred = preds[name][arm]
            event = {k: pred[k] for k in audit.FIELDS}
            event.update(mode="sparse", status="accepted", domain_complete=1, fill_seeks=totals[name])
            delta = {k: event[k] - pred[k] for k in audit.FIELDS}
            interpretation = dict(prediction=dict(pred), matches_model=not any(delta.values()),
                                  observed_minus_predicted=delta)
            rows.append(dict(api=api, arm=arm, case=name, event=event, status="ok",
                             phase="diagnostic", verdict="match", interpretation=interpretation))

        def summary():
            report = dict(valid=True, results=dict(nested=dict(diagnostic=rows)))
            return audit.check(report, "E", preds, totals)

        self.assertEqual(len(summary()["preregistered_misses"]), 8)
        self.assertFalse(summary()["posthoc_misses"])
        sample = rows[-1]
        rows[-1] = rows[0]
        with self.assertRaises(ValueError):
            summary()
        rows[-1] = sample
        for field, key in ((sample, "status"), (sample, "verdict"), (sample["event"], "fill_seeks"),
                           (sample["interpretation"]["prediction"], "edge_seeks")):
            previous = field[key]
            field[key] = None
            with self.assertRaises(ValueError):
                summary()
            field[key] = previous
        sample["event"]["edge_seeks"] += 1
        sample["interpretation"]["observed_minus_predicted"]["edge_seeks"] += 1
        sample["interpretation"]["matches_model"] = False
        self.assertEqual(len(summary()["posthoc_misses"]), 1)
        rows.pop()
        with self.assertRaises(ValueError):
            summary()


if __name__ == "__main__":
    unittest.main()
