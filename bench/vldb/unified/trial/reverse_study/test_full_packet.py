"""Exercise the pinned oracle and crossed ledger without loading the projected graph."""

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import full_packet as full
import panel
import receipts as r
from test_receipts import capture


def registration(scans=True):
    plan = dict(
        schema=full.SCHEMA,
        archive=r.scale_capture.PUBLIC,
        binary=dict(bytes=4, sha256="a" * 64),
        source=r.archived()[0].copy(),
        boot="b" * 64,
        machine="arm64",
        platform="Darwin",
        arms=full.ARMS.copy(),
        trials=1,
        seconds=600,
        scan_seconds=180 if scans else None,
        options={arm: list(panel.recipe(arm)) for arm in full.ARMS},
    )
    return dict(plan=plan, starts=[], end={k: plan[k] for k in ("source", "boot", "binary")})


def attempt(plan, job):
    trial, slot, arm = job
    engine = {"A": "A-production", "D-fixed": "succinct"}.get(arm, arm)
    replica = {"D-lists": 4_000_000, "D-lists-stride": 3_500_000}.get(arm, 0)
    size = dict(
        payload=490_000_000, navigation=100_000_000, replicas=replica, framing=136 + 48 * bool(replica)
    )
    size["total"] = sum(size.values())
    header = dict(
        engine=engine,
        size=size,
        format="unified-build-v1",
        input_rows=100_000_000,
        load_ns=7,
        build_ns=90,
        persist_ns=8,
    )
    t = (trial * 4 + slot) * 1_000_000
    record = dict(
        trial=trial,
        slot=slot,
        arm=arm,
        boot=plan["boot"],
        start_ns=t,
        end_ns=t + 900_000,
        image=dict(bytes=size["total"], sha256=str(full.ARMS.index(arm)) * 64),
        build=capture([header], True),
    )
    anchor = r.archived()[1][0]["scan"][1:]
    listing = [dict(po=anchor, subjects=2_975_397, bytes=replica, probe_rows=64, probe_read_bytes=9000)]
    for scope, name, _ in full.packets(plan, trial):
        raw = record if scope == "target" else record.setdefault(scope, {})
        packet = full.packet(name)
        for phase, proof in [("proof", True), ("time", False)]:
            gold = packet["gold"]
            answers = gold if proof else gold * 2
            log = [
                dict(
                    format="unified-query-v1",
                    engine=engine,
                    size=size,
                    proof=proof,
                    native=False,
                    open_ns=5,
                    queries=len(answers),
                )
            ]
            for i, ref in enumerate(answers):
                pos = i % len(gold)
                ns = 20
                if replica and scope == "target":
                    if pos in panel.SLOTS:
                        ns = 5
                    elif pos == 0:
                        ns = 30
                hot = replica and scope == "target" and pos in panel.SLOTS
                row = dict(
                    slot=i,
                    rows=ref["rows"],
                    scalar=ref["scalar"],
                    fold=ref["fold"],
                    ns=ns,
                    metered=arm != "A",
                    read_bytes=None if arm == "A" else replica - 16 if hot else 100,
                    decoded=ref["rows"],
                    buffered=0,
                    sorted=0,
                    sha256=ref["sha256"] if proof else None,
                )
                if proof:
                    row["extra"] = None
                    if replica:
                        target = r.posting(packet["queries"][pos])
                        lookups = int(target is not None)
                        meter = dict(
                            hits=int(target == tuple(anchor)),
                            lookups=lookups,
                            comparisons=lookups,
                            opened_blocks=11623 if hot else 0,
                            block_headers=11623 if hot else 0,
                            fence_probes=0,
                        )
                        row["extra"] = dict(lists=listing, reverse=meter)
                log.append(row)
            raw[phase] = capture(log)
            raw[phase]["resources"]["wall_ns"] = 100_000
    return record


class FullPacket(unittest.TestCase):
    def test_all_slots_and_negative_strata(self):
        doc = registration()
        plan = doc["plan"]
        doc["starts"] = [attempt(plan, job) for job in r.schedule(plan)]
        # Scan proof failure does not erase a complete target or drop pending scan slots.
        scan = doc["starts"][1]["scans"]
        del scan["time"]
        scan["proof"]["resources"].update(status="timeout", exit_code=-9)
        del scan["proof"]["log"][2:]
        doc["starts"][3]["time"]["log"][2]["ns"] = 0
        report = full.audit(doc)
        self.assertEqual(len(report["events"]), 4 * (697 + 58) * 3)
        self.assertEqual(len(report["slots"]), 6 * (697 + 58) * 2)
        self.assertEqual(len(report["hot_slots"]), 4 * 4 * 3)
        self.assertEqual(
            report["summary"]["coverage"]["scans/proof"]["verdicts"],
            {"completed": 175, "timeout": 1, "blocked": 56},
        )
        groups = {
            x["group"]: x
            for x in report["regressions"]
            if x["arm"] == "D-lists-stride"
            and x["control"] == "D-fixed"
            and x["packet"] == "target"
            and x["window"] == "first"
        }
        self.assertEqual(groups["negative"]["planned"], 201)
        self.assertEqual(groups["empty"]["planned"], 132)
        self.assertEqual(groups["scalar_zero"]["planned"], 69)
        self.assertEqual(groups["four"]["speedup"], 4)
        self.assertEqual(groups["without_four"]["planned"], 693)
        self.assertEqual(groups["reverse_prefix"]["planned"] + groups["other_operations"]["planned"], 697)
        self.assertEqual(groups["all"]["slower"], 1)
        self.assertEqual(groups["all"]["worst_extra_slot"], "0")
        self.assertEqual(groups["all"]["unresolved"], 1)
        self.assertIsNone(groups["all"]["speedup"])
        self.assertEqual(report["starts"][2]["auxiliary_bytes"], 4_000_048)
        self.assertTrue(report["starts"][2]["selected"])
        self.assertTrue(all(row["read_bytes"] is None for row in report["events"] if row["arm"] == "A"))

    def test_wrong_fold_behind_matching_digest_and_wrong_warm_scalar(self):
        plan = registration()["plan"]
        job = (0, 0, "A")
        record = attempt(plan, job)
        record["proof"]["log"][1]["fold"] ^= 1
        with self.assertRaisesRegex(ValueError, "phase after failure"):
            full.check_result(plan, job, record)
        del record["time"]
        record["scans"]["time"]["log"][-1]["scalar"] = "0"
        _, phases = full.check_result(plan, job, record)
        self.assertEqual(phases["target"]["verdicts"]["proof"][0], "wrong")
        self.assertEqual(set(phases["target"]["verdicts"]["time"]), {"blocked"})
        self.assertEqual(phases["scans"]["verdicts"]["time"][-1], "wrong")

    def test_mirrored_scan_and_source(self):
        plan = registration()["plan"]
        plan["trials"] = 2
        job = list(r.schedule(plan))[4]
        self.assertEqual(job, (1, 0, "D-lists-stride"))
        record = attempt(plan, job)
        _, phases = full.check_result(plan, job, record)
        self.assertEqual(phases["scans"]["status"], "ok")
        self.assertEqual(full.packet("scans-1")["gold"][0]["label"], "57")
        plan["source"]["sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "100M"):
            full.check_plan(plan)

    def test_image_retention_preserves_success_and_never_discards_failures(self):
        plan = registration(scans=False)["plan"]
        job = (0, 0, "A")
        for keep, wrong in [(False, False), (True, False), (False, True)]:
            record = attempt(plan, job)
            if wrong:
                record["proof"]["log"][1]["rows"] += 1

            def capture_phase(path, command, flags, seconds, build=False):
                if build:
                    command[-1].touch()
                return record[path.name]

            with (
                self.subTest(keep=keep, wrong=wrong),
                TemporaryDirectory() as tmp,
                patch.object(panel, "capture", capture_phase),
                patch.object(panel, "boot", return_value=plan["boot"]),
                patch.object(panel.resources, "identity", return_value=record["image"]),
            ):
                out = Path(tmp)
                (out / "runs").mkdir()
                args = SimpleNamespace(out=out, scans=False, binary=Path("worker"), spo=Path("rows"),
                                       seconds=600, keep_images=keep)
                full.execute(args, plan, job)
                folder = out / "runs" / "0-0-A"
                self.assertEqual((folder / "image").is_file(), keep or wrong)
                saved = r.decode((folder / "result.json").read_bytes())
                self.assertEqual("time" in saved, not wrong)

    def test_torn_final_line_preserves_timeout(self):
        with (
            TemporaryDirectory() as tmp,
            patch.object(panel.resources, "run", return_value=dict(status="timeout")),
        ):
            folder = Path(tmp)
            (folder / "stdout").write_bytes(b'{"slot":0}\n{"slot":')
            (folder / "stderr").touch()
            raw = panel.capture(folder, [], {}, 180)
            self.assertEqual(raw["resources"]["status"], "timeout")
            self.assertEqual(raw["log"], [{"slot": 0}])
            r.check_capture(folder, raw)

    def test_failed_build_replay_and_pinned_queries(self):
        doc = registration(scans=False)
        args = SimpleNamespace(spo=Path("rows"), binary=Path("worker"), starts=1, seconds=600, scans=False, keep_images=False)

        def fake(path, *args, **kwargs):
            path.mkdir()
            (path / "stdout").touch()
            (path / "stderr").touch()
            raw = capture([], True)
            raw["resources"].update(status="oom", exit_code=-9)
            return raw

        def identity(path):
            return doc["plan"]["source" if path == args.spo else "binary"]

        with (
            TemporaryDirectory() as tmp,
            patch.object(panel.resources, "identity", identity),
            patch.object(panel, "capture", fake),
            patch("builtins.print"),
        ):
            args.out = Path(tmp) / "run"
            full.run(args)
            report = full.audit(full.collect(args.out))
            self.assertEqual(report["summary"]["coverage"]["target/first"]["verdicts"], {"blocked": 4 * 697})
            self.assertTrue(all(p["result"] == "unavailable" for p in report["slots"]))
            (args.out / "queries/target-time.json").write_bytes(b"[]")
            with self.assertRaisesRegex(ValueError, "changed requests"):
                full.collect(args.out)


if __name__ == "__main__":
    unittest.main()
