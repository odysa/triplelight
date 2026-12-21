"""Cross-check bounded source prices and two out-of-panel scratch collisions."""
from itertools import product
from fractions import Fraction
from pathlib import Path
import unittest

from role_release import digest
from source_price import RENTS, study
from source_span import Offer, best, frontier


ARCHIVE = Path(__file__).resolve().parents[2] / "results/vldb-packed-clipped/physical.json.gz"


def brute(trace):
    """Independently choose capture yes/no at every event, including the last."""
    scores = {r: [] for r in RENTS}
    for steps in product((False, True), repeat=len(trace)):
        held = {}
        payload = calls = paid = 0
        for option, event in zip(steps, trace, strict=True):
            if event.source in held and event.price:
                payload += event.payload
                calls += event.reads
            elif option and event.price:
                held[event.source] = event.price
            balance = sum(held.values())
            if balance > event.slack:
                break
            paid += balance
        else:
            for r in RENTS:
                scores[r].append((16*payload - r*paid, calls, -paid, -sum(held.values())))
    return {r: max(all_scores) for r, all_scores in scores.items()}


class Frontier(unittest.TestCase):
    def test_every_short_binary_sequence(self):
        checked = 0
        for n in range(1, 5):
            for events in product(product("ab", range(4)), repeat=n):
                trace = [Offer(k, 1 + int(k == "b"), free, (i + free) % 3, int((i + free) % 3 > 0))
                         for i, (k, free) in enumerate(events)]
                options = list(frontier(trace))
                for rent, want in brute(trace).items():
                    got = best(options, rent)
                    self.assertEqual((16*got["saved"] - rent*got["occupancy"], got["reads"],
                                      -got["occupancy"], -got["resident"]), want)
                checked += 1
        self.assertEqual(checked, 4680)

    def test_no_credit_for_a_refusal(self):
        options = list(frontier([Offer("a", 1, 2, 8, 1), Offer("a", 0, 1, 7, 1),
                                 Offer("a", 1, 1, 6, 1)]))
        self.assertEqual(best(options, 0), dict(at={"a": 0}, resident=1, occupancy=3, saved=6, reads=1))

    def test_invalid_offers(self):
        a = Offer("a", 1, 2, 3, 1)
        for trace in ([], [a]*5, [Offer(k, 1, 2, 3, 1) for k in "abc"],
                      [a, Offer("a", 2, 2, 3, 1)], [Offer("a", 1, -1, 3, 1)]):
            with self.assertRaises(ValueError):
                list(frontier(trace))
        with self.assertRaisesRegex(ValueError, "negative rent"):
            best(list(frontier([a])), -1)


class SourcePricing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = study(ARCHIVE)

    def test_archive_and_recovery(self):
        self.assertEqual(digest(self.report),
                         "e4ed2db3299dc23e9b1267029953d0aa817d37d086aaff3616a1f0502ecdd6ef")
        self.assertEqual(len(self.report["controls"]), 96)
        self.assertEqual(sum(d["schedules"] for d in self.report["controls"]), 224)

    def test_continuous_rent_witnesses(self):
        bounds = self.report["interval"]
        self.assertEqual((bounds["lower"], bounds["upper"]), ("525/3488", "379/1192"))
        for label, step in (("lower", -1), ("upper", 1)):
            rent = Fraction(bounds[label])
            witness = bounds["witnesses"][label]
            delta, gain = witness["delta_occupancy"], witness["delta_bytes"]
            self.assertEqual(gain - delta * rent, 0)
            self.assertGreater(gain - delta * (rent + Fraction(step, 10000)), 0)
        for item in self.report["controls"]:
            spare = item["choices"].get("d1-spare", {})
            for alternative in frontier([Offer(**row) for row in item["offers"]]):
                for rent in (Fraction(bounds["lower"]), Fraction(bounds["upper"])):
                    self.assertGreaterEqual(spare.get("saved", 0) - rent*spare.get("occupancy", 0),
                                            alternative["saved"] - rent*alternative["occupancy"])

    def test_bounded_tradeoff(self):
        totals = self.report["totals"]
        for label, savings, payload in (
            ("64-same", (13887, 58062, 64854), 783774),
            ("64-cross", (17384, 29734, 35960), 868990),
            ("11-same", (13887, 18162, 18162), 2447047),
            ("11-cross", (17384, 20234, 21366), 1410071),
        ):
            self.assertEqual(totals[label+"-baseline"]["payload"], payload)
            for d, saving in zip((1, 2, 4), savings, strict=True):
                self.assertEqual(totals[f"{label}-d{d}-rent0"]["saved"], saving)
            spare = totals[label+"-d1-spare"]
            oracle = totals[label+"-d4-rent4"]
            self.assertEqual((spare["saved"], spare["calls"], spare["occupancy"], spare["source"]),
                             (oracle["saved"], oracle["reads"], oracle["occupancy"], oracle["resident"]))
            self.assertEqual(spare["more"] + spare["lost"] + spare["gained"] + spare["reclaimed"], 0)
            self.assertEqual(totals[label+"-d1-defer"]["saved"], 9258 if label.endswith("same") else 0)

    def test_scratch_collision(self):
        for item, base, eager, refund in zip(self.report["challenges"], ((85875, 16, 0), (62709, 13, 0)),
                                             ((46175, 147, 1076), (80346, 143, 4096)), (896, 33136), strict=True):
            def work(mode):
                calls = item["scenarios"][mode]
                return tuple(sum(e.get(k, 0) for e in calls) for k in ("bytes", "reads", "probes"))
            self.assertEqual(work("baseline"), base)
            self.assertEqual(work("eager"), eager)
            self.assertEqual(work("protect"), eager)
            self.assertEqual(work("spare"), base)
            self.assertEqual(sum(e["reclaimed"] for e in item["scenarios"]["spare"]), refund)
            self.assertEqual(sum("paid" in e for e in item["scenarios"]["defer"]), 3)
