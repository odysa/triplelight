"""A79 fixed-prefix guards and deliberate extrapolation failures."""
import unittest

from bind_check import DRAIN, RESERVE, OUT, audit, check_modes, fixed


class Bind(unittest.TestCase):
    def test_fixed_pso_tracks_distinct_subjects_not_objects(self):
        m=(1<<64)-1
        rows=[(0,0,0),(0,0,m),(0,m,0),(m,0,0)]
        (a,tape),(b,other)=fixed(rows,"wide")
        self.assertEqual(tape,other)
        self.assertEqual(len(tape),4*24)
        self.assertEqual(a["goals"],[[1,1,1],[3,2,1]])
        self.assertEqual((a["prefix"],b["prefix"]),(0,m))

    def test_bind_can_overpay_on_a_wide_gap(self):
        tables,_=audit("trap",OUT,None)
        key=("pso",3,5,"seeded","refund")
        self.assertEqual([tables[m][key]["read_bytes"] for m in ("off","both")],[216,256])
        self.assertEqual([tables[m][key]["probe_words"] for m in ("off","both")],[6,14])
        self.assertEqual(tables["both"][key]["probe_hits"],0)
        self.assertLessEqual(4*tables["both"][key]["read_bytes"],
                             5*tables["off"]["pso",3,5,"scalar","off"]["read_bytes"])

    def test_bind_can_reach_across_the_next_word(self):
        tables,_=audit("bridge",OUT,None)
        key=("pso",3,2,"seeded","refund")
        self.assertEqual([tables[m][key]["read_bytes"] for m in ("off","both")],[120,88])
        self.assertGreater(tables["both"][key]["probe_hits"],0)
        tables["both"][key]["read_bytes"] += 8
        with self.assertRaises(ValueError):
            check_modes(tables)


    def test_reserve_keeps_baseline_but_can_tie_while_guarded_wins(self):
        for graph,limit,expected in [("trap",5,[216,192,192]),
                                     ("bridge",2,[120,104,88]),
                                     (DRAIN,2,[136,120,136])]:
            tables,_=audit(graph,RESERVE,None,"reserve")
            key=("pso",3,limit,"seeded","refund")
            self.assertEqual([t[key]["read_bytes"] for t in tables.values()],expected)
        for field in ("read_bytes","source_bytes"):
            tables["reserve"][key][field]+=8
        with self.assertRaises(ValueError):
            check_modes(tables)


if __name__=="__main__":
    unittest.main()
