"""Audit one fixed aggregate release. The private inputs cannot be reconstructed from it."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent


def need(ok, what):
    if not ok:
        raise ValueError(what)


def keys(row, names):
    need(type(row) is dict and set(row) == set(names.split()), "unexpected fields")


def vector(row, length):
    need(type(row) is list and len(row) == length and all(type(i) is int for i in row), "vector shape")


def load(raw):
    def unique(items):
        value = dict(items)
        need(len(value) == len(items), "duplicate field")
        return value
    return json.loads(raw, object_pairs_hook=unique)


def numbers(row):
    if type(row) is dict:
        for v in row.values():
            numbers(v)
    elif type(row) is list:
        for v in row:
            numbers(v)
    else:
        need(type(row) is int and 0 <= row < 2**63, "expected nonnegative integer aggregate")


def controls(d):
    c, s = d["controls"], d["synthetic"]
    keys(c, "local format_control final")
    need(c["local"] == [[1], [0,0,101], [0,0,0,0,1], [0]*6]
         and c["format_control"] == 1 and c["final"] == [0]*3, "development gate history")
    keys(s, "graphs events successful refused by_mask projections projection_checks "
            "checked_variants checked_rows capture_rc timeout_s")
    need(s["capture_rc"] == 0 and s["timeout_s"] == 90, "capture status")
    need(s["refused"] == [2,2,4,4,1], "negative control coverage")
    need(len(s["by_mask"]) == 7, "synthetic masks")
    for i, row in enumerate(s["by_mask"]):
        vector(row, 5)
        b, builds, n, repeated, point = row
        need(b == i and 0 < builds <= n and max(repeated,point) <= n, "synthetic population")
    _, variants, checks, _, _ = map(sum, zip(*s["by_mask"]))
    need(s["checked_variants"] == variants == 55 and s["checked_rows"] == checks == 9937,
         "synthetic gate coverage")
    need(s["graphs"] == 14 and s["successful"] == [s["graphs"]]*2 + [variants]*2
         and s["events"] == sum(s["successful"]) + sum(s["refused"]), "command accounting")
    for index, key in ((1,"projections"),(2,"projection_checks")):
        need(s[key] == sum((r[0]+1)*r[index] for r in s["by_mask"]), "fold accounting")


def acquisition(d):
    a = d["acquisition"]
    keys(a, "attempt_rc measured_children io_stat_available limits store_files page_bytes "
            "pages_initial snapshots build query")
    need(a["attempt_rc"] == [1,0] and a["measured_children"] == [0,2] and a["io_stat_available"] == 0,
         "missing prelaunch failure")
    need(a["limits"] == [12*2**30,0,8,1,64,3300,50], "resource constraints")
    need((a["store_files"],a["page_bytes"],a["pages_initial"]) == (6,4096,1), "initial inventory")
    cap = a["limits"][0]
    snaps = a["snapshots"]
    need(len(snaps) == 4, "cgroup checkpoint count")
    for g in snaps:
        keys(g, "peak swap events cpu_us throttled_us")
        vector(g["events"], 6)
        need(g["events"][:2] + g["events"][3:] == [0]*5 and g["swap"] == g["throttled_us"] == 0,
             "pressure or termination event outside reported category")
        need(0 < g["peak"] <= cap, "cumulative peak")
    need(snaps[0]["peak"] < cap and snaps[0]["events"][2] == 0 and snaps[1]["peak"] == cap,
         "observed cap contact")
    for x,y in zip(snaps, snaps[1:]):
        need(x["peak"] <= y["peak"] and x["events"][2] <= y["events"][2]
             and x["cpu_us"] <= y["cpu_us"], "cumulative counter order")
    need(snaps[2]["events"] == snaps[3]["events"], "postquery memory events")
    for i, name in enumerate(("build","query")):
        r = a[name]
        keys(r, "rc wall_ns trace_ns rss_kib user_us system_us blocks samples max_gap_ns "
                "current_min current_max near_max at_max sampled_directory_max "
                "receipt_bytes preexisting_bytes log_bytes")
        vector(r["trace_ns"], (5,3)[i])
        vector(r["blocks"], 2)
        clock = [0,*r["trace_ns"],r["wall_ns"]]
        need(r["rc"] == 0 and all(u < v for u,v in zip(clock,clock[1:])), "phase order")
        need(r["rss_kib"] > 0 and 0 < r["system_us"] + r["user_us"]
             <= snaps[i+1]["cpu_us"] - snaps[i]["cpu_us"], "child accounting")
        need(0 < r["current_min"] <= r["current_max"] <= snaps[i+1]["peak"]
             and 0 <= r["at_max"] <= r["near_max"] <= r["samples"]
             and bool(r["at_max"]) == (r["current_max"] == cap)
             and bool(r["near_max"]) == (100*r["current_max"] >= 99*cap), "memory samples")
        need(r["samples"] > 0 and r["max_gap_ns"] <= r["wall_ns"]
             <= (r["samples"]+1)*r["max_gap_ns"], "sampling duration")
        new_file = d["graph"]["file_bytes"] if i == 0 else 0
        need(r["receipt_bytes"] == r["preexisting_bytes"] + r["log_bytes"] + new_file
             and r["preexisting_bytes"] <= r["sampled_directory_max"] <= r["receipt_bytes"],
             "observed directory size")
    need(a["build"]["receipt_bytes"] < a["query"]["preexisting_bytes"]
         and a["build"]["wall_ns"] + a["query"]["wall_ns"] < a["limits"][5]*10**9, "stage order")


def scope(d):
    s, g = d["screen"], d["graph"]
    keys(g, "bits cap cell_count examined_predicates file_bytes matrix_bytes other peak_touched_features "
            "pivots retained scanned_osp scanned_spo triples")
    need(g["scanned_spo"] == g["scanned_osp"] == g["triples"] == 1253567798
         and 0 < g["pivots"] <= 2*g["triples"], "graph scan scope")
    need(g["bits"] == 6 and g["cell_count"] == 3 << g["bits"] and g["cap"] == 16384
         and g["retained"] == g["examined_predicates"] == 8604 and g["other"] == 0
         and 0 < g["peak_touched_features"] <= 2*(g["retained"]+1), "predicate retention")
    keys(s, "families totals directions repeated_occurrences repeated_pairs predicates "
            "pairs cap reference_sources over checks")
    need(len(s["families"]) == 5 and s["cap"] == 100000, "workload scope")
    for row in s["families"]:
        vector(row, 4)
        n, eligible, hits, whole = row
        need(whole <= eligible <= min(n,hits), "family coverage")
    need(s["totals"] == list(map(sum,zip(*s["families"]))) == [2658,356,769,32], "request accounting")
    vector(s["directions"],3)
    vector(s["reference_sources"],6)
    _, _, hits, whole = s["totals"]
    need(sum(s["directions"]) == hits and s["predicates"] <= 2*s["pairs"]
         and s["pairs"] == 308 <= hits and s["repeated_pairs"] <= s["repeated_occurrences"]
         <= hits-s["directions"][1], "directional pairs")
    src = s["reference_sources"]
    need([sum(src[:5]),src[-1]] == s["checks"] == [26,6] and sum(src) == whole
         and src[-1] <= s["over"] <= whole, "whole references")


def sizes(retained, bits, records):
    cells = 3 << bits
    return 48*cells*2*(retained+1), 89+16*retained+8*cells+24*records


def histogram(row, n):
    hist = row["hist"]
    need(type(hist) is list and len(hist) == 3, "decision rows")
    for h in hist:
        vector(h,5)
    within, above, mixed = map(sum,hist)
    point, zt, zw, pt, _ = map(sum,zip(*hist))
    need(within+above+mixed == n and hist[2][0] == hist[2][1] == sum(hist[1][1:3]) == 0,
         "impossible interval class")
    need(row["width"] >= n-point + 100000*hist[2][2], "width lower bound")
    return [within,above,point,zt+zw,point+zt+pt,row["width"]]


def refinement(x, y, count=None):
    # within, above, point, open at zero, shifted-tight, width
    diff = [y[j]-x[j] for j in (0,1,2,4)] + [x[3]-y[3]]
    drop = x[5]-y[5]
    need(min(diff) >= 0 and drop >= max(diff[0]+diff[1], *diff), "aggregate refinement")
    if count is not None:
        need((drop == 0) == (count == 0) and max(diff[0]+diff[1],*diff) <= count <= drop,
             "number of stricter intervals")


def masks(d):
    s, g, z = d["screen"], d["graph"], d["exploration"]
    n = s["pairs"]
    keys(z, "subsets comparisons edges")
    subsets = z["subsets"]
    need(len(subsets) == 2**g["bits"] and len(d["layers"]) == g["bits"]+1, "missing projection")
    edges = 0
    for mask, v in enumerate(subsets):
        vector(v, 9)
        occupied, entries, low, high, points, zeros, tight, width, changed = v
        need(3 <= occupied <= 3 << mask.bit_count() and occupied <= entries <= occupied*2*g["retained"],
             "occupancy")
        need(low+high <= n and points <= min(low+high,tight) and tight <= n
             and zeros+points <= n and changed <= n-points and width >= n-points,
             "subset coverage")
        for j in range(g["bits"]):
            if not (mask & (1<<j)):
                continue
            parent = subsets[mask ^ (1<<j)]
            edges += 1
            refinement(parent[2:8],v[2:8])
            need(all(parent[k] <= v[k] <= 2*parent[k] for k in (0,1))
                 and 0 <= parent[8]-changed <= parent[7]-width, "one-flag split")
    need(edges == z["edges"] and edges*n == z["comparisons"] and subsets[-1][-1] == 0,
         "refinement coverage")
    for v in subsets:
        refinement(v[2:8],subsets[-1][2:8],v[8])
    last = None
    for b,row in enumerate(d["layers"]):
        keys(row, "bits occupied records hist tracked width narrowed whole")
        block = histogram(row,n)
        need([row["occupied"],row["records"],*block] == subsets[(1<<b)-1][:-1], "prefix mismatch")
        need(row["bits"] == b and row["tracked"] == 305 and n-row["tracked"] <= block[2]
             and row["narrowed"] <= n, "prefix screen")
        vector(row["whole"],4)
        small, over, point, width = row["whole"]
        need(small <= s["totals"][3]-s["over"] and over <= s["over"]
             and point == 0 and width >= s["checks"][0], "whole reference consistency")
        if last is not None:
            before = histogram(last,n)
            refinement(before,block,row["narrowed"])
            x,y,_,w = last["whole"]
            need(x <= small and y <= over and w >= width, "whole nesting")
            if not row["narrowed"]:
                need(row["hist"] == last["hist"] and row["whole"] == last["whole"], "unchanged intervals")
        else:
            need(row["narrowed"] == 0, "role-only baseline")
        last = row
    need(sizes(g["retained"],g["bits"],subsets[-1][1]) == (g["matrix_bytes"],g["file_bytes"]),
         "wire or allocation arithmetic")
    keys(d["ablation"], "packed centered after_sum")
    for key,v in d["ablation"].items():
        keys(v, "hist width narrowed")
        metrics = histogram(v,n)
        refinement(metrics,subsets[-1][2:8],v["narrowed"])
        need(v["narrowed"] <= n-metrics[2], "point cannot shrink")
        if key != "after_sum":
            refinement(metrics,histogram(d["ablation"]["after_sum"],n))
    # These empirical claims are specific to this panel and this set of six flags.
    score = [sum(x[2:4]) for x in subsets]
    need(score[3]-score[1] < score[35]-score[33], "diminishing-returns witness")
    winners = [m for m,v in enumerate(subsets) if v[2:4] == subsets[-1][2:4]]
    need(winners == [m for m in range(64) if (m & 48) == 48], "threshold subset characterization")
    need([m for m,v in enumerate(subsets) if v[-1] == 0] == [55,63], "full-interval equivalence")


def check(d):
    numbers(d)
    keys(d, "acquisition controls synthetic graph screen layers exploration ablation")
    controls(d)
    scope(d)
    acquisition(d)
    masks(d)


def report(raw):
    data = load(raw)
    check(data)
    sys.path.insert(0,str(HERE))
    from report import render
    return render(data, sizes, histogram)


if __name__ == "__main__":
    text = report((HERE / "aggregates.json").read_bytes())
    need(text.encode("utf-8") == (HERE / "RESULTS.md").read_bytes(), "derived report differs")
    print("Aggregate checks and deterministic report passed.")
