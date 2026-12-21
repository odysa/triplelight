#!/usr/bin/env python3
"""Derive both POS placements and exact oracle gaps from a raw audit."""
import argparse
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path

from check_comparison import digest, events, layout, require
from interval_bound import certify
import pos_files
import pos_plan as plan
from pos_oracle import Frame, certificate, charge, greedy, optimum, validate
from verify_frames import BLOCK, DIRECTORY, HEADER


def input_frames(record, triples):
    frames = [Frame(*f) for f in record["frames"]]
    validate(frames)
    require(len(frames) == (triples + BLOCK - 1) // BLOCK and digest(record["decoded"]),
            "wrong POS population")
    # Reconstruct each frame's overlap independently from the run degrees.
    keys = Counter()
    aligned = set()
    start = 0
    for n in record["prefixes"]:
        require(n > 0 and start + n <= triples, "invalid degree")
        keys[start // BLOCK] += 1
        if start % BLOCK == 0:
            aligned.add(start // BLOCK)
        start += n
    require(start == triples and all(f.continues == (i not in aligned)
            and f.keys == keys[i] + f.continues for i, f in enumerate(frames)), "bad key overlap")
    return frames


def controls(frames, arm):
    share, settings = plan.settings(arm)
    w, c = (int(settings.get("TL_POS_" + k, 0)) for k in ("WEIGHT", "CALL_BYTES"))
    selected = greedy(frames, w, c) if share == "share" else set()
    costs = dict(independent=charge(frames, set(), True, w, c),
                 ordered=charge(frames, selected, True, w, c),
                 scatter=charge(frames, selected, False, w, c))
    layout_name = settings.get("TL_POS_OUTPUT", "scatter" if share == "share" else "independent")
    if "TL_POS_WEIGHT" in settings:
        require((costs["ordered"]["score"] < costs["independent"]["score"]) == bool(selected),
                "ordered selection bound failed")
        if costs[layout_name]["score"] >= costs["independent"]["score"]:
            layout_name = "independent"
            selected = set()
    return layout_name, selected, costs


def verify_trace(row, name, costs, record):
    arm = row["arm"]
    _, opts = plan.settings(arm)
    if not opts:
        require(not row["events"], "unexpected planning")
        return
    base = 104 * len(record["frames"]) + 16384 * record["predicates"] + 655360
    require(len(row["events"]) == 4, "missing cost controls")
    expected = []
    for label in ("independent", "scatter", "ordered"):
        cost = costs[label]
        expected.append("pos_cost arm=" + label + "".join(f" {k}={cost[k]}" for k in
                        ("stored", "primary", "extents", "references", "donor", "requests", "score")))
    budget = plan.BUILD["memory_mib"] << 20
    capacity = 0 if arm == "replay" else min(budget - base, len(record["frames"]) * 6171)
    size = costs["ordered"]["stored"]
    retained = str(size <= capacity).lower()
    expected.append(f"pos_output decision={name} budget={budget} fixed={base} stage={capacity} "
                    f"payload={size} retained={retained}")
    require(expected == row["events"], f"{arm} writer and oracle disagree")


def verify_build(row, base, info, codec, cost):
    files = row["files"]
    verify = row["verify"]
    require(row["kind"] == "build" and row["returncode"] == 0 and row["wall_ns"] > 0 and
            verify["wall_s"] > 0 and verify["peak_rss_bytes"] > 0 and verify["label"] == row["arm"]
            and row["rss"] > 0 and row["samples"] > 0 and row["cpu_s"] >= 0 and
            row["sample_period_ms"] == plan.BUILD["interval_ms"] and
            0 <= row["peak_temporary_bytes"] <= row["peak_allocated_bytes"], "bad build")
    require(set(files) == set(layout.FILES) and
            all(f["bytes"] > 0 and digest(f["sha256"]) for f in files.values()), "invalid inventory")
    require(all(files[k] == base[k] for k in layout.FILES[1:-1]) and
            files["MANIFEST"]["bytes"] == base["MANIFEST"]["bytes"], "non-POS cost drift")
    name = info["decision"]
    if name == "independent":
        require(files == base, "independent fallback changed the store")
    number = ("05" if name == "independent" else "01") if codec == "v5" else (
        "06" if name == "independent" else "02")
    magic = ("RDFIDX" if name == "independent" else "RDFPOS") + number
    require(info["magic"] == magic, "unexpected POS format")
    require(files["pos"]["bytes"] == cost + HEADER.size + 32 + info["blocks"] * DIRECTORY.size,
            "POS file size mismatch")


def placement(record, rows, setup):
    frames = input_frames(record, setup["count"])
    require(set(record["controls"]) == set(plan.ARMS), "missing payload controls")
    logical, physical, output = {}, {}, {}
    for arm, row in zip(plan.ARMS, rows, strict=True):
        require(arm == row["arm"], "build order changed")
        name, selected, costs = controls(frames, arm)
        verify_trace(row, name, costs, record)
        receipt = record["controls"][arm]
        key = tuple(sorted(selected))
        require(receipt["selected"] == list(key) and digest(receipt["logical"]) and
                logical.setdefault(key, receipt["logical"]) == receipt["logical"],
                "selected payloads changed")
        require(physical.setdefault((name, key), row["files"]) == row["files"],
                "identical placement changed file bytes")
        info = dict(decision=name, magic=receipt["magic"], blocks=len(frames))
        verify_build(row, rows[0]["files"], info, setup["codec"], costs[name]["stored"])
        size = sum(x["bytes"] for x in row["files"].values())
        long = pos_files.scan(frames, selected, name != "scatter", record["prefixes"], 512)
        output[arm] = dict(decision=name, store_bytes=size, bytes_per_triple=size/setup["count"],
                           selected=costs[name], costs=costs, long=long)
    return frames, output


def intervals(degrees, weight):
    start = 0
    for n in degrees:
        end = start + n
        yield start // BLOCK, (end + BLOCK - 1) // BLOCK, weight
        start = end


def oracle(frames, degrees):
    result = {}
    for label, (w, c) in plan.PRICES.items():
        for ordered, suffix in ((False, "scatter"), (True, "ordered")):
            arm = label + "-" + suffix
            decision, _, costs = controls(frames, arm)
            best = optimum(frames, ordered, w, c)
            # A scatter optimum can also fall back to ordinary independent POS.
            optimum_score = min(costs["independent"]["score"], best["cost"]["score"])
            gap = costs[decision]["score"] - optimum_score
            proof = certificate(frames, ordered, w, c)
            require(proof["lower"] <= best["cost"]["score"] <= proof["upper"]
                    and proof["fallback_lower"] <= optimum_score <= proof["fallback_upper"]
                    and gap >= 0, "oracle and cost certificate disagree")
            result[arm] = dict(best, best_including_fallback=optimum_score, gap=gap, proof=proof)
            if ordered:
                refs = greedy(frames, w, c)
                lengths = [22 if i in refs else f.local for i, f in enumerate(frames)]
                cost = costs["ordered"]
                donor = w * (cost["donor"] + c * cost["requests"])
                interval = certify(lengths, intervals(degrees, w), c, donor=donor)
                require(interval["lower"] == proof["lower"] and interval["upper"] == proof["upper"],
                        "whole-key and interval certificates disagree")
                result[arm]["interval"] = interval
        require(result[label + "-ordered"]["cost"]["score"] <= result[label + "-scatter"]["cost"]["score"],
                "ordered optimum cannot lose to another placement")
    return result


def calls(rows, answers):
    totals = Counter()
    probes = {}
    for mode, arm, reader in plan.requests():
        for cycle, query in plan.cells():
            row = next(rows)
            require((row["arm"], row["cycle"], row["query"]) == (arm, cycle, query)
                    and row["status"] == "ok" and row["typed"] == answers[query], "answer changed")
            if mode == "diagnostic":
                require(row["kind"] == "trace" and row["group"] == "controls", "wrong diagnostic")
                probes[arm, cycle, query] = events("\n".join(row["events"]).encode())
            else:
                require((row["kind"], row["mode"], row["reader"], row["start"]) ==
                        ("query", mode, reader, 1) and 0 < row[mode + "_ns"] <= row["wall_ns"],
                        "unexpected worker")
                if mode == "ids":
                    require(row["id_rows"] == row["typed"][0], "wrong ID cardinality")
            totals[mode] += 1
    for cycle, query in plan.cells():
        reference = probes["immediate", cycle, query]
        for arm in ("scatter", "ordered", "replay"):
            require(probes[arm, cycle, query] == reference, "same references, changed work")
    require(probes["ordered", 0, "16-sparse-pair"]["access.frames"] == 42 and
            probes["ordered", 0, "16-sparse-pair"]["access.references"] == 0,
            "missing sparse control")
    return totals


def verify(payload, graph, codec, answers=None):
    rows = iter(map(json.loads, payload.splitlines()))
    setup = next(rows)
    require((setup["version"], setup["revision"], setup["kind"], setup["build"]) ==
            (plan.VERSION, plan.REVISION, "setup", plan.BUILD), "wrong release or experiment")
    require((setup["graph"], setup["codec"]) == (graph, codec) and
            (setup["source"], setup["count"]) == plan.GRAPHS[graph], "different graph")
    require(digest(setup["boot_sha256"]) and set(setup["binaries"]) == set(layout.EXECUTABLES)
            and all(map(digest, setup["binaries"].values())), "incomplete binaries")
    builds = [next(rows) for _ in plan.ARMS]
    completed = calls(rows, answers or plan.queries()[1]) if graph == "synthetic" else Counter()
    audit = next(rows)
    require(audit["kind"] == "audit" and next(rows) == {"kind": "complete"} and next(rows, None) is None,
            "incomplete trial")
    frames, arms = placement(audit, builds, setup)
    return dict(setup=setup, completed=completed, arms=arms, oracle=oracle(frames, audit["prefixes"]),
                predicates=audit["predicates"], keys=len(audit["prefixes"]),
                jsonl_sha256=sha256(payload).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt", type=Path)
    parser.add_argument("graph", choices=plan.GRAPHS)
    parser.add_argument("codec", choices=("v5", "v6"))
    args = parser.parse_args()
    print(json.dumps(verify(gzip.decompress(args.receipt.read_bytes()), args.graph, args.codec),
                     sort_keys=True, indent=2))
