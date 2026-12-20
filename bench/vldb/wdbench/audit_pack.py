"""Allowlist WDBench evidence. A complete campaign has one attempt per frozen ID and mode."""
from collections import Counter
import json
import math
from pathlib import Path
import re

from prepare import Case, FILES, digest
from run import agreement, compare, coverage, unique_object
from worker import PIPE_STATUSES


SUPPORT = json.loads((Path(__file__).resolve().parents[2] / "results/vldb-wave64/support.json").read_bytes())
STORE = "6dba55f253a8fb23b1c81c0dde2050990ecae31d50756dab6e30b28be495d202"
ORIGINAL = "original-hdt"
DERIVED = SUPPORT["mapping"]
LIMITS = dict(max_rows=100_000, max_bytes=32 << 20, timeout_s=60, grace_s=2)
ABORTS = {"client_timeout", "oversized_bytes", "transport_error", "worker_oom"}
FAILURES = (PIPE_STATUSES - {"ok"}) | ABORTS | {"unsupported_bnode", "invalid_answer"}
METRICS = ("peak_bytes", "max_events", "oom", "oom_kill", "pgmajfault", "read_bytes")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def uint(n, minimum=0):
    return type(n) is int and minimum <= n < 1 << 64


def sha(value):
    return isinstance(value, str) and re.fullmatch("[a-f0-9]{64}", value)


def number(token):
    value = float(token)
    require(math.isfinite(value), "non-finite JSON")
    return value


def parse(raw):
    return json.loads(raw, object_pairs_hook=unique_object, parse_constant=number, parse_float=number)


def encoded(data):
    return (json.dumps(data, indent=2) + "\n").encode()


def same(a, b):
    # Equality alone treats boolean true as the integer one.
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def ordered(suite):
    """Reconstruct identities and rank without the private pattern text."""
    require(suite in ("gate", "full"), "unknown suite")
    result = []
    for family, (size, _) in FILES.items():
        group = [Case(family, i, b"") for i in range(1, size + 1)]
        group.sort(key=lambda c: c.rank)
        result.extend(group[:6] if suite == "gate" else group)
    return sorted(result, key=lambda c: c.rank)


def common(meta, jena):
    source = {k: meta[k] for k in ("source_commit", "source_sha256", "suite", "query_sha256")}
    selected = ordered(source["suite"])
    require(digest(encoded(source)) == SUPPORT[source["suite"] + "_manifest_sha256"], "query manifest")
    require(all(meta[k] == SUPPORT[k] for k in ("dataset", "expected_triples")) and
            all(meta[k] == v for k, v in LIMITS.items()) and "blank_node_check" not in meta, "protocol")
    graph = meta.get("graph_variant", ORIGINAL)
    require(meta["hdt_sha256" if jena else "source_hdt_sha256"] == SUPPORT["hdt_sha256"], "wrong HDT")
    if graph == DERIVED:
        require(meta.get("mapping_sha256") == SUPPORT["mapping_sha256"], "wrong mapping")
    else:
        require(jena and graph == ORIGINAL and not {"mapping_sha256", "mapped_terms", "mapped_triples"} & meta.keys(),
                "unknown or contradictory graph")
    return selected, graph


def attempt(row, mode):
    name = row["status"]
    aborted = row.get("aborted", False)
    require(type(aborted) is bool and (not aborted or name in ABORTS) and
            (name not in ABORTS - {"oversized_bytes"} or aborted), "abort status")
    require(uint(row["wall_ns"]) and row.get("mode", "jena") == mode, "worker identity")
    if name != "ok":
        require(name in FAILURES and "typed" not in row, "unknown status or partial claim")
        return name
    require(uint(row["bytes"], 1) and row["bytes"] <= LIMITS["max_bytes"], "complete body size")
    require(fingerprint(row["typed"]) and uint(row[mode + "_ns"]) and
            not {"worker_exit", "observed_rows", "http_status"} & row.keys(), "inconsistent completion")
    if mode != "http":
        n = row["id_rows" if mode == "ids" else "jena_rows"]
        require(uint(n) and n == row["typed"][0], "wrong reported row count")
    return row["typed"]


def project(rows, selected, mode):
    require([r["case"] for r in rows] == [c.key for c in selected], "missing, extra or reordered attempts")
    outcomes, starts = {}, 1
    for r in rows:
        require(uint(r["start"]) and r["start"] == starts, "worker sequence")
        outcomes[r["case"]] = attempt(r, mode)
        if r.get("aborted") and r is not rows[-1]:
            starts += 1
    return dict(outcomes=outcomes, starts=starts)


def segments(leaves, rows, controls):
    """Retain only cumulative per-worker accounting and the last case on each worker."""
    result, offset = [], 0
    for start, leaf in enumerate(leaves, 1):
        require(same(leaf["controls"], controls) and uint(leaf["start"]) and leaf["start"] == start, "leaf binding")
        peak = leaf["ready"]["peak_bytes"]
        require(uint(peak, 1) and offset < len(rows) and rows[offset]["start"] == start, "worker startup")
        while offset < len(rows) and rows[offset]["start"] == start:
            row = rows[offset]
            kills = row["cgroup"]["oom_kill_delta"]
            require(kills is None or (uint(kills) and (not kills or row["status"] == "worker_oom")),
                    "unattributed OOM")
            new = row["cgroup"]["peak_bytes"]
            require(uint(new, peak), "decreasing worker peak")
            peak = new
            offset += 1
        reason = row["status"] if row.get("aborted") else "complete"
        require(leaf["reason"] == reason and uint(leaf["final"]["peak_bytes"], peak), "worker end")
        result.append(dict(last=row["case"], reason=reason, **{k: leaf["final"][k] for k in METRICS}))
    return result


def reference(meta, rows, selected, graph):
    require(meta["engine"] == "Apache Jena ARQ 4.3.2 / hdt-jena 3.0.10" and
            all(meta[k] == SUPPORT[k] for k in ("index_sha256", "expected_subjects")), "reference identity")
    files = meta["artifacts_sha256"]
    required = {"classes/HdtReference.class", "classes/HdtIndex.class", "lib/hdt-jena-3.0.10.jar",
                "lib/jena-arq-4.3.2.jar"}
    if graph == DERIVED:
        required.add("classes/HdtVariant.class")
        require(meta["mapped_terms"] == SUPPORT["mapped_objects"] and
                meta["mapped_triples"] == SUPPORT["mapped_triples"], "unverified mapping")
    require(required <= files.keys() and all(sha(v) for v in files.values()), "reference artifacts")
    mode = project(rows, selected, "jena")
    mode["worker_sha256"] = digest(json.dumps(files, sort_keys=True).encode())
    answers, counts = {}, {}
    for case, row in zip(selected, rows):
        if row["status"] == "ok":
            answers[case.key] = row["typed"]
        for group in ("all", case.category):
            counts.setdefault(group, Counter())[row["status"]] += 1
    require(same(meta["answers"], answers) and same(meta["coverage"], counts), "reference summary")
    return {"jena": mode}, {"heap_mib": meta["heap_mib"]}


def candidate(meta, rows, selected, leaves, summary, prior):
    require("http_drain" not in meta and all("drain" not in r for r in rows),
            "experimental drain receipts require separate analysis")
    require(meta["manifest_sha256"] == STORE and meta["stats"] is False and
            meta["graph_check"] == "cardinality only", "candidate graph or stats")
    budgets = {k: meta[k] for k in ("cache_mib", "memory_mib", "cgroup_v2", "rayon_num_threads")}
    answers = {}
    if prior:
        require("jena" in prior["modes"] and meta["reference_sha256"] == prior["inputs_sha256"]["reference.json"]
                and meta["reference_variant"] == prior["graph"] and
                meta["cross_variant"] is (prior["graph"] == ORIGINAL), "in-run reference")
        answers = prior["modes"]["jena"]["outcomes"]
    else:
        require(not {"reference_sha256", "reference_variant", "cross_variant"} & meta.keys(), "missing reference")
    records, modes = {}, {}
    require([r["mode"] for r in rows] == [m for m in meta["binaries"] for _ in selected] and
            [s["mode"] for s in leaves] == [m for m in meta["binaries"] for s in leaves if s["mode"] == m],
            "mode order")
    for name, binary in meta["binaries"].items():
        samples = [r for r in rows if r["mode"] == name]
        mode = project(samples, selected, name)
        mode["worker_sha256"] = binary
        stops = [s for s in leaves if s["mode"] == name]
        mode["segments"] = segments(stops, samples, budgets["cgroup_v2"])
        modes[name] = mode
        records[name] = {r["case"]: r for r in samples}
        for r in samples:
            answer = answers.get(r["case"])
            expected = compare(r, answer if isinstance(answer, list) else None)
            pair = agreement(records["http"][r["case"]], r) if name == "ids" and "http" in records else None
            require(r["reference"] == expected and r.get("cross_mode") == pair, "in-run comparison")
    require(same(coverage(selected, records), summary), "candidate coverage")
    return modes, budgets


def header(suite, graph, jena):
    return dict(format="wdbench-typed-v1", suite=suite, manifest_sha256=SUPPORT[suite + "_manifest_sha256"],
                graph=graph, hdt_sha256=SUPPORT["hdt_sha256"],
                mapping_sha256=SUPPORT["mapping_sha256"] if graph == DERIVED else None,
                base_sha256=SUPPORT["index_sha256"] if jena else STORE, limits=LIMITS)


def pack(root, prior=None):
    inputs = {}

    def read(name):
        raw = (root / name).read_bytes()
        inputs[name] = digest(raw)
        if name.endswith(".jsonl"):
            require(raw.endswith(b"\n"), "unterminated attempts")
            return [parse(line) for line in raw.splitlines()]
        return parse(raw)

    jena = (root / "reference.json").exists()
    require(jena != (root / "receipt.json").exists(), "expected exactly one campaign")
    meta = read("reference.json" if jena else "receipt.json")
    selected, graph = common(meta, jena)
    rows = read("samples.jsonl")
    if jena:
        require(prior is None, "unexpected reference")
        modes, budgets = reference(meta, rows, selected, graph)
    else:
        if prior is not None:
            validate(prior)
            inputs["reference.json"] = prior["inputs_sha256"]["reference.json"]
        modes, budgets = candidate(meta, rows, selected, read("cgroups.jsonl"), read("coverage.json"), prior)
    output = dict(header(meta["suite"], graph, jena), modes=modes, budgets=budgets, inputs_sha256=inputs)
    validate(output)
    return output


def fingerprint(value):
    return (isinstance(value, list) and len(value) == 2 and uint(value[0]) and value[0] <= LIMITS["max_rows"]
            and sha(value[1]))


def resources(mode, keys):
    require(len(mode["segments"]) == mode["starts"], "missing worker segment")
    ends = {}
    positions = {k: i for i, k in enumerate(keys)}
    previous = -1
    for segment in mode["segments"]:
        last, reason = segment["last"], segment["reason"]
        require(segment.keys() == {"last", "reason", *METRICS} and positions[last] > previous, "segment order")
        previous = positions[last]
        require(all(uint(segment[k]) or (k in ("pgmajfault", "read_bytes") and segment[k] is None)
                    for k in METRICS) and segment["peak_bytes"] > 0, "invalid accounting")
        require((reason == "worker_oom") == (segment["oom_kill"] > 0), "OOM accounting")
        if reason == "complete":
            require(last == keys[-1], "premature clean exit")
        else:
            require(reason in ABORTS and mode["outcomes"][last] == reason, "unbound worker abort")
        ends[last] = reason
    require(previous == len(keys) - 1, "unterminated worker")
    for key, status in mode["outcomes"].items():
        if isinstance(status, str) and status in ABORTS - {"oversized_bytes"}:
            require(ends.get(key) == status, "missing worker abort")


def validate(data):
    """Check the public schema again before any comparison, including a strict field allowlist."""
    keys = [c.key for c in ordered(data["suite"])]
    modes, budgets, inputs = data["modes"], data["budgets"], data["inputs_sha256"]
    jena = list(modes) == ["jena"]
    graph = data["graph"]
    require(graph == DERIVED or (jena and graph == ORIGINAL), "graph identity")
    fixed = header(data["suite"], graph, jena)
    require(data.keys() == {*fixed, "budgets", "modes", "inputs_sha256"} and
            all(data[k] == v for k, v in fixed.items()), "public header")
    if jena:
        files = {"samples.jsonl", "reference.json"}
        require(budgets.keys() == {"heap_mib"} and uint(budgets["heap_mib"], 1), "reference budget")
    else:
        files = {"samples.jsonl", "receipt.json", "coverage.json", "cgroups.jsonl"}
        if "reference.json" in inputs:
            files.add("reference.json")
        require(list(modes) in (["http"], ["ids"], ["http", "ids"]), "worker modes")
        controls = budgets["cgroup_v2"]
        require(budgets.keys() == {"cache_mib", "memory_mib", "cgroup_v2", "rayon_num_threads"} and
                uint(budgets["cache_mib"], 1) and uint(budgets["memory_mib"], 1) and
                re.fullmatch(r"[1-9][0-9]{0,5}", budgets["rayon_num_threads"]), "candidate budget")
        require(all(uint(v) for v in controls.values()) and controls["memory.max"] > 0 and
                controls == {"memory.max": controls["memory.max"], "memory.swap.max": 0, "memory.oom.group": 1},
                "cgroup isolation")
    require(inputs.keys() == files and all(sha(v) for v in inputs.values()), "input identities")
    for mode in modes.values():
        fields = {"worker_sha256", "starts", "outcomes"} | (set() if jena else {"segments"})
        require(mode.keys() == fields and sha(mode["worker_sha256"]) and uint(mode["starts"], 1)
                and mode["starts"] <= len(keys) and list(mode["outcomes"]) == keys, "mode identity or attempt order")
        for value in mode["outcomes"].values():
            if isinstance(value, str):
                require(value in FAILURES and not (jena and value == "worker_oom"), "unknown failure")
            else:
                require(fingerprint(value), "malformed fingerprint")
        if jena:
            restarts = sum(mode["outcomes"][k] in ("client_timeout", "transport_error") for k in keys[:-1])
            require(mode["starts"] == 1 + restarts, "reference restarts")
        else:
            resources(mode, keys)
