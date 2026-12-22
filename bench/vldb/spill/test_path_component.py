"""Surface grammar controls. The runtime must prove eligibility independently."""
import json
import unittest

from .selection import ROOT

from .path_component import Shape, classify_text


class Surface(unittest.TestCase):
    def test_connected_and_disconnected_stars(self):
        def profile(body):
            return classify_text(f"SELECT * WHERE {{ {body} }}".encode())

        suffix = "?x0 (<urn:r>/(<urn:q>)*) <urn:end>"
        left = "?x0 <urn:p> ?x1"
        other = "?x2 <urn:t> ?x3"
        self.assertEqual(profile(f"{left} . {other} . {suffix}"),
                         Shape("candidate", "sequence", 1, 0, 1, True))
        self.assertEqual(profile(f"{left} . {other} . ?x0 <urn:t> <urn:i> . ?x0 (<urn:q>)* <urn:e>"),
                         Shape("candidate", "direct", 2, 1, 1, True))
        self.assertEqual(profile(f"{left} . {other} . ?x1 <urn:z> ?x4 . {suffix}").reason,
                         "not_star")
        self.assertEqual(profile(f"{left} . ?x0 <urn:t> ?x3 . {suffix}").reason, "connected")
        self.assertEqual(profile(f"{other} . ?x0 <urn:p> ?x0 . {suffix}").reason, "self")
        self.assertEqual(profile(f"{other} . ?x2 <urn:p> ?x1 . {suffix}").reason, "no_companion")
        self.assertEqual(profile(f"{left} . <urn:g> <urn:p> <urn:o> . {suffix}").reason, "ground")
        self.assertEqual(profile(f"{left} . {suffix}").reason, "arity")

    def test_frozen_counts(self):
        report = json.loads((ROOT/"runtime-accounting/stream/path-components.json").read_text())
        self.assertEqual(sum(report["exclusions"].values()), report["path_requests"])
        self.assertEqual(report["path_requests"], 1199)
        self.assertEqual(report["candidates"], 20)
        for field in ("closure", "historical", "spokes", "constant_spokes", "independent_atoms"):
            self.assertEqual(sum(report[field].values()), report["candidates"])
        self.assertEqual(report["historical"]["memory_limit/memory_limit"],
                         sum(report["pressure"].values()))
        self.assertEqual(sum(report["unresolved_closure"].values()),
                         report["pressure"]["unresolved"])
        self.assertEqual(report["candidate_digest"],
                         "52ec15536a2b6ce9fa4acdb5b92dc10337628f334e2c765ab5f67702ecbc4532")

    def test_other_scope(self):
        body = "?x0 <urn:p> ?x1 . ?x2 <urn:t> ?x3 . ?x0 (<urn:r>/(<urn:q>)*) <urn:end>"
        query = f"SELECT * WHERE {{ {body} }}"
        for text in [
            query + " LIMIT 2",
            query.replace("SELECT *", "SELECT ?x0"),
            query.replace("?x3", "_:private"),
            query.replace("<urn:t>", "?x4"),
            query.replace("(<urn:q>)*", "(<urn:q>)+"),
            query.replace("<urn:end>", "?x4"),
            query.replace("?x2 <urn:t> ?x3", "OPTIONAL { ?x2 <urn:t> ?x3 }"),
        ]:
            self.assertNotEqual(classify_text(text.encode()).reason, "candidate")


if __name__ == "__main__":
    unittest.main()
