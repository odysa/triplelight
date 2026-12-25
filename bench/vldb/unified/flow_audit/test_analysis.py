"""Archive integrity, denominator, counter and matched-clock controls."""

import json
import tempfile
import unittest
from pathlib import Path

from . import answers, capture, paired, report
from .__main__ import DEFAULT


class CaptureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = capture.authenticated(DEFAULT)
        cls.raw = capture.unpack(cls.files)
        cls.results = report.analysis(cls.files, cls.raw)

    def modify(self, name, field, value):
        raw = self.raw.copy()
        item = capture.data(raw[name])
        item[field] = value
        raw[name] = json.dumps(item).encode()
        return raw

    def reject(self, raw, why):
        with self.assertRaisesRegex(ValueError, why):
            report.analysis(self.files, raw)

    def test_pins(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            for name, body in self.files.items():
                (d / name).write_bytes(body)
            (d / "flow.tgz").write_bytes(self.files["flow.tgz"][:-1])
            with self.assertRaisesRegex(ValueError, "flow.tgz"):
                capture.authenticated(d)
        with self.assertRaisesRegex(ValueError, "repeated key"):
            capture.data(b'{"abc": 3, "abc": 3}')

    def test_internal_inventory(self):
        inventory = capture.data(self.files["flow.inventory"])
        inventory["result/0-A-cold/stdout"]["bytes"] += 1
        with self.assertRaisesRegex(ValueError, "0-A-cold/stdout"):
            capture.unpack(
                {**self.files, "flow.inventory": json.dumps(inventory).encode()}
            )

    def test_denominator(self):
        r = self.results
        self.assertEqual(
            (len(r["phases"]), r["probe_slots_scheduled"], r["probe_slots_verified"]),
            (14, 960, 720),
        )
        self.assertEqual(r["rows_per_start"], 74780488)
        for i, n in ((1, 217362), (2, 32192)):
            f = r["phases"][f"{i}-A-warm"]
            self.assertNotIn("wall_ns", f)
            self.assertEqual(sum(f["unready"].values()), n)
        self.assertEqual(r["space"]["images"]["E"]["index_saved"], 15973092116)

    def test_admission(self):
        name = "result/1-A-warm/"
        self.reject(
            self.modify(name + "cache.json", "verified", True), "cache classification"
        )
        self.reject({**self.raw, name + "stdout": b""}, "work after refusal")
        self.reject(
            self.modify("result/status.json", "1-A-warm", "ok"), "launch status"
        )
        self.reject(self.modify("result/finished.json", "status", 0), "end")
        self.reject(
            self.modify("result/E-pos/cache.json", "pages", []), "checked files"
        )

    def test_direction_and_memory(self):
        self.reject(self.modify("result/E-pos/pos.log", "order", "spo"), "feed")
        self.reject(self.modify("result/E-build/image.json", "bytes", 1), "signature")
        self.reject(self.modify("result/E-pos/stdout", "decoded", 0), "tile pass")
        self.reject(
            self.modify("result/F-build/resources.json", "rss_sum_of_maxima", 0),
            "RSS sum",
        )
        self.reject(
            self.modify("result/E-spo/resources.json", "rss_sampled_bytes", 2**36),
            "resident limit",
        )
        name = "result/F-spo/stdout"
        self.reject(
            {**self.raw, name: self.raw[name].replace(b"verified=1", b"verified=0")},
            "cycle walk",
        )

    def test_sequence(self):
        name = "result/0-E-cold/stdout"
        rows = self.raw[name].splitlines()
        self.reject({**self.raw, name: b"\n".join(rows[:-1])}, "probe count")
        rows[0], rows[1] = rows[1], rows[0]
        self.reject({**self.raw, name: b"\n".join(rows)}, "request order")

    def test_values(self):
        def change(name, idx, key, value):
            path = "result/" + name + "/stdout"
            rows = self.raw[path].splitlines()
            rows[idx] = json.dumps({**capture.data(rows[idx]), key: value}).encode()
            return {**self.raw, path: b"\n".join(rows)}

        self.reject(change("truth", 0, "hash", 1), "positive identity")
        self.reject(change("truth", 118, "hash", 1), "positive identity")
        self.reject(change("truth", 117, "rows", 1), "prefix symmetry")
        self.reject(change("3-A-cold", 52, "hash", 42), "ordered result")
        self.reject(change("2-E-warm", 0, "rows", True), "integral counts")
        self.reject(change("1-E-warm", 25, "decoded", 42), "work drift")
        self.reject(change("0-E-cold", 17, "bytes", 0), "read accounting")

    def test_paired(self):
        summary = self.results["paired"]
        self.assertEqual(
            (
                summary["both_E_faster"],
                summary["both_E_slower"],
                summary["sign_changed"],
            ),
            (42, 76, 2),
        )
        for batch in summary["cold"].values():
            self.assertEqual(batch["kind"]["pair"]["only"]["E_slower"], 24)
            self.assertEqual(
                set(batch["singleton_deletions_reversing_total"]), {"OPS/3/seek"}
            )
            self.assertEqual(batch["all"]["E_faster"], 43)
            for key in ("anchor", "order", "kind"):
                for part in batch[key].values():
                    for metric in ("n", "A_ns", "E_ns", "E_slower", "E_faster"):
                        self.assertEqual(
                            part["only"][metric] + part["without"][metric],
                            batch["all"][metric],
                        )

    def test_ranks(self):
        self.assertEqual(
            answers.quantiles(list(range(120, 0, -1))), dict(p50=60, p95=114, p99=119)
        )
        s = paired.compare([(2, 2), (3, 6), (8, 4)], range(3))
        self.assertEqual((s["ties"], s["E_slower"], s["E_faster"]), (1, 1, 1))
        self.assertEqual(s["A_over_E_geomean"], 1.0)
        self.assertGreater(s["A_over_E_sum"], 1.0)


if __name__ == "__main__":
    unittest.main()
