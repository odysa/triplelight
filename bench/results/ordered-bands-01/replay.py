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
from evidence import APIS, ARMS, BLOCKS, CASES, PASSES, PRIMARY, SECONDARY
from evidence import MEASUREMENTS, SOURCE, check, load, markers, route_summary, table, treatment


PAIRS = ("BT", "DB", "BZ", "DT", "DZ", "ZT", "ST", "BS", "DS", "ZS")
GROUPS = {
    "primary": dict(legal=PRIMARY[::2], declined=PRIMARY[1::2], overall=PRIMARY,
                    nonuniform=PRIMARY[:4], nonuniform_legal=PRIMARY[:4:2],
                    nonuniform_declined=PRIMARY[1:4:2]),
    "secondary": dict(legal=SECONDARY[::2], declined=SECONDARY[1::2], overall=SECONDARY),
}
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
    for (api, sweep), (cohort, sets) in product(CELLS, GROUPS.items()):
        for (subset, keys), arm in product(sets.items(), ARMS):
            if single and subset not in ("legal", "declined"):
                continue
            for group in ((k,) for k in keys) if single else (keys,):
                row = dict(api=api, sweep=sweep, cohort=cohort, subset=subset, arm=arm)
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


def match(a, api, sweep, cohort, subset, pair, keys):
    x, y = pair
    for b in BLOCKS:
        left, right = (a.sessions[api, b, arm] for arm in pair)
        pos_x, pos_y = int(left["position"]), int(right["position"])
        x_ns, y_ns = (clocks(a, api, sweep, b, arm, keys) for arm in pair)
        row = dict(api=api, sweep=sweep, cohort=cohort, subset=subset,
                   pair=pair, block=b, lead=left["lead"],
                   candidate_position=pos_x, control_position=pos_y, earlier=int(pos_x < pos_y),
                   candidate_ns=x_ns, control_ns=y_ns, ratio=mean([Fraction(x_ns, y_ns)]),
                   loss=int(x_ns > y_ns))
        if len(keys) == 1:
            k = keys[0]
            # Route predictions depend only on enrolled case classes.
            row.update(key=k, profile=a.refs[k]["profile"], nonuniform=int(k in PRIMARY[:4]),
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


def interactions(api, sweep, cohort, pair, ratios):
    prefix = "nonuniform_" if cohort == "primary" else ""
    cases = GROUPS[cohort][prefix + "declined"]
    profiles = [("matched", prefix + "legal", prefix + "declined")]
    for key in cases:
        name = key.removesuffix("late")
        profiles.append((name, name + "ok", key))
    for profile, legal, late in profiles:
        x, y = ratios[legal], ratios[late]
        relative = [u / v for u, v in zip(x, y, strict=True)]
        row = dict(api=api, sweep=sweep, pair=pair, cohort=cohort, profile=profile,
                   gm_legal=mean(x), gm_late=mean(y),
                   gm=mean(relative), faster=sum(t < 1 for t in relative),
                   slower=sum(t > 1 for t in relative))
        row.update((f"block{i}", mean([v])) for i, v in enumerate(relative))
        yield row


def control_check(api, sweep, cohort, values):
    """Evaluate both independent weighted references on each matched block."""
    for name, sham in values["ST"].items():
        key = name if name in CASES else ""
        spread = mean(max(q, 1 / q) for q in sham)
        for arm in "BDZ":
            first, second = values[arm + "T"][name], values[arm + "S"][name]
            wins, losses = 0, 0
            for t, s, control in zip(first, second, sham, strict=True):
                check(t == s * control, "weighted controls inconsistent")
                wins += int(t < 1 and s < 1)
                losses += int(t > 1 and s > 1)
            yield dict(api=api, sweep=sweep, cohort=cohort, arm=arm,
                       subset="individual" if key else name, key=key, gm_over_t=mean(first),
                       gm_over_s=mean(second), gm_s_over_t=mean(sham), gm_weighted_spread=spread,
                       faster_than_both=wins, slower_than_both=losses,
                       between_or_tied=len(sham) - wins - losses)


def compact(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False)


def assignments():
    """Only a schedule index identifies a slot, restarting at zero for the timed phase."""
    for slot, session in enumerate(table("sessions")):
        base = 0 if session["phase"] == "diagnostic" else 10
        info = {k: session[k] for k in ("api", "arm", "block", "lead", "position")}
        yield info | {"tag": f"slot-{slot - base:03d}"}, session


def expand_calls(a, results):
    """Restore both call tables, including every model field even when its arm was inactive."""
    stream = iter(table("calls"))
    for job, session in assignments():
        phase = session["phase"]
        for ordinal in range(24):
            record = next(stream)
            k = record["key"]
            ref, stats = a.refs[k], a.geometry[k]
            action = treatment(job["arm"], ref["category"])
            row = dict(**job, sweep=record["sweep"], ordinal=ordinal, key=k, profile=ref["profile"],
                       category=ref["category"], expected_action=action, case_position=record["position"],
                       cohort=ref["cohort"], nonuniform=int(k in PRIMARY[:4]),
                       model_matches=stats["matches"], model_weighted=stats["weighted"],
                       model_pushes=stats["pushes"], model_saved=int(stats["rows"]) - int(stats["pushes"]))
            for field in ("direct", "queued", "peak_live", "runs", "mixed", "bins"):
                row["model_band_" + field] = ref["model"][field]
            row.update(rows=ref["rows"], body_bytes=ref["body_bytes"], ns=record["ns"],
                       drop_ns=record["drop_ns"], markers="[]")
            if phase == "diagnostic":
                m = a.observed[job["api"], int(record["sweep"]), job["arm"], k]
                trace = markers(m)
                row.update(markers=compact(trace), observed_action=m["route"])
                fields = dict(item.split("=") for item in trace[-1].split()[2:])
                for field in ("runs", "mixed", "weighted", "pushes", "bins"):
                    row["trace_" + field] = fields.get(field)
            results[phase].append(row)
    check(next(stream, None) is None, "surplus calls")


def comparisons(a):
    results = dict(actions=[], blocks=[], keys=[], ratios=[], interaction=[], calibration=[])
    for (api, sweep), (cohort, groups) in product(CELLS, GROUPS.items()):
        values = {}
        for pair in PAIRS:
            ratios = values[pair] = {}
            for subset, group in groups.items():
                choices = [group]
                if subset in ("legal", "declined"):
                    choices.extend((key,) for key in group)
                for keys in choices:
                    rows = list(match(a, api, sweep, cohort, subset, pair, keys))
                    observations = [Fraction(r["candidate_ns"], r["control_ns"]) for r in rows]
                    stats = dict(api=api, sweep=sweep, cohort=cohort, subset=subset, pair=pair)
                    stats.update(compare(rows, observations))
                    if len(keys) == 1:
                        ratios[keys[0]] = observations
                        stats.update(key=keys[0], profile=a.refs[keys[0]]["profile"])
                        results["actions"].extend(rows)
                        results["keys"].append(stats)
                    else:
                        ratios[subset] = observations
                        results["blocks"].extend(rows)
                        results["ratios"].append(stats)
            results["interaction"].extend(interactions(api, sweep, cohort, pair, ratios))
        results["calibration"].extend(control_check(api, sweep, cohort, values))
    results["losses"] = [r for r in results["actions"] if r["loss"]]
    results["block_losses"] = [r for r in results["blocks"] if r["loss"]]
    results.update(routes=route_summary(a), latency=latencies(a, False),
                   key_latency=latencies(a, True), worker_ratios=process_effects(a))
    results.update(diagnostic=[], timed=[])
    expand_calls(a, results)
    return results


def serialized(rows):
    stream = StringIO(newline="")
    writer = csv.DictWriter(stream, list(rows[0]), delimiter="\t", lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode("ascii")


def verify_table(ref, rows):
    check(len(rows) == int(ref["rows"]), "row count", ref["table"])
    check(sha256(serialized(rows)).hexdigest() == ref["sha256"], "archived table drift", ref["table"])


def verify_results(results):
    references = table("references")
    check(len(references) == len(results) and {r["table"] for r in references} == set(results),
          "result set")
    index = json.loads((MEASUREMENTS / "index.json").read_bytes())
    for ref in references:
        check(index[ref["table"] + ".tsv"] == ref["sha256"], "report commitment", ref["table"])
        verify_table(ref, results[ref["table"]])


def summary(archive, results):
    def pick(cohort, scope, *pairs):
        return [{k: v for k, v in r.items() if not k.startswith("mirror")}
                for r in results["ratios"] if r["cohort"] == cohort
                and r["subset"] == scope and r["pair"] in pairs]

    common = "primary", "nonuniform_declined"
    scatter = "primary", "nonuniform"
    diag = results["diagnostic"]
    timed = results["timed"]
    return dict(
        primary=pick(*common, "BT") + pick(*scatter, "DB"),
        matched=pick(*common, "BZ", "ST") + pick(*scatter, "DT", "ST"),
        secondary=pick("secondary", "overall", "BT", "DB", "DT", "BZ", "ST"),
        all_contrast_losses=len(results["losses"]), slower_block_totals=len(results["block_losses"]),
        workers=len(archive.sessions), responses=len(timed), rows=sum(int(q["rows"]) for q in timed),
        body_bytes=sum(int(q["body_bytes"]) for q in timed),
        sham_packed_counter_differences=archive.admission["sham_marker_differences"],
        diagnostic_responses=len(diag),
        diagnostic_scatter=sum(q["trace_bins"] not in (None, "0") for q in diag),
        diagnostic_comparison_order_D=sum(q["trace_bins"] == "0" for q in diag),
        diagnostic_capacity_D=sum(q["observed_action"] == "binned-packed" for q in diag),
        pins=archive.admission["pins"])


def additions(archive, results):
    """Check summary files and the two original process tables after privacy redactions."""
    index = json.loads((MEASUREMENTS / "index.json").read_bytes())
    files = {"summary.json": (compact(summary(archive, results)) + "\n").encode(),
             "errors.json": b"[]\n"}
    for name, raw in files.items():
        check(sha256(raw).hexdigest() == index[name], "summary mismatch", name)
    fields = "exit peak_bytes sys_s user_s wall_ns calls query_ns drop_ns serial_qps worker_qps".split()
    hashes = {"diagnostic": "c7eb877113bd661def6eb48c6317f03eb495934b8bee753d31be69cafb84cadd",
              "timed": "416b7e5b4b2b502a1a26ee15fb86fdee9c2dae9d7b061b100ac4c43fb2118c96"}
    for phase, expected in hashes.items():
        rows = [job | {k: session[k] for k in fields}
                for job, session in assignments() if session["phase"] == phase]
        raw = serialized(rows)
        check(sha256(raw).hexdigest() == expected, "process table drift", phase)
        files[phase + "_processes.tsv"] = raw
    return files


def run(source):
    archive = load(source)
    results = comparisons(archive)
    verify_results(results)
    additions(archive, results)
    check(len(results["losses"]) == archive.admission["action_losses"]
          and len(results["block_losses"]) == archive.admission["block_losses"], "loss census")
    return archive, results


def export(out, source, archive, results):
    extra = additions(archive, results)
    for folder in (MEASUREMENTS, source):
        check(not out.resolve().is_relative_to(folder.resolve()), "choose a separate export directory")
    out.mkdir(mode=0o700)
    for name, records in results.items():
        with (out / (name + ".tsv")).open("xb") as handle:
            handle.write(serialized(records))
    for name, raw in extra.items():
        with (out / name).open("xb") as handle:
            handle.write(raw)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--source", type=Path, default=SOURCE,
                        help="Directory containing the sealed study data.")
    parser.add_argument("--out", type=Path, help="Write all checked tables and the summary to a new directory.")
    args = parser.parse_args()
    archive, results = run(args.source)
    if args.out:
        export(args.out, args.source, archive, results)
    print("cohort", "set", "api", "pass", *["/".join(k) for k in PAIRS], sep="\t")
    for cohort, subset in (("primary", "nonuniform_declined"), ("primary", "nonuniform"),
                           ("primary", "overall"), ("secondary", "overall")):
        for api, sweep in CELLS:
            row = {r["pair"]: r["gm"] for r in results["ratios"]
                   if (r["api"], r["sweep"], r["cohort"], r["subset"]) == (api, sweep, cohort, subset)}
            print(cohort, subset, api, sweep, *(f"{row[k]:.6f}" for k in PAIRS), sep="\t")
    print(json.dumps(dict(diagnostic_calls=len(archive.observed), timed_calls=len(archive.calls),
                          slower_actions=len(results["losses"]), slower_blocks=len(results["block_losses"]),
                          archived_tables=len(results)), sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("Replay rejected", type(exc).__name__, str(exc)[:200], file=sys.stderr)
        raise SystemExit(1)
