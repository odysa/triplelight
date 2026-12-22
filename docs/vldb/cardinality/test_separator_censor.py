"""Mutation and exhaustive checks for conservative censored work categories."""
from copy import deepcopy
import unittest

from . import separator, separator_censor as c, separator_censor_checks as check
from . import separator_censor_report as observer
from audit_pack import parse
from prepare import digest


def arm(status, work, *, answer=1, nodes=0, runs=0):
    activity = dict.fromkeys(separator.MEASURES, 0)
    activity.update(plans=7, product_nodes=nodes, products=runs,
                    searches=work[0], visits=work[1], calls=work[2])
    return dict(status=status, size=answer if status == "count" else None, activity=activity)


class Censor(unittest.TestCase):
    def test_sign_boxes(self):
        self.assertEqual(check.boxes(), 2916)
        complete = arm("count", (4, 10, 8))
        hidden = arm("timeout", (4, 11, 8))
        self.assertEqual(c.possible(complete, hidden), ("more",))
        self.assertEqual(c.possible(hidden, complete), ("less",))
        self.assertEqual(c.possible(hidden, hidden), c.CLASSES)

    def test_all_class_assignments(self):
        self.assertEqual(check.matchings(), {"problems": 680, "candidates_per_problem": 20})
        # Individually, either a win or a tie is possible. They cannot both occur.
        region = c.region([("less", "equal"), ("mixed", "more")])
        self.assertEqual(region["subsets"]["less"], [0, 1])
        self.assertEqual(region["subsets"]["equal"], [0, 1])
        self.assertEqual(region["subsets"]["less/equal"], [1, 1])
        self.assertEqual(c.region([])["subsets"]["less"], [0, 0])

    def test_predicted_tie(self):
        a = arm("count", (12, 40, 20))
        b = arm("timeout", (11, 39, 19))
        labels = {"x": dict(label="none", required_if_complete=False, required_if_positive=False)}
        rows = {"x": dict(single=a, split=b)}
        trial = observer.tally(labels, rows, {"all": ["x"]})
        self.assertFalse(trial["issues"])
        row = trial["ordered"][0]
        self.assertEqual(row["partition"], "censored")
        self.assertEqual(row["independent"], c.CLASSES)
        self.assertEqual(row["stable"], ("equal",))
        bad = deepcopy(rows)
        bad["x"]["split"]["activity"]["calls"] = 21
        result = observer.tally(labels, bad, {"all": ["x"]})
        self.assertIn("incomparable_prefixes", result["issues"][0])
        self.assertIn("past_single_stop", result["issues"][0])
        self.assertFalse(result["cohorts"]["all"]["stable"]["cases"])

    def test_limit_mutations(self):
        n = separator.LIMITS["searches"]
        a = arm("work", (n, 0, n))
        b = arm("work", (n+1, 0, n))
        c2 = arm("timeout", (n+2, 0, n))
        self.assertEqual(list(c.violations(b)), [])
        self.assertEqual(list(c.violations(a)), ["wrong_work_boundary"])
        self.assertEqual(list(c.violations(c2)), ["wrong_work_boundary"])
        self.assertIn("different_termination", list(c.prefix_checks(a, b)))
        plan = arm("plans", (1, 0, 0))
        self.assertEqual(list(c.violations(plan)), ["bad_compile_limit"])
        plan["activity"]["plans"] = separator.LIMITS["plans"]
        self.assertFalse(list(c.violations(plan)))
        self.assertIn("different_plan_limit", list(c.prefix_checks(plan, a)))

    def test_unsupported_and_disputed(self):
        p = dict(label="unsupported", required_if_complete=False, required_if_positive=False)
        reject = arm("algebra", (0, 0, 0))
        reject["activity"]["plans"] = 0
        row = c.cell(0, p, dict(single=reject, split=reject))
        self.assertEqual(row["partition"], "unsupported")
        self.assertFalse(row["discrepancies"])
        p["label"] = "none"
        a = arm("count", (4, 1, 3))
        b = arm("count", (4, 1, 3), answer=0)
        row = c.cell(1, p, dict(single=a, split=b))
        self.assertEqual(row["partition"], "disputed")
        self.assertIn("size_disagreement", row["discrepancies"])

    def test_top_coding(self):
        raw = (separator.EVIDENCE / "censor.json").read_bytes()
        self.assertEqual(digest(raw), "6f6b17a08f968bd3630cf10efbee3b9e189def5d31943bc4d96445ee812fe1fe")
        for mode in parse(raw)["modes"].values():
            for pressure in mode["compiler_limit"]:
                self.assertEqual(pressure["independent"], list(c.CLASSES))
            for cut, data in mode["artificial"].items():
                for category in c.CLASSES:
                    actual = data["truth"][category]
                    a, b = data["independent"]["subsets"][category]
                    x, y = data["stable"]["subsets"][category]
                    self.assertTrue(a <= x <= actual <= y <= b)
                    if int(cut) >= 1000:
                        self.assertEqual(a, b)
