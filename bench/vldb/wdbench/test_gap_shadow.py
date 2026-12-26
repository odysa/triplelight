"""Negative controls for W3 launch isolation and paired answer denominators."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from . import test_paired_thermal as fixture
import paired_metrics
import paired_subset
import paired_thermal
import run
import worker


class ShadowControls(unittest.TestCase):
    def test_collectors_filter_inherited_options_but_keep_explicit_handoff(self):
        # Exercise the three actual argument parsers, stopping before any collection.
        parent = dict(RAYON_NUM_THREADS="4", TL_FAST_V5="1", TL_OPTIONAL_EXTREMA="1",
                      TL_PHYSICAL="chain=masked", TL_CRJ_ANCHOR="early", TL_CRJ="auto",
                      TL_CRJ_TRACE="stale", TL_PACKED_TRACE="1", TL_UNKNOWN_PRICING="1",
                      TRIPLELIGHT_TRACE_PLAN="1")
        with TemporaryDirectory() as folder, patch.dict(os.environ, parent, clear=True), patch.object(run, "Budget"):
            Path(folder, "MANIFEST").touch()
            base = [folder, folder, folder + "/out", "--ids", "ids", "--http", "http"]
            panel = ["--case-list", "ids-tail"]
            for module, target, extra in (
                (run, "run", ["--suite", "full"]),
                (paired_subset, "collect", panel + ["--timing"]),
                (paired_thermal, "collect", panel + ["--reference", "ref", "--cgroup-parent", "parent"]),
            ):
                with self.subTest(collector=module.__name__), patch.object(module, target, worker.worker_env):
                    argv = base + extra
                    self.assertEqual(module.main(argv), {"RAYON_NUM_THREADS": "4"})
                    for mode in ("off", "paid-terminal"):
                        flags = ["--chain", mode, "--sip", "auto", "--product", "anchors",
                                 "--anchor", "frontier", "--crj", "meeting"]
                        expected = dict(RAYON_NUM_THREADS="4", TL_CRJ="meeting", TL_CRJ_ANCHOR="frontier",
                                        TL_PHYSICAL=f"chain={mode},product=anchors,sip=auto")
                        self.assertEqual(module.main(argv + flags), expected)
                    self.assertEqual(dict(os.environ), parent)

    def test_consistency_can_survive_refusals_without_one_shared_verified_initial(self):
        with TemporaryDirectory() as folder:
            doc, bags = fixture.synthetic(Path(folder))
        doc["receipt"].update(requested_anchor="frontier", crj_anchor="frontier", crj="meeting",
                              physical=dict(chain="paid-terminal", product="anchors", sip="auto"))
        entries = doc["samples"]
        # One HTTP abort blocks the remaining slots. The corresponding IDs
        # worker survives a refusal and later returns three matching bags.
        fixture.stop(doc, 0, "oversized_bytes", 1)
        http, ids = entries[0]["sample"], entries[12]["sample"]
        for row in (http, ids):
            del row["typed"], row["bytes"]
        http.update(status="oversized_bytes", reference="incomplete", aborted=True, worker_exit=-9)
        del ids["id_rows"]
        ids.update(status="memory_limit", reference="incomplete")
        for entry in entries[13:16]:
            entry["window"] = "repeat_after_failure"
        # A second case has no reference. Both modes agree on a wrong
        # digest with the correct number of rows for the third case.
        for entry in entries[8:12] + entries[20:24]:
            entry["sample"]["typed"][1] = "0" * 64
            entry["sample"]["reference"] = "mismatch"
        with patch.object(fixture.audit.graph, "reference_data", return_value=(bags, {}, {})):
            report = fixture.audit.replay(fixture.seal(doc))
            self.assertEqual(report["consistency"]["consistent"], 3)
            self.assertEqual(report["cross_mode"], {"incomplete": 1, "blocked": 3, "agree": 8})
            self.assertEqual(report["modes"]["ids"]["windows"]["repeat_after_failure"], 3)
            self.assertEqual(report["modes"]["ids"]["reference"]["match"], 3)
            self.assertEqual(report["modes"]["http"]["reference"]["match"], 0)
            keys = list(doc["receipt"]["query_sha256"])
            runs = [SimpleNamespace(mode=mode, samples={e["case"]: e["sample"] for e in entries
                                                        if e["mode"] == mode and e["repeat"] == 0})
                    for mode in ("http", "ids")]
            pair = paired_metrics.comparison(*runs, keys)
            self.assertEqual(pair["selected"], 3)
            self.assertEqual(pair["equal_typed"]["n"], 2)
            self.assertEqual(pair["equal_verified"]["n"], 0)
            self.assertNotIn("left_over_right", pair["equal_typed"])
            entries[8]["sample"]["reference"] = "match"
            with self.assertRaisesRegex(ValueError, "incorrect reference label"):
                fixture.audit.replay(fixture.seal(doc))

    def test_pairwise_verified_counts_can_hide_disjoint_ids_and_http_cases(self):
        keys = ("paths/1", "paths/2")

        def arm(mode, refused=None):
            rows = {}
            for key in keys:
                row = dict(mode=mode, case=key, status="memory_limit", reference="incomplete")
                if key != refused:
                    row.update(status="ok", reference="match", typed=[1, "1" * 64])
                    row[mode + "_ns"] = 100
                rows[key] = row
            return SimpleNamespace(mode=mode, samples=rows)

        ids, http = arm("ids", keys[0]), arm("http", keys[1])
        for policy in (ids, http):
            pair = paired_metrics.comparison(arm(policy.mode), policy, keys)
            self.assertEqual(pair["equal_verified"]["n"], 1)
            self.assertEqual(pair["matches"]["lost_to"], {"memory_limit": 1})
        self.assertEqual(paired_metrics.comparison(ids, http, keys)["equal_verified"]["n"], 0)


if __name__ == "__main__":
    unittest.main()
