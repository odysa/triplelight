"""Basic invariants for test protocol and off-line campaign review."""
import json
from pathlib import Path
import tempfile
import unittest

from check_trials import check_settings, percentile, summarize
from trials import DEFAULT_POLICIES, checksum, schedule, controls


class CheckTrials(unittest.TestCase):
    def test_experimental_arms_require_explicit_selection(self):
        self.assertEqual(len(DEFAULT_POLICIES), 8)
        self.assertNotIn("defer-degree", DEFAULT_POLICIES)
        self.assertEqual(controls("defer-degree")["crj"], "defer-degree")
        for name in DEFAULT_POLICIES:
            controls(name)

    def test_frame_selection_resets_and_preserves_past_receipts(self):
        from argparse import Namespace
        from unittest.mock import patch
        from worker import worker_env
        base = controls("meeting")
        self.assertNotIn("frame", base)
        for policy in ("control", "advance", "range", "direct", "meeting", "packed", "carry"):
            name = "frame-" + policy
            self.assertEqual(controls(name), dict(base, frame=policy))
            args = Namespace(**controls(name), frame_order=True)
            self.assertEqual(worker_env(args)["TL_CRJ_FRAME_ORDER"], "1")
            args.frame_order = False
            env = worker_env(args)
            self.assertEqual(env["TL_CRJ_FRAME"], policy)
            self.assertNotIn("TL_CRJ_FRAME_ORDER", env)
            with self.assertRaises(ValueError):
                check_settings({name: controls(name)}, {name: base})
        for policy in ("meeting", "carry"):
            for consumer in ("ordered", "bracket", "both", "limited", "rank", "adaptive"):
                args = Namespace(**controls(f"frame-{policy}+{consumer}"))
                self.assertEqual(worker_env(args)["TL_CRJ_FRAME"], policy)
                self.assertEqual(worker_env(args)["TL_CRJ_FRONTIER"], consumer)
        for name in ("frame-off", "frame-", "frame-unknown", "frame-frame-packed",
                     "frame-advance+both", "frame-meeting+", "frame-carry+both+ordered"):
            with self.assertRaises(ValueError):
                controls(name)
        with patch.dict("os.environ", TL_CRJ_FRAME_ORDER="1", TL_CRJ_FRAME="carry", TL_CRJ_FRONTIER="both"):
            for name in ("meeting", "disabled", "main"):
                env = worker_env(Namespace(**controls(name)))
                self.assertFalse(any(k.startswith(("TL_CRJ_FRAME", "TL_CRJ_FRONTIER")) for k in env))

    def test_ordinal_replay_selects_only_a_staged_scheduler(self):
        for layout in ("plain", "suffix", "slot", "slotbits", "linked", "minority",
                       "minority-exact", "minority-twice", "minority-guard",
                       "minority-list", "minority-list-exact", "minority-bitmap", "minority-bitmap-exact",
                       "linked-negative", "minority-stride", "minority-anchored", "minority-priced",
                       "minority-certified", "minority-certified-retain",
                       "minority-mask-price", "minority-mask-certified",
                       "minority-mask-prefix", "minority-mask-budget", "minority-mask-interleave",
                       "minority-mask-groups", "minority-mask-eager"):
            for name in ("1", "4", "-sink1", "-bid1-events", "-bid4-4", "-cycle-priced4",
                         "-cover", "-cover-reverse", "-matched"):
                arm = layout+name
                self.assertEqual(controls(arm)["crj"], arm)
                self.assertNotIn(arm, DEFAULT_POLICIES)
        for invalid in ("observe-order", "plain-solo4", "plain", "suffix-auto", "suffix-meeting",
                        "slot-solo4", "slotbits", "slotbits-paired", "slot-meeting",
                        "minority-guard", "minority-twice-solo1", "minority-exact-meeting"):
            with self.assertRaises(ValueError):
                controls(invalid)

    def test_mirrors_balance_time_and_rotate(self):
        order = list(schedule(["main", "paired", "meeting"], 3))
        for i in range(3):
            block = [tag for n, tag in order if n == i]
            self.assertEqual(block, block[::-1])
            self.assertEqual(block[0], ["main", "paired", "meeting"][i])
            self.assertEqual(sorted(block[:3]), ["main", "meeting", "paired"])

    def test_missing_and_altered_answers_fail(self):
        order = list(schedule(["main", "paired"], 1))
        m = dict(format="crj-trials-v1", query_sha256={"test": "a"*64}, mode="ids",
                 schedule=order, warmups=0, runs=1, max_rows=100, diagnostics=False)
        samples = [dict(worker=i, arm=arm, repeat=0, id="test", block=block, ids_ns=23,
                        wall_ns=100, status="ok", typed=[1,"b"*64]) for i, (block,arm) in enumerate(order)]
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "manifest.json").write_text(json.dumps(m))

            def review():
                (root / "samples.jsonl").write_text("".join(json.dumps(x)+"\n" for x in samples))
                hashes = {p: checksum(root / p) for p in ("manifest.json", "samples.jsonl")}
                (root / "complete.json").write_text(json.dumps(dict(digests=hashes, counts={"ok":len(samples)})))
                return summarize(root)

            self.assertEqual(review()["common"], ["test"])
            samples[-1]["typed"][0] = 0
            with self.assertRaisesRegex(ValueError, "answer drift"):
                review()
            samples.pop(1)
            with self.assertRaisesRegex(ValueError, "reordered"):
                review()

    def test_independent_variants(self):
        for arm in ("retire", "hub", "two"):
            self.assertEqual(controls(arm + "+@13"), dict(crj="paired", factor=arm, strip=13,
                                                         strip_retire=True, diagonal=None, open=None, support=None, closed=None, bridge=None, domain=None))
            self.assertFalse(controls(arm + "@2")["strip_retire"])
        for arm in ("matching@8", "retire@1", "two@02", "hub+@0", "diagonal-all", "paired@2"):
            with self.assertRaises(ValueError):
                controls(arm)
        self.assertEqual(controls("auto"), dict(crj="auto", factor=None, strip=None,
                                               strip_retire=False, diagonal=None, open=None, support=None, closed=None, bridge=None, domain=None))
        self.assertEqual(controls("integrated"), dict(controls("auto"), support="bits", closed="components"))
        self.assertIsNone(controls("meeting")["support"])
        self.assertIsNone(controls("disabled")["closed"])
        self.assertEqual(controls("extended"), dict(controls("integrated"), bridge="bits"))
        self.assertEqual(controls("bridge-scalar")["bridge"],"scalar")
        self.assertEqual(controls("support-bits")["support"], "bits")
        self.assertEqual(controls("closed-vertices")["crj"], "meeting")
        for arm in ("packed", "grouped", "interval", "regular", "compressed"):
            self.assertEqual(controls("closed-" + arm), dict(controls("meeting"), closed=arm))
        self.assertEqual(controls("domain-bits"), dict(controls("meeting_filter"), domain="bits"))
        self.assertEqual(controls("domain-scalar"), dict(controls("meeting_filter"), domain="scalar"))
        for arm in ("domain-all", "support-unknown", "closed-invalid", "support-", "bridge-off"):
            with self.assertRaises(ValueError):
                controls(arm)
        self.assertEqual(controls("diagonal-walk")["crj"], "meeting")
        self.assertEqual(controls("meeting_filter")["factor"], "1")
        self.assertIsNone(controls("meeting")["diagonal"])
        self.assertIsNone(controls("disabled")["strip"])

    def test_prefixes_preserve_policy_and_do_not_admit_online_staged_arms(self):
        for policy in ("sink4", "solo1", "bid4-4", "cycle-reserve1", "cycle-priced4"):
            for strategy in ("prefix", "bag", "rescan", "rescan-all"):
                self.assertEqual(controls(strategy + "-" + policy),
                                 dict(controls(policy), factor="fan-" + strategy))
        for strategy in ("prefix", "bag", "online", "rescan", "rescan-all"):
            self.assertEqual(controls("fan-" + strategy),
                             dict(controls("meeting"), factor="fan-" + strategy))
        for bad in ("online-sink1", "fan-bag4", "prefix-guarded", "bag-bid1-3", "prefix-cycle2"):
            with self.assertRaises(ValueError):
                controls(bad)

    def test_legacy_controls_only_as_a_complete_inactive_extension(self):
        settings = {"main": controls("main")}
        legacy = {"main": {k: v for k, v in controls("main").items() if k not in ("closed", "support", "bridge", "domain", "open")}}
        check_settings(settings, legacy)
        with self.assertRaises(ValueError):
            check_settings({"integrated": controls("integrated")}, legacy)
        with self.assertRaises(ValueError):
            check_settings(settings, {"main": dict(legacy["main"], closed=None)})
        with self.assertRaises(ValueError):
            check_settings(settings, {"main": dict(legacy["main"], factor="1")})

    def test_open_policy_is_explicit_and_older_inactive_controls_remain_replayable(self):
        meeting = controls("meeting")
        self.assertIsNone(meeting["open"])
        for plan in ("witness", "overlap", "count", "pivot", "lazy", "compact", "chain", "cover", "recover", "reciprocal", "orbit"):
            self.assertEqual(controls("open-" + plan), dict(meeting, open=plan))
        for invalid in ("open-", "open-off", "open-unknown"):
            with self.assertRaises(ValueError):
                controls(invalid)
        old = {key: value for key, value in meeting.items() if key != "open"}
        check_settings({"meeting": meeting}, {"meeting": old})
        with self.assertRaises(ValueError):
            check_settings({"open-lazy": controls("open-lazy")}, {"open-lazy": old})
        with self.assertRaises(ValueError):
            check_settings({"meeting": meeting}, {"meeting": dict(old, open="count")})

    def test_nearest_rank(self):
        self.assertEqual(percentile([i*1_000_000 for i in range(1, 101)], 99), 99)


if __name__ == "__main__":
    unittest.main()
