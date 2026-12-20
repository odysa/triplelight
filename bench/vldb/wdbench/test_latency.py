"""Public timing evidence is paired by immutable input and complete answer."""
from contextlib import redirect_stdout
from datetime import datetime
from io import StringIO
from pathlib import Path
import unittest

from audit_pack import parse
import latency


ROOT = Path(__file__).resolve().parents[2] / "results/vldb-wave75"


def run(mode):
    return ROOT / f"sweep7-{mode}.json", ROOT / f"sweep7-{mode}-time.json"


class Latency(unittest.TestCase):
    def test_nearest_rank(self):
        self.assertEqual(latency.distribution([]), "— | — | — | —")
        self.assertEqual(latency.distribution([3_000_000, 1_000_000]),
                         "1.000 | 3.000 | 3.000 | 4.000")
        self.assertEqual(latency.distribution(i * 1_000_000 for i in range(100, 0, -1)),
                         "50.000 | 95.000 | 99.000 | 5050.000")

    def test_full_ids(self):
        output = StringIO()
        with redirect_stdout(output):
            latency.report([run("ids")])
        self.assertIn("2,658 and typed 1,211", output.getvalue())
        self.assertIn("| ids | All | 1,211 | 8,880,047 | 2.615 | 680.146 | 6401.806 | 394376.097 |",
                      output.getvalue())

    def test_missing_spurious_or_invalid_clocks(self):
        source, sidecar = run("ids")
        pack, identity = latency.load_pack(source)
        data = parse(sidecar.read_bytes())
        times = data["modes"]["ids"]
        complete = next(k for k, (_, n) in times.items() if n is not None)
        failed = next(k for k, (_, n) in times.items() if n is None)
        for case, pair in [(failed, [42, 11]), (failed, [0, None]), (complete, [3, None]),
                           (complete, [3, 4]), (complete, [2, True]), (complete, [3, 0]),
                           (complete, [3, 2, 1]), (complete, [3, 1.5]), (complete, [1 << 64, 1])]:
            original = times[case]
            times[case] = pair
            with self.subTest(case=case, pair=pair), self.assertRaises(ValueError):
                latency.validate(pack, identity, data)
            times[case] = original
        with self.assertRaises(ValueError):
            latency.validate(pack, "0" * 64, data)
        with self.assertRaises(ValueError):
            latency.validate(pack, identity, dict(data, boot_sha256="bad"))
        key = next(iter(times))
        times[key] = times.pop(key)
        with self.assertRaises(ValueError):
            latency.validate(pack, identity, data)

    def test_different_workers(self):
        with self.assertRaises(ValueError):
            latency.load_pack(ROOT / "original.json")
        with redirect_stdout(StringIO()), self.assertRaises(ValueError):
            latency.report([run("ids"), run("ids")])


class IndependentComparison(unittest.TestCase):
    def test_same_graph_typed_bags(self):
        jena = parse((ROOT / "derived.json").read_bytes())
        reference = jena["modes"]["jena"]["outcomes"]
        complete = {k: v for k, v in reference.items() if isinstance(v, list)}
        self.assertEqual((len(complete), sum(v[0] for v in complete.values())), (1065, 8201720))
        for m in ("ids", "http"):
            candidate, _ = latency.load_pack(run(m)[0])
            self.assertEqual(candidate["graph"], jena["graph"])
            self.assertEqual(candidate["mapping_sha256"], jena["mapping_sha256"])
            self.assertEqual(candidate["manifest_sha256"], jena["manifest_sha256"])
            answers = candidate["modes"][m]["outcomes"]
            self.assertEqual({k: answers[k] for k in complete}, complete)

    def test_campaign_bounds(self):
        jobs = parse((ROOT / "campaigns.json").read_bytes())
        for mode in ("http", "ids"):
            job = jobs[mode]
            pack, checksum = latency.load_pack(run(mode)[0])
            self.assertEqual(job["pack_sha256"], checksum)
            start = datetime.fromisoformat(job["start_utc"].replace("Z", "+00:00"))
            end = datetime.fromisoformat(job["end_utc"].replace("Z", "+00:00"))
            self.assertEqual((end - start).total_seconds(), job["elapsed_s"])
            entry = pack["modes"][mode]
            self.assertEqual(entry["starts"], len(entry["segments"]))
            for key, combine in (("peak_bytes", max), ("read_bytes", sum), ("oom_kill", sum)):
                self.assertEqual(job[key], combine(s[key] for s in entry["segments"]))
            samples = parse(run(mode)[1].read_bytes())["modes"][mode]
            self.assertLessEqual(sum(row[0] for row in samples.values()), (job["elapsed_s"] + 1) * 10**9)

    def test_stack_diagnostics_keep_the_failure(self):
        jena = parse((ROOT / "derived.json").read_bytes())
        evidence = parse((ROOT / "paths67.json").read_bytes())
        self.assertEqual(evidence["case"], "paths/67")
        self.assertEqual(jena["modes"]["jena"]["outcomes"]["paths/67"], "transport_error")
        original, fresh, capture, raised = evidence["attempts"]
        self.assertEqual(original["receipt_sha256"], jena["inputs_sha256"]["reference.json"])
        self.assertEqual(original["samples_sha256"], jena["inputs_sha256"]["samples.jsonl"])
        for record in (original, fresh, capture, raised):
            self.assertEqual(record["sample"]["case"], "paths/67")
            self.assertNotIn("typed", record["sample"])
        for record in (fresh, capture, raised):
            self.assertEqual(record["sample"]["start"], 1)
        self.assertEqual(capture["exception"], "java.lang.StackOverflowError")
        self.assertGreater(capture["alp_1_frames"], 0)
        self.assertEqual(raised["stack_mib"], 16)
        self.assertEqual(raised["sample"]["status"], "oversized_rows")
        first, second = evidence["isolated_path_replays"]
        self.assertTrue(first["overflow"])
        self.assertEqual(first["sample"]["status"], "transport_error")
        self.assertFalse(second["overflow"])
        self.assertEqual(second["stack_mib"], 16)
        self.assertEqual(second["sample"]["status"], "timeout")


if __name__ == "__main__":
    unittest.main()
