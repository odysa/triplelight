"""Fault injection on a re-creatable four-order snapshot and four indexes."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import bridge_check as audit
import bridge_example as example
import bridge_grammar as grammar
import bridge_plan as plan
import bridge_points as points
import bridge_limits as limits
from matrix import save
from order_receipts import strict
from order_siblings import feed_digest
from resources import identity

ROOT = Path(__file__).resolve().parents[3] / "results/unified-comparisons"


def output(path, fields):
    (path / "stdout").write_text(" ".join(f"{k}={v}" for k, v in fields.items()))


class Physical(unittest.TestCase):
    def setUp(self):
        self.data = strict(ROOT / "example.json")
        self.source = self.data["source"]
        self.store = self.source["store"]
        self.n = self.store["rows"]
        self.frame = strict(ROOT / "columns.json")
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.base = Path(scratch.name)

    def test_input(self):
        path = self.base / "graph.nt"
        self.assertEqual(self.n, example.write_input(path))
        self.assertEqual(identity(path), self.source["nt"])
        rows = path.read_text().splitlines()
        self.assertEqual(len(set(rows)), self.n)
        self.assertGreater(len(rows), self.n)
        files = self.store["files"]
        self.assertEqual(
            self.data["A"]["total"], sum(f["bytes"] for f in files.values())
        )
        self.assertEqual(self.data["A"], audit.storage(self.store, None))

    def test_coverage(self):
        for arm, expected in zip("ADEFP", (12, 13, 13, 7, 13), strict=True):
            runs = list(plan.schedule(arm, self.n))
            self.assertEqual(len(runs), expected)
            self.assertEqual(len({p.name for p in runs}), expected)
            for phase in runs:
                if phase.action == "build":
                    continue
                raw = self.source["receipts"][phase.action]
                anchor = feed_digest(raw, phase.action, self.n, self.source["feeds"])
                self.assertEqual(anchor, self.source["feeds"][phase.action])
                self.assertEqual(phase.inputs[0], raw.get("source_order", phase.action))
            if arm != "A":
                record = self.data[arm]
                build = record["build"]
                self.assertEqual(
                    build["image"]["bytes"], sum(build["sections"].values())
                )
                self.assertEqual(
                    record["storage"], audit.storage(self.store, build["image"])
                )
                self.assertEqual(
                    set(record["scans"]),
                    {p.action for p in runs if p.action != "build"},
                )

    def test_wrong_controls(self):
        phase = next(plan.schedule("A", self.n))
        digests = self.source["receipts"]
        out = self.base / "stdout"
        out.write_text(digests["pos"]["sha256"] + "  -\n")
        with self.assertRaises(ValueError):
            audit.scanned(self.base, phase, None, digests)
        out.write_text(digests["spo"]["sha256"] + "  -\n")
        audit.scanned(self.base, phase, None, digests)
        for order in ("sop", "ops"):
            digests[order]["regroup"]["sorted_rows"] = 0
            with self.assertRaises(ValueError):
                feed_digest(digests[order], order, self.n, self.source["feeds"])

    def validate_grammar(self):
        h = self.data["F"]["build"]
        return grammar.validate_build(
            h["header"],
            self.source["census"],
            self.source["limits"]["F"],
            self.frame,
            h["image"]["bytes"],
        )

    def test_framing(self):
        self.assertEqual(self.validate_grammar(), self.data["F"]["build"]["sections"])
        path = self.base / "image"
        with path.open("wb") as out:
            out.write(grammar.FILE.pack(self.frame["signature"].encode(), self.n))
            for c in self.frame["columns"]:
                out.seek(c["offset"])
                out.write(grammar.COLUMN.pack(c["length"], c["base"], c["width"]))
            out.truncate(self.data["F"]["build"]["image"]["bytes"])
        self.assertEqual(grammar.inspect(path), self.frame)
        with path.open("ab") as out:
            out.write(b"\0")
        with self.assertRaises(ValueError):
            grammar.inspect(path)

    def test_corrupt_columns(self):
        for field, value in (
            ("length", self.n + 2),
            ("width", 65),
            ("offset", 4),
            ("base", 1 << 64),
        ):
            with self.subTest(field=field):
                self.frame = strict(ROOT / "columns.json")
                self.frame["columns"][1][field] = value
                with self.assertRaises(ValueError):
                    self.validate_grammar()
        self.frame = strict(ROOT / "columns.json")
        self.source["census"]["pos"]["labels"] += 1
        with self.assertRaises(ValueError):
            self.validate_grammar()

    def test_reverse_grammar_cannot_claim_synthetic_work_or_skip_eof(self):
        item = self.data["F"]
        for order in ("pos", "ops"):
            phase = plan.Phase("F", "cold", order, self.n)
            values = item["scans"][order]
            output(self.base, values)
            self.assertEqual(
                audit.grammar_scan(self.base, phase, item["build"]), values
            )
            for key in (
                "verified",
                "source_rows",
                "distinct",
                "scratch",
                "sorted",
                "buffered",
                "headers",
                "catalog_extra",
                "allow_" + order,
            ):
                with self.subTest(counter=key):
                    output(self.base, dict(values, **{key: values[key] ^ 1}))
                    with self.assertRaises(ValueError):
                        audit.grammar_scan(self.base, phase, item["build"])

    def test_wrong_order(self):
        for arm in ("D", "E"):
            item = self.data[arm]
            phase = plan.Phase(arm, "cold", "spo", self.n)
            values = item["scans"]["pos"]
            if arm == "D":
                output(self.base, dict(values, open_ns=1, scan_ns=2))
            else:
                save(self.base / "adaptive", dict(values, ns=2))
                (self.base / "adaptive").replace(self.base / "stdout")
            with self.assertRaises(ValueError):
                audit.scanned(self.base, phase, item["build"], {})

    def test_preflight(self):
        (self.base / "plan.log").touch()
        save(self.base / "plan", self.source["limits"]["D"])
        limits.check("D", self.source, self.base)
        self.source["limits"]["D"]["array_bytes"][1] -= 1
        with self.assertRaises(ValueError):
            limits.check("D", self.source, self.base)
        output(self.base, self.source["limits"]["F"])
        (self.base / "stdout").replace(self.base / "plan")
        limits.check("F", self.source, self.base)
        self.source["limits"]["F"]["image_ceiling"] += 1
        with self.assertRaises(ValueError):
            limits.check("F", self.source, self.base)

    def test_point_layout_and_full_size_admission(self):
        frame = strict(ROOT / "point-columns.json")
        h = self.data["P"]["build"]
        self.assertEqual(points.sections(frame, h["header"]), h["sections"])
        self.assertEqual(
            points.envelope(*points.dimensions(self.source)), self.source["limits"]["P"]
        )
        full = points.envelope(1253567798, 92498623, 8604)
        self.assertEqual(
            (full["vector_ceiling"], full["image_ceiling"], full["pso_vectors"]),
            (10588212291, 21750296393, 23247051577),
        )
        frame["columns"][-1]["length"] += 1
        with self.assertRaises(ValueError):
            points.sections(frame, h["header"])

    def test_point_replay_bounds(self):
        record = self.data["P"]
        sample = plan.Phase("P", "cold", "ops", self.n)
        values = record["scans"]["ops"]
        output(self.base, values)
        self.assertEqual(points.scan(self.base, sample, record["build"]), values)
        for field in (
            "verified",
            "distinct",
            "bytes",
            "sorted",
            "buffered",
            "ops_vectors",
        ):
            output(self.base, dict(values, **{field: values[field] ^ 1}))
            with self.assertRaises(ValueError):
                points.scan(self.base, sample, record["build"])

    def test_roles_of_producers(self):
        for arm in "DEFP":
            build = next(plan.schedule(arm, self.n))
            command = build.worker(
                self.base, self.base / "image", self.base, self.source
            )
            self.assertEqual(command.count("@second"), len(build.orders) - 1)
            self.assertEqual(command.count("-"), int(arm != "E"))
            self.assertEqual(
                build.inputs,
                {
                    "D": ["pos", "spo"],
                    "E": ["spo"],
                    "F": ["spo", "pos"],
                    "P": ["spo", "pos"],
                }[arm],
            )


if __name__ == "__main__":
    unittest.main()
