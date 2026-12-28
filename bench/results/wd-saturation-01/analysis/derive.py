"""Regenerate the aggregate tables from the approved Sat8 projection."""

import argparse
import csv
import hashlib
import io
import json
from collections import Counter, defaultdict
from decimal import Decimal as D, localcontext
from fractions import Fraction
from itertools import product
from math import prod
from pathlib import Path
from statistics import median

PIN = "6d21172287d3ad2b6545954b70b94da4626c172ae5eff2f9cd6e0164021a86b5"
POLICIES = ("main-meeting", "meeting", "calibrated0-meeting", "calibrated-meeting",
            "concave-meeting", "saturated-meeting", "plateau4-meeting", "plateau2-meeting")
CASES = (234, 129, 133, 125, 126, 143, 124, 132, 127, 123)
PAIRS = ((4, 5), (0, 1), (1, 2), (2, 3), (3, 4), (3, 5), (5, 6), (5, 7), (6, 7),
         (0, 3), (0, 4), (0, 5), (0, 6), (0, 7))
STRATA = (("ids", "cold"), ("ids", "repeat"), ("http", "cold"), ("http", "repeat"))
B = range(8)
ALL = (1 << len(CASES)) - 1


def require(valid, reason):
    if not valid:
        raise ValueError(reason)


def read(path):
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == PIN, "unapproved input")
    sessions, same_api = {}, {}
    previous = None
    for i, line in enumerate(raw.splitlines()):
        s = json.loads(line)
        block, position = divmod(i, 32)
        slot, within = divmod(position, 4)
        api = ("ids", "http")[(within // 2) ^ (block % 2)]
        cache = ("cold", "repeat")[within % 2]
        u = slot if api == "ids" else 7 - slot
        delta = (u + 1) // 2 if u % 2 else -(u // 2)
        arm = (block + delta + 3 * (api == "http")) % 8
        expected = block, position, slot, api, cache, POLICIES[arm]
        keys = ("block", "position", "slot", "mode", "cache", "policy")
        require(tuple(s[k] for k in keys) == expected, "schedule")
        require(len(s["workers"]) == 1 and s["rc"] == 0, "worker continuity")
        require(cache != "cold" or sum(s["before"]) == 0, "cold pages")
        require(all(v == "agree" for vs in s["peer"].values() for v in vs), "peer grade")
        clocks = {}
        for q, r in zip(CASES, s["samples"], strict=True):
            require((r["case"], r["status"], r["reference"]) == (f"c2rpqs/{q}", "ok", "match"),
                    "incomplete or mismatching responses")
            clocks[q] = r[api + "_ns"]
            require(clocks[q] > 0, "undefined latency")
        s["clocks"] = clocks
        if cache == "cold":
            prior = previous if position else None
            same = same_api[api] if slot else None
            p = position // 2
            s["exposures"] = dict(physical=p, prior=prior, history=previous, same_api=same,
                                  joint=(p, prior), slot=slot)
            previous = same_api[api] = (api, arm)
        else:
            s["exposures"] = sessions[api, "cold", arm, block]["exposures"]
        sessions[api, cache, arm, block] = s
    require(len(sessions) == 256, "partial run")
    return sessions


def inventory(rows):
    native = sorted(v for s in rows for v in s["clocks"].values())
    workers = [s["workers"][0]["final"] for s in rows]

    def rate(k):
        return D(80_000_000_000) / sum(s[k] for s in rows)

    return dict(verified=len(native), p50_ns=native[39], p95_ns=native[75],
                p99_ns=native[79], max_ns=max(native), verified_per_s=rate("elapsed_ns"),
                outer_verified_per_s=rate("bracket_ns"), peak_bytes=max(w["peak_bytes"] for w in workers),
                pressure=sum(w["max_events"] for w in workers), kills=sum(w["oom_kill"] for w in workers))


def nuisance(left, right):
    result = {}
    for field in left[0]["exposures"]:
        counts = [Counter(s["exposures"][field] for s in cells) for cells in (left, right)]
        result[field] = 8 - sum((counts[0] & counts[1]).values())
    return dict(**result, separable=result["physical"] + result["history"])


def root(x, n):
    return (D(x.numerator) / x.denominator) ** (D(1) / n)


def stats(values):
    total = prod(values)
    mid = median(values)
    return dict(geomean=root(total, len(values)), median=D(mid.numerator) / mid.denominator,
                wins=sum(x > 1 for x in values), ties=values.count(1),
                favored="candidate" if total > 1 else "control" if total < 1 else "tie")


def sums(row):
    # The least significant set bit adds one query to a previously summed subset.
    lookup = [0] * (ALL + 1)
    for mask in range(1, ALL + 1):
        bit = mask & -mask
        lookup[mask] = row["clocks"][CASES[bit.bit_length() - 1]] + lookup[mask ^ bit]
    return lookup


def removed(mask):
    return tuple(q for i, q in enumerate(CASES) if not mask & (1 << i))


def frontier(left, right):
    directions = defaultdict(Counter)
    endpoints = defaultdict(dict)
    # Lexicographic order on retained query positions resolves exact ties.
    for bits in range(ALL, 0, -1):
        mask = int(f"{bits:010b}"[::-1], 2)
        d = 10 - mask.bit_count()
        p = prod(arr[mask] for arr in left)
        q = prod(arr[mask] for arr in right)
        directions[d][(p > q) - (p < q)] += 1
        for k, sign in (("min", -1), ("max", 1)):
            a, b, _ = endpoints[d].get(k, (0, 0, 0))
            if not b or sign * (p * b - q * a) > 0:
                endpoints[d][k] = p, q, mask
    for d, counts in sorted(directions.items()):
        item = dict(remove=d, tested=sum(counts.values()), candidate_wins=counts[1],
                    control_wins=counts[-1], ties=counts[0])
        for k, (p, q, mask) in endpoints[d].items():
            item[k] = root(Fraction(p, q), 8)
            item[k + "_omitted"] = removed(mask)
        yield item


def stress(gaps):
    for q in CASES:
        yield "one", (q,)
    yield "only_143", tuple(q for q in CASES if q != 143)
    for method, weight in (("candidate_regret", lambda x: x), ("control_regret", lambda x: -x),
                           ("absolute_change", abs)):
        ranking = sorted((q for q in CASES if weight(gaps[q]) > 0), key=lambda q: -weight(gaps[q]))
        for n in range(1, min(10, len(ranking) + 1)):
            yield method, tuple(ranking[:n])


def joint_deletion(left, right):
    """Exploratory check added after replay. Drop one block and one query together."""
    outcomes = []
    for i, q in enumerate(CASES):
        mask = ALL ^ (1 << i)
        ratios = [Fraction(x[mask], y[mask]) for x, y in zip(left, right, strict=True)]
        full = prod(ratios)
        outcomes.extend((full / ratios[b], b, q) for b in B)
    result = dict(tested=len(outcomes), candidate_wins=sum(x > 1 for x, b, q in outcomes),
                  ties=sum(x == 1 for x, b, q in outcomes))
    for name, fn in (("min", min), ("max", max)):
        value, block, q = fn(outcomes, key=lambda triple: triple[0])
        result[name] = root(value, 7)
        result[name + "_block"] = block
        result[name + "_case"] = q
    return result


def comparison(rows, indexed, a, z):
    left, right = rows[a], rows[z]
    cross, gaps = [], Counter()
    for b, (l, r) in enumerate(zip(left, right, strict=True)):
        for q in CASES:
            x, y = l["clocks"][q], r["clocks"][q]
            gaps[q] += y - x
            if 2 * max(x, y) > 3 * min(x, y):
                cross.append(dict(case=q, block=b, candidate_1_5="slower" if y > x else "faster",
                                  candidate_over_control=D(y) / x))
    fr = list(frontier(indexed[a], indexed[z]))
    ratios = [Fraction(x[ALL], y[ALL]) for x, y in zip(indexed[a], indexed[z], strict=True)]
    out = stats(ratios)
    blocks = []
    for b in B:
        omit = stats(ratios[:b] + ratios[b+1:])
        blocks.append(dict(block=b, ratio=root(ratios[b], 1), omit_geomean=omit["geomean"],
                           omit_median=omit["median"], omit_favored=omit["favored"]))
    for key in ("omit_geomean", "omit_median"):
        out[key + "_min"] = min(x[key] for x in blocks)
        out[key + "_max"] = max(x[key] for x in blocks)
    for direction in ("slower", "faster"):
        out[direction] = sum(x["candidate_1_5"] == direction for x in cross)
    reverse = "control_wins" if out["favored"] == "candidate" else "candidate_wins"
    out["first_reversal"] = next((x["remove"] for x in fr if x[reverse]), None)

    omissions = []
    for method, omit in stress(gaps):
        kept = ALL - sum(1 << CASES.index(q) for q in omit)
        subset = [Fraction(x[kept], y[kept]) for x, y in zip(indexed[a], indexed[z], strict=True)]
        omissions.append(dict(method=method, omitted=omit, **stats(subset)))
    singles = {x["omitted"][0]: x["geomean"] for x in omissions if x["method"] == "one"}
    out.update(drop_one_min=min(singles.values()), drop_one_max=max(singles.values()),
               drop_143=singles[143], only_143=omissions[10]["geomean"])

    order = []
    for tag, predicate in (("ids_leads", lambda b: b % 2 == 0),
                           ("http_leads", lambda b: b % 2 == 1),
                           ("control_first", lambda b: left[b]["slot"] < right[b]["slot"]),
                           ("candidate_first", lambda b: left[b]["slot"] > right[b]["slot"])):
        pick = tuple(b for b in B if predicate(b))
        order.append(dict(group=tag, selected=pick, **stats([ratios[b] for b in pick])))
    carry = []
    total = prod(ratios)
    for tag, d in nuisance(left, right).items():
        entry = dict(factor=tag, unmatched=d, break_even=root(max(total, 1 / total), d) if d else None)
        for c in (105, 110, 125, 150):
            weight = Fraction(c, 100) ** d
            entry[f"lower_{c}"] = root(total / weight, 8)
            entry[f"upper_{c}"] = root(total * weight, 8)
        carry.append(entry)
    return dict(summary=[out], blocks=blocks, omissions=omissions, frontier=fr, order=order,
                carry=carry, crossings=cross, joint=[joint_deletion(indexed[a], indexed[z])])


def derive(source):
    panel = read(source)
    tables = defaultdict(list)
    with localcontext() as context:
        context.prec = 80
        for api, cache in STRATA:
            rows = [[panel[api, cache, arm, b] for b in B] for arm in B]
            indexed = [list(map(sums, arm)) for arm in rows]
            for arm in B:
                tables["service"].append(dict(mode=api, cache=cache, arm=arm, **inventory(rows[arm])))
            for a, z in PAIRS:
                for name, entries in comparison(rows, indexed, a, z).items():
                    tables[name].extend(dict(mode=api, cache=cache, control=a, candidate=z, **item)
                                        for item in entries)
    return tables


def display(row):
    out = {}
    for k, v in row.items():
        if k.endswith("_ns"):
            require(k in {"p50_ns", "p95_ns", "p99_ns", "max_ns"}, "unapproved duration")
            out[k[:-3] + "_ms"] = round(D(v) / 1_000_000)
        elif k == "peak_bytes":
            out["peak_MiB"] = round(D(v) / 1_048_576)
        elif isinstance(v, D):
            out[k] = format(v, ".6f")
        elif isinstance(v, tuple):
            out[k] = ",".join(map(str, v)) or "-"
        else:
            out[k] = "NA" if v is None else v
    return out


def render(rows):
    buf = io.StringIO()
    writer = csv.DictWriter(buf, list(display(rows[0])), delimiter="\t", lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow(display(row))
    return buf.getvalue().encode("ascii")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sessions", type=Path)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--check", action="store_true", help="verify each table byte for byte")
    args = parser.parse_args()
    tables = {key + ".tsv": render(rows) for key, rows in derive(args.sessions).items()}
    if not args.check:
        args.directory.mkdir()
    for filename, contents in tables.items():
        path = args.directory / filename
        if args.check:
            require(path.read_bytes() == contents, filename + " differs")
        else:
            with path.open("xb") as handle:
                handle.write(contents)
    print(f"Sat8 aggregate tables OK, {len(tables)} tables from 2,560 assignments")


if __name__ == "__main__":
    main()
