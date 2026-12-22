"""Reconstruct all anchor probes under both correlation rules."""
from collections import Counter
import unittest

from . import java, volume_anchor as packet, volume_correlation, volume_fixtures, volume_io, volume_peer, volume_probe
from .capture import canonical
from .test_volume_anchor import BASE, FIXED, read as external
from audit_pack import parse
from prepare import digest

SCOPED = "3637012a80b451af254efdb57ebb8f230d917b22"
DATA = volume_io.EVIDENCE / "correlated"


def read(name):
    return parse((DATA / f"{name}.json").read_bytes())


class Correlated(unittest.TestCase):
    def test_question_pins(self):
        for graph, changes in (("outside", 164), ("active", 0)):
            sub, ctx = zip(*volume_correlation.requests(graph), strict=True)
            self.assertEqual(len(set(q.label for q in sub)), 528)
            self.assertEqual([q.query for q in sub], [q.query for q in ctx])
            self.assertEqual(sum(s != c for s, c in zip(sub, ctx, strict=True)), changes)
            for q in (*sub, *ctx):
                self.assertIn(q.expected, (0, 1))

    def check_arm(self, arm, graph, cases):
        statuses = Counter()
        counts = Counter()
        records = []
        self.assertEqual(arm["issues"], [])
        self.assertEqual(arm["graph"], volume_peer.key(["?o", "?p", "?s"],
                                                       volume_fixtures.graph_test(packet.GRAPHS[graph])[1]))
        for i, ((s, c), actual) in enumerate(zip(cases, arm["values"], strict=True)):
            self.assertIs(type(actual), int)
            self.assertIn(actual, (0, 1))
            observed = s.typed(actual)
            expected = s.typed(s.expected)
            status = "match" if observed == expected else "different"
            statuses[status] += 1
            counts[(observed == expected, observed == c.typed(c.expected))] += 1
            records.append([i, s.label, expected, observed, status])
        self.assertEqual(arm["statuses"], statuses)
        self.assertEqual(arm["records_sha256"], digest(canonical(records)))
        return tuple(counts[key] for key in ((True, True), (True, False), (False, True), (False, False)))

    def test_surfaces_and_peers(self):
        scores = {
            "baseline": (330, 8, 156, 34), "corrected": (364, 0, 164, 0),
            "sub": (364, 164, 0, 0), "ctx": (364, 0, 164, 0),
            "memory": (144, 164, 0, 220), "hdt": (144, 164, 0, 220),
            "pyoxigraph": (304, 0, 164, 60),
        }
        for label in ("baseline", "corrected", "sub", "ctx", "peers"):
            data = read(label)
            self.assertEqual(data["format"], "wd-anchor-correlation-v1")
            if label == "peers":
                self.assertEqual(data["pyoxigraph"], volume_peer.VERSION)
                self.assertEqual(data["jars"], java.PIN)
            else:
                self.assertEqual(data["revision"], {"baseline": BASE, "corrected": FIXED}.get(label, SCOPED))
                self.assertEqual(data["limits"], volume_probe.LIMITS)
            self.assertEqual(set(data["attempts"]), set(packet.GRAPHS))
            for graph, trial in data["attempts"].items():
                self.assertEqual(trial["graph"], digest(packet.serialized(packet.GRAPHS[graph])))
                cases = list(volume_correlation.requests(graph))
                sub, ctx = zip(*cases, strict=True)
                self.assertEqual(trial["substitution"], packet.pin(sub))
                self.assertEqual(trial["context"], packet.pin(ctx))
                arms = trial["arms"]
                if label == "peers":
                    self.assertEqual(set(arms), {"pyoxigraph", "memory", "hdt"})
                    self.assertEqual(arms["memory"], arms["hdt"])
                else:
                    self.assertEqual(set(arms), set(volume_probe.MODES))
                    self.assertEqual(arms["ids"], arms["owned"])
                    self.assertEqual(arms["owned"], arms["http"])
                for name, arm in arms.items():
                    expected = scores[name if label == "peers" else label] if graph == "outside" else (528, 0, 0, 0)
                    self.assertEqual(self.check_arm(arm, graph, cases), expected)

    def test_plain_and_image_cells(self):
        for label in ("sub", "ctx"):
            data = read(label)
            for suffix, prior in (("plain", "corrected"), ("images", "fixed-images")):
                replay = read(f"{label}-{suffix}")
                self.assertEqual(replay["attempts"], external(prior)["attempts"])
                for field in ("revision", "binaries", "limits"):
                    self.assertEqual(replay[field], data[field])
        self.assertNotEqual(read("sub")["binaries"], read("ctx")["binaries"])

    def test_initial_cli_failure_and_replay(self):
        old = [parse(x) for x in (DATA / "initial.jsonl").read_bytes().splitlines()]
        new = [parse(x) for x in (DATA / "replayed.jsonl").read_bytes().splitlines()]
        self.assertEqual(len(old), 14)
        self.assertEqual(len(new), 28)
        self.assertEqual(new[:14], old[::2] + old[1::2])
        for i, expected in enumerate((
            ("base01", 0, 1, 0, 0, 1, 1, 1),
            ("fixed01", 0, 1, 0, 0, 0, 1, 0),
            ("sub01", 1, 1, 0, 1, 1, 1, 0),
            ("ctx01", 0, 1, 0, 0, 0, 1, 0),
        )):
            name, *values = expected
            for j, n in enumerate(values):
                actual = new[7 * i + j]
                self.assertEqual(actual["arm"], name)
                self.assertEqual(actual["code"], 0)
                self.assertEqual(actual["q"], old[2 * j]["q"])
                body = parse(actual["out"].encode())
                self.assertEqual(body["head"]["vars"], ["x"])
                self.assertEqual(body["results"]["bindings"], [{"x": {"type": "uri", "value": "urn:missing"}}] * n)

    def test_first_step_sensitivity(self):
        cases = list(volume_correlation.readings("outside"))
        self.assertEqual(len(cases), 528)
        axes = Counter((s != c or a != b, s != a or c != b) for s, c, a, b in cases)
        self.assertEqual(axes, {(False, False): 264, (True, False): 164,
                                (False, True): 30, (True, True): 70})
        self.assertTrue(all(len(set(x)) == 1 for x in volume_correlation.readings("active")))
        for label, arm, expected in (
            ("baseline", "ids", [338, 486, 298, 516]),
            ("corrected", "ids", [364, 528, 264, 498]),
            ("sub", "ids", [528, 364, 428, 334]),
            ("ctx", "ids", [364, 528, 264, 498]),
            ("peers", "memory", [308, 144, 408, 174]),
            ("peers", "pyoxigraph", [304, 468, 204, 438]),
        ):
            values = read(label)["attempts"]["outside"]["arms"][arm]["values"]
            scores = [sum(x == y for x, y in zip(column, values, strict=True))
                      for column in zip(*cases, strict=True)]
            self.assertEqual(scores, expected)
