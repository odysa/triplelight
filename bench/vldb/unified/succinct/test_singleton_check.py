"""Cross-check both equality certificates and almost-saturated projected counts."""

import unittest

from compose_check import inventory
from compose_code import choose,vector
from singleton_check import OUT,audit,fixture


class Singleton(unittest.TestCase):
    def test_coarsest_bucket_and_one_surviving_collision(self):
        for graph,expected in (("identity",0),("straddle",1),("offset",8),
                               ("aligned",8),("drift",8),("binary",None),("thin",None)):
            _,_,meta=inventory(fixture(graph,None))
            selected=choose(meta,"singleton") or {}
            self.assertEqual(selected.get("singleton",False),expected is not None)
            if expected is not None:
                self.assertEqual(selected["depth"],expected)
                self.assertEqual(meta["coarse"]["active"].index(meta["n"]),expected)

    def test_saved_packet_vector_includes_rank_rounding(self):
        for graph in ("aligned","drift","offset"):
            images,_,_=audit(graph,OUT)
            plain=images["project"]
            implicit=images["singleton"]
            self.assertEqual(implicit["spec"]["depth"],plain["spec"]["depth"])
            self.assertEqual(plain["length"]-implicit["length"],vector(implicit["build"]["distinct"]))

    def test_paid_labels_and_coarse_boundaries_agree_on_every_non_selected_real_graph(self):
        for graph in ("ontology","citations"):
            images,tables,_=audit(graph,OUT)
            self.assertEqual(images["singleton"]["image"],images["compose"]["image"])
            self.assertEqual(tables["singleton"],tables["compose"])


if __name__=="__main__":
    unittest.main()
