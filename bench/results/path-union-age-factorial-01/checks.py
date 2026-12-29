"""Negative controls for chronology, answer validation, forecasting and exact thresholds."""

from contextlib import contextmanager
from copy import deepcopy

import findings
import review
from pack import require


@contextmanager
def reject(reason):
    try:
        yield
    except ValueError:
        return
    raise ValueError("accepted " + reason)


def controls(b, cases, plans, raw, first):
    require(findings.band(98, 100, 1) == findings.band(102**10, 100**10, 10) == 0 and
            findings.band(98**12 - 1, 100**12, 12) == -1 and
            findings.band(102**12 + 1, 100**12, 12) == 1, "strict threshold")
    samples = first["sessions"]
    workers = samples["stress"]
    with reject("missing stress worker"):
        b.replay.profile(plans["stress"], cases["stress"], workers[1:], raw, set(), -1, "test")
    changed = deepcopy(workers)
    changed[0]["calls"][0]["start"] = changed[0]["ready"]
    with reject("overlap"):
        b.replay.profile(plans["stress"], cases["stress"], changed, raw, set(), -1, "test")
    refused = first["report"]["results"]["stress"]["failures"]
    with reject("dropped refusal"):
        review.agree(refused, refused[1:])
    star = next(row for row in workers[0]["calls"] if row["case"] == "star64")
    with reject("different pressure answer"):
        review.answer(b, "stress", "cap65535", raw[star["body"]])
    ordinary = samples["ordinary"][0]["calls"]
    sliced = next(row for row in ordinary if row["case"] == "slice")
    answer = b.c.ref.parse(raw[sliced["body"]])
    rows = answer["results"]["bindings"]
    rows[1] = rows[0]
    with reject("illegal slice"):
        review.answer(b, "ordinary", "slice", b.c.ref.wire(answer))
    hyp = first["report"]["results"]["nested"]["hypotheses"]
    with reject("prediction miss"):
        review.agree(hyp[0], hyp[0] | {"supported": False})
