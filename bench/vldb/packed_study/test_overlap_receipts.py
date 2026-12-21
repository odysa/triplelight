"""Bind the two-call POS receipts to the forecast and a separate cache diagnosis."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import unittest

import overlap_clock as clock
import overlap_price as price
import overlap_release as audit


EVIDENCE = Path(__file__).resolve().parents[2] / "results/vldb-packed-overlap/observations.json.gz"


class Receipt(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.study = audit.read(EVIDENCE)
        cls.result = audit.summarize(cls.study)

    def test_identity(self):
        self.assertEqual(sha256(EVIDENCE.read_bytes()).hexdigest(),
                         "1675279356394a2895270cb131c418c8a2ec7e1044c4c45b26ee66df88760a8f")
        self.assertEqual(self.study["setup"]["worker"], dict(
            revision="92cd4f4a7c6fe1339e2a14b412554a9563d19b6a",
            sha256="ad0829387fc133f5cf6de7849d31a614256b4fb318bfd5bf789ce009af23d8a3"))
        self.assertEqual(self.study["setup"]["snapshot"]["loader"]["sha256"],
                         "3c0990ebc4b63d1e9ae0fd407e9b875d874724e9e98f6138a7a6866ebaa50532")
        self.assertEqual(audit.digest(self.result),
                         "e6d90b1b60046075834c2f4a2b1c3a4d017af572a060748296358d190f81ce8a")
        self.assertEqual(self.study["complete"]["outcomes"], {"ok": 336})
        self.assertEqual(self.result["failures"], [])

    def test_cold_gains_and_repeat_regressions(self):
        def group(arm, cache, phase):
            return sum((v for k, v in self.result["totals"].items()
                        if k.endswith(f"-{cache}-{arm}-{phase}")), Counter())
        baseline = group("off", 64, "cold")
        words = group("words", 64, "cold")
        self.assertEqual((baseline["packed"], words["packed"], words["excluded"]), (23, 23, 4))
        self.assertEqual((baseline["paid"], words["paid"]), (3536045, 1632876))
        self.assertEqual((baseline["bytes"], words["bytes"]), (790725, 717625))
        self.assertEqual((words["cursor_bytes_down"], words["cursor_bytes_same"],
                          words["cursor_bytes_up"]), (12, 9, 3))
        self.assertEqual(group("cursor", 64, "repeat")["bytes"], 0)
        self.assertEqual(group("words", 64, "repeat")["bytes"], 662378)
        self.assertEqual(group("cursor", 11, "repeat")["bytes"], 550944)
        self.assertEqual(group("words", 11, "repeat")["bytes"], 675007)
        self.assertEqual(group("words", 11, "cold")["packed"], 15)

    def test_forecast_errors_and_post_hoc_diagnosis(self):
        errors = self.result["predictions"]
        self.assertEqual(len(errors), 70)
        self.assertEqual({key[1] for key, _ in errors}, {11})
        self.assertTrue(all(set(d) == {"bytes", "reads", "misses", "evictions"}
                            and d["evictions"][0] == 0 < d["evictions"][1] for _, d in errors))
        self.assertEqual(clock.replay(self.study), dict(
            post_hoc=True, observations=672, eviction_queries=[9, 17, 18, 21, 23], differences=[]))

    def test_larger_first_reads_at_64_mib(self):
        layout = audit.Layout()
        excess = {9: [624, 752], 16: [633], 23: [226, 1002]}
        larger = {i: delta["bytes"] for i, budget, mode, repeat, base, delta in self.result["changes"]
                  if (budget, mode, repeat, base) == (64, "words", 0, "cursor") and delta.get("bytes", 0) > 0}
        self.assertEqual(larger, {9: 630, 16: 315, 23: 566})
        for i, ranks in excess.items():
            sides = [layout.lists[k] for k in self.study["registration"]["queries"][i]["names"]]
            selected = price.selective(layout, sides, "words")
            bounds = set.union(*(side.bounds() for side in sides))
            charged = Counter(bounds)
            for side, frames in price.child_work(selected["projected"], *selected["domain"], selected["single"]):
                charged.update(frames - (bounds & side.edges()))
            price.scalar(sides[0], sides[1:], bounds)
            self.assertEqual(charged - Counter(bounds), Counter(("pos", rank) for rank in ranks))
            self.assertEqual(set(charged), bounds)
            self.assertEqual(larger[i], sum(layout.sizes[rank] for rank in ranks))

    def test_proof_cannot_replace_the_answer(self):
        item = self.study["samples"][16]
        reply, events = next(audit.phases(item, 11))
        query = self.study["registration"]["queries"][1]
        for change in ({"digest": "0"*64}, {"count": 1}):
            with self.assertRaisesRegex(ValueError, "wrong ordered result"):
                audit.observed(dict(reply, **change), events, {}, 11, query)
        with self.assertRaisesRegex(ValueError, "mixed fallback"):
            audit.observed(dict(reply, seeks=1), events, {}, 11, query)
