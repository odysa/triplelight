"""Read serialized run.py outputs. Keep the manifest, even when a worker stopped early."""

from collections import Counter
from dataclasses import dataclass
import json
import math
import re
from pathlib import Path
from uuid import UUID

from audit_pack import ABORTS, FAILURES, SUPPORT, encoded, ordered, parse, require, same, sha, uint
from dispatch import COUNTERS, STRATEGIES, batches
from prepare import FILES, REVISION, digest
from run import ISOLATED_BNODES, agreement, coverage, graph
from worker import (ANCHOR_POLICIES, CRJ_MODIFIERS, DISJOINT_POLICIES, MODIFIER_FIELDS,
                    PHYSICAL_AXES, SUBSET_CONTROLS, check_chain)


@dataclass
class Run:
    mode: str
    protocol: dict
    inputs: dict
    samples: dict
    segments: list
    dispatch: dict | None


class Files:
    def __init__(self, root):
        self.root = Path(root)
        self.hashes = {}

    def read(self, name):
        data = (self.root / name).read_bytes()
        self.hashes[name] = digest(data)
        if name.endswith(".jsonl"):
            require(not data or data.endswith(b"\n"), f"truncated {name}")
            return [parse(line) for line in data.splitlines()]
        return parse(data)


def protocol(meta, selected):
    source = {k: meta[k] for k in ("source_commit", "source_sha256", "suite", "query_sha256")}
    manifest = digest(encoded(source))
    if meta["suite"] == "subset":
        from paired_cases import FULL, PINS, check_reference, validate
        validate(meta["panel"], meta["query_sha256"])
        check_reference(meta)
        require(meta["format"] == "wdbench-subset-v1" and meta["phase"] == "timing"
                and meta["requested_anchor"] == meta.get("crj_anchor", "baseline")
                and meta["case_list_sha256"] == PINS[meta["panel"]] and meta["full_manifest_sha256"] == FULL
                and meta["source_commit"] == REVISION and meta["source_sha256"] == {k: v[1] for k, v in FILES.items()},
                "unrecognized subset or diagnostic clocks")
    else:
        require(manifest == SUPPORT[meta["suite"] + "_manifest_sha256"], "different query manifest")
    require(list(meta["query_sha256"]) == [case.key for case in selected], "different query order")
    boot = meta["boot"]
    require(isinstance(boot, str) and str(UUID(boot)) == boot and UUID(boot).int, "missing or invalid boot")
    require(all(meta[k] == v for k, v in graph(False).items())
            and meta["expected_triples"] == SUPPORT["expected_triples"]
            and sha(meta["manifest_sha256"]) and meta["stats"] is False, "unexpected graph or stats")
    require(meta["graph_check"] == "cardinality only" and "http_drain" not in meta, "different worker protocol")
    require(all(uint(meta[k], 1) for k in ("memory_mib", "cache_mib", "max_rows", "max_bytes"))
            and all(type(meta[k]) in (int, float) for k in ("timeout_s", "grace_s"))
            and meta["timeout_s"] > 0 and meta["grace_s"] >= 0, "invalid limits")
    threads = meta["rayon_num_threads"]
    require(threads is None or (isinstance(threads, str) and re.fullmatch(r"[1-9][0-9]*", threads)),
            "invalid worker thread control")
    require(math.isfinite(meta["timeout_s"] + meta["grace_s"])
            and (meta["timeout_s"] + meta["grace_s"]) * 1e9 < 1 << 64, "invalid wall horizon")
    if "cgroup_v2" in meta:
        limits = meta["cgroup_v2"]
        require(isinstance(limits, dict) and uint(limits.get("memory.max"), 1) and same(limits, {
            "memory.max": limits["memory.max"], "memory.swap.max": 0, "memory.oom.group": 1,
        }), "invalid worker isolation")
    require(meta.get("blank_node_check") in (None, ISOLATED_BNODES), "unknown blank-node protocol")
    if "reference_sha256" in meta:
        require(sha(meta["reference_sha256"]) and meta["reference_variant"] in (meta["graph_variant"], "original-hdt")
                and meta["cross_variant"] is (meta["reference_variant"] != meta["graph_variant"]), "reference binding")
    else:
        require("reference_variant" not in meta and "cross_variant" not in meta, "missing reference digest")
    controls = {k: meta[k] for k in (
        "suite", "dataset", "graph_variant", "manifest_sha256", "system", "kernel", "rayon_num_threads",
        "timeout_s", "grace_s", "cache_mib", "memory_mib", "max_rows", "max_bytes",
    )}
    if meta["suite"] == "subset":
        controls.update(panel=meta["panel"], case_list_sha256=meta["case_list_sha256"])
    for key in ("timeout_s", "grace_s"):
        controls[key] = float(controls[key])
    controls.update({k: meta.get(k) for k in (
        "blank_node_check", "reference_sha256", "reference_variant", "cross_variant", "cgroup_v2",
    )})
    return dict(controls, query_manifest_sha256=manifest, boot_sha256=digest(meta["boot"].encode()))


def answer(row):
    if row["status"] == "ok":
        return (*row["typed"], row.get("blank_nodes", 0))
    return None


def check_attempt(meta, row):
    mode, status, reference = row["mode"], row["status"], row["reference"]
    require(uint(row["wall_ns"], 1) and uint(row["start"], 1), "invalid request wall time or worker")
    aborted = row.get("aborted", False)
    require(type(aborted) is bool and (not aborted or status in ABORTS)
            and (status not in ABORTS - {"oversized_bytes"} or aborted), "abort status")
    require(("cgroup" in row) == ("cgroup_v2" in meta), "missing or unexpected cgroup counters")
    native = mode + "_ns"
    require(("http_ns" if mode == "ids" else "ids_ns") not in row
            and (native not in row or (uint(row[native]) and row[native] <= row["wall_ns"])), "invalid native clock")
    if "blank_nodes" in row:
        require(status == "ok" and meta.get("blank_node_check") == ISOLATED_BNODES
                and uint(row["blank_nodes"], 1), "invalid isolated blank count")
    if status != "ok":
        require(status in FAILURES and reference == "incomplete" and "typed" not in row, "inconsistent failure")
        return
    require(uint(row.get(native), 1), "invalid complete clock")
    count, fingerprint = row["typed"]
    require(sha(fingerprint) and uint(count) and count <= meta["max_rows"]
            and uint(row["bytes"], 1) and row["bytes"] <= meta["max_bytes"], "invalid typed result")
    require(row.get("blank_nodes", 0) <= count, "more isolated blanks than result rows")
    require(mode != "ids" or (uint(row["id_rows"]) and row["id_rows"] == count), "ID count mismatch")
    if meta.get("panel") in ("reference-limits", "ids-tail") and "reference_sha256" in meta:
        require(reference in {"match", "mismatch"}, "missing V3 verdict")
    require(reference == "unverified" or (reference in {"match", "mismatch"} and "reference_sha256" in meta),
            "unbound reference verdict")


def diagnostics(files, meta, rows):
    require(len(meta["binaries"]) == 1 and meta["crj"] in STRATEGIES, "diagnostic mode")
    records = files.read("crj.jsonl")
    bound = dict(files.hashes)
    require(files.read("crj-checksums.json") == bound, "unbound dispatch log")
    require([r["id"] for r in records] == [r["case"] for r in rows], "different dispatch order")
    result = {}
    for record in records:
        lines = (json.dumps(batch).encode() + b"\n" for batch in record["batches"])
        result[record["id"]] = list(batches(lines, meta["crj"]))
    return result


def dispatch_metrics(events):
    rows = [b for group in events.values() for b in group]
    counts = {}
    for key in (*COUNTERS, "probe_ns", "counts", "probes", "peak_bytes"):
        values = [r[key] for r in rows if key in r]
        require(all(uint(v) for v in values), "invalid dispatch counter")
        if values:
            counts[key] = dict(observed=len(values), max=max(values), total=None if key == "peak_bytes" else sum(values))
    return dict(attempted=len(events), with_batches=sum(bool(v) for v in events.values()),
                batches=len(rows), eligible=sum(r["eligible"] for r in rows), fallback=sum(r["fallback"] for r in rows),
                reasons=Counter(r["reason"] for r in rows), strategies=Counter(r["strategy"] for r in rows),
                counters=counts)


def strategy(meta, diagnostic):
    """Only compare settings the two WDBench runners actually expose."""
    require(not meta.get("trace_plan") and meta.get("dispatch_log", False) is diagnostic,
            "use --dispatch only for --dispatch-log outputs")
    if meta["suite"] != "subset":
        require("phase" not in meta and "panel" not in meta, "unexpected phase or panel")
    if "crj" in meta:
        require(meta["crj"] in STRATEGIES and "dispatch_log" in meta, "unrecognized CRJ strategy")
        require(diagnostic or meta["crj"] not in ("observe", "observe-order"), "observer cannot be timed")
    else:
        require("dispatch_log" not in meta and not diagnostic, "missing CRJ strategy")
    require("crj_tape" not in meta, "private diagnostics cannot be timed")
    modifiers = {MODIFIER_FIELDS[k]: modes for k, modes in CRJ_MODIFIERS.items()}
    for name, choices in modifiers.items():
        if name in meta:
            require(meta.get("crj") in ("auto", "meeting") and
                    (meta[name] in choices or (meta["suite"] != "subset" and name != "crj_bridge"
                                               and meta[name] is None)), "invalid CRJ modifier")
    for name, choices in SUBSET_CONTROLS.items():
        if name in meta:
            require(meta["suite"] == "subset" and meta[name] in choices, "invalid subset control")
    if "physical" in meta:
        controls = meta["physical"]
        require(isinstance(controls, dict) and controls and all(
            axis in PHYSICAL_AXES and value in PHYSICAL_AXES[axis] for axis, value in controls.items()
        ), "invalid physical controls")
    check_chain(meta.get("memory_chain"), meta.get("physical", {}).get("chain"))
    require("crj_anchor" not in meta or meta["crj_anchor"] in ANCHOR_POLICIES, "unknown anchor policy")
    if "crj_disjoint" in meta:
        require(meta["suite"] == "subset" and meta["crj_disjoint"] in DISJOINT_POLICIES,
                "invalid disjoint control")
    keys = ("crj", *modifiers, *SUBSET_CONTROLS, "crj_anchor", "physical", "crj_disjoint")
    return {key: meta[key] for key in keys if meta.get(key) is not None}


def load(root, diagnostic=False):
    files = Files(root)
    meta = files.read("receipt.json")
    modes = list(meta["binaries"])
    require(modes in (["http"], ["ids"], ["http", "ids"]) and all(sha(v) for v in meta["binaries"].values()),
            "invalid worker modes")
    if meta["suite"] == "subset":
        selected = [c for c in ordered("full") if c.key in meta["query_sha256"]]
    else:
        selected = ordered(meta["suite"])
    controls = protocol(meta, selected)
    policies = strategy(meta, diagnostic)
    if not diagnostic:
        require(not any((files.root / name).exists() for name in ("crj.jsonl", "crj-checksums.json")),
                "unexpected dispatch files in timed campaign")
    rows = files.read("samples.jsonl")
    require(all("trace" not in r for r in rows), "diagnostic samples cannot be timed")
    events = diagnostics(files, meta, rows) if diagnostic else None
    expected = [(mode, c.key) for mode in modes for c in selected]
    require([(r["mode"], r["case"]) for r in rows] == expected[:len(rows)], "missing, extra or reordered attempt")
    records = {mode: {} for mode in modes}
    for row in rows:
        mode, key = row["mode"], row["case"]
        check_attempt(meta, row)
        cross = agreement(records["http"][key], row) if mode == "ids" and "http" in modes else None
        require(row.get("cross_mode") == cross, "incorrect cross-mode verdict")
        records[mode][key] = row
    require(same(files.read("coverage.json"), coverage(selected, records)), "coverage differs from samples")
    leaves = []
    if "cgroup_v2" in meta and (rows or (files.root / "cgroups.jsonl").exists()):
        leaves = files.read("cgroups.jsonl")
        require(all(r["mode"] in modes and same(r["controls"], meta["cgroup_v2"]) for r in leaves),
                "cgroup controls differ")
    if meta["suite"] == "subset":
        bound = dict(files.hashes)
        summary = files.read("summary.json")
        modifiers = {k: policies[k] for k in MODIFIER_FIELDS.values() if k in policies}
        require(summary.get("requested_modifiers") == (modifiers or None), "unbound subset modifiers")
        require(summary["inputs_sha256"] == bound and summary["phase"] == "timing"
                and summary["panel"] == meta["panel"] and summary["format"] == meta["format"]
                and summary["requested_anchor"] == meta["requested_anchor"]
                and summary.get("requested_disjoint") == meta.get("crj_disjoint")
                and summary["requested_crj"] == meta.get("crj") and summary.get("requested_physical") == meta.get("physical")
                and summary["assigned_per_mode"] == len(selected)
                and summary["all_attempted"] is (len(rows) == len(expected)), "unbound subset timing ledger")
    for mode in modes:
        segments = [leaf for leaf in leaves if leaf["mode"] == mode]
        if "cgroup_v2" in meta:
            require([s["start"] for s in segments] == list(range(1, len(segments) + 1)), "worker order")
            for row in records[mode].values():
                require(row["start"] <= len(segments), "missing worker segment")
                peak = row["cgroup"]["peak_bytes"]
                require(uint(peak, 1) and peak <= segments[row["start"] - 1]["final"]["peak_bytes"],
                        "inconsistent peak")
        samples = {c.key: records[mode].get(c.key) for c in selected}
        inputs = dict(sha256=files.hashes, worker_sha256=meta["binaries"][mode], strategy=policies)
        yield Run(mode, controls, inputs, samples, segments, events)
