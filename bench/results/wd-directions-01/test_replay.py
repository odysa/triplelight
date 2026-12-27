"""Small, synthetic collection tests plus a replay of the pinned public inventory."""

from copy import deepcopy
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import campaign as c
import profiles
import replay
from origin import digest, encode

REPO = replay.REPO
DUMMY_BOOT = digest(b"fixture\n")
MANIFEST = b"RDFSNAP6\x1d\0" + bytes(160)


def fixture(api, facts, selected, name, position):
    """A short valid single-mode pack with real independent references and synthetic outcomes."""
    policy, mode = name.split("-")
    prov, pack = api.provenance, api.pack
    cfg = dict(
        prov.FIXED,
        **c.BUDGETS,
        binaries={mode: c.WORKERS[mode]},
        timeout_s=60,
        grace_s=2,
        timestamp=f"2026-01-01T00:{position:02}:01Z",
        kernel_sha256=digest(b"kernel"),
        boot_sha256=digest(b"fixture"),
        manifest_sha256=c.STORE,
        query_manifest_sha256=c.FULL,
        blank_node_check="isolated-v1",
    )
    if policy != "baseline":
        cfg.update(crj=policy, dispatch_log=False)
    binaries = {prov.WORKERS[m]: value for m, value in c.WORKERS.items()}
    binaries["triplelight-import-hdt"] = "d" * 64
    proof = dict(
        binaries=binaries,
        manifest_hex=MANIFEST.hex(),
        build_sha256="a" * 64,
        verify_sha256="b" * 64,
        importer_revision="c" * 40,
        hdt={"wdbench.hdt": prov.FIXED["source_hdt_sha256"]},
        store={k: c.STORE if k == "MANIFEST" else digest(k.encode()) for k in prov.STORE},
        build_markers=list(prov.IMPORT),
        verify_marker=prov.VERIFY,
    )

    def residency(before):
        start = 10**13 * (position + 1) + (0 if before else 10**12)
        files = {
            k: dict(bytes=170 if k == "MANIFEST" else 100, pages=1, resident=int(not before))
            for k in prov.STORE
        }
        return dict(
            boot=DUMMY_BOOT,
            manifest_sha256=c.STORE,
            start_ns=start,
            end_ns=start + 1,
            page_size=4096,
            advise_requested=before,
            bytes_after_advice=0 if before else None,
            files=files,
            observed_cold=before,
            observed_resident=not before,
        )

    def snapshot(delta=False):
        gauges = dict.fromkeys(pack.gap_attempts.GAUGES, 40)
        gauges.update({k + ("_delta" if delta else ""): 0 for k in pack.gap_attempts.COUNTERS})
        return gauges

    workers, rows = [], []

    def worker(reason):
        workers.append(
            dict(
                mode=mode,
                start=len(workers) + 1,
                reason=reason,
                worker_exit=0,
                controls=cfg["cgroup_v2"],
                ready=snapshot(),
                final=snapshot(),
            )
        )

    for key in facts.order:
        ns = (150 if key == "c2rpqs/125" else 151) if policy == "forward" else 100
        row = dict(
            case=key,
            mode=mode,
            start=len(workers) + 1,
            wall_ns=ns + 5,
            status="ok",
            cgroup=snapshot(True),
            **{mode + "_ns": ns},
        )
        if key == "c2rpqs/143":
            row.update(status="oversized_rows")
            if mode == "ids":
                row.update(id_rows=facts.counts[key])
            else:
                row.update(bytes=512 + 12 * facts.counts[key], observed_rows=facts.counts[key])
        elif key == "c2rpqs/133":
            row.update(status="timeout", wall_ns=60_000_000_000)
        elif key == "c2rpqs/132":
            row.update(status="client_timeout", aborted=True, worker_exit=0, wall_ns=62_000_000_000)
            row.pop(mode + "_ns")
            worker("client_timeout")
        elif (
            (key == "c2rpqs/124" and policy == "forward")
            or (key == "c2rpqs/123" and policy == "baseline")
            or (key == facts.unknown and policy == "baseline")
        ):
            row.update(status="memory_limit")
        else:
            row.update(typed=list(facts.primary.get(key, facts.extra.get(key, [3, "a" * 64])[:2])))
            row["bytes"] = 512 + 12 * row["typed"][0]
            if key in facts.extra:
                row.update(blank_nodes=facts.extra[key][2])
            if mode == "ids":
                row.update(id_rows=row["typed"][0])
        if mode == "http" and row["status"] in {"timeout", "memory_limit"}:
            row["http_status"] = 503
        row["wall_ns"] += position
        row.update(reference=pack.run.compare(row, facts.primary.get(key)))
        rows.append(row)
    if not rows[-1].get("aborted"):
        worker("complete")
    samples = {mode: {r["case"]: r for r in rows}}
    report = dict(
        format=pack.RESIDENCY,
        config=cfg,
        source_revision=c.SOURCE,
        reference_sha256=c.V3,
        receipt_sha256=digest(name.encode()),
        provenance=proof,
        crj_sha256=None,
        samples=rows,
        samples_sha256=digest(pack.lines(rows)),
        workers=workers,
        cgroups_sha256=digest(pack.lines(workers)),
        coverage_sha256=digest(api.encoded(pack.run.coverage(selected, samples))),
        residency=dict(
            before=residency(True), after=residency(False), exit_code=0, boot_sha256=cfg["boot_sha256"]
        ),
    )
    report["summary"] = pack.replay(report)
    return report


class Audit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        api = cls.api = c.dependencies(REPO)
        all_cases = cls.all_cases = c.inventory(api)
        unknown = next(k for k in all_cases.order if k not in all_cases.primary and k not in all_cases.extra)
        extra = next(k for k, bag in all_cases.extra.items() if bag[0] < c.BUDGETS["max_rows"])
        subset = set(all_cases.doc["eligible"]) | {unknown, extra}
        facts = cls.facts = SimpleNamespace(**vars(all_cases), unknown=unknown)
        facts.order = [k for k in facts.order if k in subset]
        for field in ("labels", "primary", "sites", "extra", "counts", "blanks"):
            setattr(facts, field, {k: v for k, v in getattr(facts, field).items() if k in subset})
        a = api.pack.gap_attempts
        selected = [item for item in a.ordered("full") if item.key in subset]
        for swap in (
            patch.object(c, "STORE", digest(MANIFEST)),
            patch.object(c, "BOOT_COMMITMENT", digest(DUMMY_BOOT.encode())),
            patch.object(a, "ordered", return_value=selected),
            patch.object(
                api.provenance, "reference_data", return_value=(facts.primary, facts.counts, facts.blanks)
            ),
        ):
            swap.start()
            cls.addClassCleanup(swap.stop)
        cls.packs = {n: fixture(api, facts, selected, n, i) for i, n in enumerate(c.ORDER)}

    def test_inventory(self):
        counts = replay.describe(self.all_cases)
        self.assertEqual(
            (counts["assignments"], counts["path_intents"], counts["path_sites"]), (2658, 1199, 1308)
        )
        self.assertEqual((counts["isolated_v3"], counts["supplemental"]), (1249, 16))
        self.assertEqual(counts["expected_size"]["over_rows"], 2)
        self.assertEqual(counts["historical_eligible"]["c2rpqs/143"]["rows"], 709993)
        self.assertEqual(counts["historical_with_references"]["eligible"], 10)

    def test_complete_shape_grid_with_no_responses(self):
        facts = self.all_cases
        empty = {"outcome": ["unattempted"] * len(c.ORDER)}
        matrix = {"rows": dict.fromkeys(facts.order, empty)}
        fixed = {name: {"ids": []} for name in profiles.ALL}
        groups = profiles.structural(self.api, facts, matrix, fixed, {})
        self.assertEqual(groups["all"]["statuses"]["unattempted"], [2658] * 14)
        self.assertEqual(groups["primary_only"]["all"]["statuses"]["unattempted"], [1249] * 14)
        for family, count in (("paths", 660), ("c2rpqs", 539)):
            for table in groups[family]["partitions"].values():
                self.assertEqual(sum(bucket["cases"] for bucket in table.values()), count)
        self.assertEqual(groups["overlapping"]["reverse_star"]["cases"], 182)
        self.assertEqual(groups["overlapping"]["forced_reverse_star"]["cases"], 10)
        site = groups["overlapping"]["shape"]["p/q*"]
        self.assertEqual((site["cases"], site["sites"]), (447, 463))

    def test_primary_and_tails(self):
        reports = profiles.analyze(self.api, self.facts, self.packs)
        r = reports["summary"]
        self.assertEqual(r["problems"], {})
        self.assertEqual((len(r["pairs"]), r["attempted"], r["scheduled"]), (49, 168, 168))
        self.assertEqual(r["common"]["both"]["common"], 5)
        self.assertEqual(r["shapes"]["overlapping"]["historical_crj"]["cases"], 10)
        pair = r["pairs"]["baseline-ids/forward-ids"]
        self.assertEqual(pair["matches"]["lost_ids"], ["c2rpqs/124"])
        self.assertEqual(pair["matches"]["gained_ids"], ["c2rpqs/123"])
        tails = pair["verified_pair"]
        self.assertEqual(tails["right_minus_left_ns"], dict(n=5, p50=51, p95=51, p99=51, total=254))
        self.assertEqual(len(tails["right_over_1_5x"]), 4)
        self.assertNotIn("verified_pair", r["pairs"]["baseline-ids/baseline-http"])
        base = r["runs"]["baseline-ids"]
        self.assertEqual(base["all"]["censoring"]["censored"], 2)
        self.assertEqual(base["primary"]["count_only"]["agree"], 1)
        self.assertEqual(base["aborts"], {"client_timeout": 1})
        self.assertEqual(r["supplemental"]["common_agreement"], list(self.facts.extra))
        self.assertEqual(base["all"]["outcomes"]["no_reference"], 1)
        self.assertEqual(pair["count_only"]["tie"], 1)
        self.assertEqual(pair["verified_seven_by_exposure"]["eligible"]["n"], 5)
        table = "\n".join(replay.tables.lines(r, "a" * 64))
        self.assertIn("| historical_crj | 10 | 10 | 5 | 5 | 5 |", table)
        self.assertNotIn("Review required", table)

    def test_count_tie_is_not_typed_agreement(self):
        packs = deepcopy(self.packs)
        slot = packs["forward-ids"]
        for row in slot["samples"]:
            if row["case"] == "c2rpqs/143":
                row["id_rows"] += 1
            if row["case"] == "c2rpqs/125":
                row["typed"][1] = "e" * 64
                row["reference"] = "mismatch"
        slot["samples_sha256"] = digest(self.api.pack.lines(slot["samples"]))
        slot.pop("summary")
        slot["summary"] = self.api.pack.replay(slot)
        r = profiles.analyze(self.api, self.facts, packs)["summary"]
        pair = r["pairs"]["baseline-ids/forward-ids"]
        self.assertEqual(pair["count_disputes"], ["c2rpqs/143"])
        self.assertEqual(pair["tied_count_different_answer"], ["c2rpqs/125"])
        self.assertEqual(r["common"]["both"]["common"], 4)
        self.assertIn("unexpected_exit", r["problems"]["forward-ids"])
        self.assertIn("Review required", "\n".join(replay.tables.lines(r, "a" * 64)))

    def test_budget_refusal_body_abort_and_oom_stay_separate(self):
        packs = deepcopy(self.packs)
        pack = self.api.pack
        for name, status in (("baseline-http", "oversized_bytes"), ("forward-http", "worker_oom")):
            slot = packs[name]
            (failed,) = [r for r in slot["samples"] if r.get("aborted")]
            leaf = slot["workers"][failed["start"] - 1]
            leaf["reason"] = failed["status"] = status
            self.assertNotIn("http_ns", failed)
            if status == "worker_oom":
                failed["cgroup"]["oom_kill_delta"] = leaf["final"]["oom_kill"] = 1
            else:
                before = slot["residency"]["before"]
                before["files"]["MANIFEST"]["resident"] = 1
                before.update(observed_cold=False, bytes_after_advice=4096)
            slot["samples_sha256"] = digest(pack.lines(slot["samples"]))
            slot["cgroups_sha256"] = digest(pack.lines(slot["workers"]))
            coverage = pack.run.coverage(
                pack.gap_attempts.ordered("full"), {"http": {r["case"]: r for r in slot["samples"]}}
            )
            slot["coverage_sha256"] = digest(self.api.encoded(coverage))
            slot.pop("summary")
            slot["summary"] = pack.replay(slot)
        r = profiles.analyze(self.api, self.facts, packs)["summary"]
        self.assertEqual(r["problems"], {"baseline-http": ["residual_pages"]})
        self.assertEqual(r["runs"]["forward-http"]["all"]["funnel"]["oom"], 1)
        self.assertEqual(r["runs"]["baseline-http"]["all"]["funnel"]["unsupported"], 4)
        self.assertEqual(r["runs"]["baseline-http"]["all"]["outcomes"]["memory_limit"], 2)
        self.assertEqual(
            r["pairs"]["baseline-http/forward-http"]["transitions"]["oversized_bytes"]["worker_oom"], 1
        )

    def test_disagreement_even_after_baseline_failure(self):
        packs = deepcopy(self.packs)
        unknown = self.facts.unknown
        (key,) = self.facts.extra
        for row in packs["reverse-ids"]["samples"]:
            if row["case"] in (unknown, key):
                row["typed"][1] = "c" * 64
        source = packs["reverse-ids"]
        source["samples_sha256"] = digest(self.api.pack.lines(source["samples"]))
        source.pop("summary")
        source["summary"] = self.api.pack.replay(source)
        result = profiles.analyze(self.api, self.facts, packs)["summary"]
        self.assertEqual(set(result["problems"]["distinct_typed"]), {unknown, key})
        self.assertEqual(result["problems"]["supplemental_conflict"], [key])
        self.assertEqual(result["supplemental"]["common_agreement"], [])
        self.assertEqual(result["runs"]["reverse-ids"]["all"]["correct"], 7)

    def test_zero_clocks_and_missing(self):
        packs = deepcopy(self.packs)
        slot = packs["forward-http"]
        index = next(i for i, r in enumerate(slot["samples"]) if r["case"] == "c2rpqs/125")
        slot["samples"].pop(index)
        next(r for r in slot["samples"] if r["case"] == "c2rpqs/129")["http_ns"] = 0
        slot["samples_sha256"] = digest(self.api.pack.lines(slot["samples"]))
        slot.pop("summary")
        slot["summary"] = self.api.pack.replay(slot)
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "fixture"
            pin, _ = replay.freeze(self.api, self.facts, root, packs, None)
            result = replay.check(self.api, self.facts, root, pin)
        self.assertEqual(result["attempted"], 167)
        self.assertIn("http.missing", result["problems"]["forward-http"])
        self.assertEqual(result["runs"]["forward-http"]["all"]["unattempted"], 1)
        self.assertEqual(result["common"]["both"]["common"], 4)
        self.assertEqual(result["pairs"]["baseline-http/forward-http"]["verified_pair"]["zero_clock_pairs"], 1)

    def test_slot_guards(self):
        for change in (
            lambda p: p.pop("paired-ids"),
            lambda p: p["baseline-http"]["config"].update(crj="forward", dispatch_log=False),
            lambda p: p["forward-http"]["config"].update(physical={"sip": "auto"}),
            lambda p: p["forward-http"]["config"].update(dispatch_log=True),
            lambda p: p["heuristic-ids"]["config"].update(timeout_s=61),
            lambda p: p["meeting-http"]["config"].update(timestamp=p["baseline-ids"]["config"]["timestamp"]),
            lambda p: p["baseline-ids"].update(receipt_sha256=p["paired-ids"]["receipt_sha256"]),
            lambda p: p["baseline-http"]["residency"]["before"].update(boot="1" * 64),
            lambda p: p["reverse-http"]["residency"]["before"].update(start_ns=1),
            lambda p: p["baseline-http"].update(reference_sha256="0" * 64),
            lambda p: p["baseline-http"]["samples"].reverse(),
            lambda p: p["baseline-http"]["samples"].append(p["baseline-http"]["samples"][0]),
        ):
            packs = deepcopy(self.packs)
            change(packs)
            with self.assertRaises(ValueError):
                c.bind(self.api, self.facts, packs)

    def test_worker_semantics_after_rehash(self):
        def sample(slot, suffix):
            return next(row for row in slot["samples"] if row["case"] == "c2rpqs/" + suffix)

        for name, mutate in (
            ("forward-http", lambda p: sample(p, "125").update(bytes=1)),
            ("forward-http", lambda p: sample(p, "143").update(bytes=1)),
            ("forward-http", lambda p: sample(p, "133").update(http_status=400)),
            ("forward-http", lambda p: sample(p, "133").pop("http_status")),
            ("forward-http", lambda p: sample(p, "132").update(http_ns=1)),
            ("forward-ids", lambda p: sample(p, "133").pop("ids_ns")),
            ("forward-ids", lambda p: sample(p, "132").update(worker_exit=-9)),
            ("forward-ids", lambda p: sample(p, "125")["cgroup"].update(max_events_delta=999)),
        ):
            packs = deepcopy(self.packs)
            slot = packs[name]
            mutate(slot)
            slot["samples_sha256"] = digest(self.api.pack.lines(slot["samples"]))
            slot.pop("summary")
            slot["summary"] = self.api.pack.replay(slot)
            with self.assertRaises(ValueError):
                c.bind(self.api, self.facts, packs)
        repeated = deepcopy(self.packs)
        for field in ("samples", "samples_sha256", "workers", "cgroups_sha256"):
            repeated["paired-ids"][field] = repeated["meeting-ids"][field]
        summary = profiles.analyze(self.api, self.facts, repeated)["summary"]
        self.assertIn("duplicate_ledger_with_paired-ids", summary["problems"]["meeting-ids"])

    def test_public_lock_and_forged_report(self):
        with TemporaryDirectory() as tmp:
            target = Path(tmp) / "public"
            pin, _ = replay.freeze(self.api, self.facts, target, self.packs, None)
            self.assertEqual(replay.check(self.api, self.facts, target, pin)["problems"], {})
            with self.assertRaises(ValueError):
                replay.check(self.api, self.facts, target, "f" * 64)
            summary = target / "summary.json.gz"
            data = self.api.parse(c.unzip(summary.read_bytes(), published=True))
            data["common"]["both"]["common"] += 1
            fake = replay.compact(data)
            summary.write_bytes(c.zip_bytes(fake))
            lock = target / "lock.json"
            index = self.api.parse(lock.read_bytes())
            index["reports"]["summary"].update(
                content_sha256=digest(fake), archive_sha256=digest(summary.read_bytes())
            )
            lock.write_bytes(encode(index))
            with self.assertRaisesRegex(ValueError, "changed analysis"):
                replay.check(self.api, self.facts, target, digest(lock.read_bytes()))

    def test_private_fields_and_corrupt_archives(self):
        slot = deepcopy(self.packs["baseline-ids"])
        slot["samples"][0]["query"] = "private"
        slot["samples_sha256"] = digest(self.api.pack.lines(slot["samples"]))
        with self.assertRaisesRegex(ValueError, "invalid sample"):
            c.read(self.api, c.zip_bytes(self.api.encoded(slot)), published=True)
        raw = c.zip_bytes(b"{}")
        for blob in (raw + raw, raw + b"\0", raw[:-1]):
            with self.assertRaises(ValueError):
                c.unzip(blob, published=True)

    def boundary_log(self):
        lines = ["2026-01-01T00:00:00Z opening full"]
        for i, name in enumerate(c.ORDER):
            lines.extend(
                f"2026-01-01T00:{i:02}:0{j}Z {s} {name}" + (" 0" if s == "end" else "")
                for j, s in enumerate(("prepare", "start", "end"))
            )
        lines.append("2026-01-01T00:14:00Z closed full 0")
        return "\n".join(lines).encode()

    def test_wrapper_boundaries(self):
        raw = self.boundary_log()
        c.timeline(raw, self.packs)
        with self.assertRaises(ValueError):
            c.timeline(raw.replace(b"start baseline-ids", b"start forward-ids"), self.packs)

    def test_index_to_public_round_trip(self):
        """Use the actual raw collector with short, generated schedules, synthetic logs and controls."""
        api = self.api
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw, proof = root / "raw", root / "proof"
            raw.mkdir()
            proof.mkdir()
            script = root / "wrapper"
            script.write_bytes(b"synthetic wrapper")
            first = self.packs[c.ORDER[0]]
            cfg = first["config"]
            hashes = {k: digest(k.encode()) for k in self.facts.order}
            schedule = dict(source_commit="f" * 40, source_sha256={}, suite="full", query_sha256=hashes)
            (raw / "schedule.json").write_bytes(api.encoded(schedule))
            full = digest(api.encoded(schedule))
            ref = root / "reference.json"
            ref.write_bytes(
                encode(
                    dict(
                        query_sha256=hashes,
                        source_commit=schedule["source_commit"],
                        answers=self.facts.primary,
                        dataset=cfg["dataset"],
                        graph_variant=cfg["graph_variant"],
                        mapping_sha256=cfg["mapping_sha256"],
                        blank_node_check="isolated-v1",
                        hdt_sha256=cfg["source_hdt_sha256"],
                    )
                )
            )
            v3 = digest(ref.read_bytes())
            (raw / "order").write_text("\n".join(c.ORDER) + "\n")
            (raw / "time").write_bytes(self.boundary_log())
            (raw / "revision").write_text(c.SOURCE + "\n" + "d" * 40 + "\n")
            (raw / "workers").write_text("private host details")
            (proof / "MANIFEST").write_bytes(MANIFEST)
            (proof / "worker.sha").write_text(c.SOURCE + "\n")
            (proof / "importer.sha").write_text(first["provenance"]["importer_revision"] + "\n")
            (proof / "build.log").write_text("\n".join(api.provenance.IMPORT) + "\n")
            (proof / "verify.log").write_text(api.provenance.VERIFY + "\n")
            for field, file in (("hdt", "hdt"), ("store", "store"), ("binaries", "bin")):
                text = "".join(
                    f"{value}  /private/fake/{name}\n" for name, value in first["provenance"][field].items()
                )
                (proof / (file + ".sha256")).write_text(text)
            for name, pack in self.packs.items():
                slot = raw / name
                slot.mkdir()
                header = dict(
                    pack["config"], boot="fixture", kernel="private kernel", reference_sha256=v3, **schedule
                )
                for field in ("query_manifest_sha256", "boot_sha256", "kernel_sha256"):
                    header.pop(field)
                (slot / "receipt.json").write_bytes(api.encoded(header))
                (slot / "samples.jsonl").write_bytes(api.pack.lines(pack["samples"]))
                (slot / "cgroups.jsonl").write_bytes(api.pack.lines(pack["workers"]))
                mode = name.split("-")[1]
                mapping = {mode: {r["case"]: r for r in pack["samples"]}}
                selected = api.pack.gap_attempts.ordered("full")
                (slot / "coverage.json").write_bytes(api.encoded(api.pack.run.coverage(selected, mapping)))
                (raw / (name + ".status")).write_text("0\n")
                for side in ("before", "after"):
                    (raw / (name + "." + side + ".json")).write_bytes(encode(pack["residency"][side]))
            index = raw / "INDEX"
            lines = [
                digest(f.read_bytes()) + "  ./" + str(f.relative_to(raw)) + "\n"
                for f in sorted(raw.rglob("*"))
                if f.is_file()
            ]
            index.write_text("".join(lines))
            sha = digest(index.read_bytes())
            with (
                patch.object(c, "FULL", full),
                patch.object(c, "V3", v3),
                patch.object(c, "WRAPPER", digest(script.read_bytes())),
                patch.dict(api.provenance.SUPPORT, full_manifest_sha256=full),
            ):
                packs, commitments = c.collect(api, raw, sha, ref, proof, script)
                self.assertEqual(commitments["index_sha256"], sha)
                self.assertNotIn(b"private", encode(packs))
                public = root / "public"
                pin, _ = replay.freeze(api, self.facts, public, packs, commitments)
                self.assertEqual(replay.check(api, self.facts, public, pin)["attempted"], 168)
                with self.assertRaisesRegex(ValueError, "external INDEX"):
                    c.verify_index(raw, "0" * 64)
                (raw / "paired-http.status").write_text("1\n")
                with self.assertRaisesRegex(ValueError, "stale campaign input"):
                    c.verify_index(raw, sha)


if __name__ == "__main__":
    if len(sys.argv) >= 2 and not sys.argv[1].startswith("-"):
        REPO = Path(sys.argv.pop(1)).resolve()
    unittest.main()
