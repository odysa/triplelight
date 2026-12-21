"""The necessary screen intentionally ignores variable alignment and join order."""
from collections import Counter
import json
import unittest

from source_credit import PREFIX, STATIC, screen


class SourceShape(unittest.TestCase):
    def check(self, fragment):
        return screen(PREFIX + fragment + b" }")

    def test_accept_source_or_dual_and_overapproximate_unrelated_slots(self):
        for link in [b"?x1 <p> <a>", b"<a> <p> ?x2", b"?x9 <p> <a>"]:
            self.assertEqual(self.check(link + b" . ?x1 (<p>)+ ?x2 ."), (1, ["plus"], True))
        self.assertEqual(self.check(b"?x1 <other> <a> . ?x1 (<p>)+ ?x2"), (1, ["plus"], False))

    def test_lower_sequence_links(self):
        self.assertEqual(self.check(b"<a> ((<p>/<q>)/(<p>)*) ?x2"), (2, ["star"], True))
        self.assertEqual(self.check(b"?x1 ((<p>)+/<p>) <a>"), (1, ["plus"], True))
        self.assertEqual(self.check(b"?x1 ((<p>/<p>)/(<p>)*) ?x2"), (2, ["star"], False))
        self.assertEqual(self.check(b"?x1 ((<p>)*/(<q>)*) ?x2"), (0, ["star", "star"], False))

    def test_refuse_unknown_grammar(self):
        for fragment in [b"?x1 <p> ?x2 ;", b"?x1 ((<p>/<q>))+ ?x2", b"?x1 (<p>|<q>) ?x2"]:
            with self.assertRaises(ValueError):
                self.check(fragment)

    def test_published_coverage(self):
        frozen = json.loads(STATIC.read_bytes())
        record = json.loads((STATIC.parents[1] / "system-yago-v4/wdbench.json").read_bytes())
        candidates = [k for k, v in frozen["selection"].items() if v == "candidate"]
        self.assertEqual(record["candidates"], candidates)
        self.assertEqual(record["select_all"], len(frozen["records"]))
        self.assertEqual((record["count_queries"], record["same_predicate"]), (0, []))
        counts = Counter(s for k in candidates for s in frozen["records"][k]["sites"] if s.endswith("/both"))
        self.assertEqual(counts, record["simple_both"])


if __name__ == "__main__":
    unittest.main()
