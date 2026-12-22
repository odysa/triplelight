"""Solve anonymous lifetime certificates backward from every relevant prefix balance."""
import argparse
from collections import Counter, defaultdict
from functools import lru_cache
import json
from pathlib import Path

from audit_pack import require, uint
from cache_replay import ROOT, read
from placement import BASE, CAP, CEILING, GOALS, gain
from placement_study import PROTOCOL, SOURCE, reference
from source_fences import MASK_HEADER
from source_screen import signature


FILE = ROOT/"placements.json.gz"


def backward(rows, budget, prefix):
    """Remaining savings conditional on cumulative excess before the next free position."""
    choices = defaultdict(list)
    size = 1+max(j for i,j in rows)
    for (a,b), options in rows.items():
        for delta, peak, saving, _ in options:
            choices[a].append((b+1, delta, peak, saving))

    @lru_cache(maxsize=None)
    def visit(i, debt):
        if i == size:
            return 0 if debt < 0 else -1
        best = visit(i+1, debt)
        for next_i, delta, peak, saved in choices[i]:
            if (prefix and debt+peak > 0) or debt+delta > budget:
                continue
            later = visit(next_i, debt+delta)
            if later >= 0:
                best = max(best, saved+later)
        return best

    value = visit(0, 0)
    visit.cache_clear()
    return value


def check_plan(rows, result, goal):
    require(gain(result) == backward(rows, BASE, goal == "prefix"), "optimal value discrepancy")
    if not result:
        return
    cursor = debt = peak = saved = 0
    for i,j,d,p,v,q in result["steps"]:
        require(cursor <= i and (d,p,v,q) in rows[i,j], "infeasible selected lifetime")
        peak = max(peak, debt+p)
        debt += d
        saved += v
        cursor = j+1
    require(debt < 0 and (not peak or goal == "terminal")
            and (BASE+debt, peak, saved) == (result["calls"], result["peak"], result["saved"]),
            "witness score mismatch")


def alternatives(record, prior):
    legal, edges, opened = [[tuple(row) for row in record[k]] for k in ("accepted", "edges", "open")]
    for change, peak, amount, paid in legal+edges+opened:
        require(type(change) is int and uint(peak, max(change, 0)) and uint(amount)
                and uint(paid, MASK_HEADER+1) and paid <= CEILING, "invalid offer")
    # Take the pairwise tighter outcome. Retain all combinations for
    # independent optimization, including offers pruned by the producer.
    relaxed = legal.copy()
    if record["nodes"].get("pending"):
        relaxed.extend((d, max(0,d), v, 0) for d,v,_ in prior)
    else:
        for d,p,v,_ in opened:
            for a,b,_ in prior:
                relaxed.append((max(a,d), max(a,p), min(v,b), 0))
    return edges, legal, relaxed


def case(info, prior, edge, limit):
    counts = Counter()
    candidates = 0
    rows = {key: {} for key in ("incumbent", "lower", "upper")}
    pairs = [tuple(row["pair"]) for row in info["tree"]]
    require(pairs == sorted(prior), "lost lifetime")
    for pair, row in zip(pairs, info["tree"]):
        trials = row["nodes"]
        require(set(trials) <= {"leaf","split","dominated","global","empty","pending"}
                and all(uint(v) for v in trials.values())
                and row["tested"]+trials.get("pending", 0) == sum(trials.values()) == 2*trials.get("split", 0)+1,
                "incomplete accounting")
        require((signature([]) == row["unresolved"]) == (not trials.get("pending")), "censor record")
        counts.update(trials)
        candidates += row["candidates"]
        for layer, offers in zip(rows, alternatives(row, prior[pair]), strict=True):
            rows[layer][pair] = offers
    examined = sum(counts.values())-counts["pending"]
    require(examined == info["evaluated"] <= CAP and (examined == CAP or not counts["pending"]),
            "invalid search cap")
    scores = {}
    for goal in GOALS:
        for layer in rows:
            check_plan(rows[layer], info[layer][goal], goal)
        initial, low, high = [gain(info[k][goal]) for k in rows]
        require(initial <= low <= high <= limit["bytes_saved"], "invalid bracket")
        scores[goal] = dict(edge=initial, guaranteed=low, upper=high, gap=high-low,
                            witness=info["lower"][goal])
    require(scores["terminal"]["edge"] == edge["bytes_saved"], "wrong reference")
    return dict(candidates=candidates, boxes=examined, nodes=counts, scores=scores)


def replay(data):
    require(data["protocol"] == PROTOCOL and data["source"] == SOURCE and data["baseline"] == BASE
            and data["cap"] == CAP and data["ceiling"] == CEILING, "wrong registration")
    cases = reference()
    require(set(cases) == set(data["cases"]), "unknown order")
    return {name: case(data["cases"][name], *ref) for name,ref in cases.items()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, nargs="?", default=FILE)
    print(json.dumps(replay(read(parser.parse_args().archive)), indent=2, sort_keys=True))
