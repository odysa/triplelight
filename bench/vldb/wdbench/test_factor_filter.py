"""Check streaming admission, whole and partial reservation accounting, and all schedules."""

from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from factor_compressed_cases import WITH_DEFER
from factor_compressed_receipts import read
from factor_compressed_trials import order
from factor_filter_fixture import CASES, fixture
from factor_filter_forecast import predict, score_prediction, shape
from factor_filter_projection import cold, project
from factor_filter_trials import PRIMARY, READERS, SPLIT, configure, registration
from factor_filter_verified import REVISION, group, original, transitions
from test_factor_compressed import access
from test_factor_compressed_verified import jobs, row
from test_factor_defer import FOLDER as DEFER_RESULTS

DIRECTORY = "packed_directory method=restart words=129 comparisons=397"
FILTER = "packed_filter mode=fence input_rows=512 target_blocks=33 visits=32 direct_frames=2"
MULTI = ("packed_multi policy=window input_rows=512 rounds=1 changes=0 resident=0 "
         "target_blocks=66 visits=32 direct_frames=2")
SPLIT_GOOD = ("packed_split requested=1048576 charged=1048576 parts=2 owner=589184 "
              "borrowed=459392 rollback=0")
SPLIT_BAD = ("packed_split requested=1048576 charged=1048575 parts=2 owner=589184 "
             "borrowed=459391 rollback=1048575")
SCRATCH = "packed_scratch source=split requested=1048576"


class Readers(unittest.TestCase):
    def test_rotations_keep_the_second_archive_separate(self):
        items = list(jobs())
        for extra, modes, count in ((False, PRIMARY, 282), (True, SPLIT, 94)):
            plan = registration(items, extra, REVISION)
            self.assertEqual(plan["attempts"], count)
            controls = tuple(plan["controls"])
            records = list(order(items, controls))
            self.assertEqual(len(records), count)
            self.assertEqual(len(set(records)), count)
            for job in items:
                self.assertEqual(Counter(m for _, m, j in records if job == j), Counter(controls))
            for i, arm in enumerate(modes):
                self.assertEqual(next(m for r, m, _ in records if r == i), arm)
            with self.assertRaises(ValueError):
                registration(items[1:], extra, REVISION)

    @patch.dict("os.environ", {"TL_PACKED_MIN_ROWS": "32", "TL_PACKED_FILTER": "progressive",
                             "TL_PACKED_BORROW": "1", "TL_PACKED_SEARCH": "gallop"})
    def test_arms_isolate_cache_and_borrowing(self):
        for arm, reader in READERS.items():
            with TemporaryDirectory() as d:
                flags, limits = configure(arm, Path(d))
            self.assertEqual(limits["memory_mb"], 128)
            self.assertEqual(limits["cache_mb"], 256 if "256" in arm else 64)
            self.assertEqual(flags["TL_OPTIONAL_MASS"], "joined")
            self.assertEqual(flags["TL_REPR_INTERSECT"], "packed")
            self.assertEqual(flags["TL_PACKED_TAIL"], "stream" if arm.startswith("fence") else "full")
            self.assertEqual(flags.get("TL_PACKED_BORROW"), "split" if arm.endswith("_split") else None)
            self.assertNotIn("TL_PACKED_MIN_ROWS", flags)
            self.assertNotIn("TL_PACKED_SEARCH", flags)
            if arm.startswith("full"):
                self.assertNotIn("TL_PACKED_FILTER", flags)
            else:
                self.assertEqual(flags["TL_PACKED_FILTER"], reader.policy)

    def test_exact_length_and_pool_thresholds(self):
        self.assertEqual(shape(None), "inactive")
        self.assertEqual(shape([31, 1 << 23]), "small")
        self.assertEqual(shape([32, 511]), "small")
        self.assertEqual(shape([32, 512]), "eligible")
        self.assertEqual(shape([511, 512]), "eligible")
        self.assertEqual(shape([512, 8192]), "balanced")
        self.assertEqual(shape([512, 8193]), "eligible")
        item = "packed_pool bytes=524928 directory=640 posting_header=168 slots=32"
        self.assertTrue(cold([item] * 4))
        self.assertFalse(cold([item.replace("524928", "524927"), *([item] * 3)]))

    def test_cold_prediction_retains_partial_and_unequal_results(self):
        scalar = row("joined/scalar")
        fallback = dict(scalar, selection="declined")
        estimate = predict(2, [512, 8193], scalar, fallback)
        self.assertEqual(estimate.savings, 1025)
        self.assertEqual(score_prediction(estimate, "full64", "declined", fallback), "match")
        self.assertEqual(score_prediction(estimate, "fence64_split", "fence", row("joined/packed")), "match")
        self.assertEqual(score_prediction(estimate, "fence64_split", "fence", scalar), "different_work")
        self.assertEqual(score_prediction(estimate, "fence64", "posting", scalar), "different_route")
        self.assertEqual(score_prediction(estimate, "fence64", "incomplete", {}), "incomplete")

    def test_split_fence_and_window_include_empty_answers(self):
        for label, width, bounds in ((FILTER, 2, (8705, 8705)), (MULTI, 3, (9217, 16898))):
            events = [SPLIT_GOOD, SCRATCH, access()[1], DIRECTORY, label]
            data = project(READERS["fence64_split"], events, "accepted", width, 0, bounds)
            self.assertEqual(data["empty"], 1)
            self.assertEqual(data["scratch_admitted"], 1 << 20)
            self.assertEqual(data["split_borrowed"], 459392)
            self.assertEqual(data["directory_comparisons"], 397)
            for mutation in (events[1:], events + [label], [*events[:-1], label.replace("frames=2", "frames=1")]):
                with self.assertRaises(ValueError):
                    project(READERS["fence64_split"], mutation, "accepted", width, 0, bounds)
            with self.assertRaises(ValueError):
                project(READERS["fence64"], events, "accepted", width, 0, bounds)

    def test_denial_after_partial_reservation_and_cancellation(self):
        reader = READERS["hybrid64_split"]
        declined = SCRATCH.replace("source=split", "source=declined")
        data = project(reader, [SPLIT_BAD, declined], "declined", 2, 0, (8705, 8705))
        self.assertEqual(data["scratch_declined"], 1)
        self.assertEqual(data["split_rollback"], 1048575)
        self.assertEqual(data.get("scratch_admitted", 0), 0)
        partial = project(reader, [SPLIT_GOOD, SCRATCH, access()[1]])
        self.assertEqual(partial["payload_bytes"], 480)
        self.assertNotIn("via_fence", partial)
        for event in (SPLIT_BAD.replace("rollback=1048575", "rollback=0"),
                      SPLIT_BAD.replace("owner=589184", "owner=589183"), SPLIT_GOOD):
            with self.assertRaises(ValueError):
                project(reader, [event, declined], "declined", 2, 0, (8705, 8705))

    def test_missing_observations_remain_in_the_denominator(self):
        first = next(jobs())
        base = row("joined/scalar")
        controls = {(first, m): dict(status="window") for m in READERS}
        controls[first, "joined/scalar"] = base
        controls[first, "joined/packed"] = row("joined/packed")
        predictions = {first: predict(2, [512, 8193], base, dict(base, selection="declined"))}
        source = {first.query: dict(status="timeout")}
        for extra in (False, True):
            result = group([first], controls, predictions, source, extra)
            self.assertEqual(result["agreement"], {"insufficient": 1})
            for row_data in result["modes"].values():
                self.assertEqual(row_data["outcomes"], {"window": 1})
                self.assertEqual(row_data["independent"], {"reference_timeout": 1})
                self.assertEqual(row_data["baseline"]["comparison"]["incomplete"], 1)
                for pair in row_data["compared"].values():
                    self.assertEqual(pair["readers"], {"incomplete to incomplete": 1})

    def test_generated_degree_product_and_absence(self):
        cases = {c: fixture(c) for c in CASES}
        self.assertEqual(len(cases), 13)
        job, live = cases["all", "minimum"]
        self.assertEqual((job.expected, live), (120, 32))
        for key in (("all", "upper"), ("last", "upper", "all"), ("rare", "all", "odd")):
            self.assertEqual((cases[key][0].expected, cases[key][1]), (0, 0))

    def test_suffix_price_and_ratio_when_root_work_changes(self):
        prior = read(DEFER_RESULTS / "report.json")
        self.assertEqual(tuple(prior["order"]), WITH_DEFER)
        for scale in prior["panels"].values():
            for phase in ("initial", "repeat"):
                slopes = Counter()
                for case in scale["cases"].values():
                    if not case["eligible"]:
                        continue
                    prices = case[phase]["probes"]
                    direct, ordered, eager, delayed = prices[::4]
                    best = min(direct, ordered)
                    for i, source in enumerate(("scalar", "cursor", "packed", "auto")):
                        d, o, e, late = prices[i::4]
                        removed = direct - d
                        self.assertGreaterEqual(removed, 0)
                        self.assertEqual([ordered - o, eager - e, delayed - late], [removed] * 3)
                        new = min(d, o)
                        change = late * best - delayed * new
                        self.assertEqual(change, removed * (delayed - best))
                        if source == "packed":
                            slopes["same" if change == 0 else "down" if change < 0 else "up"] += 1
                self.assertEqual(slopes, {"up": 9, "down": 1, "same": 4})

    def test_projected_bytes_and_total_probe_counts_stay_distinct(self):
        item = next(jobs())
        left = row("joined/scalar")
        right = row("joined/packed")
        right["physical"].update(via_posting=1, payload_bytes=125, empty=0, emitted=4)
        baseline = dict(right, physical={"payload_bytes": 125})
        self.assertEqual(original(baseline, right), "identical")
        result = transitions([item], {(item, "a"): left, (item, "b"): right}, "a", "b")
        self.assertEqual(result["projected"]["payload_bytes_more"], 1)
        self.assertEqual(result["projected"]["visits_equal"], 1)
        self.assertEqual(result["comparison"]["probes_fewer"], 1)
        right["physical"]["payload_bytes"] += 1
        self.assertEqual(original(baseline, right), "projection_changed")


class Registered(unittest.TestCase):
    def test_three_seals_and_fixed_conditional_prices(self):
        from factor_filter_verified import FORECAST
        from factor_scope import digest

        folder = DEFER_RESULTS.parent / "optional-filter"
        for filename, signature, count, modes in (
                ("schedule", "030534582c3409688603d352f480b26f5f21e433cc6cff8f18785a548905dd64",
                 282, PRIMARY),
                ("split-schedule", "c7547dead7ce955cca8951503b81479ef0439ecb5c69a6e85a4f2ff03f041f52",
                 94, SPLIT)):
            path = folder / (filename + ".json")
            self.assertEqual(digest(path.read_bytes()), signature)
            panel = read(path)
            self.assertEqual(panel["worker"], REVISION)
            self.assertEqual(panel["attempts"], count)
            self.assertEqual(panel["controls"], list(modes))
        forecast = folder / "forecast.json"
        self.assertEqual(digest(forecast.read_bytes()), FORECAST)
        pre = read(forecast)
        self.assertEqual(pre["all"]["shapes"], dict(eligible=29, inactive=3, balanced=13, small=2))
        self.assertEqual(pre["all"]["savings"], 1_118_403)
        for item in [*pre["groups"].values(), pre["all"]]:
            self.assertEqual(item["pooled_probes"] + item["savings"], item["local_probes"])
            self.assertEqual(sum(item["pooled"].values()), item["n"])
            self.assertEqual(sum(item["local"].values()), item["n"])

    def test_paired_fixture_preserves_controls_and_split_charges(self):
        from factor_filter_fixture import EARLIER, records
        from factor_scope import digest

        path = DEFER_RESULTS.parent / "optional-filter/fixture.json"
        self.assertEqual(digest(path.read_bytes()), "12cd9bda58589136549428a130695030412d254738563ad45dd4f3ae2a350580")
        proof = read(path)
        graph = digest(b"".join(records()))
        self.assertEqual(proof["repeated"], {"identical": 78})
        for label, worker, arms in (("earlier", EARLIER, PRIMARY), ("matched", REVISION, READERS)):
            panel = proof[label]
            self.assertEqual(panel["worker"]["revision"], worker)
            self.assertEqual(panel["graph"], graph)
            self.assertEqual(panel["outcomes"], {"ok": len(CASES) * len(arms)})
            for case, checks in zip(CASES, panel["checks"], strict=True):
                job, live = fixture(case)
                self.assertEqual(checks["query"], digest(job.query))
                self.assertEqual((checks["live"], checks["count"]), (live, job.expected))
                self.assertEqual(set(checks["attempts"]), set(arms))
                for item in checks["attempts"].values():
                    self.assertEqual(item["status"], "ok")
        totals = proof["matched"]["totals"]
        for mode, n in (("fence", 9), ("hybrid", 4)):
            local, enlarged, split = (totals[mode + suffix] for suffix in ("64", "256", "64_split"))
            self.assertEqual(local["scratch_declined"], n)
            self.assertEqual(split["scratch_split"], n)
            self.assertEqual(split["parts_2"], n)
            self.assertEqual(split["split_charged"], n * (1 << 20))
            self.assertEqual(split["split_owner"] + split["split_borrowed"], split["split_charged"])
            self.assertEqual(split["split_rollback"], 0)
            self.assertEqual(split["empty"], 3)
            for metric in ("probes", "payload_bytes", "decoded_rows", "mask_rows", "visits"):
                self.assertEqual(split[metric], enlarged[metric])
            self.assertLess(split["probes"], local["probes"])
            self.assertGreater(split["payload_bytes"], local["payload_bytes"])

    def test_window_before_supplement_does_not_open_the_store(self):
        from factor_diagnostic import encoded
        from factor_filter_trials import capture
        from factor_filter_verified import collect_controls
        from factor_scope import digest

        items = list(jobs())
        frozen = registration(items, True, REVISION)
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "revision").write_text(REVISION)
            (root / "wdbench-ids").write_bytes(b"unused")
            hashes = "".join(f"{digest((root / n).read_bytes())}  {n}\n" for n in ("revision", "wdbench-ids"))
            (root / "checksums").write_text(hashes)
            archive = root / "stopped"
            capture(archive, items, frozen, root / "absent", root, 0)
            lookup, proof = collect_controls(archive, items, True)
            self.assertEqual(proof["stopped_before_open"], "window")
            self.assertEqual(len(lookup), 94)
            self.assertTrue(all(row == {"status": "window"} for row in lookup.values()))
            path = archive / "093.json"
            changed = read(path)
            changed["reply"]["status"] = "space"
            path.write_bytes(encoded(changed))
            with self.assertRaises(ValueError):
                collect_controls(archive, items, True)
