"""A direction-only change may alter timings, never the alignment or traffic fields."""

import json
from unittest import TestCase

from . import role_sides_width as sides


def reply(ns=1, opened=2, prepared=3, width=129, work=4, hits=5, alias=0, **extra):
    data = sides.front.expected(width, "Forward", "borrowed")
    data.update(ns=ns, open_ns=opened, prepare=dict(ns=prepared, positions=hits),
                work=work, another=dict(alias=alias), **extra)
    return json.dumps(data).encode()


class IdenticalAnswers(TestCase):
    def test_clocks_only(self):
        reference = sides.costs(reply())
        self.assertEqual(reference, sides.costs(reply(4, 5, 6)))
        for change in (dict(width=128), dict(work=5), dict(hits=4), dict(alias=1), dict(extra_ns=1)):
            with self.subTest(change=change):
                self.assertNotEqual(reference, sides.costs(reply(**change)))

    def test_missing_and_mistyped_fields(self):
        row = json.loads(reply())
        baseline = sides.costs(json.dumps(row))
        row["selection"]["fallback"] = 0
        self.assertNotEqual(baseline, sides.costs(json.dumps(row)))
        del row["prepare"]["ns"]
        with self.assertRaises(KeyError):
            sides.costs(json.dumps(row))
