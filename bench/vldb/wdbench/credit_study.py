"""Authenticated transfer of both alignment endpoints to all fixed paid histories."""
import argparse
from pathlib import Path

from aligned_groups import Counts
from alignment_replay import FILE, HISTORY, PRIOR, SHA256, read, replay
from audit_pack import require
from causal import Step
from causal_study import POLICIES
from credit import (Opening, Problem, constrained, cost, curve, deficits, dynamic, greedy, latest,
                    minimum, watermark)
from history_study import GATES, WINDOWS
from prepare import digest
from source_cache import emit


PROTOCOL = "52f16c794be05b5b4d3486dd217999bea374dfc3"


def prices(order, h, layer, steps, table, policy):
    debit = layer["debit"]
    upper = []
    core = []
    charges = [x.held + debit for x in steps]
    peak = max(charges)
    credit = difference = 0
    original = []
    adjusted = []
    aligned = []
    for i, (x, pair) in enumerate(zip(steps, layer["empty"], strict=True)):
        lo, hi = pair
        credit += lo - x.reads
        require(lo == hi and credit == x.bank, "unmatched reference price")
        if x.action == "fill":
            u, e = table[order, h, i, x.offer, x.fill, x.reuse]
            require(e.left * e.right == 0 and x.reads == u.total >= e.total, "wrong geometry")
            um, em = curve(u), curve(e)
            if policy.calls == "free":
                require(u.left + u.right <= lo <= u.total and um[0] != 3, "unguarded free fill")
            upper.append(Opening(i, charges[i], um))
            core.append(Opening(i, charges[i], em))
            difference += u.total - e.total
            aligned.append(min(u.total - e.total, len(em) - 1))
        original.append(credit)
        adjusted.append(credit + difference)
    require(peak <= policy.ceiling and len(original) == 170
            and sum(x[0] for x in layer["empty"]) == 220, "changed workload")
    saved = sum(x.saved for x in steps)
    copied = sum(x.copied for x in steps)
    require(not credit or saved > 0, "strictness mismatch")
    reserve = int(credit > 0)
    return ((saved, copied, credit, peak),
            (Problem(peak, tuple(original), reserve, tuple(upper)), [0] * len(upper)),
            (Problem(peak, tuple(adjusted), reserve, tuple(core)), aligned))


def route(instance, extras):
    return dict(path="".join(map(str, extras)), work=cost(instance, extras),
                violations=deficits(instance, extras))


def evaluate(instance, fixed, policy):
    instance.validate()
    minimum_work = dynamic(instance)
    ranks, path = latest(instance)
    optimal = route(instance, path)
    combined, short = minimum(instance, True)
    room, witness = minimum(instance, False)
    require(combined == watermark(instance, True) and room == watermark(instance, False)
            and minimum_work == (*optimal["work"][:2], combined, room), "DP disagreement")
    small = route(instance, constrained(instance, combined))
    require(not small["violations"] and small["work"].peak == combined
            and small["work"][:2] == dynamic(instance, combined)[:2], "peak route")
    fixed_route = route(instance, fixed)
    require(not fixed_route["violations"], "alignment control")
    predeclared = [route(instance, greedy(instance, reserve)) for reserve in (0, 1)]
    protected = predeclared[instance.reserve]
    initial = cost(instance, [0] * len(path))
    if policy.calls == "free":
        require(all(x <= y for x, y in zip(instance.credit, instance.credit[1:]))
                and not protected["violations"] and not predeclared[1]["violations"],
                "unsafe free routing")
        z, r, x = ranks
        count = sum(map(int, protected["path"]))
        require(x == r and x - instance.reserve <= count <= x and room <= 32, "free rank loss")
        for a, b, c, scale in zip(initial[:2], optimal["work"][:2], protected["work"][:2],
                                  (2, 1), strict=True):
            require(a - c >= scale * count and a - b == scale * (x + z), "greedy savings")
    return dict(final=instance.credit[-1], initial=initial, fixed=fixed_route, ranks=ranks,
                optimal=optimal, minimum_peak=small, under_peak=short, room=room,
                under_room=witness, greedy=predeclared)


def collect():
    require(digest(FILE.read_bytes()) == SHA256 and digest(HISTORY.read_bytes()) == PRIOR,
            "changed sources")
    geometry = read(FILE)
    replay(geometry)
    table = {tuple(key): (Counts(*u[:6]), Counts(*e[:6])) for key, u, e in geometry["rows"]}
    history = read(HISTORY)
    catalogue = history["catalogue"]
    rows = []
    for order in ("corpus", "reverse"):
        for h, panel in zip(WINDOWS, history["results"][order]["panels"], strict=True):
            for gate, tags in zip(GATES, panel["traces"], strict=True):
                for j, (policy, tag) in enumerate(zip(POLICIES, tags, strict=True)):
                    steps = [Step(*line) for line in catalogue[tag]]
                    before, full, core = prices(order, h, panel, steps, table, policy)
                    u = evaluate(*full, policy)
                    e = evaluate(*core, policy)
                    require(all(x <= y for x, y in zip(e["optimal"]["work"][:2],
                                                       u["optimal"]["work"][:2], strict=True))
                            and e["room"] <= u["room"]
                            and e["minimum_peak"]["work"].peak <= u["minimum_peak"]["work"].peak,
                            "inverted endpoints")
                    rows.append(((order, h, gate, j), before, u, e))
    require(len(rows) == 4608, "incomplete census")
    return dict(protocol=PROTOCOL, alignment=SHA256, history=PRIOR, rows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    emit(collect(), parser.parse_args().archive)
