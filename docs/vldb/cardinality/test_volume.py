"""Fast offline checks, with no dependency on external RDF sources or binaries."""
from collections import Counter
import gzip
import json
import unittest

from . import volume_acquire, volume_arq, volume_cases, volume_comparison, volume_fixtures
from . import volume_io, volume_packet, volume_peer, volume_plan, volume_probe, volume_w3c
from .capture import canonical
from audit_pack import parse
from prepare import digest

TINY = volume_io.EVIDENCE / "tiny"


class Boundaries(unittest.TestCase):
    def test_registration(self):
        plan = volume_acquire.registration()
        self.assertEqual([len(plan[k]) for k in ("controls", "focus", "secondary", "roster")],
                         [24, 306, 151, 481])
        self.assertEqual(Counter(plan["syntax"][k][0] for k in plan["focus"]), {"ready": 306})
        self.assertEqual(Counter(x[0] for x in plan["syntax"].values()),
                         {"ready": 1174, "nested": 3, "cycle": 19, "no_seed": 3})

    def test_real_control_labels_and_anchors(self):
        keys = volume_acquire.registration()["controls"]
        _, base = volume_plan.prior()
        anchors, *_ = volume_plan.report.anchors()
        # Only check historical input agreement. A missing fresh control fails closed.
        result = volume_comparison.gate(keys, base, anchors, {})
        self.assertEqual(result["passed"], 0)
        self.assertEqual(len(result["failures"]), 24)

    def test_frozen_change(self):
        before = parse((volume_io.EVIDENCE / "precursor/registration.json").read_bytes())
        after = volume_acquire.registration()
        self.assertEqual([k for k in before if after[k] != before[k]],
                         ["java_sha256", "syntax", "syntax_sha256"])
        changes = set(k for k, v in before["syntax"].items() if after["syntax"][k] != v)
        self.assertEqual(len(changes), 7)
        self.assertEqual(len(changes.intersection(before["focus"])), 2)
        for k in changes:
            self.assertEqual([before["syntax"][k][0], after["syntax"][k][0]], ["nested", "ready"])

    def test_numeric_workers(self):
        fixtures = parse((TINY / "fixtures.json").read_bytes())
        self.assertEqual(fixtures["sources"], volume_io.commitments())
        native = parse((TINY / "ids.json").read_bytes())["suites"]
        for label, entry in fixtures["suites"].items():
            self.assertEqual(entry["source_sha256"], native[label]["source_sha256"])
            self.assertEqual(entry["arq"]["graph"]["status"], "match")
            self.assertEqual([r["i"] for r in entry["arq"]["differences"]],
                             [] if label in ("masks", "paired") else [105, 106])
            self.assertEqual(entry["workers"]["uncached"]["totals"]["hits"], 0)
            self.assertGreater(entry["workers"]["fixture"]["totals"]["hits"], 0)
            for group in entry["workers"].values():
                self.assertEqual(group["differences"], [])
                self.assertEqual(group["results"]["count"], entry["cases"])
                self.assertEqual(sum(group["results"].values()), entry["cases"] + entry["negative"])

    def test_packet(self):
        files = volume_packet.packet()
        for name, raw in files.items():
            self.assertEqual((TINY / "packet" / name).read_bytes(), raw)
        manifest = parse(files["manifest.json"])
        self.assertEqual(len(manifest["cases"]), 33)
        self.assertEqual(manifest["nt"], digest(files["graph.nt"]))
        self.assertEqual(manifest["answers_sha256"], digest(files["answers.json"]))
        records = parse(files["answers.json"])
        scores = {}
        for item in manifest["cases"]:
            key = item["label"]
            scores[key] = volume_packet.typed(canonical(records[key]), False)
            self.assertEqual(scores[key], item["typed"])
        for key in ("duplicate", "overlap", "nested"):
            self.assertEqual(scores[key], scores[key + "-union"])
        self.assertEqual([scores[k][0] for k in ("diamonds", "diamonds-plus", "product")], [2, 1, 9])
        self.assertEqual([scores[k][0] for k in ("values-option", "absent-option-start", "absent-join")], [0, 1, 0])

    def test_graph_guard_and_canonicalization(self):
        x = volume_cases.X
        iri = volume_cases.A
        self.assertNotEqual(volume_peer.key([x], [{x: iri}]), volume_peer.key([x], [{x: iri}, {x: iri}]))
        self.assertEqual(volume_peer.key([x], [{x: "_:1"}]), volume_peer.key([x], [{x: "_:b"}]))
        for rows in ([{x: "_:a"}, {x: "_:b"}], [{}]):
            with self.assertRaises(ValueError):
                volume_peer.key([x], rows)
        term = {"type": "literal", "value": "1", "datatype": volume_packet.INTEGER}
        self.assertEqual(volume_fixtures.token(term), volume_packet.XSD)
        with self.assertRaises(ValueError):
            volume_fixtures.token(dict(term, **{"xml:lang": "en"}))
        with self.assertRaises(ValueError):
            volume_packet.json_term("_:blank")

    def test_peer_packet(self):
        before = parse((TINY / "answer-order.json").read_bytes())
        for old, receipt in before.items():
            current = TINY / ("native.json" if old.startswith("native") else "oxigraph.json")
            self.assertEqual(digest(current.read_bytes()), receipt["replay_sha256"])
            body = parse(current.read_bytes())
            body["manifest"] = receipt["manifest"]
            version = (json.dumps(body, sort_keys=True, indent=2) + "\n").encode()
            self.assertEqual(digest(version), receipt["initial_sha256"])
        for name in ("native", "oxigraph", "arq"):
            doc = parse((TINY / f"{name}.json").read_bytes())
            self.assertEqual(doc["manifest"], digest(volume_packet.packet()["manifest.json"]))
            for arm, series in doc["arms"].items():
                actual = Counter()
                for (label, query, expect), row in zip(volume_probe.requests(), series["results"], strict=True):
                    self.assertEqual([label, digest(query.encode()), expect], [
                        row["label"], row["query_sha256"], row["expected"]])
                    if row["status"] == "different":
                        self.assertNotEqual(row["observed"], expect)
                        self.assertEqual(volume_packet.typed(canonical(row["body"]), False), row["observed"])
                    else:
                        self.assertEqual(row["observed"], expect)
                    actual[row["status"]] += 1
                self.assertEqual(series["statuses"], actual)
                self.assertEqual(actual["match"], {"oxigraph": 19, "arq": 28, "hdt": 28}.get(arm, 33))

    def test_w3c(self):
        self.assertEqual(digest((volume_io.EVIDENCE / "w3c.SHA256SUMS").read_bytes()), volume_w3c.PIN)
        controls = {}
        for engine in ("native", "oxigraph", "arq"):
            data = parse((TINY / f"w3c-{engine}.json").read_bytes())
            self.assertEqual(data["suite"], volume_w3c.REVISION)
            self.assertEqual(set(data["results"]), set(volume_w3c.SUITE))
            for label, row in data["results"].items():
                self.assertEqual(row["expected"], controls.setdefault(label, row["expected"]))
                self.assertEqual(row["approved"], volume_w3c.SUITE[label][-1])
                self.assertEqual(row["ordered"], label == "pp16")
                match = not (engine == "oxigraph" and label.startswith("zero_or_"))
                match = match and not (engine == "arq" and label == "values_and_path")
                self.assertEqual(match, row["expected"] == row["observed"])
                self.assertEqual(row["status"], "match" if match else "different")

    def test_full_tiny(self):
        modes = {}
        with gzip.open(TINY / "oxigraph-full.json.gz", "rb") as f:
            peer = parse(f.read())
        for mode in volume_probe.MODES:
            receipt = parse((TINY / f"{mode}.json").read_bytes())
            self.assertEqual(receipt["mode"], mode)
            for label, total, diff in zip(volume_cases.SUITES, (302, 302, 11789, 18548), (44, 16, 907, 16), strict=True):
                row = receipt["suites"][label]
                self.assertEqual(modes.setdefault(label, row), row)
                self.assertEqual(row["graph"]["status"], "match")
                self.assertEqual(row["statuses"], {"match": total})
                result = peer["results"][label]
                self.assertEqual(row["source_sha256"], result["source_sha256"])
                self.assertEqual(len(result["differences"]), diff)
                self.assertEqual(result["statuses"], {"match": total - diff, "different": diff})
                self.assertEqual(result["graph_equal"], label != "typed")
                for item in result["differences"]:
                    self.assertNotEqual(item["peer"], item["expected"])


class Protocol(unittest.TestCase):
    @staticmethod
    def fixture(item):
        raw = b"H 2 1 1 2 0\nV 0 fixture 0 " + item + b"\nE 1\n"
        return volume_io.decode(raw, ["key"], {"key": ["ready"]}, fixture=True)[1][0]

    def test_partial_and_over_budget(self):
        self.assertEqual(0, self.fixture(b"count 0 0 0 0 0 0 0 0 0")["rows"])
        self.assertIsNone(self.fixture(b"timeout - 2 1 1 2 2 0 0 0")["rows"])
        for entry in (b"count - 0 0 0 0 0 0 0 0", b"visits - 1 3 0 0 0 0 0 0",
                      b"timeout 0 0 0 0 0 0 0 0 0", b"count 9223372036854775808 0 0 0 0 0 0 0 0",
                      b"count 01 0 0 0 0 0 0 0 0", b"count 1 3 3 0 0 0 3 2 2",
                      b"count 1 3 3 0 1 2 0 0 0", b"count 1 20000001 0 0 0 0 0 0 0",
                      b"count 1 3 3 0 1 1 0 0 0\nV 1 fixture 0 count 1 0 0 0 0 0 0 0 0"):
            with self.assertRaises(ValueError):
                self.fixture(entry)

    def test_retry_partition(self):
        expected = [(0, "primary", "timeout", "-"), *[(i, "primary", "count", "0") for i in range(1, 330)],
                    (0, "repeat", "count", "1"), *[(i, "secondary", "window", "-") for i in range(330, 481)]]

        def read(items):
            lines = [f"V {i} {phase} {k} {status} {size} 0 0 0 0 0 0 0 0"
                     for i, (k, phase, status, size) in enumerate(items)]
            body = "\n".join(["H 2 1 1 2 0", *lines, f"E {len(items)}", ""])
            return volume_io.decode(body.encode(), list(range(481)), {k: ["ready"] for k in range(481)})[1]

        stages, answers = volume_comparison.phases(read(expected))
        self.assertEqual(answers[0], ("hdt_path_repeat", 1))
        self.assertEqual(stages["primary"]["statuses"], {"count": 329, "timeout": 1})
        self.assertEqual(stages["repeat"]["statuses"], {"count": 1})
        for bad in (expected[:330] + expected[331:], expected + [expected[330]], expected[::-1]):
            with self.assertRaises(ValueError):
                read(bad)

    def test_typed_gate(self):
        typed = {"k": ("jena", [3, "bag"])}
        ids = {"k": ["ok", 3, "bag", None]}
        for ref in ({}, {"k": ("path", 4)}):
            self.assertEqual(0, volume_comparison.gate(["k"], ids, typed, ref)["passed"])
        self.assertEqual(1, volume_comparison.gate(["k"], ids, typed, {"k": ("path", 3)})["passed"])
        with self.assertRaises(ValueError):
            volume_comparison.gate(["k"], {"k": ["ok", 3, "other", None]}, typed, {})

    def test_arq_drain(self):
        valid = b"ready 1\nok 3 0 27\n" + b'{"results":{"bindings":[]}}'
        self.assertEqual(len(list(volume_arq.wire(valid, 1, 1))), 1)
        for raw in (valid[:-1], valid + b"x", valid.replace(b"0 27", b"1 27"), b"ready 1\ntimeout 1 0 1\nx"):
            with self.assertRaises(ValueError):
                list(volume_arq.wire(raw, 1, 1))
