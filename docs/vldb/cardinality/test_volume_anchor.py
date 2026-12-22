"""Reconstruct the typed digest of every published anchor cell offline."""
from collections import Counter
import unittest

from . import java, volume_anchor as packet, volume_fixtures, volume_io, volume_peer, volume_probe
from .capture import canonical
from audit_pack import parse
from prepare import digest

BASE = "6ff39789655a17563705c250f746296676e4a2e4"
FIXED = "7fffa6e4815e7811188465d9540e4bad6ceeedc5"
DATA = volume_io.EVIDENCE / "external"


def read(arm):
    return parse((DATA / f"{arm}.json").read_bytes())


class Anchors(unittest.TestCase):
    def test_shape_counts(self):
        forms = {(m > 0, b > 0, a > 0) for _, _, m, b, a in packet.FORMS}
        self.assertEqual(len(forms), 4)
        for _, _, m, b, a in packet.FORMS:
            self.assertTrue(0 <= m <= b <= a)
        for graph, changes in (("outside", 82), ("active", 0)):
            cases, alternate = list(packet.requests(graph)), list(packet.requests(graph, grounded_step=True))
            self.assertEqual(len(set(q.label for q in cases)), 396)
            self.assertEqual([q.query for q in cases], [q.query for q in alternate])
            self.assertEqual(sum(q != r for q, r in zip(cases, alternate, strict=True)), changes)

    def check_arm(self, arm, graph, cases):
        status = Counter()
        records = []
        sensitive = Counter()
        other = list(packet.requests(graph, grounded_step=True))
        self.assertEqual(arm["issues"], [])
        self.assertEqual(arm["graph"], volume_peer.key(["?o", "?p", "?s"],
                                                       volume_fixtures.graph_test(packet.GRAPHS[graph])[1]))
        for i, (q, r, actual) in enumerate(zip(cases, other, arm["values"], strict=True)):
            self.assertIs(type(actual), int)
            self.assertTrue(0 <= actual <= 8)
            observed = q.typed(actual)
            expected = q.typed(q.expected)
            label = "match" if observed == expected else "different"
            status[label] += 1
            records.append([i, q.label, expected, observed, label])
            if q.expected == r.expected:
                sensitive["agreed_arms"] += label == "match"
            elif actual == q.expected:
                sensitive["fresh"] += 1
            elif actual == r.expected:
                sensitive["grounded"] += 1
        self.assertEqual(arm["statuses"], status)
        self.assertEqual(arm["records_sha256"], digest(canonical(records)))
        return tuple(sensitive[k] for k in ("agreed_arms", "fresh", "grounded"))

    def test_surface_and_peer_digests(self):
        expected = {"baseline": (282, 0, 82), "corrected": (314, 82, 0),
                    "pyoxigraph": (178, 70, 0), "memory": (212, 0, 82), "hdt": (212, 0, 82)}
        for version in ("baseline", "corrected", "peers"):
            summary = read(version)
            if version == "peers":
                self.assertEqual(summary["pyoxigraph"], volume_peer.VERSION)
                self.assertEqual(summary["jars"], java.PIN)
            else:
                self.assertEqual(summary["revision"], BASE if version == "baseline" else FIXED)
                self.assertEqual(summary["limits"], volume_probe.LIMITS)
            self.assertEqual(set(summary["attempts"]), set(packet.GRAPHS))
            for graph, trial in summary["attempts"].items():
                cases = list(packet.requests(graph))
                self.assertEqual(trial["graph"], digest(packet.serialized(packet.GRAPHS[graph])))
                self.assertEqual(trial["questions"], packet.pin(cases))
                self.assertEqual(trial["expected"], [q.expected for q in cases])
                arms = trial["arms"]
                if version == "peers":
                    self.assertEqual(set(arms), {"pyoxigraph", "memory", "hdt"})
                    self.assertEqual(arms["memory"], arms["hdt"])
                else:
                    self.assertEqual(set(arms), set(volume_probe.MODES))
                    self.assertEqual(arms["ids"], arms["owned"])
                    self.assertEqual(arms["owned"], arms["http"])
                for name, arm in arms.items():
                    counts = self.check_arm(arm, graph, cases)
                    if graph == "active":
                        self.assertEqual(counts, (336 if name == "pyoxigraph" else 396, 0, 0))
                    else:
                        self.assertEqual(counts, expected[name if version == "peers" else version])

    def test_original_and_two_images(self):
        old = parse((volume_io.EVIDENCE / "images/outcomes.json").read_bytes())
        for inputs, results in (("baseline", "base-images"), ("corrected", "fixed-images")):
            version, images = read(inputs), read(results)
            for name in ("revision", "limits", "binaries"):
                self.assertEqual(images[name], version[name])
            self.assertEqual(set(images["attempts"]), set(old["attempts"]))
            for label, record in images["attempts"].items():
                earlier = old["attempts"][label]
                self.assertEqual(record["profile"], earlier["profile"])
                arms = record["typed"]
                self.assertEqual(set(arms), set(volume_probe.MODES))
                self.assertEqual(arms["ids"], arms["owned"])
                self.assertEqual(arms["owned"], arms["http"])
                for name, series in arms.items():
                    self.assertEqual(series["graph"]["status"], "match")
                    if inputs == "baseline" or label != "original":
                        self.assertEqual(series, earlier["typed"][name])
                    if inputs == "corrected":
                        self.assertEqual(series["statuses"], {"match": 1199})
                        self.assertEqual(series["differences"], [])
