"""Independent overlap and endpoint-order checks for deferred predicate merges."""
from collections import Counter
from pathlib import Path
import tempfile
import unittest

import frontier_check as model
import sweep_panel


class Frontier(unittest.TestCase):
    def test_inclusive_maximal_id_intervals(self):
        hi=(1<<64)-1
        self.assertEqual(model.overlap(Counter({0:8,hi:16,hi+1:-24})),24)
        self.assertEqual(model.overlap(Counter({0:8,hi:8,hi+1:-16})),16)

    def test_disjoint_predicates_and_complete_interleaving(self):
        apart=list(model.generated("apart"))
        self.assertEqual(len(apart),49152)
        self.assertEqual(apart,sorted(set(apart)))
        self.assertEqual({p for _,p,_ in apart},set(range(64)))
        self.assertEqual(len({s for s,_,_ in apart}),64*256)
        with tempfile.TemporaryDirectory() as tmp:
            path,meta=model.fixture("weave",None,Path(tmp),None)
            self.assertEqual(meta["rows"],32768)
            self.assertEqual(len(sweep_panel.packet(path,meta["rows"])),58)

    def test_control_protocol_remains_unchanged(self):
        self.assertEqual(next(sweep_panel.schedule()),("proof",None))
        plan=list(sweep_panel.schedule(model))
        self.assertEqual(len(plan),11)
        self.assertEqual(plan[0],("runs",None))
        self.assertEqual(plan[1],("Turns","forward"))
        self.assertEqual(plan[-1],("Turns","reverse"))


if __name__=="__main__":
    unittest.main()
