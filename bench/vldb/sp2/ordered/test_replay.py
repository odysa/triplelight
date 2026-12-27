"""Adversarial replay of small synthetic metadata. No raw query packets or running engines."""
from copy import deepcopy
import gzip
from hashlib import sha256
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import replay as r


def key(text):
    return sha256(text.encode()).hexdigest()


def registry(label):
    return dict(revision=key(label)[:40], manifest=key(label + "-manifest"),
                tools={name: key(label + name) for name in ("triplelight", "examples/embedded_bench")})


def body(scale, name):
    return key(f"{scale}-{name}-wire")


def frame(job):
    http = job["mode"] == "http"
    calls = [dict(id=q, sweep=t, status="ok", correct=True, ns=4, rows=1, bytes=256, body=body(job["scale"], q),
                  code=200 if http else None, drop=None if http else 1)
             for t in (0, 1) for q in job["queries"]]
    return dict(job=job, label="ok", calls=calls, rss_bytes=4096, wall_ns=40)


def panel(root, scale):
    roster = list(r.jobs("paired", scale))
    refs = {f"{g}-{v}": dict(rows=1, digest=key(f"{scale}-{g}-{v}")) for g in r.GROUPS for v in r.VARIANTS}
    bodies = {body(scale, q): dict(bytes=256, **refs[q]) for q in roster[0]["queries"]}
    raw = gzip.compress(b"".join(r.canonical(frame(j)) + b"\n" for j in roster), mtime=0)
    (root / f"paired-{scale}.jsonl.gz").write_bytes(raw)
    return dict(study="paired", scale=scale, nt=r.GRAPHS[scale], sha256=sha256(raw).hexdigest(),
                schedule=sha256(r.canonical(roster)).hexdigest(), reference=refs, bodies=bodies,
                base=registry("base"), candidate=registry("candidate"), driver=key("driver"),
                plan=key(f"plan-{scale}"), audit=key(f"audit-{scale}"), seal=key(f"seal-{scale}"))


class Replay(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.index = dict(host=key("host"), panels=[panel(self.root, scale) for scale in sorted(r.GRAPHS)])

    def write(self, index):
        raw = r.canonical(index) + b"\n"
        (self.root / "index.json").write_bytes(raw)
        return sha256(raw).hexdigest()

    def test_detached_pin_covers_consistent_rewrite(self):
        pin = self.write(self.index)
        tables = r.replay(self.root, pin)
        self.assertEqual([len(tables[t]) for t in ("process", "service", "paired", "tails")], [24, 48, 108, 432])
        self.assertEqual(sum(row["ok"] for row in tables["service"]), 768)
        p = self.index["panels"][0]
        q = "name1-mixed"
        p["reference"][q]["digest"] = p["bodies"][body(p["scale"], q)]["digest"] = key("other")
        self.write(self.index)
        with self.assertRaisesRegex(ValueError, "index digest"):
            r.replay(self.root, pin)

    def test_structure_even_with_fresh_pins(self):
        def reject(change):
            index = deepcopy(self.index)
            change(index["panels"])
            pin = self.write(index)
            with self.assertRaises(ValueError):
                r.replay(self.root, pin)

        reject(lambda ps: ps.pop())
        reject(lambda ps: ps.append(ps[0]))
        reject(lambda ps: ps[1].update(candidate=registry("swapped")))
        reject(lambda ps: ps[1].update(driver=key("other")))
        reject(lambda ps: ps[1].update(nt=ps[0]["nt"]))
        reject(lambda ps: ps[0].update(private_path="leak"))
        reject(lambda ps: ps[0]["reference"].pop("name1-keys"))
        reject(lambda ps: ps[0]["reference"]["name1-bag"].update(rows=2))
        reject(lambda ps: ps[0]["bodies"][body(ps[0]["scale"], "name1-mixed")].update(rows=True))

    def test_recompression_requires_new_receipt(self):
        pin = self.write(self.index)
        path = next(self.root.glob("*.jsonl.gz"))
        path.write_bytes(gzip.compress(gzip.decompress(path.read_bytes()), mtime=7))
        with self.assertRaisesRegex(ValueError, "changed archive"):
            r.replay(self.root, pin)

    def test_process_contract(self):
        p = self.index["panels"][0]
        job = next(r.jobs("paired", p["scale"]))
        for invalid in (dict(sweep=False), dict(rows=True), dict(bytes=256.0), dict(status="wrong"),
                        dict(drop=-1), dict(ns=0), dict(extra=True), dict(body=key("different"))):
            f = frame(job)
            f["calls"][0].update(invalid)
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                r.check_frame(f, job, p["reference"], p["bodies"])
        for invalid in (dict(job=dict(job, block=False)), dict(wall_ns=39), dict(calls=frame(job)["calls"][:-1])):
            with self.assertRaises(ValueError):
                r.check_frame(dict(frame(job), **invalid), job, p["reference"], p["bodies"])

        http = next(j for j in r.jobs("paired", p["scale"]) if j["mode"] == "http")
        for invalid in (dict(code=200.0), dict(code=500), dict(drop=0)):
            f = frame(http)
            f["calls"][0].update(invalid)
            with self.assertRaises(ValueError):
                r.check_frame(f, http, p["reference"], p["bodies"])

    def test_missed_slot_is_retained_without_claiming_issue(self):
        p = self.index["panels"][0]
        job = next(r.jobs("paired", p["scale"]))
        f = frame(job)
        f["label"] = "absent"
        f["calls"][0].update(status="wrong", correct=False)
        f["calls"][-1].update(status="absent", correct=None, ns=None, bytes=None, body=None, drop=None, rows=None)
        r.check_frame(f, job, p["reference"], p["bodies"])
        counts = r.service(f["calls"])
        self.assertEqual([counts[k] for k in ("issued", "absent", "wrong", "ok")], [7, 1, 1, 6])
        f["calls"][-1]["ns"] = 5
        with self.assertRaises(ValueError):
            r.check_frame(f, job, p["reference"], p["bodies"])


if __name__ == "__main__":
    unittest.main()
