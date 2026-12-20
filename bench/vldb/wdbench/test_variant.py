"""Cross-check the read-only dictionary view against an explicitly converted fixture."""
import contextlib
import io
import json
import os
from pathlib import Path
import unittest

import hdt
from prepare import digest
import reference
import run
from test_protocol import Fixture
from test_reference import tiny_hdt


class Mapping(Fixture):
    def test_real_plan_is_pinned_to_the_original_bytes(self):
        receipt = dict(dataset=run.DATASET, expected_triples=run.TRIPLES,
                       hdt_sha256=run.graph(False)["source_hdt_sha256"])
        path = Path(__file__).with_name("variant.json")
        reference.mapping(path, receipt)
        self.assertEqual(receipt["graph_variant"], run.graph(False)["graph_variant"])
        self.assertEqual(receipt["mapping_sha256"], run.graph(False)["mapping_sha256"])
        changed = self.root / "changed.json"
        changed.write_bytes(path.read_bytes() + b"\n")
        with self.assertRaisesRegex(ValueError, "pinned"):
            reference.mapping(changed, receipt)
        with self.assertRaisesRegex(ValueError, "different graph"):
            reference.mapping(path, dict(receipt, hdt_sha256="0" * 64))


@unittest.skipUnless(os.getenv("WDBENCH_REFERENCE"), "provide compiled JVM tool")
class DerivedFixture(Fixture):
    def setUp(self):
        super().setUp()
        self.tool = Path(os.environ["WDBENCH_REFERENCE"])
        self.options = ["--tool", str(self.tool), "--heap-mb", "256", "--fixture-triples", "58"]
        self.index = self.root / "index"
        self.plan = self.root / "plan.json"
        self.source = self.fixture("input", False)
        # The shared term is ID 1, then the literal and the 54 object-only IRIs.
        self.mapping = dict(dataset="fixture", variant="fixture-derived", expected_triples=58,
                            hdt_sha256=digest(self.source.read_bytes()),
                            language={"object_id": 2, "from": "en", "to": "x-wdbench"},
                            iri=dict(prefix="urn:alias:", object_ids=list(range(3, 57))))
        hdt.main([str(self.source), str(self.index), *self.options])

    def fixture(self, name, derived):
        def iri(i):
            return f"<urn:alias:{i}>" if derived else f"<urn:i{i:02}>"

        lang = "x-wdbench" if derived else "en"
        rows = [f'<urn:s> <urn:p> "雪"@{lang} .', f"<urn:t> <urn:q> {iri(3)} .",
                "<urn:s> <urn:r> <urn:s> .", "<urn:held:3> <urn:pred:3> <urn:z:3> ."]
        rows.extend(f"<urn:s> <urn:p> {iri(i)} ." for i in range(3, 57))
        src = self.root / f"{name}.nt"
        target = self.root / f"{name}.hdt"
        src.write_text("\n".join(rows) + "\n")
        tiny_hdt(self.tool, src, target)
        return target


class Derived(DerivedFixture):
    def answers(self, name, converted=None):
        output = self.root / name
        flags = []
        if not converted:
            self.plan.write_text(json.dumps(self.mapping))
            flags = ["--index", str(self.index), "--variant", str(self.plan)]
        with contextlib.redirect_stdout(io.StringIO()):
            status = reference.main([str(self.root), str(converted or self.source), str(output),
                                     *self.options, "--suite", "full", "--require-complete", *flags])
        self.assertEqual(status, 0)
        for path in output.iterdir():
            self.assertNotIn("urn:", path.read_text())
        return json.loads((output / "reference.json").read_text())

    def test_both_directions_and_all_incidences(self):
        self.patterns(b"?x1 ?x2 ?x3", b"?x1 <urn:p> <urn:alias:3>", b"?x1 <urn:p> <urn:i03>",
                      '<urn:s> <urn:p> "雪"@x-wdbench'.encode(), '<urn:s> <urn:p> "雪"@en'.encode(),
                      b"?x1 <urn:p> ?x2 . ?x3 <urn:q> ?x2", b"<urn:t> <urn:q>/^<urn:p> ?x1",
                      b"<urn:s> <urn:p>+ ?x1", b"<urn:alias:3> ^<urn:q> ?x1",
                      b"<urn:alias:3> <urn:q> ?x1", b"?x1 <urn:p> ?x2 . OPTIONAL { ?x3 <urn:q> ?x2 }")
        explicit = self.answers("explicit", self.fixture("derived", True))
        view = self.answers("mapped")
        self.assertEqual(view["answers"], explicit["answers"])
        self.assertEqual([view["answers"][f"fixture/{i}"][0] for i in range(1, 12)],
                         [58, 1, 0, 1, 0, 1, 1, 55, 1, 0, 55])
        self.assertEqual((view["mapped_terms"], view["mapped_triples"]), (55, 56))
        self.assertEqual(view["graph_variant"], "fixture-derived")
        self.assertEqual(view["mapping_sha256"], digest(self.plan.read_bytes()))
        self.assertEqual(self.mapping["hdt_sha256"], digest(self.source.read_bytes()))

    def test_rejects_collisions_and_wrong_source_shape(self):
        self.patterns(b"?x1 ?x2 ?x3")
        for role in ["held", "pred", "z"]:
            self.mapping["iri"]["prefix"] = f"urn:{role}:"
            with self.assertRaisesRegex(RuntimeError, "startup verification"):
                self.answers(role)
        self.mapping["iri"]["prefix"] = "urn:alias:"
        for name, alternate in [("shared", 1), ("duplicate", 4), ("wrong-count", 57)]:
            self.mapping["iri"]["object_ids"][0] = alternate
            error = ValueError if name == "duplicate" else RuntimeError
            with self.assertRaises(error):
                self.answers(name)
            receipt = self.root / name / "reference.json"
            if receipt.exists():
                rejected = json.loads(receipt.read_text())
                self.assertFalse(rejected["answers"])
                self.assertNotIn("mapped_terms", rejected)
