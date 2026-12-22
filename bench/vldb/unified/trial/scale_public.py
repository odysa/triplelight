"""Replay frozen feeds, cold construction and two disjoint operation panels."""

from collections import Counter
import json
from pathlib import Path

import scale_audit
import scale_feed
import scale_scans
from scale_capture import open_packet
from scale_policy import ARMS, SAMPLE, design, read, require

FOLDER = Path(__file__).resolve().parents[3] / "results" / "unified-scale-01"
HOT = (430, 478, 540, 612)


def builders(root, host, matrix):
    """The eight extra builds must reproduce the previously checked ranked image."""
    base = root / "builders"
    plan = read(base / "plan.json")
    prior = matrix["attempts"]["00-G-build-ranked"]["phases"][0]
    variants = design()["builders"]
    require(
        plan["jobs"] == variants + variants[::-1]
        and plan["input_cache"] == "cold"
        and plan["timeout"] == design()["phase_seconds"]
        and plan["pins"]
        == dict(binary=host["binary"], source=host["dump"], expected=prior["image"]),
        "changed builder plan",
    )
    records = []
    for index, name in enumerate(plan["jobs"]):
        child = base / str(index)
        scale_audit.cache(read(child / "cache.json"), "cold", 24 * SAMPLE, True, True)
        process = read(child / "resources.json")
        require(
            read(child / "verdict.json") == process["status"] == "ok"
            and process["exit_code"] == 0
            and read(child / "image.json") == prior["image"],
            "changed builder outcome",
        )
        header = read(child / "stdout")
        require(
            header["input_rows"] == SAMPLE
            and header["size"] == prior["sections"]
            and header["engine"] == "role-fibers",
            "builder dimensions",
        )
        records.append(dict(method=name, build_ns=header["build_ns"], process=process))
    return records


def panel(standard, broad):
    """Reconcile successful phases and every launch absent after a proof timeout."""
    slots = 58 if broad else 697
    schedule = standard["attempts"]
    require(len(schedule) == 2 * len(ARMS), "missing arms")
    charges = Counter()
    proofs = Counter()
    for key, attempt in schedule.items():
        proof, cold, warm = attempt["phases"][-3:]
        require(proof["action"] == "proof", key)
        proofs[proof["status"]] += 1
        require(proof["status"] in {"ok", "timeout"}, key)
        for phase, state in ((cold, "cold"), (warm, "warm")):
            require(phase["action"] == "time" and phase["cache"] == state, key)
            expected = "ok" if proof["status"] == "ok" else "not_started"
            require(phase["status"] == expected, key)
            charges[expected] += slots
            if expected == "ok":
                require(
                    phase["timings"]["count"] == slots
                    and sum(v["total_ns"] for v in phase["operations"].values())
                    == phase["timings"]["total_ns"],
                    "operation ledger",
                )
    require(
        sum(charges.values()) == standard["planned_time_queries"]
        and charges["ok"] == standard["verified_time_queries"],
        "coverage",
    )
    return dict(proofs=proofs, timings=charges)


def interrupted(path, gold):
    """Verify flushed answers only. No clocks from a killed proof enter timing results."""
    lines = path.read_bytes().splitlines()
    if not lines:
        return dict(header=False, flushed=0, mismatches=[], next_slot=None)
    header, *prior = map(json.loads, lines)
    require(
        header["proof"] is True and header["queries"] == len(gold) > len(prior),
        "unexpected proof header or scope",
    )
    keys = ("slot", "rows", "fold", "scalar", "sha256")
    bad = [i for i, row in enumerate(prior) if any(row[k] != gold[i][k] for k in keys)]
    expected = gold[len(prior)]
    return dict(
        header=True,
        flushed=len(prior),
        mismatches=bad,
        next_slot={k: expected[k] for k in ("slot", "op", "cohort", "rows")},
    )


def incomplete(root, panel, *, broad):
    records = {}
    for key, item in panel["attempts"].items():
        if item["phases"][-3]["status"] == "timeout":
            path = root / "runs" / key
            packet = root / "packet"
            if broad:
                packet = root / "scans" / str(int(key[:2]))
                path = path / "scans" / "0"
            else:
                path = path / "1"
            records[key] = interrupted(path / "stdout", read(packet / "expected.json"))
    return records


def repetition(root):
    """Keep the original workload. Compute diagnostic sensitivities on the same observations."""
    queries = read(root / "packet/queries.json")
    first = {}
    for n, question in enumerate(queries):
        first.setdefault(json.dumps(question, sort_keys=True), n)
    s, p, o = queries[HOT[0]]["scan"]
    require(s is None and p is not None and o is not None, "reverse list")
    same = [{"scan": [None, p, o]}, {"reverse": [o, p]}]
    require(tuple(n for n, q in enumerate(queries) if q in same) == HOT, "repeat")
    return list(first.values())


def sensitivity(path, time, keep):
    _, *lines = path.read_bytes().splitlines()
    rows = list(map(json.loads, lines))
    require(
        [r["slot"] for r in rows] == list(range(697))
        and sum(r["ns"] for r in rows) == time["timings"]["total_ns"]
        and all(rows[i]["rows"] == 2_975_397 for i in HOT),
        "timed slots",
    )
    return dict(
        four_ns=sum(rows[i]["ns"] for i in HOT),
        unique_ns=sum(rows[i]["ns"] for i in keep),
        nominal_bytes=[rows[i]["read_bytes"] for i in HOT],
    )


def frontier(points):
    """Minimize every charge. A tied observation never suppresses a duplicate."""
    return sorted(
        arm
        for arm, costs in points.items()
        if not any(
            other != costs and all(x <= y for x, y in zip(other, costs, strict=True))
            for other in points.values()
        )
    )


def charges(root, ordinary, scans, keep):
    paired = {}
    for key, attempt in ordinary["attempts"].items():
        build, proof, cold, warm = attempt["phases"]
        require(build["status"] == "ok", "missing image")
        item = dict(
            size=build["sections"],
            build_ns=build["build_ns"],
            process=build["process"],
            main_proof=proof["status"],
            broad_proof=scans["attempts"][key]["phases"][0]["status"],
        )
        path = root / "runs" / key
        for n, phase in enumerate((cold, warm), 2):
            if phase["status"] == "ok":
                part = dict(phase)
                part.update(sensitivity(path / str(n) / "stdout", phase, keep))
                item[phase["cache"]] = part
        paired[key] = item
    return paired


def pareto(items, broad, metric):
    # A separate upper envelope on each cost, with both starts required.
    qualified = {}
    for arm in ARMS:
        pair = [items[f"{n:02d}-{arm}"] for n in range(2)]
        if any("warm" not in v or (broad and v["broad_proof"] != "ok") for v in pair):
            continue
        rows = []
        for row in pair:
            proc = row["process"]
            latency = []
            for cache in ("cold", "warm"):
                sample = row[cache]
                value = sample["timings"]["total_ns"]
                if metric == "without_four":
                    value -= sample["four_ns"]
                if metric == "unique":
                    value = sample["unique_ns"]
                latency.append(value)
            rows.append(
                [
                    row["size"]["total"],
                    proc["wall_ns"],
                    proc["max_rss_bytes"],
                    proc["temporary_peak_sampled_bytes"],
                    *latency,
                ]
            )
        qualified[arm] = [max(a, b) for a, b in zip(*rows, strict=True)]
    return dict(worst=qualified, nondominated=frontier(qualified))


def report():
    with open_packet(FOLDER) as (base, included):
        root = base / "result"
        host = read(root / "host.json")
        protocol = read(base / "protocol.json")
        require(
            protocol["design"] == design() == read(root / "design.json")
            and protocol["boot"] == host["boot"] == (base / "boot").read_text().strip()
            and int((base / "scale.status").read_text()) == 1,
            "registered run",
        )
        require(
            all(
                protocol["files"]["package/suite/" + name] == pin
                for name, pin in host["tools"].items()
            )
            and scale_feed.inspect(root) == read(root / "feeds.json")
            and host["dump"] == read(root / "binding.json")["dump"],
            "source changed",
        )
        ordinary = scale_audit.replay(root, root / "runs", root / "packet")
        scans = scale_scans.replay(root, ordinary)
        require(
            ordinary == read(root / "matrix.json")
            and scans == read(root / "scan-results.json"),
            "different matrix or scan panel",
        )
        keep = repetition(root)
        paired = charges(root, ordinary, scans, keep)
        return dict(
            files=len(included),
            store=host["store"],
            launches=paired,
            builders=builders(root, host, ordinary),
            operations=panel(ordinary, False),
            scans=panel(scans, True),
            broad_scans=scans["attempts"],
            interrupted=dict(
                broad=incomplete(root, scans, broad=True),
                main=incomplete(root, ordinary, broad=False),
            ),
            unique=len(keep),
            repeats=HOT,
            frontier={
                m: pareto(paired, False, m) for m in ("all", "unique", "without_four")
            },
            complete=pareto(paired, True, "all"),
        )


if __name__ == "__main__":
    print(json.dumps(report(), sort_keys=True, indent=2))
