"""Pure Python. No native binaries, sockets, timers or captured measurements."""

from collections import Counter
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import accounting
import fan
import membership
import protocol as p
import report
import study
import suite
from suite import wire

BINS = {b: {api: dict(path=f"/{b}/{exe}") for api, exe in p.APIS.items()} for b in "kg"}


def sample(n, arm, swapped=False):
    heads = (n + 63) // 64
    hierarchy = 8 * (heads + (heads + 63) // 64) if heads > 1 else 8
    stack = 14 * n if arm == "K" else 2 * hierarchy + 24 * ((n + 511) // 512) + 8 * n
    q = stack + 2 * hierarchy + (2 if arm == "K" else 4) * heads
    ids = 40 if n <= 129 else 40 << (((n + 128) // 129 - 1).bit_length())
    return dict(
        arms=2,
        candidates=n,
        scc_bytes=q,
        count_seeks=0,
        fill_seeks=2 * n,
        edge_seeks=fan.model(n, arm, swapped)["edge_seeks"],
        order_seeks=2,
        rows=n,
        id_bytes=ids,
        id_peak_bytes=ids if n <= 129 else ids + ids // 2,
        fresh_bytes=hierarchy,
        stack_bytes=stack,
        output_bytes=32 * n,
        component_peak_bytes=ids + max(q, 32 * n + hierarchy),
        domain_complete=1,
        active_peak=n,
        depth_peak=2,
        bucket_peak=2,
        stack_full=0,
    )


def marker(fields, status="accepted"):
    result = f"DIAGONAL342 mode=sparse status={status}"
    return (result + "".join(f" {k}={v}" for k, v in fields.items()) + "\n").encode()


def body(values):
    cells = [{"x": dict(type="uri", value=v[1:-1])} for v in values]
    return wire(dict(head=dict(vars=["x"]), results=dict(bindings=cells)))


class Protocol(unittest.TestCase):
    def test_inventory(self):
        maps = []
        for arm in "KG":
            inventory = p.HERE / f"{arm}.sha256"
            study.source(inventory, arm)
            with self.assertRaises(ValueError):
                study.source(inventory, "G" if arm == "K" else "K")
            maps.append(
                {
                    path: sha
                    for sha, path in (line.split("  ") for line in inventory.read_text().splitlines())
                }
            )
        a, b = maps
        self.assertEqual(a.keys(), b.keys())
        self.assertEqual(len(a), 20)
        self.assertEqual(
            {path.split("union/")[-1] for path in a if a[path] != b[path]},
            {"membership/fresh.rs", "membership/sparse.rs", "tests/pressure.rs"},
        )

    def test_all_assignments(self):
        total, calls, disk = 0, 0, 0
        for name in ("ordinary", "stress", "fan"):
            plan, data, cases = p.experiment(name, BINS)
            disk += len(data)
            del data
            arms = "KG" if name == "fan" else "KGUW"
            jobs = plan["schedule"]
            total += len(jobs)
            self.assertEqual(len(jobs), len(arms) * (2 if name == "stress" else 18))
            for j in jobs:
                block, arm, api = j["block"], j["arm"], j["api"]
                calls += len(list(p.calls(j)))
                env = p.environment(plan, Path("scratch"), j)
                self.assertEqual(env.get("TL_PATH_UNION"), "sparse" if arm in "KG" else None)
                self.assertEqual(env.get("TL_PATH_UNION_TRACE"), None if block else "1")
                self.assertEqual(
                    set(env) - {"TL_PATH_UNION", "TL_PATH_UNION_TRACE"},
                    {
                        "LC_ALL",
                        "TMPDIR",
                        "TRIPLELIGHT_SCRATCH_DIR",
                        "TRIPLELIGHT_HOST",
                        "PATH",
                        "RAYON_NUM_THREADS",
                    },
                )
                cmd = p.launch(plan, j, Path("out"), None if api == "ids" else 45678)
                binary = "k" if arm in "UK" else "g"
                self.assertEqual(cmd[0], BINS[binary][api]["path"])
                labels = [q for q, c in cases.items() if not block or c["group"]]
                self.assertCountEqual(j["order"], labels)
                if block:
                    self.assertEqual(
                        list(p.calls(j)),
                        [(phase, q) for phase in ("first", "repeat") for q in j["order"]],
                    )
            for api in p.APIS:
                seq = [j for j in jobs if j["api"] == api]
                self.assertCountEqual([j["arm"] for j in seq if not j["block"]], arms)
                if name == "stress":
                    continue
                rows = []
                previous = None
                first = []
                for block in range(1, 9):
                    jobs_b = [j for j in seq if j["block"] == block]
                    row = "".join(j["arm"] for j in jobs_b)
                    rows.append(row)
                    self.assertCountEqual(row, arms)
                    order = jobs_b[0]["order"]
                    self.assertTrue(all(j["order"] == order for j in jobs_b))
                    first.append(order[0])
                    if block % 2 == 0:
                        self.assertEqual(rows[-2], row[::-1])
                        self.assertEqual(previous, order[::-1])
                    previous = order
                if name == "fan":
                    self.assertCountEqual(first, cases)
                for col in zip(*rows, strict=True):
                    self.assertEqual(Counter(col), Counter({a: 8 // len(arms) for a in arms}))
                pairs = Counter((a, b) for row in rows for a, b in zip(row, row[1:]))
                self.assertEqual(
                    pairs, Counter({(a, b): 8 // len(arms) for a in arms for b in arms if a != b})
                )
            zero = report.summarize(plan, cases, {}, {}, False)
            self.assertEqual(zero["coverage"]["blocked"], plan["assigned"])
            self.assertFalse(zero["timing_evidence"])
        self.assertEqual((total, calls, disk), (116, 2208, 56_997_876))

    def test_small_truth(self):
        for n in range(3, 41):
            data, cases = fan.prepare((n,))
            fan.verify(data, cases, (n,))
            edges = {
                (int(x[-5:-1]), int(y[-5:-1]))
                for x, _, y, _ in (line.split() for line in data.splitlines())
            }
            self.assertEqual(len(edges), 1 + n * (n - 1) // 2)
            self.assertEqual(suite.positive(edges), set(range(n)))
            for mutated in (data + data, data.split(b"\n", 1)[1], data.replace(b":p>", b":q>", 1)):
                with self.assertRaises(ValueError):
                    fan.verify(mutated, cases, (n,))

    def test_calls(self):
        # Enumerate actual start ranks, including misses. Child 1 and Gabow
        # use a fresh successor after the first hit. Root tries every sibling.
        for n in [*range(3, 72), 128, 512, 1024]:
            for arm in "KG":
                starts = [("p", int(i != 0)) for i in range(n - 1)]
                for x in range(1, n):
                    starts.append(("q", int(x == 1)))
                    if arm == "K" and x > 1:
                        starts.extend(("q", int(i < x)) for i in range(2, x + 1))
                    elif x + 1 < n:
                        starts.append(("q", 0))
                for swapped in (True, False):
                    first = "q" if swapped else "p"
                    hits = sum(success for label, success in starts if label == first)
                    self.assertEqual(
                        fan.model(n, arm, swapped),
                        dict(
                            logical_calls=len(starts), early_hits=hits, edge_seeks=2 * len(starts) - hits
                        ),
                    )

    def test_layout_and_mutations(self):
        for n in fan.SIZES:
            case = fan.prepare((n,))[1][f"fan{n:04d}"]
            for a in "KG":
                j = dict(arm=a, block=0)
                e = sample(n, a)
                event = p.marker(j, case, marker(e))
                self.assertEqual(event["rows"], n)
                self.assertEqual(
                    accounting.interpretation(event, a, "fan")["observed_minus_predicted"], 0
                )
                for other in "KUGW".replace(a, ""):
                    with self.assertRaises(ValueError):
                        p.marker(dict(arm=other, block=0), case, marker(e))
                for k in (
                    "stack_bytes",
                    "scc_bytes",
                    "rows",
                    "candidates",
                    "component_peak_bytes",
                    "fresh_bytes",
                ):
                    with self.assertRaises(ValueError):
                        p.marker(j, case, marker(dict(e, **{k: e[k] + 1})))
                for log in (b"", marker(e) * 2, marker(e).replace(b"mode=sparse", b"mode=bits")):
                    with self.assertRaises(ValueError):
                        p.marker(j, case, log)
                with self.assertRaises(ValueError):
                    p.marker(dict(arm=a, block=1), case, marker(e))

    def test_charge_boundaries(self):
        for n in (1, 8, 64, 65, 511, 512, 513, 65535, 65536, 179616):
            for cap in {1, n, n // 2 + 1}:
                for active in {cap, min(cap, 512), 1}:
                    occupied = membership.stack(cap, active)
                    room = membership.stack(cap, cap)
                    self.assertTrue(membership.feasible(n, active, occupied, room, False))
                    self.assertFalse(membership.feasible(n, active, occupied + 1, room, False))
                    self.assertFalse(membership.feasible(n, active, occupied, occupied - 1, False))
        case = p.adversary.cases()["cap65536"]
        e = dict(
            arms=3,
            candidates=65536,
            scc_bytes=936194,
            count_seeks=0,
            fill_seeks=131081,
            edge_seeks=196605,
            order_seeks=0,
            rows=0,
            id_bytes=20480,
            id_peak_bytes=30720,
            fresh_bytes=8328,
            stack_bytes=917490,
            output_bytes=0,
            component_peak_bytes=956674,
            domain_complete=1,
            active_peak=65535,
            depth_peak=65535,
            bucket_peak=0,
            stack_full=1,
        )
        log = marker(e, "declined")
        job = dict(arm="K", api="ids", block=0)
        row = p.judge(job, case, dict(status="memory_limit"), None, log, 1)
        self.assertTrue(row["admissible"] and not row["correct"])
        fallback = p.judge(job, case, dict(status="ok", id_rows=1), body(case["expected"]), log, 1)
        self.assertTrue(fallback["correct"] and fallback["event"]["status"] == "declined")
        for arm in ("G", "U", "W"):
            self.assertFalse(
                p.judge(dict(job, arm=arm), case, dict(status="memory_limit"), None, log, 1)[
                    "admissible"
                ]
            )

    def test_replay(self):
        plan = dict(config=dict(cache_mib=32, memory_mib=64, threads=1, timeout=10), binaries=BINS)
        case = fan.prepare((32,))[1]["fan0032"]
        for api in ("ids", "http"):
            with tempfile.TemporaryDirectory() as d:
                out = Path(d)
                (out / "bodies").mkdir()
                dest = out / "001"
                dest.mkdir()
                j = dict(name="001", arm="G", api=api, block=0, order=["fan0032"])
                port = None if api == "ids" else 37001
                start = dict(output=d, pin="x")
                launch = dict(
                    pin="x",
                    job=j,
                    argv=p.launch(plan, j, out, port),
                    env=p.environment(plan, dest / "scratch", j),
                    port=port,
                    enter_ns=1,
                )
                (dest / "launch.json").write_bytes(wire(launch))
                log = marker(sample(32, "G"))
                (dest / "stderr").write_bytes(log)
                raw = body(case["expected"])
                h = suite.digest(raw)
                (out / "bodies" / h).write_bytes(raw)
                rec = (
                    dict(status="ok", ids_ns=7, id_rows=32)
                    if api == "ids"
                    else dict(status="ok", http_ns=7)
                )
                score = p.judge(j, case, rec, raw, log, 64)
                self.assertTrue(score["correct"])
                wrong = p.judge(j, case, rec, body(case["expected"][::-1]), log, 64)
                self.assertEqual(wrong["verdict"], "order_mismatch")
                sample_bytes = wire(
                    dict(
                        phase="diagnostic",
                        case="fan0032",
                        body=h,
                        start_ns=7,
                        end_ns=15,
                        stderr_end=len(log),
                        record=rec,
                        score=score,
                    )
                )
                (dest / "samples.jsonl").write_bytes(sample_bytes)
                receipt = dict(
                    log_sha=suite.digest(log),
                    samples_sha=suite.digest(sample_bytes),
                    attempted=1,
                    ready_ns=2,
                    leave_ns=18,
                    safe=True,
                    rc=0 if api == "ids" else -15,
                    forced=False,
                    peak_rss_bytes=1,
                    pid=1,
                    admissible=True,
                )
                (dest / "receipt.json").write_bytes(wire(receipt))
                ledger = {}

                def audit():
                    return report.replay(out, start, plan, j, {"fan0032": case}, 0, ledger)

                self.assertEqual(audit(), (receipt, 18))
                for target in (dest / "stderr", dest / "samples.jsonl", out / "bodies" / h):
                    saved = target.read_bytes()
                    target.write_bytes(saved + b" ")
                    with self.assertRaises(ValueError):
                        audit()
                    target.write_bytes(saved)
                launch["env"].pop("TL_PATH_UNION")
                (dest / "launch.json").write_bytes(wire(launch))
                with self.assertRaises(ValueError):
                    audit()

    def test_timing_gates(self):
        plan, _, cases = p.experiment("ordinary", BINS)
        rows = {}
        for job in plan["schedule"]:
            cost = {"K": 4, "G": 8, "W": 3, "U": 3}[job["arm"]]
            rows[job["name"]] = [
                dict(correct=True, status="ok", verdict="match", native=cost, wall=cost + 1)
                for _ in p.calls(job)
            ]
        result = report.summarize(plan, cases, rows, {}, True)
        self.assertEqual(len(result["timing"]), 4)
        for panel in result["timing"].values():
            self.assertEqual(panel["worst_native"]["K_over_G"]["slower_cases"], 11)
            ratio = panel["overall"]["clocks"]["native"]["ratio"]
            self.assertEqual(ratio["K_over_G"]["per_block"], [0.5] * 8)
            self.assertEqual(ratio["U_over_W"]["gm"], 1)
        rows["009"][0].update(correct=False, verdict="timeout")
        result = report.summarize(plan, cases, rows, {}, True)
        self.assertFalse(result["timing_evidence"])
        self.assertEqual(result["coverage"]["failed"], 1)
        self.assertFalse(any("clocks" in panel["overall"] for panel in result["timing"].values()))


if __name__ == "__main__":
    unittest.main()
