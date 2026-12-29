"""Mutation checks using only the archived inputs and the verified driver."""

from contextlib import contextmanager
from copy import deepcopy
import lzma

import capture as c
from capture import require
import metrics
import replay


@contextmanager
def rejected(reason):
    try:
        yield
    except (ValueError, lzma.LZMAError):
        return
    raise ValueError("mutation accepted: " + reason)


def check(p, meta, data, source, corrected):
    path = c.HERE / p.PAIR / "readings.json.xz"
    with rejected("trailing bytes in the capture"):
        c.decompress(path.read_bytes() + b"x")
    bad = deepcopy(meta)
    bad["binaries"]["g"]["ids"] = bad["binaries"][p.TRIAL.lower()]["ids"]
    with rejected("reassigned build"):
        c.sources(p, source, bad, data["acquisition"])
    bodies = data["bodies"].copy()
    bodies[next(iter(bodies))] += " "
    with rejected("response drift"):
        replay.responses(bodies)
    bodies = replay.responses(data["bodies"])
    plan, _, cases = p.experiment("ordinary", c.portable_bins(p, meta["binaries"]))
    jobs = data["sessions"]["ordinary"]
    for kind in ("worker", "order", "overlap", "extra"):
        changed = jobs.copy()
        first = changed[0] = deepcopy(jobs[0])
        if kind == "worker":
            first["arm"] = "G"
        elif kind == "order":
            first["calls"].reverse()
        elif kind == "extra":
            changed.append(first)
        else:
            first["calls"][0]["start"] = first["ready"]
        with rejected(kind):
            replay.profile(plan, cases, changed, bodies, set(), -1, "test")
    session = next(j for j in jobs if j["arm"] == "G" and j["api"] == "ids" and not j["block"])
    sample = next(call for call in session["calls"] if call["case"] == "base")
    job = plan["schedule"][int(session["name"]) - 1]
    require(sample["trace"], "missing control marker")
    for kind in ("short clock", "answer", "ID count", "trace", "layout", "status"):
        bad = deepcopy(sample)
        if kind == "short clock":
            bad["wall"] = sample["record"]["ids_ns"] - 1
        elif kind == "answer":
            bad["body"] = next(x["body"] for x in session["calls"] if x["case"] == "acyclic")
        elif kind == "ID count":
            bad["record"]["id_rows"] += 1
        elif kind == "trace":
            bad["trace"] = ""
        elif kind == "layout":
            bad["trace"] = sample["trace"].replace("stack_bytes=", "stack_bytes=7")
        else:
            bad["record"]["status"] = "memory_limit"
        with rejected(kind):
            replay.observation(job, cases["base"], bad, bodies, set(), 64)
    error = data["sessions"]["stress"][0]["calls"][0]
    require(error["record"]["status"] == "memory_limit", "stress fixture")
    bad = dict(error, record=error["record"] | {"http_status": 200})
    with rejected("HTTP memory classification"):
        replay.observation(dict(api="http"), {"policy": "pressure"}, bad, bodies, set(), 1)
    changed = deepcopy(data["report"])
    changed["results"]["stress"]["failures"].pop()
    with rejected("erased failure"):
        replay.agree(data["report"], changed)
    with rejected("revised forecast substituted for the original"):
        d = deepcopy(next(r for r in data["report"]["results"]["nested"]["diagnostic"]
                          if r["case"] == "shortcut"))
        revised = deepcopy(d)
        revised["interpretation"]["prediction"]["fill_seeks"] = corrected["shortcut"]
        replay.agree(d, revised)
    # The sign of a loss must survive display rounding.
    a = [10**12] * 8
    b = a[:-1] + [a[-1] + 1]
    require(metrics.rates(a, b)[2:] == (1, 1) and metrics.rates(b, a)[2:] == (0, 0)
            and metrics.rates(a, a)[2:] == (0, 0), "loss arithmetic")
    with rejected("incomplete pairing"):
        metrics.rates(a, b[:-1])
