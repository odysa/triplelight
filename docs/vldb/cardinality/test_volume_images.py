"""Offline checks for original-text and IRI image diagnostics."""
from collections import Counter
import unittest

from . import volume_acquire, volume_images, volume_io, volume_peer
from audit_pack import parse

X, Y, P, Q, M = volume_images.SYMBOLS[:5]
DB = [(X, P, X), (X, P, Y), (X, Q, Y), (Y, Q, Y)]


class Images(unittest.TestCase):
    def results(self, body):
        return volume_images.answers(DB, "SELECT * WHERE { " + body + " }")

    def test_precedence_multiplicities_and_closure(self):
        for path, count in ((f"{P}|{P}/{Q}", 3), (f"({P}|{P})/{Q}", 4),
                            (f"({P}/{Q})+", 1), (f"({P}|{Q})?", 1), (f"^({P}|{Q})", 0)):
            self.assertEqual(self.results(f"{X} {path} {Y}"), [{}] * count)
        self.assertEqual(self.results(f"{Y} ^({P}|{Q}) {X}"), [{}, {}])
        self.assertEqual(self.results(f"{X} (!{P})* {Y}"), [{}])

    def test_named_variables(self):
        self.assertEqual(self.results(f"?x1 {P} ?x1"), [{"?x1": X}])
        self.assertEqual(self.results(f"?x1 {P} ?x1 . ?x1 {Q} ?x2 ."), [{"?x1": X, "?x2": Y}])
        self.assertEqual(self.results(f"{X} ?x2 {Y}"), [{"?x2": P}, {"?x2": Q}])
        self.assertEqual(self.results(f"?x1 {P}* {M}"), [{"?x1": M}])
        self.assertEqual(self.results(f"?x1 {P}*/{Q}* {M}"), [])

    def test_images_and_rejections(self):
        body = f"{P} ({Y}/{P}) ?x3"
        self.assertEqual(volume_images.image(body, "injective"), f"{X} ({Y}/{X}) ?x3")
        self.assertEqual(volume_images.image(body, "collapsed"), f"{X} ({X}/{X}) ?x3")
        for body in (f"{X} {P}", f"?x1 {P} {Y} ?x1 {Q} {X}", f"{X} {P} {Y} FILTER(true)",
                     f"{X} ({Q}/{P} ?x3", f"{X} !{P} ?x4"):
            with self.assertRaises(ValueError):
                self.results(body)

    def test_all_captured_arms(self):
        report = parse((volume_io.EVIDENCE / "images/outcomes.json").read_bytes())
        self.assertEqual(report["registration"], volume_acquire.PIN)
        self.assertEqual(report["pyoxigraph"], volume_peer.VERSION)
        self.assertEqual(set(report["attempts"]), set(volume_images.IMAGES))
        preregistration = volume_acquire.registration()
        trials = report["attempts"]
        self.assertEqual(trials["original"]["profile"]["queries_sha256"], preregistration["all_input_sha256"])
        self.assertEqual(trials["collapsed"]["profile"]["empty"], 0)
        for k, arq, ox in zip(volume_images.IMAGES, (13, 1, 0), (283, 41, 60), strict=True):
            current = trials[k]
            self.assertEqual(current["profile"]["cases"], 1199)
            self.assertEqual(current["counts"]["syntax_changes"], [])
            arms = current["counts"]["arms"]
            self.assertEqual(set(arms), {"forward", "reverse", "uncached"})
            for name, summary in arms.items():
                self.assertEqual(summary["matched_counts"], 1174)
                self.assertEqual(summary["statuses"], dict(count=1174, nested=3, cycle=19, no_seed=3))
                self.assertEqual(summary["differences"], [])
                self.assertEqual(summary["hits"] == 0, name == "uncached")
            typed = current["typed"]
            native = (1 if k == "original" else 0)
            expected = dict(arq=arq, pyoxigraph=ox, ids=native, owned=native, http=native)
            self.assertEqual(set(typed), set(expected))
            for arm, failures in expected.items():
                outcome = typed[arm]
                self.assertEqual(outcome["graph"]["status"], "match")
                self.assertEqual(Counter(outcome["statuses"]), Counter(match=1199 - failures, different=failures))
                self.assertEqual(len(outcome["differences"]), failures)
                for d in outcome["differences"]:
                    self.assertNotEqual(d["expected"], d["peer"])
            self.assertEqual(typed["ids"], typed["owned"])
            self.assertEqual(typed["ids"], typed["http"])
        [issue] = trials["original"]["typed"]["ids"]["differences"]
        self.assertEqual((issue["i"], issue["expected"]["rows"], issue["peer"]["rows"]), (558, 0, 1))
        key = volume_images.volume_plan.PATHS[issue["i"]]
        self.assertEqual(preregistration["syntax"][key][0], "nested")
