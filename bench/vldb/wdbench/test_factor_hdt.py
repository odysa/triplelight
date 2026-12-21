"""Validate replay gates independently of the private HDT and database."""

from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from factor_compressed_trials import MODES
from factor_diagnostic import encoded
from factor_hdt_capture import Selection, collect, register
from factor_hdt_fixture import DIRECT, document, fixtures, graph
from factor_hdt_oracle import COUNTERS, ROW_LIMIT, verdict, verify
from factor_hdt_verified import comparisons
from factor_panel import expected_document
from factor_scope import digest, mirror

FOLDER = Path(__file__).resolve().parents[2] / "results/optional-hdt"


def jobs():
    for tier, n in (("typed", 26), ("blank", 3), ("native", 11), ("open", 7)):
        for i in range(n):
            query = f"SELECT * WHERE {{ ?x <urn:{tier}> <urn:p{i}> }}".encode()
            yield Selection(query, ("x",), tier)


def response(answers):
    calls = dict.fromkeys(COUNTERS, 0)
    calls.update(components=1, leaves=answers)
    packet = dict(status="ok", count=answers, counters=calls, bag_status="ok")
    return packet, encoded(expected_document(answers))


class Reference(unittest.TestCase):
    def test_private_selection_and_complete_unstarted_replay(self):
        items = list(jobs())
        self.assertEqual(register(items)["tiers"], dict(typed=26, blank=3, native=11, open=7))
        with self.assertRaises(ValueError):
            register(items[1:])
        with TemporaryDirectory() as directory:
            root = Path(directory)
            counts = collect(None, root, items[:1], 0)
            self.assertEqual(counts, dict(window=1))
            self.assertEqual(json.loads((root / "0.json").read_text())["reply"], dict(status="window"))

    def test_literal_type_and_duplicate_checks(self):
        packet, scalar = response(1)
        bag = encoded(document(["x"], [{"x": {"type": "uri", "value": "urn:test"}}]))
        self.assertEqual(verify(packet, scalar, bag, {"x"})["count"], 1)
        for bad in (scalar.replace(b"#integer", b"#int"), scalar.replace(b'"1"', b'"01"'),
                    scalar.replace(b'"value":', b'"value": "0", "value":')):
            with self.assertRaises(ValueError):
                verify(packet, bad, bag, {"x"})
            self.assertEqual(verdict(packet, bad, bag, {"x"}), {"status": "invalid_answer"})
        bad = deepcopy(packet)
        bad["counters"]["leaves"] = 2
        with self.assertRaises(ValueError):
            verify(bad, scalar, bag, {"x"})
        with self.assertRaises(ValueError):
            verify(packet, scalar, bag, {"y"})

    def test_no_partial_bag_at_capacity(self):
        reply, scalar = response(ROW_LIMIT + 1)
        reply.update(bag_status="oversized_rows")
        self.assertEqual(verify(reply, scalar, None, {})["count"], ROW_LIMIT + 1)
        for bad in (b"", b"{}"):
            with self.assertRaises(ValueError):
                verify(reply, scalar, bad, {})
        with self.assertRaises(ValueError):
            verify(dict(reply, bag_status="oversized_bytes"), scalar, None, {})

    def test_missing_reference_never_uses_worker_row_count(self):
        job = list(jobs())[-1]
        engine = {(mirror(job.query), mode): dict(number=42) for mode in MODES}
        missing = {job.query: {"status": "timeout"}}
        outcome = comparisons(missing, [job], {}, engine)
        self.assertEqual(outcome["checks"].get("complete_scalars", 0), 0)
        self.assertEqual(outcome["workers"][MODES[0]], {"no_reference": 1})
        packet, _ = response(41)
        known = {job.query: dict(packet, bag_status="oversized_bytes")}
        other = comparisons(known, [job], {job.query: (None, None)}, engine)
        self.assertEqual(other["workers"][MODES[0]], {"mismatch": 1})

    def test_explicit_occupancy_per_variant(self):
        self.assertEqual(len(list(graph())), 5399)
        counts = Counter()
        for mask in range(DIRECT):
            for name, _, expected in fixtures(mask):
                counts[name] += len(expected["results"]["bindings"])
        self.assertEqual(counts["same"], counts["out"])
        self.assertEqual(counts["in"], counts["out"])
        self.assertEqual(counts["loop"], DIRECT * 3)
        self.assertGreater(counts["independent"], counts["out"])

    def test_registration_and_small_graph_certificate(self):
        schedule = (FOLDER / "schedule.json").read_bytes()
        fixture = (FOLDER / "fixture.json").read_bytes()
        self.assertEqual(digest(schedule), "9b2974ef16b6b600c6210547e81e1eadcc5c4e491f13d9395164ae16ae88ef80")
        self.assertEqual(digest(fixture), "9b51310ac703f445f296f56c65323b63a3baf19a453c23612d572488b714a985")
        frozen = json.loads(schedule)
        registration = register(list(jobs()))
        for field in registration.keys() - {"schedule"}:
            self.assertEqual(frozen[field], registration[field])
        expected = json.loads(fixture)
        self.assertEqual(expected["graph"], digest(("\n".join(graph()) + "\n").encode()))
        self.assertEqual(expected["controls"]["beyond_u64"], str(3 * 16**16))
        self.assertEqual(sum(expected["explicit"]["requests"].values()), 3072)
        self.assertEqual(expected["arq_matches"], 3077)
        self.assertEqual(expected["mapping"], dict(checked_objects=55, mapped_triples=56, hidden_source=0,
                                                    exposed_alias=2))
