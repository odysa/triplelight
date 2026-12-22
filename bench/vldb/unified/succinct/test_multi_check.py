"""Independent rectangular pricing, wire shape and regression controls."""
from contextlib import redirect_stdout
import io
import unittest

from multi_check import OUT, audit, choose, vector


class Multiple(unittest.TestCase):
    def test_all_integer_rectangles_including_slack_lanes(self):
        for p in range(3,41):
            hist = [1+(19*x+77) % 217 for x in range(p)]
            n = sum(hist)
            b = (p-1).bit_length()
            for policy,cap in (("balanced",b), ("multi",8)):
                plain = b*vector(n)
                best = plain
                for j in range(1,b):
                    k = 1 << j
                    for lanes in range(1,k+1):
                        w = p-k+lanes
                        depth = ((w+lanes-1)//lanes-1).bit_length()
                        if j+depth > cap:
                            continue
                        h = min(sum(hist[i:i+w]) for i in range(p-w+1))
                        best = min(best, j*vector(n)+depth*vector(h)+16)
                choice = choose(hist,"off",policy)
                self.assertEqual(choice["saving"], plain-best, (p,policy))

    def test_older_depth_restrictions_can_cost_space(self):
        hist = [20_000]+[1]*1023
        for rank in ("off","support"):
            bounded = choose(hist,rank,"balanced")
            deeper = choose(hist,rank,"multi")
            self.assertEqual(bounded["saving"], 0)
            self.assertGreater(deeper["saving"], 0)
            self.assertEqual(deeper["pivot"], 1)
            self.assertEqual(deeper["depth"], 10)
            self.assertEqual(deeper["active"], 1023)
            self.assertEqual(deeper["half"], 2)

    def test_unassigned_suffix_is_charged_only_for_live_groups(self):
        hist = [100_000,100_000]+[9]*8589+[100_000]
        spec = choose(hist,"support","multi")
        p = len(hist)
        k, lanes, d = spec["half"], spec["lanes"], spec["depth"]
        self.assertGreater(d, 1)
        self.assertLessEqual(p-k+lanes,lanes*(1<<d))
        self.assertLess(spec["active"], sum(hist))

    def test_saved_space_need_not_reduce_longest_scan(self):
        with redirect_stdout(io.StringIO()):
            images, tables, _ = audit("gapped", OUT, None)
        n = images["support","multi"]["build"]["distinct"]
        self.assertGreater(images["support","multi"]["spec"]["saving"], 0)
        row = "pso", None, n, "seeded", "refund"
        self.assertGreater(tables["multi"][row]["read_bytes"],tables["off"][row]["read_bytes"])


if __name__ == "__main__":
    unittest.main()
