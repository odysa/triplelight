"""Reconstruct and verify all timing, regression and route tables from the release."""

import argparse
import csv
from fractions import Fraction
from hashlib import sha256
from io import StringIO
from itertools import product
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from evidence import APIS, ARMS, BLOCKS, CASES, PASSES, check, load, route_summary, table, treatment


PAIRS = ("XV", "XF", "XS", "SV", "VF", "SF")
TRIOS = {"legal": CASES[::2], "late": CASES[1::2], "overall": CASES}
CELLS = tuple(product(APIS, PASSES))


def mean(values):
    """Six-place geometric mean, certified by exact comparisons at rounding boundaries."""
    values = tuple(values)
    check(values and all(isinstance(v, Fraction) and v > 0 for v in values), "positive rationals")
    scale = 10**6
    if len(values) == 1:
        return round(values[0] * scale) / scale
    n = len(values)
    guess = round(scale * math.exp(math.fsum(map(math.log, values)) / n))
    ratio = math.prod(values)
    exact = ratio.numerator * (2 * scale) ** n

    def relative_to(midpoint):
        return exact - ratio.denominator * midpoint ** n

    # At a tie an even central integer owns both boundary points.
    while True:
        lo = relative_to(2 * guess - 1) if guess else 1
        hi = relative_to(2 * guess + 1)
        if lo < 0 or (lo == 0 and guess % 2):
            guess -= 1
        elif hi > 0 or (hi == 0 and guess % 2):
            guess += 1
        else:
            return guess / scale


def distribution(times):
    ordered = sorted(times)
    count, total = len(ordered), sum(ordered)
    def percentile(p):
        return ordered[math.ceil(p * count / 100) - 1]
    return dict(n=count, total_ns=total, p50_ns=percentile(50), p95_ns=percentile(95),
                p99_ns=percentile(99), max_ns=ordered[-1], serial_qps=round(count * 1e9 / total, 3))


def clocks(a, api, sweep, block, arm, keys):
    return sum(int(a.calls[api, sweep, block, arm, key]["ns"]) for key in keys)


def latencies(a, single):
    rows = []
    for (api, sweep), (subset, keys), arm in product(CELLS, TRIOS.items(), ARMS):
        if single and subset == "overall":
            continue
        for group in ((k,) for k in keys) if single else (keys,):
            row = dict(api=api, sweep=sweep, subset=subset, arm=arm)
            if single:
                row["key"] = group[0]
            times = (clocks(a, api, sweep, b, arm, (k,)) for k, b in product(group, BLOCKS))
            rows.append(row | distribution(times))
    return rows


def process_effects(a):
    results = []
    for api, pair in product(APIS, PAIRS):
        x, y = pair
        row = dict(api=api, pair=pair)
        for field in ("peak_bytes", "wall_ns", "query_ns"):
            by_block = [Fraction(int(a.sessions[api, b, x][field]), int(a.sessions[api, b, y][field]))
                        for b in BLOCKS]
            row["gm_" + field] = mean(by_block)
            row["higher_" + field] = sum(v > 1 for v in by_block)
        results.append(row)
    return results


def match(a, api, sweep, subset, pair, keys):
    x, y = pair
    for b in BLOCKS:
        left, right = (a.sessions[api, b, arm] for arm in pair)
        pos_x, pos_y = int(left["position"]), int(right["position"])
        x_ns, y_ns = (clocks(a, api, sweep, b, arm, keys) for arm in pair)
        row = dict(api=api, sweep=sweep, subset=subset, pair=pair, block=b, lead=left["lead"],
                   candidate_position=pos_x, control_position=pos_y, earlier=int(pos_x < pos_y),
                   candidate_ns=x_ns, control_ns=y_ns, ratio=mean([Fraction(x_ns, y_ns)]),
                   loss=int(x_ns > y_ns))
        if len(keys) == 1:
            k = keys[0]
            # Route predictions depend only on enrolled case classes.
            row.update(key=k, profile=a.refs[k]["profile"],
                       case_position=int(a.calls[api, sweep, b, x, k]["position"]),
                       expected_candidate=treatment(x, a.refs[k]["category"]),
                       expected_control=treatment(y, a.refs[k]["category"]))
        yield row


def compare(rows, values):
    def split(field, group):
        return mean(v for r, v in zip(rows, values, strict=True) if r[field] == group)
    even = values[::2]
    odd = values[1::2]
    mirrors = [left * right for left, right in zip(even, odd, strict=True)]
    result = dict(paired_blocks=len(values), gm=mean(values), faster=sum(v < 1 for v in values),
                  slower=sum(v > 1 for v in values), ties=values.count(1), gm_earlier=split("earlier", 1),
                  gm_later=split("earlier", 0), gm_ids_first=split("lead", "ids"),
                  gm_http_first=split("lead", "http"), gm_forward=mean(even), gm_reverse=mean(odd),
                  mirror_faster=sum(v < 1 for v in mirrors), mirror_slower=sum(v > 1 for v in mirrors))
    for i, pair in enumerate(zip(even, odd, strict=True)):
        result["mirror" + str(i)] = mean(pair)
    return result


def interactions(api, sweep, pair, ratios):
    for legal, late in [("legal", "late"), *zip(CASES[::2], CASES[1::2], strict=True)]:
        profile = "overall" if legal == "legal" else legal.removesuffix("ok")
        x, y = ratios[legal], ratios[late]
        relative = [u / v for u, v in zip(x, y, strict=True)]
        row = dict(api=api, sweep=sweep, pair=pair, profile=profile, gm_legal=mean(x), gm_late=mean(y),
                   gm=mean(relative), faster=sum(t < 1 for t in relative),
                   slower=sum(t > 1 for t in relative))
        row.update((f"block{i}", mean([v])) for i, v in enumerate(relative))
        yield row


def comparisons(a):
    results = dict(actions=[], blocks=[], keys=[], ratios=[], interaction=[])
    for (api, sweep), pair in product(CELLS, PAIRS):
        ratios = {}
        for subset, group in TRIOS.items():
            choices = [group]
            if subset != "overall":
                choices.extend((key,) for key in group)
            for keys in choices:
                rows = list(match(a, api, sweep, subset, pair, keys))
                values = [Fraction(r["candidate_ns"], r["control_ns"]) for r in rows]
                stats = dict(api=api, sweep=sweep, subset=subset, pair=pair) | compare(rows, values)
                if len(keys) == 1:
                    ratios[keys[0]] = values
                    stats.update(key=keys[0], profile=a.refs[keys[0]]["profile"])
                    results["actions"].extend(rows)
                    results["keys"].append(stats)
                else:
                    ratios[subset] = values
                    results["blocks"].extend(rows)
                    results["ratios"].append(stats)
        results["interaction"].extend(interactions(api, sweep, pair, ratios))
    results["losses"] = [r for r in results["actions"] if r["loss"]]
    results["block_losses"] = [r for r in results["blocks"] if r["loss"]]
    results.update(routes=route_summary(a), latency=latencies(a, False),
                   key_latency=latencies(a, True), worker_ratios=process_effects(a))
    return results


def serialized(rows):
    stream = StringIO(newline="")
    writer = csv.DictWriter(stream, list(rows[0]), delimiter="\t", lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode("ascii")


def verify_results(results):
    references = table("references")
    check(len(references) == len(results) and {r["table"] for r in references} == set(results),
          "result set")
    for ref in references:
        name = ref["table"]
        rows = results[name]
        check(len(rows) == int(ref["rows"]), "row count", name)
        check(sha256(serialized(rows)).hexdigest() == ref["sha256"], "archived table drift", name)


def run(source):
    archive = load(source)
    results = comparisons(archive)
    verify_results(results)
    check(len(results["losses"]) == archive.admission["action_losses"]
          and len(results["block_losses"]) == archive.admission["block_losses"], "loss census")
    return archive, results


def export(out, source, results):
    for folder in (ROOT / "measurements", source):
        check(not out.resolve().is_relative_to(folder.resolve()), "choose a separate export directory")
    out.mkdir(mode=0o700)
    for name, records in results.items():
        with (out / (name + ".tsv")).open("xb") as handle:
            handle.write(serialized(records))


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--source", type=Path, default=ROOT / "source",
                        help="Directory containing the sealed study data.")
    parser.add_argument("--out", type=Path, help="Expand the eleven checked tables to a new directory.")
    args = parser.parse_args()
    archive, results = run(args.source)
    if args.out:
        export(args.out, args.source, results)
    print("api\tpass\tcase_group\tX/V\tX/F\tX/S\tS/V")
    for subset, (api, sweep) in product(TRIOS, CELLS):
        row = {r["pair"]: r["gm"] for r in results["ratios"]
               if (r["api"], r["sweep"], r["subset"]) == (api, sweep, subset)}
        print(api, sweep, subset, *(f"{row[k]:.6f}" for k in PAIRS[:4]), sep="\t")
    print(json.dumps(dict(diagnostic_calls=len(archive.observed), timed_calls=len(archive.calls),
                          slower_actions=len(results["losses"]), slower_blocks=len(results["block_losses"]),
                          archived_tables=len(results)), sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("Replay rejected", type(exc).__name__, str(exc)[:200], file=sys.stderr)
        raise SystemExit(1)
