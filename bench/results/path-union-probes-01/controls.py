"""Negative tests run against the historical data without invoking a query engine."""

from contextlib import contextmanager
from copy import deepcopy
import json

from frozen import check_source, require
from evidence import check_forecast, scoreboard


@contextmanager
def reject(reason):
    try:
        yield
    except ValueError:
        return
    raise ValueError("accepted mutation " + reason)


def control_source(b, meta):
    with reject("substituted registration"):
        check_source(b, meta | {"seal": meta["receipt"]})
    bad = deepcopy(meta)
    bad["profiles"]["nested"]["graph"] = bad["profiles"]["ordinary"]["graph"]
    with reject("substituted graph"):
        check_source(b, bad)
    bad = deepcopy(meta)
    bad["binaries"]["e"]["ids"] = bad["binaries"][b.pair[1].lower()]["ids"]
    with reject("substituted executable"):
        check_source(b, bad)


def control_answers(b, data, tables):
    worker = data["sessions"]["nested"][0]
    first = worker["calls"][0]
    body = data["bodies"][first["body"]]
    changed = body.replace("https://example.org/arm/b/", "urn:b:")
    require(body != changed, "namespace control")
    with reject("short URN"):
        b.reference.compare("nested", first["case"], changed.encode(), mapped=True)
    altered = data | {"bodies": data["bodies"] | {first["body"]: body + " "}}
    with reject("body corruption"):
        b.validate.strict_checks(b, altered)
    ordinary = data["sessions"]["ordinary"][0]
    sliced = next(row for row in ordinary["calls"] if row["case"] == "slice")
    answer = json.loads(data["bodies"][sliced["body"]])
    rows = answer["results"]["bindings"]
    rows[1] = rows[0]
    result = b.reference.compare("ordinary", "slice", b.p.wire(answer), mapped=True)
    require(not result["semantic"] and not result["registered"], "duplicate slice")
    failures = data["report"]["results"]["stress"]["failures"]
    with reject("erased refusal"):
        b.replay.agree(failures, failures[1:])
    new = tables["references.tsv"].replace(b"\ttimeout\t", b"\tok\t")
    with reject("timeout counted as direct"):
        scoreboard(b, tables | {"references.tsv": new})


def check(b, meta, data, tables):
    control_source(b, meta)
    control_answers(b, data, tables)
    nested = data["report"]["results"]["nested"]
    event = next(x for x in nested["diagnostic"] if x["case"] == "shortcut")
    hyp = next(h for h in nested["hypotheses"]
               if all(h[k] == event[k] for k in ("arm", "api", "case")))
    model = json.loads((b.kit / "predictions.json").read_bytes())["shortcut"]
    model[event["arm"]]["fill_seeks"] += 1
    with reject("revised forecast"):
        check_forecast(b, "nested", event, model, hyp)
    before = [10**12] * 8
    after = before[:-1] + [10**12 + 1]
    require(b.metrics.rates(before, after)[2:] == (1, 1), "rounded loss")
    with reject("unpaired denominator"):
        b.metrics.rates(before, after[:-1])
