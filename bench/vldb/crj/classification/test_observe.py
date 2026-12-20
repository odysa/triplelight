"""Exercise active-set freezing with invented WDBench-shaped ledgers."""
import json
import unittest

import observe
from freeze import cohort, parse
from test_audit import Campaign, SECRET, write
from run import coverage


def site(**changes):
    record = dict(v=1, strategy="observe", reason="eligible", eligible=True, fallback=False, plus=False,
                  inverse=True, predicate_known=True, rows=20, sources=3, targets=2, pairs=5,
                  events=0, seeks=0, edges=0, rounds=0, scheduler_ns=0)
    return {**record, **changes}


class Classify(unittest.TestCase):
    def test_controls_use_rank_and_never_reference_answers(self):
        records = {
            "paths/9": parse("1 star/both"), "paths/3": parse("0 plus/neither"),
            "c2rpqs/222": parse("0 alternative/fixed"), "c2rpqs/1": parse("0 star/fixed"),
            "paths/4": parse("1 star/source"), "paths/6": parse("0 plus/neither"),
            "c2rpqs/2": parse("1 inverse_plus/target"), "paths/7": parse("0 star/same"),
            "c2rpqs/10": parse("2"), "c2rpqs/9": parse("2 composite/both"),
        }
        selected = cohort(records)
        self.assertEqual(list(selected), [k for k in records if k != "paths/6"])
        self.assertEqual(selected["paths/9"], "candidate")
        self.assertEqual(selected["c2rpqs/9"], "unsupported_pair")
        self.assertRaises(ValueError, parse, "1 secret/both")

    def test_unavailable_counts_and_invalid_observations(self):
        result = observe.batch(site(reason="observe_capacity", pairs=0, sources=0, targets=0))
        self.assertTrue(result["eligible"])
        self.assertIsNone(result["pairs"])
        for changes in (dict(v=True), dict(pairs=2), dict(pairs=7), dict(rows=4), dict(targets=False),
                        dict(reason="unbound"), dict(strategy="forward"), dict(rounds=1), dict(reason=SECRET)):
            self.assertRaises(ValueError, observe.batch, site(**changes))
        for raw in (b'{"id":"a","batches":[]}', b'{"id":"a","id":"a","batches":[]}\n',
                    b'{"id":"b","batches":[]}\n', b'{"id":"a","batches":[]}\n'*2):
            self.assertRaises(ValueError, observe.read_batches, raw, ["a"])

    def test_union_and_mismatch_have_no_success_filter(self):
        keys = ["paths/1", "paths/2", "paths/3"]
        wrong = [2, "1" * 64]
        arms = []
        for i, mode in enumerate(("ids", "http")):
            answers = dict(zip(keys, ["memory_limit", [2, "0" * 64] if i == 0 else wrong, "timeout"]))
            arms.append(dict(suite="full", mode=mode, outcomes=answers,
                             batches={k: [observe.batch(site())] if j == i else [] for j, k in enumerate(keys)}))
        result = observe.report(dict(selection=dict.fromkeys(keys, "candidate")), arms, {})
        self.assertEqual(result["observed_union"], keys[:2])
        self.assertEqual(result["candidates_without_eligible"], keys[2:])
        self.assertEqual(result["comparisons"]["ids/http"]["mismatch_ids"], keys[1:2])


class Ledger(Campaign):
    def test_binding_and_failure_retention(self):
        records = self.receipts(suite="full")
        records["receipt.json"].update(crj="observe", dispatch_log=True)
        del records["receipt.json"]["binaries"]["ids"]
        for name in ("samples.jsonl", "cgroups.jsonl"):
            records[name] = [r for r in records[name] if r["mode"] == "http"]
        rows = {r["case"]: r for r in records["samples.jsonl"]}
        records["coverage.json"] = coverage(self.queries["full"], {"http": rows})
        records["crj.jsonl"] = [dict(id=k, batches=[site(private=SECRET)] if i == 3 else [])
                               for i, k in enumerate(rows)]
        write(self.tl, records)
        bound = {k: observe.digest((self.tl / k).read_bytes()) for k in ("receipt.json", "samples.jsonl", "crj.jsonl")}
        write(self.tl, {"crj-checksums.json": bound})
        run = observe.campaign(self.tl, None)
        self.assertNotIn(SECRET, json.dumps(run))
        summary = observe.summarize(run, list(rows))
        self.assertEqual(summary["counted_rows"], 20)
        self.assertEqual(summary["observed_by_status"]["eligible/worker_oom"], 1)
        self.assertEqual(summary["observed_by_status"]["no_record/memory_limit"], 1)
        for key in bound:
            path = self.tl / key
            raw = path.read_bytes()
            path.write_bytes(raw + b"\n")
            self.assertRaises(ValueError, observe.campaign, self.tl, None)
            path.write_bytes(raw)


if __name__ == "__main__":
    unittest.main()
