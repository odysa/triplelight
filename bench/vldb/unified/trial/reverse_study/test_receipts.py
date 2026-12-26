"""No native binary or private dataset is needed to test the receipt replay."""

import array
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import panel
import receipts as r


EMPTY = sha256(b"").hexdigest()
ARMS = ["A", "D-fixed", "D-paid", "D-lists-wide", "D-lists"]


def capture(log, build=False):
    use = dict(
        status="ok",
        exit_code=0,
        wall_ns=10_000,
        user_s=0.0,
        system_s=0.0,
        max_rss_bytes=8192,
        minor_faults=0,
        major_faults=0,
        in_blocks=0,
        out_blocks=0,
        temporary_peak_sampled_bytes=512 if build else None,
        temporary_samples=1 if build else None,
    )
    return dict(resources=use, log=log, stderr=EMPTY)


def synthetic(name="synthetic", trials=2, *, offset=0, base=2800):
    queries, gold = panel.packet(array.array("Q", range(256)), 7, 9)
    pin = dict(bytes=1234, sha256="a" * 64)
    plan = dict(
        version=1,
        name=name,
        boot="b" * 64,
        platform="Darwin",
        machine="arm64",
        source=dict(bytes=24 * 512, sha256="c" * 64),
        binary=pin,
        fixture=pin,
        trials=trials,
        arms=ARMS.copy(),
        seconds=60,
        queries=queries,
        gold=gold,
        options={arm: list(panel.recipe(arm)) for arm in ARMS},
    )
    starts = []
    for trial, slot, arm in r.schedule(plan):
        native = arm == "A"
        selected = arm == "D-lists"
        engine = "A-production" if native else "succinct" if arm in ("D-fixed", "D-paid") else arm
        size = dict(payload=base - 212, framing=112, replicas=0, navigation=100, total=base)
        extra = None
        if arm.startswith("D-lists"):
            listing = dict(po=[7, 9], bytes=64, subjects=256, probe_rows=64, probe_read_bytes=9000)
            meter = dict(
                hits=int(selected),
                lookups=int(selected),
                block_headers=int(selected),
                opened_blocks=int(selected),
                comparisons=int(selected),
                fence_probes=0,
            )
            extra = dict(lists=[listing] if selected else [], reverse=meter)
        if selected:
            size.update(framing=160, replicas=64, total=base + 112)
        header = dict(
            format="unified-build-v1",
            input_rows=512,
            engine=engine,
            size=size,
            build_ns=100,
            persist_ns=50,
            load_ns=30,
        )
        image = dict(bytes=size["total"], sha256=("d" if selected else "e") * 64)
        t = offset + len(starts) * 100_000
        start = dict(
            trial=trial,
            slot=slot,
            arm=arm,
            boot=plan["boot"],
            start_ns=t,
            end_ns=t + 50_000,
            build=capture([header], True),
            image=image,
        )
        for phase, proof in [("proof", True), ("time", False)]:
            count = 16 if proof else 32
            log = [
                dict(
                    format="unified-query-v1",
                    engine=engine,
                    native=False,
                    size=size,
                    proof=proof,
                    queries=count,
                    open_ns=5,
                )
            ]
            for i in range(count):
                ref = gold[i % 16]
                fold = 256 << 7 if ref["scalar"] else 0 if not ref["rows"] else 1
                if ref["label"].endswith("-middle"):
                    fold = r.fold([128, 7, 9])
                item = dict(
                    slot=i,
                    rows=ref["rows"],
                    scalar=ref["scalar"],
                    fold=fold,
                    sha256=ref["sha256"] if proof else None,
                    ns=(i + 1) * (1 if selected else 2),
                    metered=not native,
                    read_bytes=None if native else 48 if selected else 16,
                    decoded=ref["rows"],
                    buffered=0,
                    sorted=0,
                )
                if proof:
                    item["extra"] = extra
                log.append(item)
            start[phase] = capture(log)
        starts.append(start)
    return dict(plan=plan, starts=starts, pilot=trials == 1, interrupted=False)


def audit(*runs):
    return r.audit(dict(schema=r.SCHEMA, panels=list(runs)))


class TestReceipts(unittest.TestCase):
    def test_crossed_queries_and_costs(self):
        run = synthetic(trials=4)
        summary = audit(run)
        self.assertEqual(len(summary.events), 20 * 48)
        self.assertEqual(summary.summary()["measured"]["warm"]["verdicts"], {"completed": 320})
        picked = summary.starts[4]
        self.assertEqual((picked["auxiliary_bytes"], picked["budget_bytes"]), (112, 112))
        self.assertTrue(picked["selected"])
        self.assertEqual((picked["max_rss_bytes"], picked["temporary_peak_sampled_bytes"]), (8192, 512))
        pair = next(x for x in summary.pairs if x["arm"] == "D-lists" and x["label"] == "four")
        self.assertEqual((pair["speedup"], pair["ns"], pair["max_ns"], pair["max_label"]), (2, 10, 4, "612"))
        self.assertEqual((pair["read_bytes"], pair["control_read_bytes"]), (192, None))
        with TemporaryDirectory() as tmp:
            tables = Path(tmp) / "tables"
            summary.write(tables)
            self.assertEqual(len((tables / "events.tsv").read_text().splitlines()), 961)

    def test_unresolved_clocks(self):
        run = synthetic()
        run["starts"][4]["time"]["log"][1]["ns"] = 0
        run["starts"][0]["time"]["log"][31]["ns"] = 0
        report = audit(run)
        self.assertEqual(report.summary()["measured"]["warm"]["clock_unresolved"], 1)
        missing = [p for p in report.pairs if p["speedup"] is None]
        self.assertEqual(len(missing), 7)  # two controls x (430 and four), three candidates x ops-empty
        self.assertEqual({p["label"] for p in missing}, {"430", "four", "ops-empty"})

    def test_wrong_and_partial_answers_are_charged(self):
        run = synthetic()
        build, proof, time, wrong, warm = run["starts"][:5]
        build["build"] = capture([], True)
        build["build"]["resources"].update(status="oom", exit_code=-9)
        for k in ("image", "proof", "time"):
            del build[k]
        proof["proof"]["log"][1]["sha256"] = "0" * 64
        del proof["time"]
        time["time"]["resources"].update(status="timeout", exit_code=-9)
        del time["time"]["log"][6:]
        wrong["time"]["log"][14]["rows"] += 1
        warm["time"]["log"][32]["fold"] = 99
        report = audit(run)
        counts = report.summary()["measured"]
        self.assertEqual(counts["proof"]["verdicts"], dict(completed=143, wrong=1, blocked=16))
        self.assertEqual(counts["first"]["verdicts"], dict(completed=116, timeout=1, blocked=42, wrong=1))
        self.assertEqual(counts["warm"]["verdicts"], dict(completed=111, blocked=48, wrong=1))
        self.assertTrue(all(x["speedup"] is None for x in report.pairs if x["trial"] == 0))
        proof["time"] = time["time"]
        with self.assertRaisesRegex(ValueError, "phase after failure"):
            audit(run)

    def test_crossed_and_bound(self):
        for key, value in (("trial", 0), ("slot", False), ("boot", "f" * 64), ("start_ns", 0), ("arm", "A")):
            run = synthetic()
            run["starts"][5][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                audit(run)
        run = synthetic()
        with self.assertRaisesRegex(ValueError, "overlapping panels"):
            audit(run, synthetic("other", offset=4))
        later = synthetic("later", offset=2_000_000)
        audit(run, later)
        later["plan"]["binary"]["bytes"] += 1
        with self.assertRaisesRegex(ValueError, "campaign parameters"):
            audit(run, later)
        with self.assertRaisesRegex(ValueError, "budget"):
            audit(synthetic(base=2799))

    def test_structural_edits_rejected(self):
        original = synthetic()
        for path, value in [
            (("plan", "queries", 7, "range", 3), 9),
            (("plan", "options", "D-paid", 1), {}),
            (("plan", "gold", 9, "scalar"), "42"),
            (("starts", 4, "time", "log", 17, "slot"), 0),
            (("starts", 0, "time", "log", 1, "read_bytes"), 0),
            (("starts", 3, "time", "log", 1, "decoded"), True),
            (("starts", 0, "proof", "log", 1, "fold"), 5),
            (("starts", 4, "proof", "log", 1, "extra", "lists", 0, "bytes"), 63),
            (("starts", 4, "time", "log", 0, "proof"), True),
            (("starts", 4, "build", "resources", "temporary_samples"), 0),
            (("starts", 2, "image", "sha256"), "d" * 64),
        ]:
            run = deepcopy(original)
            obj = run
            for k in path[:-1]:
                obj = obj[k]
            obj[path[-1]] = value
            with self.subTest(path=path), self.assertRaises(ValueError):
                audit(run)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            r.decode('{"rows":0,"rows":0}')

    def test_archive_binding(self):
        source, queries, answers = r.archived()
        plan = synthetic()["plan"]
        plan["source"] = source
        _, p, o = queries[0]["scan"]
        plan["queries"], gold = panel.packet(array.array("Q", [10, 11, 12]), p, o)
        for row, ref in zip(gold[:4], answers, strict=True):
            row.update(rows=ref["rows"], sha256=ref["sha256"])
        n = gold[0]["rows"]
        for i in (9, 15):
            gold[i].update(scalar=str(n), sha256=sha256(n.to_bytes(16, "little")).hexdigest())
        plan["gold"] = gold
        folds, matched = r.packet(plan)
        self.assertTrue(matched)
        self.assertEqual(folds[gold[3]["sha256"]], answers[3]["fold"])
        for row in gold[:2]:
            row["sha256"] = "f" * 64
        with self.assertRaisesRegex(ValueError, "100M answer"):
            r.packet(plan)

    def test_pack_cross_checks_on_disk(self):
        run = synthetic(trials=1)
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            plan = run["plan"]
            for name, packet in [("plan", plan), ("proof", plan["queries"]), ("time", plan["queries"] * 2)]:
                (folder / (name + ".json")).write_bytes(r.encode(packet))
            for start in run["starts"]:
                path = folder / "{trial}-{slot}-{arm}".format(**start)
                path.mkdir()
                (path / "result.json").write_bytes(r.encode(start))
                for phase in r.PHASES:
                    (path / phase).mkdir()
                    (path / phase / "stderr").touch()
                    lines = [r.encode(row) for row in start[phase]["log"]]
                    (path / phase / "stdout").write_bytes(b"\n".join(lines))
            self.assertEqual(r.collect(folder), run)
            (path / "proof/stdout").write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError, "stdout mismatch"):
                r.collect(folder)

    def test_unfinished_pilot(self):
        run = synthetic(trials=1)
        del run["starts"][2:]
        del run["starts"][-1]["end_ns"]
        with self.assertRaisesRegex(ValueError, "missing starts"):
            audit(run)
        run["interrupted"] = True
        counts = audit(run).summary()["pilot"]
        self.assertEqual(counts["starts"], dict(ok=1, interrupted=1, not_started=3))
        self.assertEqual(counts["proof"]["verdicts"]["blocked"], 48)


if __name__ == "__main__":
    unittest.main()
