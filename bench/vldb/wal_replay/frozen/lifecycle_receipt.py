#!/usr/bin/env python3
"""Pack or independently verify a Jena lifecycle receipt with Python's standard library."""
import argparse
from collections import Counter
from datetime import datetime
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
from statistics import median
import sys
import zlib


STAGES = ("scan", "wal", "compact", "reopen")
COUNTS = ("Completed", "Timeout", "OOM", "Error", "Wrong")
INTEGER = "http://www.w3.org/2001/XMLSchema#integer"
QUERIES = {
    "foreground.rq": ("SELECT (COUNT(*) AS ?n) (SUM(?v) AS ?total) WHERE { ?s <urn:lifecycle:score> ?v "
                      "FILTER (?v >= 32 && ?v < 64) }"),
    "audit.rq": "SELECT ?s ?v WHERE { ?s <urn:lifecycle:score> ?v FILTER (?v < 0 || ?v >= 1024) }",
}


def require(ok, why):
    if not ok:
        raise ValueError(why)


def keys(obj, required, optional=""):
    want = set(required.split())
    require(type(obj) is dict and want <= obj.keys() <= want.union(optional.split()), "unexpected report fields")


def natural(n):
    return type(n) is int and n >= 0


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def same(x, y, why):
    # Type-sensitive equality rejects True == 1, in particular for failure counts.
    require(encoded(x) == encoded(y), why)


def parse(data):
    def unique(pairs):
        obj = dict(pairs)
        require(len(obj) == len(pairs), "duplicate JSON key")
        return obj

    obj = json.loads(data, object_pairs_hook=unique)
    encoded(obj)  # also reject infinities and NaN
    return obj


def graph_size(settings):
    links = settings.get("links_per_item", 0) * settings["rows"]
    return settings["rows"] + 2 * settings["edits"] + links


def graph_inputs(settings):
    """Generate the exact byte streams without keeping the graph in memory."""
    def edge(subject, v):
        return f'<urn:lifecycle:{subject}> <urn:lifecycle:score> "{v}"^^<{INTEGER}> .'

    def pair(i, edited):
        values = (f"-{i+1}", f"-0{i+1}") if edited else (1024+2*i, 1025+2*i)
        return [edge(f"edit:{i}", value) for value in values]

    def nt(edited):
        for i in range(settings["rows"]):
            yield edge(f"item:{i}", i % 1024) + "\n"
        for i in range(settings["edits"]):
            for line in pair(i, edited):
                yield line + "\n"
        # Independently reconstruct each layer as a cyclic permutation.
        size, degree = settings["rows"], settings.get("links_per_item", 0)
        width, remainder = divmod(size, degree + 1)
        last = 0
        for layer in range(1, degree + 1):
            shift = layer * width + (layer * remainder) // (degree + 1)
            require(last < shift < size, "duplicate or reflexive link layer")
            last = shift
            for source in range(size):
                dest = source + shift
                if dest >= size:
                    dest -= size
                yield f"<urn:lifecycle:item:{source}> <urn:lifecycle:zz-link> <urn:lifecycle:item:{dest}> .\n"

    def updates():
        for i in range(settings["edits"]):
            old, new = " ".join(pair(i, False)), " ".join(pair(i, True))
            yield f"DELETE DATA {{ {old} }}; INSERT DATA {{ {new} }}\n"

    for name, text in QUERIES.items():
        yield name, [text]
    yield "updates.ru", updates()
    yield "input.nt", nt(False)
    yield "edited.nt", nt(True)


def inputs(settings, folder=None):
    hashes = {}
    for name, chunks in graph_inputs(settings):
        digest = sha256()
        stream = (folder / name).open("xb") if folder else None
        try:
            for chunk in chunks:
                block = chunk.encode("ascii")
                digest.update(block)
                if stream:
                    stream.write(block)
        finally:
            if stream:
                stream.close()
        hashes[name] = digest.hexdigest()
    return hashes


def signature(names, rows):
    names = sorted(names)
    digest = sha256(json.dumps(names).encode())
    for row in sorted(encoded([r[k] for k in names]) for r in rows):
        digest.update(b"\n" + row)
    return [len(rows), digest.hexdigest()]


def answer(body):
    """Only the public fixture vocabulary may enter an archive."""
    obj = parse(body)
    keys(obj, "head results")
    keys(obj["head"], "vars")
    keys(obj["results"], "bindings")
    names, rows = obj["head"]["vars"], obj["results"]["bindings"]
    require(type(names) is list and type(rows) is list and sorted(names) in (["n", "total"], ["s", "v"]),
            "SELECT columns")
    for row in rows:
        require(type(row) is dict and row.keys() == set(names), "incomplete binding")
        for k, term in row.items():
            if k == "s":
                keys(term, "type value")
                require(term["type"] == "uri" and re.fullmatch(r"urn:lifecycle:edit:[0-9]+", term["value"]),
                        "unexpected subject")
            else:
                keys(term, "type datatype value")
                require(term["type"] == "literal"
                        and re.fullmatch(r"http://www\.w3\.org/2001/XMLSchema#[a-zA-Z0-9]+", term["datatype"])
                        and re.fullmatch(r"[-+]?[0-9]+(?:\.[0-9]+)?", term["value"]), "unexpected literal")
    return signature(names, rows)


def references(report):
    settings = report["settings"]
    hashes = inputs(settings)
    edited = hashes.pop("edited.nt")
    same(report["inputs"], hashes, "input, update or query hash")
    blocks, rem = divmod(settings["rows"], 1024)
    tail = max(0, min(32, rem - 32))

    def number(v):
        return dict(type="literal", datatype=INTEGER, value=str(v))

    total = 1520 * blocks + tail * (63 + tail) // 2
    aggregate = dict(n=number(blocks * 32 + tail), total=number(total))
    oracle = {"foreground": signature(["n", "total"], [aggregate])}
    keys(report["jena"], "initial edited")
    for state, digest in (("initial", hashes["input.nt"]), ("edited", edited)):
        rows = []
        for i in range(settings["edits"]):
            values = (1024 + 2*i, 1025 + 2*i) if state == "initial" else (-1-i, f"-0{i+1}")
            for v in values:
                rows.append(dict(s=dict(type="uri", value=f"urn:lifecycle:edit:{i}"), v=number(v)))
        oracle[state] = signature(["s", "v"], rows)
        ref = report["jena"][state]
        keys(ref, "data_sha256 responses foreground audit")
        keys(ref["responses"], "foreground audit")
        require(ref["data_sha256"] == digest, "Jena graph hash")
        for query, key in (("foreground", "foreground"), ("audit", state)):
            same(answer(ref["responses"][query]), oracle[key], "Jena answer")
            same(ref[query], oracle[key], "Jena digest")
    same(oracle, report["expected"], "oracle")
    return oracle


def counts(statuses):
    counts = Counter(statuses)
    require(counts.keys() <= set(COUNTS), "unknown outcome")
    return dict(attempts=sum(counts.values()), **{key: counts[key] for key in COUNTS})


def windows(samples):
    # Linear sweep independent of the collector's binary search. Count a read
    # straddling two calls once, and endpoint-only contacts zero times.
    groups = {name: [] for name in ("first", "baseline", "concurrent", "post", "background", "overlap",
                                    "concurrent_without_overlap", "foreground", "audit")}
    writes = groups["background"]
    writes.extend(s for s in samples if s["kind"] == "write")
    cursor = 0
    for s in samples:
        if s["kind"] == "write":
            continue
        phase = s["phase"]
        if phase in ("before", "after"):
            groups["audit"].append(s)
            continue
        groups["foreground"].append(s)
        groups[phase].append(s)
        if phase == "concurrent":
            while cursor < len(writes) and writes[cursor]["end_ns"] <= s["start_ns"]:
                cursor += 1
            hit = cursor < len(writes) and s["end_ns"] > writes[cursor]["start_ns"]
            groups["overlap" if hit else "concurrent_without_overlap"].append(s)
    results = {}
    for name, seq in groups.items():
        summary = results[name] = counts(s["status"] for s in seq)
        elapsed = sorted(s["end_ns"] - s["start_ns"] for s in seq if s["status"] == "Completed")
        summary["at_least_100_completed"] = len(elapsed) >= 100
        for p in (50, 95, 99):
            summary[f"p{p}_ms"] = elapsed[(p * len(elapsed) - 1) // 100] / 1e6 if elapsed else None
    return results


def check_clock(row, last, limit=None):
    start, end = row["start_ns"], row["end_ns"]
    require(natural(start) and natural(end) and last <= start < end, "inverted or overlapping clock")
    require(limit is None or end <= limit, "event outside its process")
    return end


def measure_stats(line, available, applicable):
    tag, operation, call, through, usable, origin, a, b = line.split("\t")
    require(tag == "stats" and operation in ("open", "compact"), "malformed statistics")
    require(usable == str(applicable).lower(), "statistics applicability")
    row = dict(call_ns=int(call), through_stats_ns=int(through), applicable=applicable, origin=origin)
    require(0 < int(call) <= int(through), "statistics clock")
    if available is None:
        require(origin == "scanned", "missing statistics scan")
        row.update(scan_ms=float(a), persist_ms=float(b))
        require(min(float(a), float(b)) >= 0 and (float(a) + float(b))*1e6 <= int(through) + 1,
                "statistics scan or persistence exceeds observation")
    else:
        require(origin == "persisted" and int(a) == available, "persisted statistics bytes")
        row.update(bytes=int(a), load_ms=float(b))
        require(0 <= float(b)*1e6 <= int(call) + 1, "statistics load exceeds open")
    return row


def replay_row(row, stage, oracle, responses, digests):
    kind, phase, status = row["kind"], row["phase"], row["status"]
    base = "kind phase status start_ns end_ns"
    require(kind in ("read", "write") and status in COUNTS, "unknown sample")
    if status in ("Timeout", "OOM", "Error"):
        keys(row, base)
        body = "0" if kind == "write" else ""
    elif kind == "write":
        keys(row, base + " changed")
        require(natural(row["changed"]), "invalid write count")
        body = str(row["changed"])
        right = row["changed"] == (4 if stage == "wal" else 0)
        require((status == "Completed") == right, "wrong mutation count or status")
        status = "Completed"  # driver success, subject to subsequent semantic validation
    else:
        idx = row["response"]
        require(natural(idx) and idx < len(responses), "missing answer evidence")
        key = "foreground"
        if phase in ("before", "after"):
            key = "edited" if phase == "after" or stage in ("compact", "reopen") else "initial"
        body, actual = responses[idx], digests[idx]
        right = actual == oracle[key]
        require((status == "Completed") == right, "incorrect read verdict")
        if right:
            keys(row, base + " response")
        else:
            keys(row, base + " response expected observed")
            same([row["expected"], row["observed"]], [key, actual], "wrong-answer evidence")
        status = "Completed"
    return f"{kind}\t{phase}\t{row['start_ns']}\t{row['end_ns']}\t{status}\t{body}\n"


def check_stage(name, result, settings, oracle, previous):
    keys(result, "start_ns end_ns status stdout_sha256 samples windows stat_lines responses stats",
         "stderr_sha256 exit_code invalid")
    elapsed = result["end_ns"] - result["start_ns"]
    if "stderr_sha256" in result:
        digest_field(result["stderr_sha256"])
    timeout = result["status"] == "Timeout" and elapsed >= settings["process_seconds"] * 10**9
    if "exit_code" in result:
        require(type(result["exit_code"]) is int and result["exit_code"] and result["status"] == "Error",
                "invalid process exit")
    partial = result.get("invalid") == "incomplete stage schedule"
    if partial:
        require(timeout or "exit_code" in result, "unverifiable incomplete process")
    samples, bodies = result["samples"], result["responses"]
    require(type(samples) is list and type(bodies) is list and len(set(bodies)) == len(bodies),
            "malformed response dictionary")
    digests = [answer(body) for body in bodies]
    indexes = list(dict.fromkeys(r["response"] for r in samples if "response" in r))
    same(indexes, list(range(len(bodies))), "unused or reordered answers")
    reads = [r for r in samples if r["kind"] == "read"]
    writes = [r for r in samples if r["kind"] == "write"]
    # A failed compact() produces no refreshed statistics. The collector
    # records the missing origin as a stage error even for a completed trace.
    failed_compact = bool(name == "compact" and writes and writes[0]["status"] in ("Error", "OOM", "Timeout"))
    if not partial:
        if failed_compact:
            require(result.get("invalid") == "unexpected statistics origin" and result["status"] == "Error",
                    "missing compaction failure")
        else:
            require("invalid" not in result, "unverified stage")
    phases = [r["phase"] for r in reads]
    scheduled = ["first", "before"] + ["baseline"] * settings["runs"]
    if name in ("wal", "compact"):
        scheduled += ["concurrent"] * phases.count("concurrent") + ["after"] + ["post"] * settings["runs"]
    expected_writes = {"wal": settings["edits"], "compact": 1}.get(name, 0)
    require(phases == scheduled[:len(phases)] and len(writes) <= expected_writes
            and all(w["phase"] == name for w in writes), "stage sequence")
    full = len(writes) == expected_writes and phases == scheduled
    require(partial != full, "incomplete or mislabeled stage")

    # Recover the original TSV byte stream and check the driver's timestamps
    # before using any of its counts, windows, percentiles or qualification.
    last = {"read": 0, "write": 0}
    lines = []
    for row in samples:
        lines.append(replay_row(row, name, oracle, bodies, digests))
        kind = row["kind"]
        last[kind] = check_clock(row, last[kind], elapsed)
    stats = {}
    stat_lines = result["stat_lines"]
    if samples or stat_lines:
        index, line = stat_lines[0]
        require(natural(index) and index == 0 and line.startswith("stats\topen\t"), "open statistics sequence")
        available = None
        if name != "scan":
            available = previous["files"][f"stats-{int(name == 'reopen')}.v1"]
        edits = settings["edits"]
        applicable = name != "compact" or 4 * edits <= graph_size(settings) // 10
        stats["open"] = measure_stats(line, available, applicable)
        first = reads[0]["start_ns"] if reads else elapsed
        require(stats["open"]["through_stats_ns"] <= first, "first read before statistics")
    if writes:
        baseline = [r for r in reads if r["phase"] == "baseline"]
        after = [r for r in reads if r["phase"] == "after"]
        require(len(baseline) == settings["runs"] and baseline[-1]["end_ns"] <= writes[0]["start_ns"],
                "worker started before baseline")
        if after:
            require(len(writes) == expected_writes and writes[-1]["end_ns"] <= after[0]["start_ns"],
                    "audit before writer finished")
        if name == "compact" and len(stat_lines) == 2:
            index, line = stat_lines[1]
            stop = next((i for i, s in enumerate(samples) if s["phase"] == "after"), len(samples))
            require(natural(index) and index == stop and line.startswith("stats\tcompact\t"),
                    "compaction statistics sequence")
            compact = stats["compact"] = measure_stats(line, None, True)
            start, end = writes[0]["start_ns"], writes[0]["end_ns"]
            require(compact["call_ns"] == end - start, "compaction call duration")
            latest = max(s["end_ns"] for s in samples[:stop])
            observed = start + compact["through_stats_ns"]
            require(latest <= observed <= (after[0]["start_ns"] if after else elapsed),
                    "compaction statistics observation outside join")
        if name == "compact" and not partial:
            require(("compact" in stats) != failed_compact, "inconsistent compaction statistics")
    require(len(stat_lines) == len(stats), "unexpected statistics event")
    same(result["stats"], stats, "statistics mismatch")
    for i, line in reversed(stat_lines):
        lines.insert(i, line + "\n")
    require(sha256("".join(lines).encode()).hexdigest() == result["stdout_sha256"], "driver trace hash")
    same(result["windows"], windows(samples), "wrong overlap, denominator or percentile")
    failures = sorted({s["status"] for s in samples} - {"Completed"})
    if not timeout and "exit_code" not in result and not failed_compact:
        require(result["status"] == (failures[0] if failures else "Completed"), "incorrect stage outcome")


def wal_bytes(edits):
    # A single sequential writer synchronizes one batch per transaction.
    # Each batch frames four default-graph change lines followed by C and LF.
    total = 0
    for i in range(edits):
        values = (1024 + 2*i, 1025 + 2*i, -1-i, f"-0{i+1}")
        n = len("C\n") + sum(len(f'+ <urn:lifecycle:edit:{i}> <urn:lifecycle:score> "{v}"^^<{INTEGER}> .\n')
                             for v in values)
        total += n + len(f"B {n} 0000000000000000\n")
    return total


def check_space(space, name, label, previous, settings, triples):
    linked = "links_per_item" in settings
    fields = "files logical_bytes allocated_bytes bytes_per_triple base magic"
    keys(space, fields + (" index_headers" if linked else ""))
    files = space["files"]
    generation = int(name in ("compact", "reopen"))
    require(space["base"] == f"base-{generation}" and space["magic"] == ("RDFSNAP8" if label == "B" else "RDFSNAP6"),
            "wrong base or format")
    expected = {"CURRENT"}
    orders = {"MANIFEST", "dictionary.unified", "spo", "pso", "pos", "osp"}
    if label == "B":
        orders.add("values")
    for gen in ([0, 1] if name == "compact" else [generation]):
        expected.update(f"base-{gen}/{f}" for f in orders)
    if name != "build":
        expected.update(("LOCK", "wal.log", f"stats-{generation}.v1"))
        require(files["wal.log"] == (wal_bytes(settings["edits"]) if name == "wal" else 0), "wrong WAL size")
        for path in (files.keys() & previous["files"].keys()) - {"CURRENT", "wal.log"}:
            require(files[path] == previous["files"][path], "immutable file changed")
    require(files.keys() == expected and all(natural(n) and (n or key in ("LOCK", "wal.log"))
                                              for key, n in files.items()), "wrong file inventory")
    if linked:
        headers = space["index_headers"]
        keys(headers, "spo pso pos osp")
        for order, text in headers.items():
            require(type(text) is str and re.fullmatch("[0-9a-f]{48}", text), "bad index header")
            data = bytes.fromhex(text)
            require(re.fullmatch(rb"RDFIDX0[567]", data[:8]) or
                    (order == "pos" and re.fullmatch(rb"RDFPOS0[123]", data[:8])), "index version")
            require(files[f"base-{generation}/{order}"] >= len(data)
                    and data[8:] == triples.to_bytes(8, "little") + (256).to_bytes(8, "little"),
                    "wrong physical row count or block size")
        if previous and previous["base"] == space["base"]:
            same(headers, previous["index_headers"], "immutable header changed")
    require(files["CURRENT"] == len("base-0\n" if name in ("build", "scan") else "walcrc-1 base-0\n"),
            "wrong CURRENT fence size")
    total = sum(files.values())
    same([space["logical_bytes"], space["bytes_per_triple"]], [total, total/triples], "space totals")
    require(natural(space["allocated_bytes"]) and space["allocated_bytes"] % 512 == 0, "allocated bytes")


def digest_field(text):
    require(re.fullmatch("[0-9a-f]{64}", text), "invalid SHA-256")


def build_metrics(build, label, settings, triples):
    keys(build, "start_ns end_ns label wall_s cpu_s user_s sys_s peak_rss_bytes sample_space_ms "
                "space_samples peak_sampled_allocated_bytes triples_per_s")
    require(build["label"] == label and build["sample_space_ms"] == settings["sample_space_ms"], "build settings")
    require(all(natural(build[k]) and build[k] for k in ("space_samples", "peak_rss_bytes",
                                                          "peak_sampled_allocated_bytes")), "missing build resources")
    require(all(type(build[k]) is float and build[k] >= 0 for k in ("cpu_s", "user_s", "sys_s", "wall_s"))
            and build["cpu_s"] == build["user_s"] + build["sys_s"], "build CPU")
    require(0 < build["wall_s"] <= (build["end_ns"] - build["start_ns"]) / 1e9
            and build["triples_per_s"] == triples / build["wall_s"], "build throughput")


def replay_trial(trial, label, index, last, settings, oracle, triples):
    keys(trial, "index label value_ids build stages space status")
    require(natural(trial["index"]) and trial["index"] == index and trial["label"] == label
            and trial["value_ids"] == ("0" if label == "A" else settings["value_ids"]), "ABBA order or treatment")
    last = check_clock(trial["build"], last)
    build_metrics(trial["build"], label, settings, triples)
    previous = trial["space"]["build"]
    check_space(previous, "build", label, None, settings, triples)
    attempted, checkpoints = set(), {"build"}
    for name in STAGES:
        attempted.add(name)
        result = trial["stages"][name]
        last = check_clock(result, last)
        check_stage(name, result, settings, oracle, previous)
        if result["status"] != "Completed":
            break
        current = trial["space"][name]
        check_space(current, name, label, previous, settings, triples)
        previous = current
        checkpoints.add(name)
    require(trial["status"] == result["status"] and attempted == trial["stages"].keys()
            and checkpoints == trial["space"].keys(), "trial status or skipped stage")
    return last


def arm(trials):
    aggregate = dict(outcomes=counts(t["status"] for t in trials), stages={})
    for name in STAGES:
        stages = [t["stages"][name] for t in trials if name in t["stages"]]
        out = aggregate["stages"][name] = dict(outcomes=counts(s["status"] for s in stages),
                                                not_started=len(trials)-len(stages))
        for group in ("foreground", "audit", "baseline", "background", "overlap"):
            out[group] = {key: sum(s["windows"][group][key] for s in stages) for key in ("attempts", *COUNTS)}
        if name in ("wal", "compact"):
            ratios = []
            for stage in stages:
                w = stage["windows"]
                if stage["status"] == "Completed" and min(w[k]["Completed"] for k in ("baseline", "overlap")) >= 100:
                    ratios.append(w["overlap"]["p99_ms"] / w["baseline"]["p99_ms"])
            out["paired_p99_ratio"] = (dict(by_process=ratios, median=median(ratios))
                                      if len(ratios) == len(trials) else None)
    return aggregate


def validate(report, allow_failed=False):
    linked = report.get("protocol") == "triplelight-lifecycle-links-v1"
    require(linked or report.get("protocol") == "triplelight-lifecycle-v2", "unknown lifecycle protocol")
    keys(report, "protocol complete qualified settings boot collector_sha256 platform cpus order timestamp trials "
                 "triples sha256 jena expected inputs outcomes by_arm overlap_observed")
    require(report["complete"] is True and report["settings"]["smoke"] is False, "incomplete or smoke collection")
    settings = report["settings"]
    fields = "smoke rows edits runs blocks threads cache_mib query_ms process_seconds sample_space_ms value_ids"
    keys(settings, fields + (" links_per_item" if linked else ""))
    require(not linked or settings["links_per_item"] in (16, 32), "invalid link degree")
    require(all(natural(v) and v > 0 for k, v in settings.items() if k not in ("smoke", "value_ids"))
            and settings["rows"] >= 64 and settings["value_ids"] in ("1", "source"), "invalid settings")
    require(re.fullmatch(r"[a-zA-Z0-9_+. -]+", report["platform"]) and natural(report["cpus"]) and report["cpus"],
            "invalid host metadata")
    require(re.fullmatch(r"[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}", report["boot"]), "boot ID")
    datetime.strptime(report["timestamp"], "%Y-%m-%dT%H:%M:%SZ")
    keys(report["sha256"], "binary driver jena")
    for digest in [report["collector_sha256"], *report["sha256"].values()]:
        digest_field(digest)
    trials = report["trials"]
    require(len(trials) == settings["blocks"] * 4 and report["order"] == "ABBA" * settings["blocks"], "trial count")
    triples = graph_size(settings)
    same(report["triples"], triples, "triple count")
    oracle = references(report)
    last = 0
    for i, (trial, label) in enumerate(zip(trials, report["order"], strict=True)):
        last = replay_trial(trial, label, i, last, settings, oracle, triples)
    same(report["outcomes"], counts(t["status"] for t in trials), "trial denominator")
    same(report["by_arm"], {k: arm([t for t in trials if t["label"] == k]) for k in "AB"}, "arm summaries")
    valid = (report["outcomes"]["Completed"] == len(trials)
             and all(t["stages"][stage]["windows"]["overlap"]["Completed"]
                     for t in trials for stage in ("wal", "compact")))
    require(report["qualified"] is valid and report["overlap_observed"] is valid, "wrong qualification")
    require(valid or allow_failed, "negative outcome, pass --allow-failed to audit separately")
    return valid


def pack(source, output, allow_failed=False):
    report = parse(source.read_bytes())
    # Error messages can include local paths. Only structured evidence and
    # a fingerprint of any diagnostics are portable.
    for trial in report["trials"]:
        for stage in trial["stages"].values():
            if "stderr" in stage:
                stage["stderr_sha256"] = sha256(stage.pop("stderr").encode()).hexdigest()
    validate(report, allow_failed)
    raw = encoded(report)
    with output.open("xb") as target:
        with gzip.GzipFile(filename="", mode="wb", fileobj=target, mtime=0) as gz:
            gz.write(raw)
    return report


def verify(source, allow_failed=False, expected_sha256=None):
    data = source.read_bytes()
    if expected_sha256 is not None:
        require(sha256(data).hexdigest() == expected_sha256, "archive SHA-256")
    require(data[:8] == b"\x1f\x8b\x08\x00\x00\x00\x00\x00", "unexpected gzip header")
    payload = gzip.decompress(data)
    report = parse(payload)
    require(payload == encoded(report), "noncanonical archive")
    validate(report, allow_failed)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("pack", "verify", "inputs"):
        sub = commands.add_parser(name)
        sub.add_argument("source", type=Path, help="raw JSON" if name == "pack" else "packed .json.gz")
        if name != "verify":
            sub.add_argument("output", type=Path, help="new archive" if name == "pack" else "new input directory")
        if name != "pack":
            sub.add_argument("--sha256", help="expected archive digest from an independent record")
        sub.add_argument("--allow-failed", action="store_true", help="audit structured negative outcomes too")
    args = parser.parse_args(argv)
    try:
        if args.action == "pack":
            report = pack(args.source, args.output, args.allow_failed)
            path = args.output
        else:
            report = verify(args.source, args.allow_failed, args.sha256)
            path = args.source
            if args.action == "inputs":
                args.output.mkdir()
                inputs(report["settings"], args.output)
        print(json.dumps(dict(sha256=sha256(path.read_bytes()).hexdigest(), qualified=report["qualified"],
                              trials=report["outcomes"]), sort_keys=True))
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, OSError, EOFError,
            OverflowError, zlib.error) as error:
        print(f"invalid lifecycle receipt ({error})", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
