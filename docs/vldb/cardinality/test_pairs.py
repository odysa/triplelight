"""Independent semantics, table boundaries and strict transcript consumption."""
import unittest
from unittest.mock import patch

from . import pair_fixture, pair_plan, pair_report, pair_trial, pair_wire
from audit_pack import parse

ROOT = pair_plan.EVIDENCE


def tiny(name):
    return parse((ROOT / "fixtures.json").read_bytes())["fixtures"][name]


def decode(lines):
    raw = ("\n".join(lines) + "\n").encode()
    return pair_wire.decode(raw, power=10, width=int(lines[0].split()[7]), fixture=True)


class PairChecks(unittest.TestCase):
    def test_registration(self):
        record = pair_trial.registration()
        self.assertEqual(list(pair_plan.CASES), record["primary"] + record["later"])
        self.assertEqual(record["table"], ["V 14336 29360128", "C 896 1 count 896 896 0 79",
                                          "C 897 1 slots 896 896 0 79", "C 7 128 count 896 7 7 5",
                                          "C 8 128 promotions 1023 8 7 8", "E 9216"])
        domain = pair_plan.domain()
        cells = [str(domain[k]) for k in pair_wire.DIMENSIONS.split()] + ["25", "1048576", "372182200"]
        self.assertEqual(pair_wire.header(cells, 25, 1 << 20)["array_bytes"], 372_182_200)

    def test_tiny_semantics(self):
        observations = parse((ROOT / "fixtures.json").read_bytes())
        self.assertEqual(list(pair_fixture.queries()), observations["queries"])
        attempts = 0
        for name, facts, width, status in pair_fixture.fixtures():
            data = tiny(name)
            answer = decode(data["stream"])
            self.assertEqual(data["expected"], pair_fixture.compare(facts, answer))
            self.assertEqual(answer["primary"]["status"], status)
            self.assertEqual(answer["domain"]["width"], width)
            for case in data["counts"]:
                self.assertEqual(case["size"], data["expected"][case["index"]])
                attempts += 1
        self.assertEqual(attempts, 43)

    def test_role_and_spelling(self):
        alias = decode(tiny("role-alias")["stream"])
        self.assertEqual(alias["diagonal"]["role_aliases"], 4)
        self.assertEqual(alias["diagonal"]["loops"], 0)
        self.assertEqual(alias["diagonal"]["rows"], 0)
        self.assertEqual([8, 10, 6, 6], tiny("typed")["expected"])

    def test_partition_scope(self):
        for name, expected in (("slots", 1024), ("promotions", 147456), ("width", None),
                               ("excess", None), ("work", None)):
            answer = decode(tiny(name)["stream"])
            self.assertIsNone(answer["primary"]["rows"])
            self.assertEqual(answer["partition_sum"], expected)

    def test_bad_wire(self):
        with self.assertRaises(ValueError):
            pair_wire.decode((ROOT / "initial-malformed.out").read_bytes(), power=10, width=8, fixture=True)
        rows = tiny("promotion")["stream"]
        for lines in (rows[:-1], rows[1:], rows + ["E 4"], rows[:2] + rows[3:]):
            with self.assertRaises(ValueError):
                pair_wire.decode(("\n".join(lines) + "\n").encode(), power=10, width=8, fixture=True)
        for i in (0, 1, 2, 3, 4, 5, 6, 7, 9, 10, 13):
            altered = list(rows)
            altered[i] = rows[i].rsplit(" ", 1)[0] + " 999999"
            with self.subTest(record=i), self.assertRaises(ValueError):
                decode(altered)
        for name in ("promotions", "slots", "excess", "width", "work"):
            trial = tiny(name)["stream"]
            trial[4] = trial[4].removesuffix("-") + "0"
            with self.assertRaises(ValueError):
                decode(trial)

    def test_changed_form(self):
        queries = list(pair_fixture.queries())
        for query, signature in zip(queries, pair_plan.CASES.values(), strict=True):
            with self.assertRaises(ValueError):
                pair_plan.forms(query.replace("?x0", "?x1").encode(), signature)

    def test_strata_and_disagreements(self):
        loop, shared, single, both = pair_plan.CASES
        values = decode(tiny("slots")["stream"])
        prior = {k: [] for k in pair_plan.CASES}
        prior[shared] = [dict(rows=10)]
        conflict = pair_report.compare(values, prior, {loop: 7}, {single})
        self.assertEqual([row["key"] for row in conflict["disagreements"]], [loop, shared, single])
        with patch.object(pair_report, "inspect", return_value=conflict), self.assertRaises(ValueError):
            pair_report.counts(None)
        prior[shared] = [dict(rows=1024)]
        exact = pair_report.compare(values, prior, {loop: 8}, set())
        with patch.object(pair_report, "inspect", return_value=exact):
            self.assertEqual(pair_report.counts(None), {loop: 8})
            self.assertEqual(pair_report.counts(None, include_partitions=True), {loop: 8, shared: 1024})
            self.assertEqual(pair_report.counts(None, include_later=True), {loop: 8, single: 9, both: 6})
            with self.assertRaises(ValueError):
                pair_report.counts(None, include_later=1)

    def test_live_shape_and_missing_pass(self):
        # Never read the benchmark graph. Exercise the real framing using tiny synthetic counts.
        header = "H 1253567798 92498623 8604 305877616 33580954 25 1048576 372182200"
        tiny_rows = tiny("typed")["stream"]
        body = [header, "R 0 1253567798", *tiny_rows[2:5], "R 1 1253567798", *tiny_rows[6:8], "E 4"]
        result = pair_wire.decode(("\n".join(body) + "\n").encode())
        self.assertEqual(result["primary"]["rows"], 10)
        self.assertEqual(result["partitions"], [])
        for malformed in (body[:-1], body[:5] + body[6:], body + ["E 4"]):
            with self.assertRaises(ValueError):
                pair_wire.decode(("\n".join(malformed) + "\n").encode())
