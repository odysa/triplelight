"""Reconstruct the mixed and broad scan denominators of the systematic projection."""

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path


REPORT = Path(__file__).resolve().parents[2]/"bench/results/unified-scale-01/report.json"
SHA = "27c17714b5aef84393a4055d4eb3f5bd913552b2553322493f852b9cda6b8f42"
ARMS = {"A": "A", "B": "B", "C": "C", "D-span": "D span", "D-fixed": "D fixed", "E": "E",
        "E-anchors-fold": "E fold", "F": "F", "F-runs-reverse": "F runs",
        "G-build-ranked": "G rank", "G-joint-span-bounded": "G joint"}


def require(ok, context):
    if not ok:
        raise ValueError(context)


def packet():
    raw = REPORT.read_bytes()
    require(sha256(raw).hexdigest() == SHA, "changed systematic projection ledger")
    return json.loads(raw)


def front(costs):
    def dominates(first, second):
        return first != second and all(a <= b for a, b in zip(first, second, strict=True))

    keep = [k for k, v in costs.items() if not any(dominates(w, v) for w in costs.values())]
    return dict(worst=costs, nondominated=sorted(keep))


def proof(rows, field, count, expected):
    observed = Counter(r[field] for r in rows)
    require(observed == expected["proofs"] and sum(observed.values()) == 22, "proof counts")
    timed = dict(ok=2*count*observed["ok"], not_started=2*count*observed["timeout"])
    require(timed == expected["timings"], "timing denominator")


def prices(report):
    src, matrix = report["store"], report["launches"]
    require(src["rows"] == 1253567798 and src["index"] == 23365420672 and
            src["dictionary"]+src["metadata"] == 3086177422 and
            src["total"] == src["index"]+src["dictionary"]+src["metadata"] == 26451598094,
            "production source")
    proof(matrix.values(), "main_proof", 697, report["operations"])
    proof(matrix.values(), "broad_proof", 58, report["scans"])
    require(report["unique"] == 693 and report["repeats"] == [430, 478, 540, 612], "tail panel")
    all_costs, full, result = {}, {}, []
    for key, label in ARMS.items():
        pair = [matrix[f"{i:02}-{key}"] for i in range(2)]
        require(pair[0]["size"] == pair[1]["size"], key)
        size = pair[0]["size"]
        require(sum(size[k] for k in ("framing", "navigation", "payload", "replicas")) ==
                size["total"], "index only")
        scans = sum(r["broad_proof"] == "ok" for r in pair)
        proc = [r["process"] for r in pair]
        wall = max(p["wall_ns"] for p in proc)
        rss = max(p["max_rss_bytes"] for p in proc)
        tmp = max(p["temporary_peak_sampled_bytes"] for p in proc)
        tail, total = "--", "--"
        if all(r["main_proof"] == "ok" for r in pair):
            clocks = []
            for kind in ("cold", "warm"):
                rows = [r[kind]["timings"] for r in pair]
                require(all(p["count"] == 697 and r[kind]["status"] == "ok"
                            for p, r in zip(rows, pair, strict=True)), key)
                clocks.append(max(p["total_ns"] for p in rows))
            tail = f"{max(r['warm']['timings']['p99_ns'] for r in pair)/1e6:.1f}"
            total = f"{clocks[1]/1e9:.3f}"
            costs = [size["total"], wall, rss, tmp, *clocks]
            all_costs[key] = costs
            if scans == 2:
                full[key] = costs
            if key == "D-fixed":
                require(all(r["warm"]["four_ns"]*100 > 99*r["warm"]["timings"]["total_ns"]
                            for r in pair), "four calls")
        else:
            require(key == "F-runs-reverse" and "warm" not in pair[1], "censored mixed launch")
        result.append([label, f"{size['total']/1e8:.3f}", f"{wall/1e9:.1f}", f"{rss/2**30:.2f}",
                       tail, total, str(scans)])
    require(front(all_costs) == report["frontier"]["all"], "all six mixed metrics")
    require(front(full) == report["complete"] and sorted(full) == ["A", "B", "C"] and
            front(full)["nondominated"] == ["A", "B"], "complete scan subset")
    return result


def table():
    return prices(packet())


if __name__ == "__main__":
    for row in table():
        print("| " + " | ".join(row) + " |")
