"""Check recent-use evidence, matched controls, refused openings and anonymous geometry."""
from copy import deepcopy
import json
import unittest

from causal_study import POLICIES
from history_check import audit
from history_replay import FILE, SHA256, read, replay, transitions
from history_sensitivity import SEAL, sensitivity
from history_study import WINDOWS, anonymous, collect
from prepare import digest
from test_lifetime import fixture


class HistoryReceipts(unittest.TestCase):
    def test_history_archive(self):
        self.assertEqual(digest(FILE.read_bytes()),SHA256)
        out = replay(read(FILE))
        self.assertEqual((out["traces"],len(out["both"])), (1515,51))
        cases = out["schedules"]
        for order, wins, upper in (("corpus",138,17), ("reverse",114,20)):
            axes = [q for x in cases[order]["panels"] for q in x["gates"]]
            self.assertEqual(sum(len(t["arms"]) for t in axes)*170,391680)
            self.assertTrue(all(t["above_baseline"] == 0 and t["unchanged_baseline"] for t in axes))
            self.assertEqual(sum(q["strict_net"] for q in axes),wins)
            self.assertEqual(cases[order]["unlimited"][1]["max_hits"],upper)
        self.assertEqual(digest((json.dumps(out,sort_keys=True,indent=2)+"\n").encode()),SEAL)
        self.assertEqual([s["both"] for s in sensitivity(cases)], [51,44,4,0])

    def test_cross_checked_tiny_schedule(self):
        axis = [0,16,48,123,222,251,277,311,367]
        keys = [0,0,0,1,1,0]
        reqs = fixture([(1+3*k,4+3*k) for k in keys],keys,1500)
        catalogue = {}
        events = [list(row) for row in anonymous(axis,reqs)]
        layers = [collect(axis,reqs,size,catalogue) for size in WINDOWS]
        raw = dict(catalogue=catalogue,results={"test":dict(events=events,panels=layers)})
        checks = audit(axis, reqs, raw, "test")
        self.assertEqual(checks["events"], len(keys)*len(POLICIES)*3*len(WINDOWS))
        self.assertGreater(checks["aged_hits"],0)
        # An interior hit on an uncertain clip would leave two separate
        # reads where the cold upper bound needs only one. Refuse it.
        loose = fixture([(1+3*k,4+3*k) for k in keys],keys,1500,uncertain=True)
        rejected = {}
        collect(axis,loose,1,rejected)
        self.assertTrue(all(row.action == "idle" for trace in rejected.values() for row in trace))
        altered = deepcopy(raw)
        altered["results"]["test"]["events"][1][0] = 0
        with self.assertRaises(ValueError):
            audit(axis, reqs, altered, "test")

        h = layers[0]
        prices = h["empty"]
        first = catalogue[h["traces"][0][0]]
        invoice = (first, keys, [w for _,w in events], [True]*len(keys), prices, prices, h["debit"], POLICIES[0])
        self.assertEqual(transitions(*invoice)["hits"],3)
        invoice[3][0] = False
        with self.assertRaises(ValueError):
            transitions(*invoice)
