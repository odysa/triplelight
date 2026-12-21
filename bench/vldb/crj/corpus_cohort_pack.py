#!/usr/bin/env python3
"""Bind real CRJ subgroup trials to the full sweep and allowlist their evidence."""
import argparse
from collections import defaultdict
from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from check_trials import inspect
import corpus
import corpus_controls as v2
import corpus_pack as cp
from corpus_pack import POLICIES, RESULTS, digest, encoded, parse, pinned, require, same, sha, uint, wd
from replay_campaign import check_logs
from trials import schedule

PRODUCT_SOURCE = "acdd32fcdbd980f8144031c33d88f603a2609b99"
PRODUCTS_HASH = "2b6ad0e524bb2e34028519fd1a32981831e10c35a3d858903d11ef568a8dc093"
AUDIT_QUERIES = "3be9ad709ddeaf2c4a0edc6aa2dffb0d0341eb3dd9fa1cabf727228f966262f9"
PRODUCTS = RESULTS / "crj-products-v1/campaign.json"
SOURCES = {**corpus.SOURCES, **v2.SOURCES, "crj2": PRODUCT_SOURCE}
TAGS = {f"{phase}-crjmain-{'crj2' if phase == 'answers' else 'crj1'}-{mode}": (phase, mode)
        for phase in ("audit", "timing", "answers") for mode in ("ids", "http")}
AGE_DESIGNS = {"first124": ["c2rpqs/124"], "after234": ["c2rpqs/234", "c2rpqs/124"]}
AGE_TAGS = {f"{phase}-crjmain-crj1-{mode}": (phase, mode)
            for phase in AGE_DESIGNS for mode in ("http", "ids")}
AGE_PREPARATION = "cc3d33d8c5f6fdfe78dba9917c78e730309b80813075df8830b89642bc7a9f1a"
LEVELS = {"current_bytes", "peak_bytes", "anon_bytes", "file_bytes"}
DELTAS = {"pgmajfault", "read_bytes", "max_events", "oom", "oom_kill"}


def contract(tag, observer):
    if tag in AGE_TAGS:
        phase, mode = AGE_TAGS[tag]
        keys = list(AGE_DESIGNS[phase])
        _, options = contract("timing-crjmain-crj1-" + mode, observer)
        # The age driver writes a compact JSON array followed by one newline.
        options["dataset"]["cohort_sha256"] = digest((json.dumps(keys, separators=(",", ":")) + "\n").encode())
        options["runs"] = 3
        return keys, options
    extended = tag in v2.TAGS
    phase, mode = (v2.TAGS if extended else TAGS)[tag]
    if extended:
        selection = "extra-v2.json" if phase in ("additional", "filtered") else "all-v2.json"
        keys = v2.inputs(observer)[selection]
    elif phase == "audit":
        keys = pinned(RESULTS / "crj-reference/static.json", cp.observe.STATIC_SHA256)["selection"]
        keys = list(keys)
    else:
        keys = [k for k, batches in observer["observations"].items() if any(b["eligible"] for b in batches)]
    answer = phase == "answers"
    arms = ["main", *POLICIES, "matching"] if answer else ["main", "disabled", *POLICIES]
    if extended:
        arms = list(v2.ARMS[phase])
        binaries = v2.workers()
    else:
        campaign = pinned(PRODUCTS, PRODUCTS_HASH) if answer else pinned(corpus.TRAINING, corpus.TRAINING_HASH)
        binaries = campaign["binaries"]
    diagnostic = phase not in ("timing", "filtered")
    options = trial_options(keys, mode, arms, diagnostic, answer, binaries[mode], observer["kernel"])
    if extended:
        options["policy_controls"] = {arm: v2.policy(arm) for arm in arms}
    return keys, options


def trial_options(keys, mode, arms, diagnostic, expanded, workers, kernel):
    order = [[0, arm] for arm in arms] if diagnostic else list(map(list, schedule(arms, 2)))
    options = dict(format="crj-trials-v1", mode=mode, expected_triples=wd.SUPPORT["expected_triples"],
                   dataset=dict(dataset=wd.SUPPORT["dataset"], graph_variant=wd.DERIVED,
                                mapping_sha256=wd.SUPPORT["mapping_sha256"], source_hdt_sha256=wd.SUPPORT["hdt_sha256"],
                                cohort_sha256=digest(encoded(keys))),
                   kernel=kernel, binaries=workers, store=wd.STORE,
                   cache_mib=6144, memory_mib=1024, stats=False, threads=4,
                   max_rows=1_000_000 if expanded else 100_000, max_bytes=(512 if expanded else 32) << 20,
                   timeout_s=180 if expanded else 60, grace_s=2, tick_hz=100, cgroup_v2=cp.BUDGETS["cgroup_v2"],
                   runs=1, warmups=0, diagnostics=diagnostic, schedule=order,
                   factor_policy={"matching": "matching"} if "matching" in arms else {})
    return options


def members(options):
    names = {"manifest.json", "samples.jsonl", "cgroups.jsonl", "complete.json"}
    if options["diagnostics"]:
        for i, (_, arm) in enumerate(options["schedule"]):
            names.add(f"events-{i}.jsonl")
            names.update(f"{name}-{i}.jsonl" for name in v2.streams(options, arm))
    return names


def manifest(m, keys, options, observer=None):
    require(m.keys() == options.keys() | {"boot_sha256", "timestamp", "query_sha256"}
            and same({k: m[k] for k in options}, options), "different subgroup configuration")
    queries = m["query_sha256"]
    require(list(queries) == keys, "subgroup order")
    if len(keys) == 28:
        require(digest(encoded(queries)) == AUDIT_QUERIES, "frozen query digests")
    if "policy_controls" in options:
        checked = v2.inputs(observer)["checked-v2.json"]
        require(all(queries[k] == checked["query_sha256"][k] for k in keys), "extended query hashes")
    else:
        links = pinned(cp.LINKS, cp.LINKS_HASH)
        active = links["query_sha256"]
        expected = keys if keys in AGE_DESIGNS.values() else active
        require(all(queries[k] == active[k] for k in expected), "active query hashes")
    date = datetime.strptime(m["timestamp"], "%Y-%m-%dT%H:%M:%SZ")
    require(date.strftime("%Y-%m-%dT%H:%M:%SZ") == m["timestamp"], "invalid subgroup timestamp")
    return int(date.replace(tzinfo=timezone.utc).timestamp())


def group_metrics(data, delta):
    counters = {k + "_delta" for k in DELTAS} if delta else DELTAS
    require(data.keys() == LEVELS | counters and all(uint(data[k]) for k in LEVELS) and
            all(data[k] is None or uint(data[k]) for k in counters), "invalid cgroup counters")


def batch_envelope(row, arm, settings, extra_fields, extra_fallbacks):
    fields = cp.BATCH_FIELDS | {"counts", "probe_ns", "peak_bytes", "trace_omitted"} | extra_fields
    strategies = {"paired", "hub"} if arm == "matching" else {arm}
    if settings:
        fields.update(("pruned_edges", "gap_hits", "walk_hits"))
        if settings["crj"] == "auto":
            strategies = {"auto", "meeting", "paired", "hub", "two"}
        else:
            strategies = {settings["crj"]}
    require(row.keys() == fields, "unexpected batch fields")
    require(arm not in ("main", "disabled") and row["strategy"] in strategies and row["trace_omitted"] is False,
            "unattributed batch")
    reasons = {"capacity", "policy", "staging"} if settings else {"capacity", "policy"}
    reasons.update(extra_fallbacks)
    fallback = row["reason"] in reasons
    require(row["reason"] in cp.observe.REASONS | reasons
            and row["fallback"] is fallback and row["eligible"] is (fallback or row["reason"] == "eligible"),
            "invalid fallback")
    boolean = {"eligible", "plus", "inverse", "predicate_known", "fallback", "trace_omitted"}
    numeric = row.keys() - boolean - {"strategy", "reason"}
    require(all(type(row[k]) is bool for k in boolean) and all(uint(row[k]) for k in numeric)
            and row["v"] == 1 and row["edges"] <= row["events"], "invalid event counters")
    if not row["eligible"]:
        require(not any(row[k] for k in ("edges", "seeks", "events", "rounds", "counts")), "unattributed work")


def check_batch(row, arm, settings=None):
    batch_envelope(row, arm, settings, set(), set())
    strategy = row["strategy"]
    if row["eligible"] and not row["fallback"] and arm != "matching" and strategy not in ("hub", "two"):
        multiplier = 2 if strategy in ("paired", "meeting", "independent") else 1
        require(row["events"] == multiplier * row["rounds"], "unfinished round")


def exit_code(value):
    return value is None or (type(value) is int and -255 <= value <= 255)


def sample_envelope(row, m, streams):
    fields = {"block", "worker", "arm", "repeat", "id", "status", "wall_ns", "start", "cgroup"}
    if m["diagnostics"]:
        fields.add("batches")
    fields.update(name + "_stats" for name in streams)
    clock = m["mode"] + "_ns"
    numeric = {clock, "id_rows", "cpu_ticks", "hwm_bytes", "bytes", "observed_rows", "http_status"}
    require(fields <= row.keys() <= fields | numeric | {"typed", "worker_exit", "aborted"}
            and all(uint(row[k]) for k in numeric & row.keys())
            and all(uint(row[k]) for k in ("repeat", "block", "worker"))
            and uint(row["wall_ns"], 1) and exit_code(row.get("worker_exit")), "unsafe sample")
    status = row["status"]
    aborted = row.get("aborted", False)
    require(type(aborted) is bool and status in wd.FAILURES | {"ok"} and
            (not aborted or status in wd.ABORTS) and ("worker_exit" in row) == aborted, "worker status")
    group_metrics(row["cgroup"], True)
    if status == "ok":
        n, h = row["typed"]
        require(isinstance(row["typed"], list) and uint(n) and n <= m["max_rows"] and sha(h)
                and 0 < row["bytes"] <= m["max_bytes"] and 0 < row[clock] <= row["wall_ns"]
                and (m["mode"] != "ids" or n == row["id_rows"]), "invalid complete answer")
    else:
        require("typed" not in row, "partial fingerprint")
    if m["diagnostics"]:
        require(isinstance(row["batches"], list), "missing diagnostic records")


def sample(row, m):
    streams = v2.streams(m, row["arm"])
    sample_envelope(row, m, streams)
    if m["diagnostics"]:
        settings = m.get("policy_controls", {}).get(row["arm"])
        for b in row["batches"]:
            check_batch(b, row["arm"], settings)
        for name in streams:
            v2.stats(name, row[name + "_stats"], settings)


def workers(m, groups, leaves):
    offset, output = 0, defaultdict(list)
    for i, (_, arm) in enumerate(m["schedule"]):
        # A worker can abort midway through multiple attempts on the same query.
        rows = [dict(r, case=(r["id"], r["repeat"])) for r in groups[i]]
        start = 1
        for row in rows:
            require(uint(row["start"]) and row["start"] == start, "worker restart order")
            start += int(row.get("aborted", False))
        stops = leaves[offset:offset + rows[-1]["start"]]
        for leaf in stops:
            require(leaf.keys() == {"mode", "start", "reason", "worker_exit", "controls", "ready", "final"}
                    and leaf["mode"] == m["mode"] and exit_code(leaf["worker_exit"]), "worker ledger")
            group_metrics(leaf["ready"], False)
            group_metrics(leaf["final"], False)
        parts = wd.segments(stops, rows, m["cgroup_v2"])
        require(len(parts) == rows[-1]["start"], "missing worker")
        outcomes = {r["case"]: r.get("typed", r["status"]) for r in rows}
        require(len(outcomes) == len(rows), "repeated slot")
        wd.resources(dict(segments=parts, starts=len(parts), outcomes=outcomes), list(outcomes))
        output[arm].extend(parts)
        offset += len(parts)
    require(offset == len(leaves), "extra worker segment")
    return output


def validate(run, tag, observer):
    keys, options = contract(tag, observer)
    files = run["files"]
    expected = {"format", "tag", "archive_sha256", "boot_sha256", "trial_boot_sha256", "utc_seconds", "files"}
    if tag in AGE_TAGS:
        expected.add("prepared_sha256")
        require(run["prepared_sha256"] == AGE_PREPARATION, "different trial preparation")
    if tag in v2.TAGS:
        expected.add("transfer_sha256")
        v2.check_preparation(run["transfer_sha256"])
    require(run.keys() == expected and run["format"] == "crj-cohort-v1" and run["tag"] == tag
            and files.keys() == members(options) and sha(run["archive_sha256"]) and sha(run["trial_boot_sha256"])
            and run["boot_sha256"] == observer["boot_sha256"], "invalid cohort identity")
    meta = parse(files["manifest.json"])
    stamp = manifest(meta, keys, options, observer)
    require(meta["boot_sha256"] == run["trial_boot_sha256"] and stamp == run["utc_seconds"]["receipt"],
            "trial boot or time")
    complete = parse(files["complete.json"])
    require(complete.keys() == {"counts", "digests"} and complete["digests"].keys() == files.keys() - {"complete.json"}
            and all(k in wd.FAILURES | {"ok"} and uint(n, 1) for k, n in complete["counts"].items()), "receipt")
    for name, raw in files.items():
        if name.endswith(".jsonl"):
            require(not raw or raw.endswith("\n"), "partial JSONL")
            for line in raw.splitlines():
                parse(line)
    with TemporaryDirectory() as scratch:
        root = Path(scratch)
        for name, raw in files.items():
            (root / name).write_bytes(raw.encode())
        _, arms = inspect(root)
        if meta["diagnostics"]:
            check_logs(root, arms)
    if tag in v2.TAGS:
        v2.validate_references(arms, v2.inputs(observer)["checked-v2.json"]["answers"])
    groups = defaultdict(list)
    elapsed = 0
    for rows in arms.values():
        for r in rows:
            sample(r, meta)
            groups[r["worker"]].append(r)
            elapsed += r["wall_ns"]
    cp.check_windows(run["utc_seconds"], elapsed)
    leaves = [parse(line) for line in files["cgroups.jsonl"].splitlines()]
    return meta, arms, workers(meta, groups, leaves)


def private_archive(root, tag, observer, expected, sources, packages=None):
    folder = root / tag
    require({p.name for p in folder.iterdir()} == expected, "subgroup file set")
    files = {k: (folder / k).read_bytes() for k in sorted(expected)}
    contents = {f"{tag}/{name}": raw for name, raw in files.items()}
    contents[f"{tag}.json"] = (root / f"{tag}.json").read_bytes()
    signature = cp.transfer(root, tag, contents)
    log = (root / f"{tag}.log").read_text()
    require(cp.one(log, rf"^([0-9a-f]{{64}})  {tag}\.tar\.gz$") == signature, "remote archive checksum")
    receipt = (root / corpus.OBSERVER / "receipt.json").read_bytes()
    require(digest(receipt) == observer["evidence"]["inputs_sha256"]["receipt.json"], "changed observer")
    meta = parse(receipt)
    trial = parse(files["manifest.json"])
    _, main, release, mode = tag.split("-")
    for role, label in (("main", main), ("release", release)):
        installed = cp.build(root, label)
        require(installed["source"] == sources[label] and installed["workers"][mode] == trial["binaries"][role],
                "wrong subgroup build")
        if packages is not None:
            require(installed["package_sha256"] == packages[label], "wrong subgroup package")
    require(all(meta["query_sha256"][k] == v for k, v in trial["query_sha256"].items()), "query binding")
    stamp = datetime.strptime(trial["timestamp"], "%Y-%m-%dT%H:%M:%SZ")
    times = {"receipt": int(stamp.replace(tzinfo=timezone.utc).timestamp())}
    for kind, key in (("starting", "started"), ("done", "complete")):
        date = cp.one(log, rf"^{kind} {tag} (.+)$")
        times[key] = int(datetime.strptime(date, "%a %b %d %H:%M:%S UTC %Y").replace(tzinfo=timezone.utc).timestamp())
    # The two existing protocols hash boot_id with different newline handling.
    out = dict(format="crj-cohort-v1", tag=tag, archive_sha256=signature,
               boot_sha256=digest(meta["boot"].encode()), trial_boot_sha256=digest((meta["boot"] + "\n").encode()),
               utc_seconds=times, files={k: raw.decode() for k, raw in files.items()})
    return out


def pack(root, tag, observer):
    _, options = contract(tag, observer)
    out = private_archive(root, tag, observer, members(options), SOURCES)
    if tag in AGE_TAGS:
        out["prepared_sha256"] = digest((root / "trials.ready").read_bytes())
    if tag in v2.TAGS:
        out["transfer_sha256"] = v2.preparation(root)
    validate(out, tag, observer)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("campaign", type=Path)
    parser.add_argument("public", type=Path)
    parser.add_argument("tags", nargs="+", choices=(*TAGS, *AGE_TAGS, *v2.TAGS))
    args = parser.parse_args()
    data, _ = corpus.load(args.public)
    for tag in args.tags:
        group = "worker-age" if tag in AGE_TAGS else "extensions" if tag in v2.TAGS else "cohorts"
        folder = args.public / group
        folder.mkdir(exist_ok=True)
        cp.publish(folder, tag, pack(args.campaign, tag, data[corpus.OBSERVER]))


if __name__ == "__main__":
    main()
