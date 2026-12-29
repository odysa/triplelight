"""Engine-free tests with a tiny generated graph and mocked process receipts."""
from collections import Counter
import csv
import json
from pathlib import Path
import struct
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import extract
import panel
import receipt
from reference import BASE, MAX, WIDTH, describe, generate, identity, prove_certificate, read, save, sha256


def v5(arm, n):
    k = 4 if arm == "A" else 6
    directory = 36*((n+255)//256)
    files = [b"" if arm == "A" and i in (1, 5) else
             struct.pack("<8sQQ", b"RDFIDX05", n, 256) + bytes(32+directory+i+1)
             for i in range(6)]
    header = b"TLABC01" + arm.encode() + struct.pack("<7Q", 0, *map(len, files))
    blob = header + sha256(header).digest() + b"".join(files)
    return blob, [dict(stage="build", engine=receipt.NATIVE[arm], input_rows=n, bytes=len(blob),
                       load_ns=2, build_ns=3, persist_ns=5, load_through_sync_ns=11,
                       framing=56*k+96, navigation=k*directory, payload=1,
                       replicas=len(blob)-96-(56+directory)*k-1)]


def rect(arm, n):
    layout, codec = receipt.RECT[arm]
    mode = ("stars", "forward", "reverse", "dual-stars").index(layout)
    data = struct.pack("<8sQQ", b"TLRECT02", 2, n) + arm.encode().ljust(700, b".")
    return data, [dict(stage="build", layout=layout, codec=codec, read_ns=2, construct_ns=3,
                       write_sync_ns=5, total_ns=10),
                  dict(stage="image", rows=n, predicates=2, groups=4, members=n+4, bytes=len(data),
                       headers=88, navigation=20, incidence=len(data)-108,
                       modes=",".join("2" if i == mode else "0" for i in range(4)))]


def tsv(row):
    return "\t".join([row["stage"], *(f"{k}={v}" for k, v in row.items() if k != "stage")])


class Fake:
    def __init__(self):
        self.case, self.raw, self.cert, self.pages = generate()
        self.calls = Counter()
        self.fail = {}

    def run(self, folder, cmd, env, seconds, *, sample):
        job = folder.parent.name
        arm = job.split("-", 3)[3]
        native = arm in receipt.NATIVE
        name = folder.name
        c = self.case
        problem = self.fail.get((job, name))
        self.calls[arm, name] += 1
        (folder/"scratch").mkdir()
        (folder/"stderr").touch()
        blob, rows = (v5 if native else rect)(arm, c["rows"])
        if name == "build":
            assert cmd[1:3] == [arm, "build"] if native else cmd[1:3] == ["build", receipt.RECT[arm][0]]
            assert cmd[-1] == str(folder.parent/"image") if native else cmd[-1] == receipt.RECT[arm][1]
            (folder.parent/"image").write_bytes(blob)
        else:
            if native:
                rows = [dict(stage="open", engine=receipt.NATIVE[arm], open_ns=4)]
            else:
                rows[0] = dict(stage="open", validated_ns=4)
            if name == "verify":
                assert cmd[2] == "verify"
                rows.extend(dict(stage="verified", rank=i, rows=c["rows"]) for i in range(6))
            elif name in receipt.ORDERS:
                assert cmd[3] == name
                rows.append(dict(stage="scan", order=name, rows=c["rows"]))
                if name == "SPO":
                    Path(cmd[-1]).write_bytes(self.raw)
            else:
                i = 2 if native else 1
                assert cmd[i:i+5] == ["pair", str(folder.parent/"image"), "in_star", "106", "279"]
                assert cmd[i+5] == name
                mode = "view" if name in ("cert", "pages") else name
                used = c["centers"]*(24 if native else 40) if mode == "view" else 0
                for trial in range(1 if name in ("cert", "pages") else 4):
                    rows.append(dict(stage="pair", strategy=mode, trial=trial, answer=c["count"],
                        centers=c["centers"], steps=8, largest=c["largest"], covered=c["entries"],
                        used=used, allocated=used, total_ns=20-trial, scratch=0, probes=0, batch_rows=0))
                if name == "cert":
                    Path(cmd[-1]).write_bytes(self.cert + (b"x" if problem == "cert" else b""))
                    rows.append(dict(stage="cert", ns=4, scratch=16))
                if name == "pages":
                    assert cmd[-9] == str(folder) and cmd[-8] == str(WIDTH)
                    assert list(map(int, cmd[-7:])) == c["offsets"]
                    for j, (at, data) in enumerate(zip(c["offsets"], self.pages)):
                        (folder/f"{j}.le").write_bytes(data + (b"x" if j == 0 and problem == "page" else b""))
                        rows.append(dict(stage="page", index=j, offset=at, limit=WIDTH,
                                         rows=len(data)//24, scratch=0, ns=12, batch_rows=0))
        if problem == "truncated":
            rows.pop()
        if problem == "number":
            rows[-1]["largest"] += 1
        write = json.dumps if native else tsv
        (folder/"stdout").write_text("".join(write(r)+"\n" for r in rows))
        return dict(status="timeout" if problem == "timeout" else "ok", wall_ns=120, max_rss_bytes=1500,
                    temporary_peak_sampled_bytes=300, temporary_samples=2, exit_code=0)


def mocked_plan(root, repeats=2):
    case, raw, _, _ = generate()
    graph = root/"toy"
    graph.write_bytes(raw)
    binaries = {}
    for role in ("native", "rect"):
        path = root/role
        path.write_bytes(role.encode())
        binaries[role] = dict(path=str(path), sha256=identity(path)["sha256"])
    arms = panel.ARMS
    p = dict(boot="fixed", python=sys.version, sources={"toy": str(graph)}, cases={"toy": case},
             jobs=panel.schedule(arms, ["toy"], "latin")[:len(arms)*repeats], order_checks=True,
             binaries=binaries, code=panel.seal(), reserve_mib=256, watchdog=10)
    save(root/"plan.json", p)
    save(root/"seal.json", identity(root/"plan.json"))
    return p


class Checks(unittest.TestCase):
    def setUp(self):
        f = tempfile.TemporaryDirectory()
        self.addCleanup(f.cleanup)
        self.root = Path(f.name).resolve()
        self.fake = Fake()
        clocks = SimpleNamespace(time_ns=lambda: 1, perf_counter_ns=lambda: 1)
        system = SimpleNamespace(platform=lambda: "mock", machine=lambda: "mock")
        for obj in (patch.object(panel.resources, "run", self.fake.run),
                    patch.object(panel, "time", clocks),
                    patch.object(panel, "platform", system),
                    patch.object(panel.os, "umask"),
                    patch.object(panel, "boot_id", return_value="fixed"),
                    patch.object(panel.shutil, "disk_usage", return_value=type("Free", (), dict(free=10**10))),
                    patch("builtins.print")):
            obj.start()
            self.addCleanup(obj.stop)

    def test_schedule(self):
        for extra, n in (([], 5), (["dual-stars-unit"], 6)):
            jobs = panel.schedule(panel.ARMS+extra, ["155", "158"], "williams")
            for key in ("155", "158"):
                chosen = [j for j in jobs if j["case"] == key]
                exposures = Counter((j["arm"], j["position"]) for j in chosen)
                carry = Counter((a["arm"], b["arm"]) for a, b in zip(chosen, chosen[1:])
                                if a["round"] == b["round"])
                self.assertEqual(len(exposures), n*n)
                self.assertEqual(set(exposures.values()), {2 if n % 2 else 1})
                self.assertEqual(len(carry), n*(n-1))
                self.assertEqual(set(carry.values()), set(exposures.values()))
        self.assertEqual(len(panel.schedule(panel.ARMS, ["155", "158"], "latin")), 50)

    def test_identical_encodings(self):
        p = mocked_plan(self.root, 1)
        p["jobs"] = [dict(seq=i, block=1, round=1, position=i, case="toy", arm=arm,
                          slot=f"01-{i}-toy-{arm}") for i, arm in enumerate(
                              ("dual-stars-auto", "dual-stars-unit"), 1)]
        original = rect
        def same(arm, n):
            _, rows = original(arm, n)
            blob, _ = original("dual-stars-auto", n)
            return blob, rows
        with patch.object(sys.modules[__name__], "rect", side_effect=same):
            self.assertEqual(panel.run(self.root, p), 0)
            self.assertEqual(panel.run(self.root, p), 0)
        self.assertEqual(self.fake.calls["dual-stars-unit", "cert"], 0)
        self.assertEqual(self.fake.calls["dual-stars-unit", "pages"], 1)
        self.assertEqual(len(list(self.root.glob("*/image"))), 1)

    def test_arithmetic(self):
        case, _, cert, _ = generate()
        f = self.root/"cert"
        f.write_bytes(cert)
        self.assertEqual(prove_certificate(f, case)["derived_pages"], case["pages"])
        self.assertEqual(case["offsets"][-1], MAX)
        f.write_bytes(cert[:-1]+bytes([cert[-1]^1]))
        with self.assertRaises(ValueError):
            prove_certificate(f, case)
        corrupt = {**case, "certificate": identity(f)}
        with self.assertRaises(ValueError):
            prove_certificate(f, corrupt)

    def test_resume_and_extract(self):
        p = mocked_plan(self.root)
        self.assertEqual(panel.run(self.root, p, 1), 0)
        self.assertEqual(extract.report(self.root, p), 1)
        self.assertEqual(panel.run(self.root, panel.load(self.root)), 0)
        self.assertEqual(extract.report(self.root, p), 0)
        self.assertEqual(len(list(self.root.glob("*/image"))), 5)
        self.assertEqual(len(list(self.root.glob("*/cert/answer.le"))), 1)
        self.assertEqual(len(list(self.root.glob("*/SPO/proof.spo"))), 0)
        for arm in panel.ARMS:
            self.assertEqual(self.fake.calls[arm, "cert"], 1)
            self.assertEqual(self.fake.calls[arm, "pages"], 2)
            self.assertEqual(self.fake.calls[arm, "scan"], 2)
            self.assertEqual(self.fake.calls[arm, "probe"], 2*int(arm in receipt.NATIVE))
        qas = [read(f) for f in self.root.glob("extract-*/qa.json")]
        qa = next(q for q in qas if q["complete"])
        self.assertEqual(qa["rows"]["pages"], 70)
        self.assertEqual(qa["rows"]["contrasts"], 12)
        first = self.root/p["jobs"][0]["slot"]
        (first/"pages/2.le").write_bytes(b"tampered")
        self.assertEqual(extract.report(self.root, p), 1)

    def test_preserves_failure(self):
        p = mocked_plan(self.root)
        for job, (name, issue) in zip(p["jobs"][5:], (("pages", "page"), ("scan", "number"),
                                      ("view", "timeout"), ("build", "truncated"), ("jump", "truncated"))):
            self.fake.fail[job["slot"], name] = issue
        self.assertEqual(panel.run(self.root, p), 1)
        for j in p["jobs"][5:]:
            folder = self.root/j["slot"]
            self.assertEqual(read(folder/"report.json")["status"], "failed")
            self.assertTrue((folder/"image").exists())
        self.assertEqual(extract.report(self.root, p), 1)
        self.assertEqual(read(next(self.root.glob("extract-*/qa.json")))["statuses"]["failed"], 5)

    def test_rejects_wrong_certificate(self):
        p = mocked_plan(self.root, 1)
        job = p["jobs"][1]
        self.fake.fail[job["slot"], "cert"] = "cert"
        self.assertEqual(panel.run(self.root, p), 1)
        self.assertTrue((self.root/job["slot"]/"cert/answer.le").exists())

    def test_seals(self):
        p = mocked_plan(self.root, 1)
        with self.assertRaises(ValueError):
            panel.run(self.root, {**p, "boot": "another"})
        (self.root/"native").write_bytes(b"other")
        with self.assertRaises(ValueError):
            panel.run(self.root, p)
        (self.root/"plan.json").write_bytes(b"{}")
        with self.assertRaises(ValueError):
            panel.load(self.root)
        self.assertFalse(self.fake.calls)

    def invoke(self, *args):
        with patch.object(sys, "argv", ["panel.py", *map(str, args)]):
            return panel.main()

    def tools(self, version):
        opts = ["--rect-version", version]
        for role in ("native", "rect"):
            path = self.root/role
            path.write_bytes(role.encode())
            path.chmod(0o700)
            opts.extend(["--"+role, path, "--"+role+"-sha256", identity(path)["sha256"]])
        return opts

    def test_portable_frontend(self):
        out = self.root/"sample"
        opts = self.tools("04")
        with self.assertRaisesRegex(ValueError, "both --source"):
            self.invoke("plan", out, *opts)
        with self.assertRaisesRegex(ValueError, "toy takes no"):
            self.invoke("plan", out, *opts, "--toy", "--source-155", self.root)
        with self.assertRaisesRegex(ValueError, "rect SHA-256"):
            self.invoke("plan", out, *opts[:-2], "--toy")
        self.assertFalse(out.exists())
        self.assertEqual(self.invoke("plan", out, *opts, "--toy"), 0)
        with self.assertRaises(FileExistsError):
            self.invoke("plan", out, *opts, "--toy")
        p = panel.load(out)
        self.assertEqual(p["cases"], {"toy": self.fake.case})
        self.assertEqual(Path(p["sources"]["toy"]).read_bytes(), self.fake.raw)
        self.assertEqual(len(p["jobs"]), 5)
        self.assertEqual(self.invoke("run", out), 0)
        self.assertEqual(self.invoke("report", out), 0)

    def test_source_corruption_stops_all_builds(self):
        out = self.root/"input-change"
        self.assertEqual(self.invoke("plan", out, *self.tools("10"), "--toy"), 0)
        path = out/"toy.spo"
        raw = path.read_bytes()
        path.write_bytes(raw[:-1] + bytes([raw[-1]^1]))
        self.assertEqual(self.invoke("run", out), 1)
        self.assertEqual(self.invoke("report", out), 1)
        self.assertFalse(self.fake.calls)
        result, = out.glob("extract-*/qa.json")
        self.assertEqual(read(result)["statuses"], {"failed": 5})

    def test_source_pins(self):
        history = read(BASE/"historical.json")
        for name, digest in history["original_helpers_sha256"].items():
            raw = (BASE/name).read_bytes()
            # Recover the final blank line of these two historical scripts.
            if name in ("receipt.py", "extract.py"):
                raw += b"\n"
            self.assertEqual(sha256(raw).hexdigest(), digest)
        p = (BASE/"panel.py").read_bytes()
        r = (BASE/"reference.py").read_bytes()
        parts = {
            "boot_id_and_seal": p[p.index(b"def boot_id("):p.index(b"def schedule(")],
            "schedule": p[p.index(b"def schedule("):p.index(b"def locate_binaries(")],
            "plan_tail": p[p.index(b"        need(src.is_file()"):p.index(b"def stamp(")],
            "stamp_through_run": p[p.index(b"def stamp("):p.index(b"def main(")],
            "execution_dispatch": p[p.index(b'    start = task.add_parser("run")'):].rstrip(),
            "reference_start_through_generate": r[:r.index(b"def cases(")],
            "prove_certificate": r[r.index(b"def prove_certificate("):].rstrip(),
        }
        self.assertEqual({k: sha256(v).hexdigest() for k, v in parts.items()},
                         history["unchanged_sections_sha256"])
        for capture in history["captures"].values():
            self.assertEqual(sha256(self.fake.raw).hexdigest(),
                             capture["original_driver_sha256"]["toy.spo"])

    def test_two_panel_schemas(self):
        # Real schedules, CLI, retention, checks and extracts. Both inputs, executables
        # and all process data are fixtures. No production graph is opened.
        history = read(BASE/"historical.json")
        opts = []
        fake_inputs = {}
        for key in ("155", "158"):
            path = self.root/(key+".spo")
            path.write_bytes(self.fake.raw)
            opts.extend(["--source-"+key, path])
            fake_inputs[key] = self.fake.case
        for version in ("04", "10"):
            out = self.root/version
            capture = history["captures"][version]
            with patch.object(panel, "cases", return_value=fake_inputs):
                self.assertEqual(self.invoke("plan", out, *self.tools(version), *opts), 0)
            p = panel.load(out)
            self.assertEqual(len(p["jobs"]), 50)
            self.assertEqual(p["sources"], {k: str(self.root/(k+".spo")) for k in fake_inputs})
            # Substitute archival identities only in memory for a public plan digest comparison.
            keys = "arms calls design order_checks rect_version version watchdog width reserve_mib jobs"
            projected = {k: p[k] for k in keys.split()}
            projected["binaries"] = {"native": panel.ORIGINAL_SHA256["native"],
                                     "rect": panel.ORIGINAL_SHA256[version]}
            self.assertEqual(projected["binaries"], capture["binary_sha256"])
            projected["cases"] = {
                k: {f: v for f, v in c.items() if f not in ("audit_sha256", "pilot_records_sha256")}
                for k, c in read(BASE/"pins.json").items()
            }
            body = json.dumps(projected, sort_keys=True, indent=2) + "\n"
            self.assertEqual(sha256(body.encode()).hexdigest(), capture["projected_plan_sha256"])
            self.assertEqual(self.invoke("run", out), 0)
            self.assertEqual(self.invoke("report", out), 0)
            result, = out.glob("extract-*")
            qa = read(result/"qa.json")
            self.assertEqual(qa["rows"], capture["rows"])
            self.assertEqual(qa["statuses"], {"ok": 50})
            self.assertEqual(len(list(out.glob("*/image"))), 10)
            headers = {}
            for table, count in qa["rows"].items():
                with (result/(table+".csv")).open(newline="") as stream:
                    rows = csv.reader(stream)
                    names = next(rows)
                    headers[table] = " ".join(k for k in names if k != "free_before")
                    self.assertEqual(sum(len(r) == len(names) for r in rows), count)
            body = json.dumps(headers, sort_keys=True, separators=(",", ":"))
            self.assertEqual(sha256(body.encode()).hexdigest(), history["projected_headers_sha256"])


if __name__ == "__main__":
    unittest.main()
