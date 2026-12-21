"""Check the complete native panel, observations and the deterministic reference tables offline."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
from statistics import median

from yago_cases import encoded, template
from yago_family import ORDERS, probes_at, read, save
from yago_native import ORDINARY, POLICIES, panel
from yago_oracle import count
from yago_reference import digest
from yago_source import require
from yago_suite import reconcile

FAMILIES = ("family1", "family2")


def log(text):
    return list(map(json.loads, text.splitlines()))


def seal(root, output):
    """Keep all structured receipts and plan traces, omitting private startup paths in stderr."""
    roots = [root / f"native-{family}" for family in FAMILIES] + [root / f"pilot{i}" for i in range(1, 6)]
    roots.append(root / "replayed")
    files = {}
    for folder in roots:
        require(folder.is_dir(), "missing campaign")
        for file in sorted(folder.rglob("*")):
            if file.suffix in (".jsonl", ".json"):
                text = file.read_text()
            elif file.suffix in (".err", ".log"):
                text = "".join(line for line in file.read_text().splitlines(True) if line.startswith("plan_trace "))
            else:
                continue
            require("/Users/" not in text and "/tmp/" not in text, "private path")
            files[file.relative_to(root).as_posix()] = text
    with (output / "native.json.gz").open("xb") as out:
        out.write(gzip.compress(encoded(files), mtime=0))


def unpack(output):
    return json.loads(gzip.decompress((output / "native.json.gz").read_bytes()))


def verify_probes(folder, graph):
    probes = probes_at(folder)
    direct = read(folder / "direct.json")
    result = reconcile(folder, graph, direct, probes=probes)
    result["reference_version"] = "yago-rectangles-v1"
    require(result == read(folder / "manifest.json"), "unverified manifest")
    require(result["cases"] == log((folder / "proof.jsonl").read_text()), "wrong proof order")
    profiles = log((folder / "rectangles.jsonl").read_text())
    require([p["label"] for p in profiles] == [k for k in probes if k not in ORDERS], "logical coverage")
    for p in profiles:
        require(p["nt"] == graph["sha256"] and count(p["answer"]) == direct[p["label"]], "logical answer")
        require(p["optimum_label"] <= p["optimum"] <= min(p["forward"], p["reverse"]), "impossible optimum")
        for mode in ("paired", "labelled", "matching"):
            opt = p["optimum"] if mode == "paired" else p["optimum_label"]
            require(opt <= p[mode]["events"] <= 2 * opt, "competitive ratio")
        for direction, witness in p["bounds"].items():
            if any(row["margin"] >= 0 for row in witness["evidence"]):
                require(p["optimum_label"] == witness["cost"] == p["optimum"], "invalid margin")
    return probes, direct


def attach_traces(files, prefix, requests):
    """End offsets prevent misattribution if a query emits zero or several path records."""
    keys = ("memory", "paths", "factor", "support")
    traces = {k: files[prefix + k + ".jsonl"].encode() for k in keys}
    start = dict.fromkeys(keys, 0)
    for req in requests:
        for key, data in traces.items():
            stop = req["end"][key]
            require(start[key] <= stop <= len(data), "invalid trace offset")
            req[key] = log(data[start[key]:stop])
            start[key] = stop
        require(len(req["memory"]) == 1, "missing memory report")
        for factor in req["factor"]:
            require(count(factor["count"]) == req.get("typed"), "factor result disagrees")
    require(all(start[k] == len(t) for k, t in traces.items()), "orphaned trace bytes")


def attempts(files, folder, graph):
    probes, direct = verify_probes(folder, graph)
    root = "native-" + folder.name + "/"
    plan = json.loads(files[root + "plan.json"])
    require(plan["reference"] == digest(folder / "manifest.json") and plan["nt"] == graph["sha256"],
            "wrong native reference")
    require(plan["policies"] == POLICIES and plan["plan"] == [list(group) for group in panel(list(probes))],
            "wrong controls")
    observed = Counter()
    for i, (control, mode, _, names) in enumerate(plan["plan"]):
        prefix = root + str(i) + "/"
        requests = log(files[prefix + "requests.jsonl"])
        require(len(requests) == len(names), "missing response")
        if mode == "probe":
            attach_traces(files, prefix, requests)
        for name, req in zip(names, requests):
            require(template(name, probes[name]).items() <= req.items(), "request identity")
            if req["status"] == "ok":
                require(req["typed"] == direct[name], "wrong typed answer")
            observed[req["status"]] += 1
        yield control, mode, requests
    require(observed == json.loads(files[root + "complete.json"]), "incomplete run")


def summary(files, folder, graph):
    observed = Counter()
    times = {}
    diagnostic = {}
    for control, mode, rows in attempts(files, folder, graph):
        observed.update(r["status"] for r in rows)
        if mode != "probe":
            times[control, mode] = {r["label"]: r["wall_ns"] for r in rows if r["status"] == "ok"}
            continue
        traces = [t for r in rows for t in r["paths"] if t["eligible"]]
        diagnostic[control] = dict(
            completed=sum(r["status"] == "ok" for r in rows),
            peak_reserved=max(r["memory"][0]["peak_reserved_bytes"] for r in rows),
            factors=sum(len(r["factor"]) for r in rows),
            eligible_traces=len(traces), fallbacks=sum(t["fallback"] for t in traces),
            events=sum(t["events"] for t in traces), edges=sum(t["edges"] for t in traces),
            scheduler_ns=sum(t["scheduler_ns"] for t in traces))
    contrasts = {}
    for mode in ORDINARY:
        a, b = times["paired", mode], times["retire", mode]
        pairs = sorted(a.keys() & b.keys())
        ratios = [a[k] / b[k] for k in pairs]
        contrasts[mode] = dict(pairs=len(pairs), median_paired_over_retire=median(ratios),
                               paired_wall_ns=sum(a[k] for k in pairs), retire_wall_ns=sum(b[k] for k in pairs),
                               slower_retire=[k for k in pairs if a[k] < b[k]],
                               tied=[k for k in pairs if a[k] == b[k]])
    return dict(status=dict(observed), probe=diagnostic, paired_vs_retire=contrasts)


def report(output):
    files = unpack(output)
    graph = read(output.parent / "system-yago-v1" / "manifest.json")["graphs"]["compact"]
    return {family: summary(files, output / family, graph) for family in FAMILIES}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--seal", type=Path)
    args = parser.parse_args()
    if args.seal is not None:
        seal(args.seal, args.output)
        save(args.output / "summary.json", report(args.output))
    else:
        require(report(args.output) == read(args.output / "summary.json"), "summary mismatch")
