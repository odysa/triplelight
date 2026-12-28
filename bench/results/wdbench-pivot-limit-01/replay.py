"""Reproduce the aggregate cap study using Python 3.12 and the standard library."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
INPUTS = {
    "outcomes.tsv": "58baaad1ff4723c1738585543289cad967431e87c98a8b42982633c7f5c48df5",
    "checks.tsv": "c5a82fd76bd2a5baf5236b451517a34932537c7eaa829835f8f078f8c79aca91",
    "blocks.tsv": "5fe76edf0245da93ffaaf7ca47b9f8343b8fb3f471501de103363d493d443443",
    "controls.json": "f32d6ac51de26a884598eba699019d4f981e2d3e7e4294082e49fd6b17753a5f",
}
APIS = ("ids","http")
ARMS = ("N","G","H","C")
BLOCKS = range(1, 5)
OUTCOMES = ("gate_assigned trace_assigned screen_match screen_unverified screen_memory screen_output "
            "repeat_match repeat_memory").split()
CHECKS = ("screen_both repeat_both target_gc_gt3 target_cn_gt1 target_ch_gt1 "
          "other_c_slower other_c_faster g_work_100k_floor c_work_100k_floor "
          "target_over_80_blocks full_robust_blocks").split()
CLOCKS = "target_gc target_cn target_ch other_gc all_sum_gc".split()


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def encode(data):
    return (json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()


def read():
    files = {}
    for name,pin in INPUTS.items():
        p = HERE / name
        need(p.is_file() and not p.is_symlink() and p.stat().st_size < 8192, "input file")
        files[name] = p.read_bytes()
        need(sha256(files[name]).hexdigest() == pin, "input digest")
    return files


def parse(data, fields, measures, sequence):
    need(data.endswith(b"\n"), "table termination")
    hdr, *rows = data[:-1].decode("ascii").split("\n")
    need(hdr.split("\t") == fields + measures and len(rows) == len(sequence), "table schema")
    result = {}
    for row, key in zip(rows, sequence, strict=True):
        parts = row.split("\t")
        values = parts[len(fields):]
        need(tuple(parts[:len(fields)]) == key and len(values) == len(measures), "schedule")
        need(all(re.fullmatch("0|[1-9][0-9]{0,8}", x) for x in values), "unsigned count")
        result[key] = dict(zip(measures, map(int, values), strict=True))
    return result


def controls(data):
    profile = json.loads(data)
    need(encode(profile) == data, "canonical controls")
    off = dict(TL_CRJ="meeting", TL_CRJ_ANCHOR="frontier", TL_CRJ_BRIDGE="bits",
               TL_CRJ_CLOSED="components", TL_CRJ_DISJOINT="star-loop-guards",
               TL_CRJ_SELECT="bound", TL_CRJ_SUPPORT="bits", TL_FACTOR_PATH="both",
               TL_PATH_REDUCE="all", TL_PHYSICAL="product=anchors,sip=auto")
    want = {"N":{}, "H":off}
    for arm, preset in (("C","paid-pivots-short"), ("G","paid-pivots")):
        want[arm] = dict(off, TL_MEMORY_CHAIN=preset, TL_PHYSICAL=f"chain={preset},"+off["TL_PHYSICAL"])
    need(want == profile, "treatment drift")


def clock_summary(blocks):
    """Median of the four published values for each aggregate, with exact decimal display."""
    result = {}
    for name in CLOCKS:
        values = [row[name] for row in blocks]
        need(len(values) == 4 and all(v>0 for v in values), "positive block ratios")
        _, lo, hi, _ = sorted(values)
        integer, decimal = divmod(5 * (lo + hi), 100000)
        result[name] = f"{integer}.{decimal:05d}"
    return result


def workload(outcomes, checks):
    assignments = dict(gate=0, diagnostic=0, screen=0, repeat=0)
    counts = {}
    for arm, row in outcomes.items():
        need(all(v == 0 or v >= 3 for v in row.values()), "small cell")
        need(row["screen_match"] <= 33 and row["screen_unverified"] <= 50, "reference scope")
        answered = row["screen_match"] + row["screen_unverified"]
        failed = row["screen_memory"] + row["screen_output"]
        repeated = row["repeat_match"] + row["repeat_memory"]
        n = (row["gate_assigned"],row["trace_assigned"],answered+failed,repeated)
        need(n == (30,83,83,132), "roster size")
        for k,v in zip(assignments, n, strict=True):
            assignments[k] += v
        counts[arm] = dict(screen_complete=answered, screen_incomplete=failed,
                           screen_verified=row["screen_match"], repeat_verified=row["repeat_match"],
                           repeat_incomplete=row["repeat_memory"])
    for stage, limit in (("screen",33), ("repeat",132)):
        need(checks[stage+"_both"] == counts["G"][stage+"_verified"] ==
             counts["C"][stage+"_verified"] == limit, "paired retention")
    need(checks["other_c_slower"] + checks["other_c_faster"] == 30, "remaining census")
    need(all(checks[s] == 3 for s in ("target_gc_gt3","target_cn_gt1","target_ch_gt1")),
         "target certificate")
    need(checks["target_over_80_blocks"] == checks["full_robust_blocks"] == len(BLOCKS),
         "sensitivity certificate")
    low, high = checks["g_work_100k_floor"], checks["c_work_100k_floor"] + 1
    need(low >= high > 1, "work intervals")
    # G >= low*100000 and 0 < C < high*100000. The lower bound is strict.
    return dict(assignments=assignments, coverage=counts, retained=dict(screen=33,repeat=132),
                diagnostic_work_ratio_strictly_above=low//high,
                target_checks=dict(median_gc_above_three=checks["target_gc_gt3"],
                                   median_cn_above_one=checks["target_cn_gt1"],
                                   median_ch_above_one=checks["target_ch_gt1"]),
                blocks_with_target_share_above_80_percent=checks["target_over_80_blocks"],
                blocks_favoring_c_after_any_one_omission=checks["full_robust_blocks"],
                remaining=dict(c_slower=checks["other_c_slower"], c_faster=checks["other_c_faster"]))


def compute(files):
    need(files.keys() == INPUTS.keys(), "input roster")
    controls(files["controls.json"])
    counts = parse(files["outcomes.tsv"], ["api","arm"], OUTCOMES,
                   [(api,arm) for api in APIS for arm in ARMS])
    checks = parse(files["checks.tsv"], ["api"], CHECKS, [(api,) for api in APIS])
    blocks = parse(files["blocks.tsv"], ["api","block"], CLOCKS,
                   [(api,str(block)) for api in APIS for block in BLOCKS])
    responses = {}
    for api in APIS:
        evidence = checks[(api,)]
        need(all(v >= 3 for v in evidence.values()), "small evidence cell")
        summary = workload({arm:counts[api,arm] for arm in ARMS}, evidence)
        summary["median_of_rounded_block_aggregates"] = clock_summary([blocks[api,str(b)] for b in BLOCKS])
        responses[api] = summary
    n = sum(sum(r["assignments"].values()) for r in responses.values())
    need(n == 2624, "total census")
    for k in ("g_work_100k_floor", "c_work_100k_floor"):
        need(checks[("ids",)][k] == checks[("http",)][k], "diagnostic disagreement")
    return dict(assignments=n, interfaces=responses,
                target_medians_above_three=sum(r["target_checks"]["median_gc_above_three"]
                                               for r in responses.values()))


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--emit", action="store_true", help="write recomputed JSON without reading the summary")
    args = cli.parse_args()
    result = compute(read())
    if args.emit:
        sys.stdout.buffer.write(encode(result))
        return
    need(encode(result) == (HERE/"summary.json").read_bytes(), "summary disagreement")
    print("Reconciled", result["assignments"], "assignments.")
    for api,value in result["interfaces"].items():
        print(api, "G/C joint matches", value["retained"], "remaining directions", value["remaining"])
        print(api, "block medians", value["median_of_rounded_block_aggregates"])


if __name__ == "__main__":
    main()
