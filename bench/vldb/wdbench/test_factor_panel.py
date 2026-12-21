"""Explicit mapping enumeration and adverse receipt checks for the optional COUNT panel."""

from collections import defaultdict
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from factor_diagnostic import checked_rows, mirror_group
from factor_fixtures import fixtures, graph
from factor_panel import MEMORY, environment, expected_document, release, typed, work
from factor_scope import digest, parse


def explicit(facts, body):
    """Construct compatible mapping bags. The synthetic panel always binds shared keys."""
    mandatory, arms = parse(f"SELECT * WHERE {{ {body} }}".encode())

    def triples(atom):
        for fact in facts:
            row = {}
            for term, value in zip(atom, fact, strict=True):
                if term.startswith(b"?"):
                    row.setdefault(term, value)
                if row.get(term, term) != value:
                    break
            else:
                yield row

    def extend(left, right, columns, optional):
        def key(row):
            return tuple(row[c] for c in columns)

        by_key = defaultdict(list)
        for row in right:
            by_key[key(row)].append(row)
        for row in left:
            matches = by_key.get(key(row))
            if matches:
                for other in matches:
                    yield row | other
            elif optional:
                yield row

    def bgp(atoms):
        rows, names = iter([{}]), set()
        for atom in atoms:
            cols = {t for t in atom if t.startswith(b"?")}
            rows = extend(rows, triples(atom), sorted(names & cols), False)
            names |= cols
        return rows, names

    rows, bound = bgp(mandatory)
    for atoms, nested in arms:
        if nested:
            raise ValueError("unexpected synthetic group")
        right, cols = bgp(atoms)
        rows = extend(rows, right, sorted(bound & cols), True)
    return sum(1 for _ in rows)


class Panel(unittest.TestCase):
    def test_explicit_bags(self):
        facts = [line.split()[:3] for line in graph()]
        for item in fixtures():
            self.assertEqual(explicit(facts, item.body), item.count, item.name)

    def test_types_and_extra_rows(self):
        target = expected_document(12)
        self.assertTrue(typed(json.dumps(target), 12))
        self.assertFalse(typed(json.dumps(target), 13))
        for attr, bad in [("value", "012"), ("type", "uri"), ("datatype", "urn:integer")]:
            changed = deepcopy(target)
            changed["results"]["bindings"][0]["n"][attr] = bad
            self.assertFalse(typed(json.dumps(changed), 12))
        target["results"]["bindings"] *= 2
        self.assertFalse(typed(json.dumps(target), 12))
        self.assertFalse(typed(b'{"head":{},"head":{}}', 0))

    def test_trace_requires_a_complete_unique_attempt(self):
        line = (b"plan_trace strategy=optional-mass patterns=0 in=1 out=1 us=18 descriptor_bytes=64 "
                b"components=1 exceptions=1 seeks=33 counts=49 repeated=16 corrections=16 outcome=accepted\n")
        self.assertEqual(work(b"other\n" + line)["corrections"], 16)
        self.assertIsNone(work(b"ordinary\n"))
        for bad in (line + line, line[:-3], line.replace(b"accepted", b"budget")):
            with self.assertRaises(ValueError):
                work(bad)

    def test_discard_unverified_controls(self):
        inherited = dict(TL_OPTIONAL_MASS="auto", TL_CRJ="xyz", TRIPLELIGHT_TRACE_PLAN="1", TL_MEMORY_LOG="tmp")
        with patch.dict("os.environ", inherited, clear=True):
            self.assertEqual(environment("off"), {"RAYON_NUM_THREADS": "1"})
            self.assertEqual(environment("direct", "file"), {
                "RAYON_NUM_THREADS": "1", "TL_OPTIONAL_MASS": "direct",
                "TRIPLELIGHT_TRACE_PLAN": "1", "TL_MEMORY_LOG": "file"})
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "revision").write_text("1" * 40)
            (base / "sample").write_bytes(b"test")
            (base / "checksums").write_text("".join(
                f"{digest((base / name).read_bytes())}  {name}\n" for name in ["revision", "sample"]))
            self.assertEqual(release(base, "sample", "1" * 40)["sha256"], digest(b"test"))
            (base / "sample").write_bytes(b"changed")
            with self.assertRaises(ValueError):
                release(base, "sample", "1" * 40)

    def test_preserve_losses_and_check_each_request(self):
        jobs = [("case", b"q", 12)]
        first = dict(query=digest(b"q"), start=1, request=1, status="ok", plan=None, aborted=False,
                     memory=dict.fromkeys(MEMORY, 0), body=digest(b"ok"),
                     typed=digest(json.dumps(expected_document(12), sort_keys=True).encode()))
        second = dict(query=digest(b"q"), start=1, request=1, status="client_timeout", plan=None, aborted=True)
        summary = mirror_group(jobs, dict(off=checked_rows("off", jobs, [first]),
                                          auto=checked_rows("auto", jobs, [second])))
        self.assertEqual(summary["checked_rows"], dict(off=12, auto=0))
        self.assertEqual(summary["transitions"]["auto"], {"ok to client_timeout": 1})
        for key, value in (("request", 2), ("typed", "0" * 64), ("query", digest(b"x")), ("status", "surprise")):
            with self.assertRaises(ValueError):
                checked_rows("off", jobs, [{**first, key: value}])
        with self.assertRaises(ValueError):
            checked_rows("auto", jobs, [])

    def test_public_status_projection_rejects_inconsistent_transitions(self):
        from check_factor_panel import totals
        from factor_panel import MODES

        jobs = [("kind", b"query", 123)]
        baseline = dict(status="ok", memory=dict.fromkeys(MEMORY, 0), plan=None)
        failed = dict(status="transport_error", plan=None)
        group = mirror_group(jobs, {k: [baseline if k == "off" else failed] for k in MODES})
        totals(group)
        group["transitions"]["direct"]["transport_error to ok"] += 1
        with self.assertRaises(ValueError):
            totals(group)

    def test_native_synthetic_work_and_input_hashes(self):
        from check_factor_panel import synthetic

        root = Path(__file__).resolve().parents[2] / "results/optional-mass"
        data = json.loads((root / "fixtures.json").read_bytes())
        synthetic(data)
        data["cases"]["spike"]["modes"]["exceptions"]["plan"]["seeks"] += 1
        with self.assertRaises(ValueError):
            synthetic(data)

    def test_public_receipts_and_negative_work(self):
        from check_factor_panel import check_work, verify

        root = Path(__file__).resolve().parents[2] / "results/optional-mass"
        verify(root)
        comparison = json.loads((root / "work.json").read_bytes())
        selected = json.loads((root / "mirrors.json").read_bytes())
        comparison["compared_to_direct"]["auto"]["added"] -= 1
        with self.assertRaises(ValueError):
            check_work(comparison, selected)
