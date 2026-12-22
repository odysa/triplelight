"""Independent controls for clipped terminal window loading."""

import unittest

from gather_check import OUT, audit, inventory, vector


class Gather(unittest.TestCase):
    def test_ontology_recovery_is_relative_to_the_projected_control(self):
        prior,tables,selected,_=audit("ontology",OUT)
        self.assertTrue(selected)
        key="pso",None,71496,"seeded","refund"
        self.assertLess(tables["carry"][key]["read_bytes"],prior[key]["read_bytes"])
        self.assertGreater(tables["carry"][key]["read_bytes"],tables["flat"][key]["read_bytes"])
        key="pso",None,1024,"seeded","refund"
        self.assertGreater(tables["carry"][key]["read_bytes"],tables["off"][key]["read_bytes"])

    def test_plain_metadata_includes_payload_and_rank_rounding(self):
        for n,h in [(64,1),(65,64),(513,512),(90_000,27_100)]:
            bill=dict(total=vector(h)+16,payload=8*((h+63)//64),navigation=8*((h+511)//512),
                      framing=16,replicas=0)
            plain=inventory(bill,h,n)
            self.assertEqual(plain["total"],vector(n))
            self.assertEqual(plain["payload"],8*((n+63)//64))
            self.assertEqual(plain["navigation"],8*((n+511)//512))
            self.assertEqual(plain["framing"],0)

    def test_faster_access_can_still_lose_selection_on_space(self):
        prior,tables,selected,_=audit("citations",OUT)
        self.assertFalse(selected)
        key="pso",None,352807,"seeded","refund"
        self.assertLess(2*tables["carry"][key]["read_bytes"],prior[key]["read_bytes"])


if __name__=="__main__":
    unittest.main()
