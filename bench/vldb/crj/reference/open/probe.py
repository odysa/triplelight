#!/usr/bin/env python3
"""One active request at a time, with original and derived COUNT results kept separate."""
import argparse
import json
import os
from pathlib import Path
import platform
import shlex
import tempfile
import time

from open_check import IDS, observed, signature
from closed_probe import additions, typed_count
from prepare import cases, digest, manifest
from run import TRIPLES, ISOLATED_BNODES, check_body, graph, unique_object
from worker import session

ARMS = ("off", "witness", "overlap", "count", "pivot")


def compact_bag(body, variables, expected_rows):
    # The worker hands us one bounded body. Discard the cell dictionaries
    # as each row closes so we retain just one compact tuple per binding.
    source, target = variables

    def compact(pairs):
        d = unique_object(pairs)
        if set(d) == {"type", "value"}:
            if d["type"] not in ("uri", "bnode") or not isinstance(d["value"], str) or not d["value"]:
                raise ValueError("unexpected term")
            return d["type"], d["value"]
        if set(d) == {source, target}:
            if not all(isinstance(v, tuple) for v in d.values()) or d[source][0] != "uri":
                raise ValueError("unsupported binding")
            return d[source][1], *d[target]
        return d

    data = json.loads(body, object_pairs_hook=compact)
    if sorted(data["head"]["vars"]) != sorted(variables):
        raise ValueError("wrong projection")
    rows = data["results"]["bindings"]
    if len(rows) != expected_rows or not all(isinstance(r, tuple) and len(r) == 3 for r in rows):
        raise ValueError("incorrect row count or shape")
    return signature(rows)


def attempt(engine, case, form, expected, max_rows):
    request, variables = case.query, case.variables
    if form == "count":
        request = request.replace(b"SELECT * WHERE", b"SELECT (COUNT(*) AS ?n) WHERE", 1)
        if request == case.query:
            raise ValueError("missing projection")
        variables = {"n"}
    sample, body = engine.ask(request)
    sample.update(id=case.key, form=form, query_sha256=digest(request))
    if body is None:
        return sample
    if max_rows > 100_000 and form == "select":
        sample.update(agrees=False, supplemental=True)
        try:
            sample["bag"] = compact_bag(body, expected["variables"], expected["rows"])
            sample["agrees"] = sample["bag"] == expected["bag"]
            sample["bytes"] = len(body)
        except (KeyError, TypeError, ValueError):
            sample["bag_error"] = True
        return sample
    sample.update(check_body(body, variables, max_rows, sample.get("id_rows")))
    if form == "count":
        sample["agrees"] = sample.get("typed") == typed_count(expected["rows"])
    elif "bag" in expected and sample["status"] in ("ok", "unsupported_bnode"):
        isolated = check_body(body, variables, max_rows, sample.get("id_rows"), ISOLATED_BNODES)
        sample.update(isolated=isolated, agrees=False)
        if isolated["status"] == "ok":
            try:
                sample["bag"] = observed(body, expected["variables"])
                sample["agrees"] = sample["bag"] == expected["bag"]
            except (ValueError, KeyError, TypeError):
                sample["bag_error"] = True
    return sample


def trial(args, arm, selected, oracle, stream):
    with tempfile.TemporaryDirectory(prefix="open-probe-") as tmp:
        root = Path(tmp)
        log = root / "events.jsonl"
        command = root / "worker"
        command.write_text("#!/bin/sh\n" + f"export TL_CRJ_OPEN={shlex.quote(arm)}\n" +
                           f"export TL_CRJ_OPEN_LOG={shlex.quote(str(log))}\n" +
                           f'exec {shlex.quote(str(args.binary.resolve()))} "$@"\n')
        command.chmod(0o700)
        with session(args.mode, command, args) as engine:
            offsets = {}
            for case in selected:
                for form in args.forms:
                    for i in range(args.repeat):
                        sample = attempt(engine, case, form, oracle[case.key], args.max_rows)
                        sample.update(arm=arm, repeat=i, events=additions(log, offsets))
                        print(json.dumps(sample, separators=(",", ":")), file=stream, flush=True)
                        print(arm, case.key, form, i, sample["status"], sample.get("agrees"),
                              sample.get("id_rows"), [e["strategy"] for e in sample["events"]], flush=True)


def check_event(event, answer, memory_mib):
    n = answer["rows"]
    strategy = event["strategy"]
    if event["suffix_edges"] != answer["suffix"] or event.get("lower_rows", 0) > n:
        raise ValueError("invalid certificate")
    # Accept the earlier reference format and replay against the
    # independently instrumented BFS whenever its work record is supplied.
    work = answer.get("work", {})
    if "lower_rows" in event and "lower_rows" in work and event["lower_rows"] != work["lower_rows"]:
        raise ValueError("incorrect direct lower bound")
    if event.get("fallback"):
        return
    if strategy == "open-lower":
        if "lower_rows" not in event:
            raise ValueError("missing lower bound")
        return
    if strategy in ("open-witness", "open-empty"):
        if event["rows"] != n or (strategy == "open-empty" and answer["overlap"]):
            raise ValueError("incorrect replay size or false disjointness")
        fields = ("witnesses",) if strategy == "open-witness" else ()
    else:
        if (event["rows"] != 1 or event["multiplicity"] != n
                or event["overlap_keys"] != answer["overlap"]):
            raise ValueError("incorrect aggregate or overlap")
        if strategy == "open-count":
            fields = ("visited",)
        elif strategy in ("open-pivot", "open-lazy", "open-compact"):
            fields = ("active_rows", "pivot_values", "residual_values")
            if (event["membership_seeks"] > event["residual_values"]
                    or not 0 <= event["pivot_bytes"] <= memory_mib << 20
                    or (event["active_rows"] and not event["pivot_bytes"])):
                raise ValueError("invalid pivot work or reservation")
            if strategy in ("open-lazy", "open-compact"):
                fields += ("max_active",)
                if strategy == "open-compact" and (event["shifted"] > answer["step"] * 64
                        or event["pivot_bytes"] < event["max_active"] * 16):
                    raise ValueError("invalid compact work or reservation")
                if event["induced_seeks"] < event["active_rows"]:
                    raise ValueError("insufficient induced searches")
            elif "step_keys" in answer:
                if event["step_keys"] != answer["step_keys"]:
                    raise ValueError("wrong synthetic step target domain")
            elif event["step_keys"] < answer["step_shared_objects"]:
                raise ValueError("incomplete step target domain")
        else:
            raise ValueError("unknown sequence diagnostic")
    if work and any(event[field] != work[field] for field in fields):
        raise ValueError("disagreement with independent HDT traversal")


def audit(path, reference):
    with path.open() as stream:
        info = json.loads(next(stream))
        samples = [json.loads(line) for line in stream]
    expected = [(a, k, f, i) for a in info["arms"] for k in info["query_sha256"]
                for f in info["forms"] for i in range(info["repeat"])]
    if [(s["arm"], s["id"], s["form"], s["repeat"]) for s in samples] != expected:
        raise ValueError("incomplete campaign or wrong schedule")
    for row in samples:
        expected = reference["answers"][row["id"]]
        n = expected["rows"]
        if row["status"] in ("ok", "unsupported_bnode") and row.get("agrees") is not True:
            raise ValueError("missing or incorrect complete answer")
        if row.get("agrees") is False:
            raise ValueError("incorrect result")
        if row.get("id_rows") is not None and row["id_rows"] != (1 if row["form"] == "count" else n):
            raise ValueError("unexpected embedded cardinality")
        if row.get("agrees") and row["form"] == "count" and row["typed"] != typed_count(n):
            raise ValueError("wrong typed count")
        if row.get("agrees") and row["form"] == "select" and row["bag"] != expected["bag"]:
            raise ValueError("wrong canonical bag")
        if row["arm"] == "off" and row["events"]:
            raise ValueError("operator fired in disabled control")
        if row["arm"] != "off" and row.get("agrees") and not row["events"]:
            raise ValueError("missing operator log")
        for event in row["events"]:
            check_event(event, expected, info["memory_mib"])
    return samples


def run(args):
    args.max_rows, args.max_bytes = (700_000, 160 << 20) if args.wide else (100_000, 32 << 20)
    args.grace, args.startup_timeout = 2, 180
    args.expected_triples, args.crj = TRIPLES, "meeting"
    os.environ["RAYON_NUM_THREADS"] = "2"
    raw = args.reference.read_bytes()
    reference = json.loads(raw)
    pool = {case.key: case for case in cases(args.source, "full")}
    selected = [pool[k] for k in args.ids]
    if args.wide and reference.get("materialized_at_most") != args.max_rows:
        raise ValueError("missing expanded HDT reference")
    suite = "open-expanded-v1" if args.wide else "open-feasibility-v1"
    info = manifest(selected, suite) | graph(False)
    info.update(expected_triples=TRIPLES, threads=2, kernel=platform.release(), arch=platform.machine(),
                binary_sha256=digest(args.binary.read_bytes()), reference_sha256=digest(raw),
                store_sha256=digest((args.store / "MANIFEST").read_bytes()),
                cache_mib=args.cache_mb, memory_mib=args.memory_mb, mode=args.mode,
                max_rows=args.max_rows, max_bytes=args.max_bytes, timeout_seconds=args.timeout,
                repeat=args.repeat, arms=args.arms, forms=args.forms,
                timestamp=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    if (any(reference[k] != info[k] for k in ("dataset", "graph_variant", "mapping_sha256",
                                             "source_commit", "source_sha256", "expected_triples"))
            or reference["hdt_sha256"] != info["source_hdt_sha256"]
            or any(reference["query_sha256"][k] != info["query_sha256"][k] for k in args.ids)):
        raise ValueError("input drift")
    with args.output.open("x") as stream:
        print(json.dumps(info, separators=(",", ":")), file=stream, flush=True)
        for arm in args.arms:
            trial(args, arm, selected, reference["answers"], stream)
    if (digest(args.binary.read_bytes()) != info["binary_sha256"]
            or digest((args.store / "MANIFEST").read_bytes()) != info["store_sha256"]):
        raise ValueError("changed worker or store")
    audit(args.output, reference)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("store", "source", "binary", "reference", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--mode", choices=("http", "ids"), required=True)
    parser.add_argument("--arms", choices=ARMS + ("lazy", "compact"), nargs="+", default=ARMS)
    parser.add_argument("--forms", choices=("select", "count"), nargs="+", default=("select", "count"))
    parser.add_argument("--ids", choices=IDS, nargs="+", default=IDS)
    parser.add_argument("--memory-mb", type=int, default=1024)
    parser.add_argument("--cache-mb", type=int, default=512)
    parser.add_argument("--timeout", type=int, default=60)
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--wide", action="store_true", help="separate 700k-row validation, 160 MiB responses")
    args = parser.parse_args()
    if min(args.memory_mb, args.cache_mb, args.timeout, args.repeat) < 1:
        parser.error("positive limits required")
    run(args)
