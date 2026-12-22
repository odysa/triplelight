"""Pure receipt checks. These fixtures contain no source queries or engine results."""
from copy import deepcopy
from types import SimpleNamespace
import unittest

from . import component_audit as audit
from component_driver import METRICS
from component_plan import CAP, STORE, digest, registration, stamp, tickets


def fixture():
    refs, cases, samples = [], [], []
    for i in range(20):
        case = SimpleNamespace(query=f"placeholder-{i}".encode())
        cohort = "unresolved" if i < 13 else "index_over" if i < 17 else "controls"
        cases.append((case, cohort, ["memory_limit"] * 2))
        size = CAP + 1 if i < 18 else 6
        refs.append(audit.Reference("fixture", size, [size, stamp(i)] if i == 19 else None))
    for ticket in tickets(20, 1):
        _, i, _, _ = ticket
        case, group, _ = cases[i]
        n = refs[i].size
        status = "oversized_rows" if n > CAP else "ok"
        validation = "no_body" if n > CAP else "unsupported_bnode" if i == 18 else "ok"
        samples.append(dict(ticket=list(ticket), opening=stamp(ticket), query=digest(case.query), cohort=group,
                            rows=n, size=int(status == "ok"), status=status, validation=validation,
                            typed=refs[i].typed, metrics=dict.fromkeys(METRICS, 0), decision="none"))
    meta = dict(plan=stamp(registration()), store_before=STORE, store_after=STORE,
                worker="a"*40, runner="b"*40, binary="c"*64)
    return cases, refs, dict(samples=samples, processes=[], metadata=meta)


class Comparison(unittest.TestCase):
    def test_unsupported_and_anonymous(self):
        ref = audit.Reference("number", CAP)
        row = dict(status="ok", validation="unsupported_bnode", rows=CAP, typed=None)
        self.assertEqual(audit.judge(row, ref), ("untyped_size_match", {}))
        row.update(validation="ok", typed=[CAP, "a"*64])
        self.assertEqual(audit.judge(row, ref), ("typed_size_only", {}))
        self.assertEqual(audit.judge(row, audit.Reference("unknown", None)), ("unreferenced", {}))
        self.assertEqual(audit.judge(dict(status="memory_limit", rows=0), ref), ("no_size", {}))

    def test_active_witness_is_not_global(self):
        row = dict(status="ok", validation="ok", rows=0, typed=[0, stamp(1)], decision="witness")
        self.assertEqual(audit.judge(row, audit.Reference("size", 0)), ("typed_size_only", {}))
        row.update(decision="empty")
        self.assertEqual(audit.judge(row, audit.Reference("size", 1))[1],
                         {"contradicted_empty": 1, "size_conflict": 1})

    def test_independent_conflict(self):
        row = dict(status="ok", validation="ok", rows=4, typed=[4, stamp(1)])
        ref = audit.Reference("typed", 4, [4, stamp(2)])
        self.assertEqual(audit.judge(row, ref), ("typed_conflict", {"typed_conflict": 1}))
        row.update(status="oversized_rows")
        self.assertEqual(audit.judge(row, ref)[1], {"impossible_cap_status": 1})

    def test_only_unassigned_position_changes(self):
        data = audit.parse((audit.cr.EVIDENCE / "profile-before.json").read_bytes())
        self.assertEqual(data["references"]["path_sha256"], audit.volume_checked.RECEIPT)
        self.assertEqual(data["typed"], 1)
        for n, label in ((None, "unknown"), (0, "zero"), (CAP, "within"), (CAP + 1, "over")):
            after = audit.update(data, dict(result=dict(rows=n)))
            self.assertEqual(after["typed"], data["typed"])
            self.assertEqual(after["by_group"]["controls"], data["by_group"]["controls"])
            self.assertEqual(after["by_group"]["index_over"], data["by_group"]["index_over"])
            want = audit.Counter(over=12)
            want[label] += 1
            self.assertEqual(after["by_group"]["unresolved"], want)

    def test_registered_supplement(self):
        folder = audit.cr.EVIDENCE
        before = audit.parse((folder / "profile-before.json").read_bytes())
        after = audit.parse((folder / "profile-after.json").read_bytes())
        capture = audit.cr.verify(folder)
        self.assertEqual(capture["output_sha256"],
                         "51996e59a776f567d992df660646ca754edcb7d60c4f04ac8caefcd1ea2734e0")
        self.assertTrue(audit.same(after, audit.update(before, capture)))

    def test_aggregate(self):
        cases, refs, private = fixture()
        result = audit.evaluate(cases, refs, {}, private)
        public = audit.summary(private, cases)
        audit.verify(public, result)
        self.assertEqual(result["adjudication"]["controls/owned/aligned"],
                         dict(typed_match=1, untyped_size_match=1, refusal_size_match=1))
        self.assertEqual(result["typed_transitions"]["ids/scalar"], dict(both=1, neither=19))
        bad = deepcopy(result)
        bad["outcomes"]["over/ids/scalar"]["ok"] += 1
        with self.assertRaises(ValueError):
            audit.verify(public, bad)
        bad = deepcopy(result)
        bad["typed_transitions"]["ids/aligned"]["loss"] += 1
        with self.assertRaises(ValueError):
            audit.verify(public, bad)


if __name__ == "__main__":
    unittest.main()
