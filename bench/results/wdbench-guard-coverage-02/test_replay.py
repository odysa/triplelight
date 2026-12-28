"""Check arithmetic, rejection paths and indistinguishable anonymous assignments."""
from collections import Counter
import itertools
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import replay as r


def replace(data, index, **updates):
    rows = [line.split("\t") for line in data.decode("ascii").splitlines()]
    for key, value in updates.items():
        rows[index + 1][rows[0].index(key)] = str(value)
    return ("\n".join("\t".join(row) for row in rows) + "\n").encode("ascii")


def anonymous(report, misses, parked=0):
    """Realize the released marginals with arbitrary stock misses on eligible positions."""
    gain = set(misses)
    r.require(len(gain) == report["gains"] and all(0 <= i < r.ELIGIBLE for i in gain), "gain universe")
    unseen = set(range(r.REFERENCES + parked, r.REFERENCES + parked + 16))
    result = {}
    for arm, metrics in report["arms"].items():
        failures = gain if arm == "N" else set()
        labels = ["memory_limit" if i in failures else "match" for i in range(r.ELIGIBLE)]
        labels.extend(["output_limit"] * (r.REFERENCES - r.ELIGIBLE))
        remaining = Counter({k: metrics[k] for k in r.OUTCOMES})
        remaining.subtract(labels)
        remaining.subtract(unverified=len(unseen))
        r.require(all(n >= 0 for n in remaining.values()), "negative multiplicity")
        rest = iter(remaining.elements())
        labels.extend("unverified" if i in unseen else next(rest) for i in range(r.REFERENCES, r.FULL))
        r.require(next(rest, None) is None, "unplaced response")
        result[arm] = labels
    return result


class Replay(unittest.TestCase):
    def setUp(self):
        self.files = {k: r.checked(r.HERE / k, pin) for k, pin in r.SOURCES.items()}

    def test_replay(self):
        report = r.compute(self.files)
        self.assertEqual(r.encoded(report), (r.HERE / "summary.json").read_bytes())
        self.assertEqual(report["total"], 11080)
        self.assertEqual(report["possible_gain_overlap_across_interfaces"], [0, 11])

    def test_schema(self):
        with self.assertRaisesRegex(ValueError, "release inputs"):
            r.compute({**self.files, "extra.tsv": b""})
        with self.assertRaisesRegex(ValueError, "release inputs"):
            r.compute({"outcomes.tsv": self.files["outcomes.tsv"]})
        for name, data in self.files.items():
            lines = data.splitlines(keepends=True)
            for bad in [data[:-1], data + lines[-1], data + b"\n", data.replace(b"\n", b"\r\n"),
                        data.replace(b"api", b"arm"), b"".join([lines[0], *reversed(lines[1:])]),
                        b"".join([lines[0], lines[-1], *lines[2:]]), data.replace(b"ids", b"ids\t")]:
                with self.subTest(name=name), self.assertRaises(ValueError):
                    r.compute({**self.files, name: bad})

    def test_bad_cells(self):
        malformed = ["", "-1", "+11", "11 ", "011", "1e1", "1", "2", "12345", "inf"]
        for n in malformed:
            with self.subTest(value=n), self.assertRaises(ValueError):
                r.compute({**self.files, "paired.tsv": replace(self.files["paired.tsv"], 0, G_only=n)})

    def test_changed_census(self):
        for name, edit in [
            ("outcomes.tsv", dict(gate_assigned=31)),
            ("outcomes.tsv", dict(diagnostic_assigned=0)),
            ("outcomes.tsv", dict(full_assigned=2657)),
            ("outcomes.tsv", dict(timeout=4)),
            ("outcomes.tsv", dict(match=1237, memory_limit=751)),
            ("outcomes.tsv", dict(oom=3, timeout=3)),
            ("outcomes.tsv", dict(mismatch=3, timeout=3)),
            ("outcomes.tsv", dict(error=3, timeout=3)),
            ("paired.tsv", dict(neither=1412)),
            ("paired.tsv", dict(N_only=3, both=1233, G_only=14, neither=1408)),
            ("paired.tsv", dict(G_only=10, neither=1412)),
        ]:
            with self.subTest(name=name, edit=edit), self.assertRaises(ValueError):
                r.compute({**self.files, name: replace(self.files[name], 0, **edit)})

    def test_input_digest(self):
        with self.assertRaisesRegex(ValueError, "digest"):
            r.checked(r.HERE / "outcomes.tsv", r.SOURCES["paired.tsv"])
        with self.assertRaisesRegex(ValueError, "digest"):
            r.compare(r.compute(self.files), r.HERE)

    def test_overlap_formula(self):
        for n in range(7):
            sets = [set(t) for i in range(n + 1) for t in itertools.combinations(range(n), i)]
            for a in range(n + 1):
                for b in range(n + 1):
                    observed = {len(x & y) for x in sets for y in sets if len(x) == a and len(y) == b}
                    low, high = r.overlap(a, b, n)
                    self.assertEqual(observed, set(range(low, high + 1)))

    def test_same_tables_allow_every_overlap(self):
        report = r.compute(self.files)
        # These labels are anonymous, synthetic and in arbitrary order.
        fixed = set(range(11))
        for overlap in range(12):
            variable = set(range(overlap)) | set(range(11, 22 - overlap))
            for api, missed in (("ids", fixed), ("http", variable)):
                spec = report["per_interface"][api]
                labels = anonymous(spec, missed, 16 if api == "http" else 0)
                for arm in labels:
                    actual = Counter(labels[arm])
                    self.assertEqual([actual[k] for k in r.OUTCOMES],
                                     [spec["arms"][arm][k] for k in r.OUTCOMES])
                gains = {i for i, (a, b) in enumerate(zip(labels["N"], labels["G"], strict=True))
                         if a != "match" and b == "match"}
                self.assertEqual(gains, missed)
                self.assertEqual(spec["losses"], 0)
                self.assertEqual(spec["verified_by_both"], labels["N"].count("match"))
                self.assertEqual(spec["verified_by_neither"], r.FULL - labels["G"].count("match"))
            self.assertEqual(len(fixed & variable), overlap)


if __name__ == "__main__":
    unittest.main()
