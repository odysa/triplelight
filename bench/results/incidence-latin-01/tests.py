"""Offline mutation tests, including checks that operate after the digest gate."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from receipt import HERE, DIAG, TIMED, cases, decode, read, sha, validate
from source import check_body, wire
from tables import latency, lead, tables


class Guards(unittest.TestCase):
    def setUp(self):
        self.roster = cases()
        self.d = decode(DIAG, read(HERE / "diag.tsv"))
        self.t = decode(TIMED, read(HERE / "timed.tsv"))

    def reject(self, message):
        with self.assertRaisesRegex(ValueError, message):
            validate(self.d, self.t, self.roster)

    def test_slot(self):
        self.t.pop()
        self.reject("denominators")

    def test_position(self):
        self.t[0]["arm"], self.t[1]["arm"] = self.t[1]["arm"], self.t[0]["arm"]
        self.reject("schedule")

    def test_answer(self):
        self.t[0]["matches"] -= 1
        self.reject("answer")

    def test_cache(self):
        self.t[1]["resident"] = 1
        self.reject("file-cache")

    def test_timers(self):
        self.t[1]["api4_ns"] = self.t[1]["wall4_ns"] + 1
        self.reject("clock")

    def test_startup(self):
        self.t[2]["worker_ns"] = self.t[2]["startup_ns"]
        self.reject("lifetime")

    def test_fallback(self):
        r = next(x for x in self.d if x["route"] == "weighted_window")
        r["route"] = "fallback_unsupported"
        self.reject("dispatch")

    def test_work(self):
        r = next(x for x in self.d if x["route"] == "weighted_window")
        r["weighted_slots"] += 1
        self.reject("witness")

    def test_suffix(self):
        r = next(x for x in self.d if x["route"] == "suffix_used")
        r["suffix_fetched"] -= 1
        self.reject("suffix work")

    def test_silent_clock_edit(self):
        self.t[3]["api1_ns"] -= 1
        validate(self.d, self.t, self.roster)
        self.assertNotEqual(tables(self.t, self.roster)["totals.tsv"], read(HERE / "totals.tsv"))
        with self.assertRaisesRegex(ValueError, "digest"):
            read(HERE / "timed.tsv", "0" * 64)

    def test_prefix(self):
        self.assertEqual(lead([0.5, 1, 0.9, 0.8]), 3)
        self.assertEqual(lead([0.2, 0.1, 0.3, 1]), "-")
        self.assertEqual(latency(list(range(1, 53))), [26, 50, 52])

    def test_terms(self):
        rows = [["urn:a", "urn:b", "urn:c"]] * 2 + [["urn:d", "urn:b", "urn:a"]]
        keys = ["x1", "x2", "x3"]
        pages = [{"rows": rows}, {"rows": rows[::-1]}]
        c = dict(rows=3, orientation=0, order_sha256=sha(wire(rows)), bag_sha256=sha(wire(sorted(rows))))

        def body(order, kind="uri"):
            items = [{k: dict(type=kind, value=v) for k, v in zip(keys, row, strict=True)} for row in order]
            return wire(dict(head=dict(vars=keys), results=dict(bindings=items)))

        c["body_sha256"] = sha(body(rows))
        self.assertEqual(check_body(body(rows), c, pages), ([0], [0, 1]))
        for payload in (body(rows[::-1]), body(rows[1:]), body(rows, "literal"), body([rows[0]] * 3)):
            with self.assertRaises(ValueError):
                check_body(payload, dict(c, body_sha256=sha(payload)), pages)


if __name__ == "__main__":
    unittest.main()
