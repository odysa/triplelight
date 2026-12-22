"""Frozen signed continuation controls and a post-run audit independent of the launcher."""
import argparse
import json
from pathlib import Path
from statistics import median

from credit_check import check_charge
from evidence import RESULTS, require
from moved_panel import known, policy
from signed_packet import N, check, oracle, specs
from transport_panel import CHECK, DUMP

PIN = "62423a863ad77ea7a67fdc8d74451e5c9bb33fa6"
OUT = RESULTS / "signed-a69.jsonl"
ARMS = {
    "hierarchy-scalar": None,
    "hierarchy-bulk": None,
    "hierarchy-window": None,
    "moved-scalar": None,
    "moved-bulk": None,
    "moved-ordinary": ("ordinary", "scalar", "off"),
    "moved-eager": ("eager", "scalar", "off"),
    "moved-frontier": ("frontier", "scalar", "off"),
    "moved-stream": ("frontier", "stream", "off"),
    "moved-staged": ("frontier", "staged", "off"),
    "moved-cached": ("frontier", "staged", "cached"),
    "moved-prepaid": ("frontier", "staged", "prepaid"),
    "moved-refund": ("frontier", "staged", "refund"),
}
TRACE = (
    "touched scalar_groups started probed seeded direct declined peak_bytes groups support_bytes "
    "board_subjects residuals board_bytes window_plans plan_reads windows loaded consumed retained "
    "largest denied read_floor deferred load_reads load_bound recovered refused headroom"
).split()
FIELDS = "slot order rows fold sha256 ns decoded read_bytes sorted buffered".split() + TRACE


def eligible(arm, scope):
    if arm.endswith("-bulk"):
        # The existing detached PSO prefix would fall back to scalar.
        return scope["fixed"] is None
    if arm == "hierarchy-window":
        return scope["fixed"] is not None
    direct = ARMS[arm]
    if direct and direct[1] in ("stream", "staged"):
        return True
    return scope["limit"] is not None or not scope["rows"]


def controls(arm):
    policy = ARMS[arm]
    bulk = arm.endswith(("-bulk", "-window"))
    flags = dict(SWEEP="all", ROUTE="fan", SPILL="pair", POS="compact",
                 SOURCE="transpose", FORK_SCAN="all" if bulk else "off", SWEEP_MIB="64")
    if policy:
        flags.update(zip(("CONTINUATION", "FRONTIER_SOURCE", "FRONTIER_WINDOW"), policy, strict=True))
    if arm == "hierarchy-window":
        flags["PREFIX"] = "window"
    return {f"TL_SUCCINCT_{k}": v for k,v in flags.items()}


def schedule():
    """Proof first, then two complementary orders over arms and argument order."""
    for cycle in range(3):
        for arm in (reversed(ARMS) if cycle == 2 else ARMS):
            queries = [case["spec"] for case in specs() if eligible(arm, case)]
            yield dict(cycle=cycle, arm=arm, layout=arm.split("-")[0], flags=controls(arm),
                       mode="timed" if cycle else "proof",
                       args=queries[::-1] if cycle == 2 else queries)


def meter(row, ref, arm, off):
    policy = ARMS[arm]
    if not policy or not ref["rows"]:
        require(all(row[f] == 0 for f in TRACE), row)
        return
    delay, source, window = policy
    groups, predicates = ref["groups"], ref["predicates"]
    require((row["groups"], row["touched"]) == (groups, predicates), row)
    require(0 < row["peak_bytes"] <= (64 << 20)-(64 << 10), row)
    require(row["direct"] <= row["rows"] and row["support_bytes"] <= row["read_bytes"], row)
    require(row["probed"] <= 1560*row["started"] and row["seeded"] <= row["probed"], row)
    started = dict(ordinary=0, eager=predicates, frontier=ref["repeated"])[delay]
    require(row["started"] == started, row)
    if not row["declined"]:
        scalar = dict(ordinary=groups, eager=0, frontier=predicates)[delay]
        require(row["scalar_groups"] == scalar, row)
    if source == "scalar" or ref["order"] == 2:
        require(row["board_bytes"] == 0, row)
    require(row["board_bytes"] <= row["peak_bytes"], row)
    if window == "off":
        require(all(not row[k] for k in TRACE[13:]), row)
        return
    require(row["windows"] <= row["window_plans"] and row["largest"] <= 65536, row)
    require(row["consumed"] <= row["loaded"] <= row["retained"] + row["consumed"], row)
    require(row["consumed"] <= row["retained"] <= row["rows"]-row["direct"], row)
    if ref["limit"] is None:
        require(row["consumed"] == row["loaded"], row)
    if window in ("prepaid", "refund"):
        require(not row["declined"] and row["support_bytes"] == off["support_bytes"], row)
        check_charge(window, off["read_bytes"], row)


def prove(job, result, packet, proofs):
    require(result["exit"] == 0 and not result["stderr"] and not result["timeout"], result)
    require(result["cpu_ns"] > 0 and result["wall_ns"] > 0 and result["rss"] > 0, result)
    arm = job["arm"]
    seen = {}
    for spec, fields in zip(job["args"], result["rows"], strict=True):
        row = dict(zip(FIELDS, fields, strict=True))
        ref = packet[row["slot"]]
        require(spec == ref["spec"] and row["order"] == ref["order"], row)
        require(all(isinstance(v,int) and v >= 0 for k,v in row.items() if k != "sha256"), row)
        require(row["rows"] == row["decoded"] == ref["rows"] and row["sorted"] >= row["seeded"], row)
        require((row["ns"] > 0 or not row["rows"]) and row["fold"] == ref["fold"], row)
        if job["mode"] == "proof":
            require(row["sha256"] == ref["sha256"], row)
        else:
            before = proofs[arm][row["slot"]]
            require(row["sha256"] == "" and all(row[k] == before[k] for k in (*CHECK, *TRACE)), row)
        off = proofs.get("moved-staged", {}).get(row["slot"])
        meter(row, ref, arm, off)
        seen[row["slot"]] = row
    if not job["cycle"]:
        proofs[arm] = seen
    return seen


def audit(path, data=None):
    timings = {}
    peaks = {}
    controls = known("split")
    proofs = {}
    visits = 0
    with path.open() as fp:
        records = map(json.loads, fp)
        header = next(records)
        require(header["pin"] == PIN and header["source"] == DUMP and header["edges"] == N, header)
        require(header["cache"] == "uncontrolled" and header["fields"] == FIELDS, header)
        require(all(len(bytes.fromhex(header[k])) == 32 for k in ("builder", "driver")), header)
        if data:
            require(header["cases"] == oracle(data/"l4-10m-adaptive"/"rows.bin"), "replay mismatch")
        packet = check(header["cases"])
        for layout, expected in controls.items():
            built = next(records)
            require(built["layout"] == layout and built["env"] == policy("split", layout), built)
            metadata = built["build"]
            for k in ("image", "payload", "navigation", "framing", "replicas", "sha256"):
                require(metadata[k] == expected[k], (layout, k, metadata[k], expected[k]))
        for job in schedule():
            record = next(records)
            require(record["job"] == job, record)
            result = record["result"]
            seen = prove(job, result, packet, proofs)
            visits += len(seen)
            if job["cycle"]:
                arm = job["arm"]
                peaks[arm] = max(peaks.get(arm, 0), result["rss"])
                for slot, row in seen.items():
                    timings.setdefault((arm,slot), []).append(row["ns"])
        require(next(records,None) is None, "trailing receipt")
    print(visits, "matched visits")
    for arm in ARMS:
        metrics = []
        for slot in (1,4,0,11,14,10,20,30,40):
            matches = timings.get((arm,slot), [])
            if matches:
                require(len(matches) == 2, (arm,slot))
                metrics.append((slot, round(median(matches)/1e6,4), proofs[arm][slot]["read_bytes"]))
        print(arm, peaks[arm], metrics)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--result", type=Path, default=OUT)
    parser.add_argument("--data", type=Path)
    args = parser.parse_args()
    audit(args.result, args.data)
