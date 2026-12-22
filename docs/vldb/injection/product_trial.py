"""Compare all typed RDF product controls with pinned external and embedded workers."""
import argparse
from collections import Counter
import json
from pathlib import Path
import shutil
import subprocess

from . import product_rdf
from ..cardinality import java, volume_arq, volume_packet, volume_probe
from ..cardinality.capture import canonical
from audit_pack import require
from prepare import digest

POLICIES = {"default": {}, "bound": dict(TL_CRJ="paired", TL_CRJ_FACTOR="two_matched",
                                         TL_CRJ_SELECT="bound", TL_CRJ_SWEEP="auto")}


def compare(cases, stream):
    statuses, errors, evidence = Counter(), {}, []
    semantic = Counter()
    source = False
    iterator = None
    failure = None
    try:
        iterator = iter(stream())
        for label, kind, query, expected in cases:
            status, body, n = next(iterator)
            detail = {}
            actual = None
            if status == "ok":
                try:
                    actual = volume_packet.typed(body, False)
                    require(n is None or n == actual[0], "wrong worker count")
                    status = "match" if actual == expected else "different"
                except (ValueError, TypeError, KeyError, AssertionError) as exc:
                    status = "invalid"
                    detail["error"] = type(exc).__name__
            if label == "graph":
                source = status == "match"
            if status != "match":
                detail.update(status=status, observed=actual, expected=expected, question=digest(query.encode()))
                if body is not None:
                    detail["body_hex"] = body.hex()
                errors[label] = detail
            statuses[status] += 1
            semantic[f"{kind}/{status}"] += 1
            evidence.append([label, status, actual])
        require(next(iterator, None) is None, "unassigned answer")
    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError, StopIteration) as exc:
        failure = type(exc).__name__
        statuses["unattempted"] += len(cases) - len(evidence)
    finally:
        if iterator is not None and hasattr(iterator, "close"):
            iterator.close()
    return dict(source_accepted=source, status=statuses, classes=semantic, interrupted=failure,
                answers_sha256=digest(canonical(evidence)), details=errors)


def trace(path):
    if not path.exists():
        return dict(status="absent")
    overall = Counter()
    reasons = Counter()
    for line in path.read_text().splitlines():
        event = json.loads(line)
        overall["records"] += 1
        for name in ("eligible", "fallback", "events", "edges", "seeks", "rounds"):
            overall[name] += int(event[name])
        reasons[event["reason"]] += 1
    return dict(status="present", activity=overall, reasons=reasons)


def trial(folder, runtime, job, source, cases, triples):
    env = volume_probe.build(folder, job, source)
    queries = [q for _, _, q, _ in cases]
    output = {}
    for policy, flags in POLICIES.items():
        for mode, program in volume_probe.MODES.items():
            key = f"{policy}_{mode}"
            settings = env | flags
            path = job / f"{key}.jsonl"
            if flags:
                settings["TL_CRJ_LOG"] = str(path)

            def native():
                return volume_probe.worker_replies(mode, folder / program, job, settings, triples, queries)

            result = compare(cases, native)
            log = job / f"{mode}.log"
            if log.exists():
                log.rename(job / f"{key}.log")
            if flags:
                result["trace"] = trace(path)
            output[key] = result

    def endpoint(model):
        graph = job / "graph.nt"
        if not model:
            target = job / "graph.hdt"
            java.execute(job, "pack", [*runtime, "TinyHdt", graph, target])
            graph = target
        label = "memory" if model else "mapped"
        return volume_arq.ask(job, label, runtime, graph, triples, queries, model=model)

    output["arq"] = compare(cases, lambda: endpoint(True))
    output["arq_hdt"] = compare(cases, lambda: endpoint(False))
    return output


def run(folder, tool, directory, pick, *, suites=product_rdf.suites):
    revision, binaries = volume_probe.verified(folder)
    directory.mkdir()
    runtime = volume_arq.compile_memory(tool, directory)
    graphs = {}
    totals = {}
    for name, source, cases, metadata in suites():
        if pick and name != pick:
            continue
        require(shutil.disk_usage(directory).free > 15_850_000 << 10, "low disk headroom")
        arms = trial(folder, runtime, directory / name, source, cases, metadata["triples"])
        graphs[name] = dict(metadata=metadata, arms=arms)
        for key, result in arms.items():
            summary = totals.setdefault(key, dict(graphs=0, accepted=0, status=Counter(), classes=Counter()))
            summary["graphs"] += 1
            summary["accepted"] += int(result["source_accepted"])
            summary["status"].update(result["status"])
            summary["classes"].update(result["classes"])
    require(graphs, "empty graph selection")
    return dict(revision=revision, binaries=binaries, limits=volume_probe.LIMITS, policies=POLICIES,
                arq="4.3.2", jars=java.PIN, memory_sha256=digest(volume_arq.MEMORY.read_bytes()),
                graphs=graphs, totals=totals)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("native", type=Path)
    parser.add_argument("tool", type=Path)
    parser.add_argument("scratch", type=Path)
    parser.add_argument("--name")
    args = parser.parse_args()
    print(json.dumps(run(args.native, args.tool, args.scratch, args.name),
                     separators=(",", ":"), sort_keys=True))
