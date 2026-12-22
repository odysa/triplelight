"""Replay anonymous cache charge options and independently certify every integer grant."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path

from audit_pack import parse, require, uint
from cache_quota import BOUNDS, CAP, GOALS, RULES
from frame_cache import decision
from prepare import digest
from source_budget import COMPETING, FRAME
from source_cache import MODELS, PROTOCOL, SEAL
from source_fences import MASK_HEADER
from source_screen import signature


ROOT = Path(__file__).resolve().parents[2] / "results/vldb-packed-source-fences"
BASIS = ROOT/"budget.json"
ARCHIVE = ROOT/"cache.json.gz"


def read(path):
    with gzip.open(path) as f:
        raw = f.read((32 << 20)+1)
    require(len(raw) <= 32 << 20, "oversize cache record")
    return parse(raw)


def menu(rows, limit):
    """Balanced convolution over disjoint sets of source keys."""
    if not rows:
        return [(0, 0, 0, 0)]
    if len(rows) == 1:
        result = [(0, 0, 0, 0)]
        for calls, held, saved in rows[0]:
            require(type(calls) is int and uint(held, MASK_HEADER+1) and uint(saved)
                    and saved <= (held-MASK_HEADER)*169, "invalid entry")
            if held <= limit:
                result.append((calls, held, saved, 1))
        return result
    mid = len(rows)//2
    left, right = menu(rows[:mid], limit), menu(rows[mid:], limit)
    costs = {}
    for a, x, b, k in left:
        for c, y, d, j in right:
            if x+y > limit:
                continue
            label = a+c, bool(b+d)
            record = x+y, -(b+d), k+j
            if label not in costs or record < costs[label]:
                costs[label] = record
    return sorted((g, q, -s, n) for (g, _), (q, s, n) in costs.items())


def independently_certify(points, rule, goal, stop, intervals):
    """Interpolate required charge from the closest sampled grants on either side."""
    order = sorted(points)
    require(order[0] == 0 and order[-1] == stop, "missing coverage limits")
    columns = []
    for key in BOUNDS:
        column = []
        for x in order:
            cost = points[x][key][rule][goal]
            column.append(stop+1 if cost is None else cost)
        require(sorted(column) == column, "nonmonotone minimum")
        columns.append(column)
    optimistic, robust = columns
    require(all(l <= h for l, h in zip(*columns)), "inverted envelopes")
    totals = Counter()
    start = j = 0
    for left, right, label in intervals:
        require(start == left <= right <= stop, "bad interval")
        for credit in range(left, right+1):
            if order[j] < credit:
                j += 1
            lo = j if order[j] == credit else j-1
            if label == "guaranteed":
                valid = robust[j] <= credit
            elif label == "excluded":
                valid = optimistic[lo] > credit
            elif label == "ambiguous":
                valid = robust[lo] > credit >= optimistic[j]
            else:
                valid = label == "censored" and len(order) == CAP
            require(valid, "interval not certified")
        totals[label] += right-left+1
        start = right+1
    require(start == stop+1, "unclassified grant")
    return totals


def replay(data):
    require(data["basis"] == digest(BASIS.read_bytes()) == SEAL and data["protocol"] == PROTOCOL,
            "changed budget or protocol")
    source = parse(BASIS.read_bytes())["whole"]
    prior = {r["competing"]: r for r in source["cells"] if r["floor"] == FRAME}
    grid = data["grid"]
    stop = max(grid)
    require(sorted({x for x in COMPETING if x <= stop} | {stop}) == grid, "wrong pressure schedule")
    require(data["excluded"] == [r for q, r in prior.items() if q > stop], "discarded exclusion")
    require(data["header"] == MASK_HEADER and data["cap"] == CAP, "changed control")
    require(set(data["models"]) == set(MODELS), "omitted placement model")
    population = data["population"]
    require(population["requests"] == source["cases"] == 170
            and sum(population["repeats"].values()) == population["repeated"] <= 32, "incomplete population")
    reference = source["full_grouped_calls"]
    baseline = data["baseline"]
    require([a+b for a,b in zip(reference, prior[0]["extra_calls"])] == [baseline]*2, "reference reads")

    solved = {}
    for stamp, offers in data["menus"].items():
        require(signature(offers) == stamp and len(offers) == population["repeated"], "invalid menu")
        solved[stamp] = [entry for entry in menu(offers, stop) if entry[2]]
    used, models = set(), {}
    for name, contents in data["models"].items():
        trace = contents["trace"]
        require(len(trace) <= data["cap"] and all(str(x) in trace for x in grid), "missing sampled grant")
        points = {}
        for label, row in trace.items():
            x = int(label)
            require(0 <= x <= stop and str(x) == label and set(row) == set(BOUNDS), "invalid sample")
            pressure = {}
            for bound, slot in row.items():
                count = slot["uncached"]
                require(uint(count, baseline), "invalid charged read count")
                pressure[bound] = {}
                for rule in RULES:
                    tag = slot[rule]
                    used.add(tag)
                    pressure[bound][rule] = decision(solved[tag], x, count, baseline)
            low, high = (row[bound]["uncached"] for bound in BOUNDS)
            require(low <= high, "inverted call intervals")
            if x in prior:
                minimum, maximum = [a+b for a,b in zip(reference, prior[x]["extra_calls"])]
                require(minimum <= low <= high <= maximum, "cold grouping conflict")
            points[x] = pressure
        checks = {}
        for rule in RULES:
            for goal in GOALS:
                label = rule+"_"+goal
                checks[label] = independently_certify(points, rule, goal, stop, contents["intervals"][label])
        ends = {e for series in contents["intervals"].values() for a, b, _ in series for e in (a, b)}
        keep = set(grid) | ends.intersection(points)
        models[name] = dict(sampled=len(points), checks=checks, intervals=contents["intervals"],
                            landmarks={str(x): points[x] for x in sorted(keep)})
    require(used == set(solved), "orphaned price set")
    return dict(population=population, baseline=baseline, menus=len(solved), grid=grid,
                excluded=data["excluded"], protocol=PROTOCOL, models=models)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", nargs="?", default=ARCHIVE, type=Path)
    print(json.dumps(replay(read(parser.parse_args().archive)), indent=2, sort_keys=True))
