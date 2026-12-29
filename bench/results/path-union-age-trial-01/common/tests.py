"""Pure Python. No native binaries, sockets, timers or captured measurements."""

from collections import Counter
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import accounting
import nested
import witness
from binding import TRIAL, PAIR
import membership
import protocol as p
import report
import study
import suite
from suite import wire

BINS = {b: {api: dict(path=f"/{b}/{exe}") for api, exe in p.APIS.items()} for b in PAIR.lower()}


def sample(n, arm, swapped=False):
    heads = (n + 63) // 64
    hierarchy = 8 * (heads + (heads + 63) // 64) if heads > 1 else 8
    stack = 2 * hierarchy + 24 * ((n + 511) // 512) + 8 * n
    q = stack + 2 * hierarchy + 4 * heads
    ids = 40 if n <= 129 else 40 << (((n + 128) // 129 - 1).bit_length())
    expected = accounting.EXPECTED[f"nested{n:04d}" + ("_swapped" if swapped else "")][arm]
    return dict(
        arms=2,
        candidates=n,
        scc_bytes=q,
        count_seeks=0,
        fill_seeks=expected["fill_seeks"],
        edge_seeks=expected["edge_seeks"],
        order_seeks=expected["order_seeks"],
        rows=n - 1,
        id_bytes=ids,
        id_peak_bytes=ids if n <= 129 else ids + ids // 2,
        fresh_bytes=hierarchy,
        stack_bytes=stack,
        output_bytes=32 * (n - 1),
        component_peak_bytes=ids + max(q, 32 * (n - 1) + hierarchy),
        domain_complete=1,
        active_peak=n,
        depth_peak=3,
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
        for arm in PAIR:
            inventory = p.HERE / f"{arm}.sha256"
            study.source(inventory, arm)
            with self.assertRaises(ValueError):
                study.source(inventory, "G" if arm == TRIAL else TRIAL)
            maps.append(
                {
                    path: sha
                    for sha, path in (line.split("  ") for line in inventory.read_text().splitlines())
                }
            )
        a, b = maps
        self.assertGreaterEqual(len(b), 20)
        self.assertEqual(len(a), 20)
        name = "crates/triplelight-exec/src/path/cycles/union/membership/sparse.rs"
        self.assertNotEqual(a[name], b[name])

    def test_all_assignments(self):
        total, calls, disk = 0, 0, 0
        for name in ("ordinary", "stress", "nested"):
            plan, data, cases = p.experiment(name, BINS)
            disk += len(data)
            del data
            arms = PAIR if name == "nested" else PAIR + "UW"
            jobs = plan["schedule"]
            total += len(jobs)
            self.assertEqual(len(jobs), len(arms) * (2 if name == "stress" else 18))
            for j in jobs:
                block, arm, api = j["block"], j["arm"], j["api"]
                calls += len(list(p.calls(j)))
                env = p.environment(plan, Path("scratch"), j)
                self.assertEqual(env.get("TL_PATH_UNION"), "sparse" if arm in PAIR else None)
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
                binary = "g" if arm in "UG" else TRIAL.lower()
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
                self.assertEqual(len(set(first)), 8)
                for col in zip(*rows, strict=True):
                    self.assertEqual(Counter(col), Counter({a: 8 // len(arms) for a in arms}))
                pairs = Counter((a, b) for row in rows for a, b in zip(row, row[1:]))
                self.assertEqual(
                    pairs, Counter({(a, b): 8 // len(arms) for a in arms for b in arms if a != b})
                )
            zero = report.summarize(plan, cases, {}, {}, False)
            self.assertEqual(zero["coverage"]["blocked"], plan["assigned"])
            self.assertFalse(zero["timing_evidence"])
        self.assertEqual((total, calls, disk), (116, 2984, 58_117_471))

    def test_exact_work(self):
        data, cases = nested.prepare()
        expected = witness.derive(data, cases)
        self.assertEqual(wire(expected), (p.HERE / "predictions.json").read_bytes())
        for n in (32, 128, 512, 1024):
            x = expected[f"nested{n:04d}"]
            self.assertEqual(x["G"]["logical"], (n * n - n + 2) // 2)
            for a in "HE":
                self.assertEqual(x[a]["logical"], 3 * n - 6)
                self.assertEqual(x[a]["edge_seeks"], 5 * n - 9)
        self.assertEqual([expected["cut08"][a]["logical"] for a in "GHE"], [33168, 775, 775])
        self.assertEqual([expected["cut09"][a]["logical"] for a in "GHE"], [33170, 33162, 776])
        self.assertEqual([expected["physical"][a]["logical"] for a in "GHE"], [7] * 3)
        self.assertEqual([expected["physical"][a]["edge_seeks"] for a in "GHE"], [12, 11, 11])
        self.assertEqual([expected["physical_swapped"][a]["edge_seeks"] for a in "GHE"], [14] * 3)
        self.assertGreater(expected["gapped"][TRIAL]["outsiders"], 0)
        self.assertEqual(
            expected["reverse"]["G"]["edge_seeks"], expected["reverse"][TRIAL]["edge_seeks"]
        )
        self.assertEqual(len(cases["slottrap"]["expected"]), 4)
        self.assertEqual(len(cases["selftrap"]["expected"]), 1)
        self.assertFalse(cases["closed"]["expected"])
        bad = dict(cases)
        bad["nested0032"] = dict(bad["nested0032"], expected=[])
        with self.assertRaises(ValueError):
            witness.derive(data, bad)
        with self.assertRaises(ValueError):
            list(witness.components(data[:100].replace(b"urn:a:a", b"urn:a:x")))

    def test_explicit_slot_model(self):
        # The ID gaps are real noncandidates. Compare every 3-vertex digraph to
        # positive searches, with and without an outsider after each initial rank.
        ids = [2, 4, 6]
        for mask in range(512):
            edges = {(ids[i], ids[j]) for i in range(3) for j in range(3) if mask & (1 << (i * 3 + j))}
            answer = sorted(suite.positive(edges))
            for gaps in (False, True):
                arcs = {}
                for x, y in edges:
                    arcs.setdefault((x, (x + y) // 2 % 2), []).append(y)
                if gaps:
                    for x in ids:
                        arcs.setdefault((x, 1), []).append(x - 1)
                for col in arcs.values():
                    col.sort()
                adj = [sorted(arcs.get((x, 0), []) + arcs.get((x, 1), [])) for x in ids]
                self.assertEqual(witness.positives(ids, adj), answer)
                for arm in "GHE":
                    self.assertEqual(witness.walk(ids, adj, arcs, arm)[0], answer)

    def test_model_is_not_a_measurement(self):
        cases = nested.prepare()[1]
        rows = []
        for a in PAIR:
            j = dict(arm=a, api="ids", block=0)
            event = p.marker(j, cases["nested0032"], marker(sample(32, a)))
            self.assertTrue(accounting.interpretation(event, a, "nested0032")["matches_model"])
            rows.append(dict(**j, event=event, case="nested0032", verdict="match"))
            for key in ("rows", "component_peak_bytes", "scc_bytes", "stack_bytes", "fresh_bytes"):
                corrupt = sample(32, a)
                corrupt[key] += 1
                with self.assertRaises(ValueError):
                    p.marker(j, cases["nested0032"], marker(corrupt))
            for bad in (dict(j, block=1), dict(j, arm="W")):
                with self.assertRaises(ValueError):
                    p.marker(bad, cases["nested0032"], marker(sample(32, a)))
        delta = accounting.probe_deltas(rows)[0]
        self.assertTrue(delta["both_match"] and delta["signature_matches"])
        self.assertEqual(delta["delta"]["edge_seeks"], -814)
        rows[1]["event"]["edge_seeks"] += 1
        drift = accounting.probe_deltas(rows)[0]
        self.assertFalse(drift["signature_matches"])
        self.assertEqual(drift["delta"]["edge_seeks"], -813)
        self.assertFalse(p.compare_markers(rows))
        rows[1]["event"]["fill_seeks"] += 1
        self.assertTrue(p.compare_markers(rows))

    def test_pressure(self):
        for n in (1, 63, 64, 512, 513, 65535, 65536, 179616):
            active = min(n, 512)
            paid = membership.stack(n, active)
            room = membership.stack(n, n)
            self.assertTrue(membership.feasible(n, active, paid, room, False))
            self.assertFalse(membership.feasible(n, active, paid + 1, room, False))
        j = dict(arm="W", api="ids", block=0)
        case = p.adversary.cases()["cap65536"]
        score = p.judge(j, case, dict(status="memory_limit"), None, b"", 1)
        self.assertTrue(score["admissible"] and not score["correct"])
        self.assertFalse(
            p.judge(dict(j, arm=TRIAL), case, dict(status="memory_limit"), None, b"", 1)["admissible"]
        )

    def test_replay(self):
        plan = dict(config=dict(cache_mib=32, memory_mib=64, threads=1, timeout=10), binaries=BINS)
        case = nested.prepare()[1]["nested0032"]
        for api in ("ids", "http"):
            with tempfile.TemporaryDirectory() as d:
                out = Path(d)
                (out / "bodies").mkdir()
                dest = out / "001"
                dest.mkdir()
                j = dict(name="001", arm="G", api=api, block=0, order=["nested0032"])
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
                    dict(status="ok", ids_ns=7, id_rows=31)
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
                        case="nested0032",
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
                    return report.replay(out, start, plan, j, {"nested0032": case}, 0, ledger)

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
            cost = {"G": 4, TRIAL: 8, "W": 3, "U": 3}[job["arm"]]
            rows[job["name"]] = [
                dict(correct=True, status="ok", verdict="match", native=cost, wall=cost + 1)
                for _ in p.calls(job)
            ]
        result = report.summarize(plan, cases, rows, {}, True)
        self.assertEqual(len(result["timing"]), 4)
        for panel in result["timing"].values():
            self.assertEqual(panel["worst_native"]["G_over_" + TRIAL]["slower_cases"], 11)
            ratio = panel["overall"]["clocks"]["native"]["ratio"]
            self.assertEqual(ratio["G_over_" + TRIAL]["per_block"], [0.5] * 8)
            self.assertEqual(ratio["U_over_W"]["gm"], 1)
        rows["009"][0].update(correct=False, verdict="timeout")
        result = report.summarize(plan, cases, rows, {}, True)
        self.assertFalse(result["timing_evidence"])
        self.assertEqual(result["coverage"]["failed"], 1)
        self.assertFalse(any("clocks" in panel["overall"] for panel in result["timing"].values()))


if __name__ == "__main__":
    unittest.main()
