#!/usr/bin/env python3
"""Preserve the recovered prefix without treating a partial schedule as a complete trial."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
import sys

import corpus
import corpus_cohort_pack as panel
import corpus_controls as v2
import corpus_extended as ext
import corpus_pack as cp
from corpus_pack import digest, encoded, parse, require, same

JOB = "timing-crj6-crj9-http"
PREVIOUS = "answers-crj6-crj9-http"
RECOVERY = JOB + "-before-interruption"
ARCHIVE = "cf731328e2b2a23f1e64bf098f14246c0ab75a823eb729a33f63288df612f87b"
MEMBERS = {
    "cgroups.jsonl": "a232ff0a7c171db1676eac40a7951f8f703f6e1e62be59dc0c681f7fc22bb4bb",
    "manifest.json": "7d7b1db5045760a1c2e950ee5a3458593490529a639eca786fc7778268f314b9",
    "samples.jsonl": "02e72e2c3fac36074a038788c69fa873a35a8cb7058ac4ca9e3c21d819895e94",
}
START = 1797800000


def capture(root):
    """The recovery has an outer checksum and file digests but no normal completion marker."""
    files = root / RECOVERY
    archive = (root / (RECOVERY + ".tar.gz")).read_bytes()
    log = (root / (RECOVERY + ".remote")).read_text()
    require(ARCHIVE == digest(archive) == cp.one(log, rf"^([0-9a-f]{{64}})  {RECOVERY}\.tar\.gz$"),
            "recovery transfer")
    require({f.name for f in files.iterdir()} == MEMBERS.keys(), "recovery member set")
    contents = {k: (files / k).read_bytes() for k in MEMBERS}
    checks = "".join(f"{h}  {RECOVERY}/{k}\n" for k, h in MEMBERS.items()).encode()
    require((root / (RECOVERY + ".sha256")).read_bytes() == checks, "recovery checksums")
    cp.check_members(archive, RECOVERY, {f"{RECOVERY}/{k}": v for k, v in contents.items()}
                     | {RECOVERY + ".sha256": checks})
    log = (root / (RECOVERY + ".log")).read_text()
    start = cp.one(log, rf"^starting {JOB} (.+)$")
    stamp = datetime.strptime(start, "%a %b %d %H:%M:%S UTC %Y").replace(tzinfo=timezone.utc)
    require(stamp.timestamp() == START and f"done {JOB}" not in log, "unexpected completion log")
    return dict(format="crj-interruption-v1", tag=RECOVERY, archive_sha256=ARCHIVE,
                started=START, transfer_sha256=v2.preparation(root), files={k: v.decode() for k, v in contents.items()})


def prefix(meta, rows, leaves, refs):
    """Require complete observed sessions and an unobserved suffix of this exact schedule."""
    keys = list(meta["query_sha256"])
    width = len(keys)
    count, rem = divmod(len(rows), width)
    require(not rem and 0 < count < len(meta["schedule"]), "incomplete session or no missing suffix")
    arms, workers = defaultdict(list), defaultdict(list)
    for i, r in enumerate(rows):
        w, j = divmod(i, width)
        block, arm = meta["schedule"][w]
        key = keys[j]
        require(same([r[k] for k in ("worker", "block", "arm", "id", "repeat")], [w, block, arm, key, 0]),
                "slot reuse or gap in prefix")
        panel.sample(r, meta)
        arms[arm].append(r)
        workers[w].append(r)
    v2.validate_references(arms, refs)
    segments = panel.workers(dict(meta, schedule=meta["schedule"][:count]), workers, leaves)
    return arms, segments, meta["schedule"][count:]


def validate(saved, observer, previous):
    require(saved.keys() == {"format", "tag", "archive_sha256", "started", "transfer_sha256", "files"}
            and saved["format"] == "crj-interruption-v1" and saved["tag"] == RECOVERY
            and saved["archive_sha256"] == ARCHIVE and saved["started"] == START, "unexpected interruption")
    v2.check_preparation(saved["transfer_sha256"])
    raw = saved["files"]
    require({k: digest(v.encode()) for k, v in raw.items()} == MEMBERS, "recovery contents")
    keys, options = panel.contract(JOB, observer)
    meta = parse(raw["manifest.json"])
    stamp = panel.manifest(meta, keys, options, observer)
    panel.validate(previous, PREVIOUS, observer)
    require(meta["boot_sha256"] == previous["trial_boot_sha256"]
            and previous["utc_seconds"]["complete"] <= START <= stamp, "recovery boot or time")
    rows, leaves = ([parse(line) for line in raw[k + ".jsonl"].splitlines()] for k in ("samples", "cgroups"))
    groups, segments, missing = prefix(meta, rows, leaves, v2.inputs(observer)["checked-v2.json"]["answers"])
    details = {}
    for arm, attempts in groups.items():
        details[arm] = dict(statuses=Counter(r["status"] for r in attempts),
                            hdt_matches=sum(r["status"] == "ok" for r in attempts),
                            starts=len(segments[arm]), peak_bytes=max(s["peak_bytes"] for s in segments[arm]),
                            oom_kills=sum(s["oom_kill"] for s in segments[arm]))
    return dict(observed=len(rows), arms=details, missing_sessions=missing,
                unknown_slots=len(missing)*len(keys), receipt=stamp), groups


def report(base):
    observer = corpus.load(base)[0][corpus.OBSERVER]
    folder = base / "extensions"
    previous, prior_hash = ext.read_run(folder / (PREVIOUS + ".json.gz"), PREVIOUS)
    saved, prefix_hash = ext.read_run(folder / "interrupted" / (RECOVERY + ".json.gz"), RECOVERY)
    summary, before = validate(saved, observer, previous)
    rerun, full_hash = ext.read_run(folder / (JOB + ".json.gz"), JOB)
    _, after, _ = panel.validate(rerun, JOB, observer)
    require(rerun["trial_boot_sha256"] == previous["trial_boot_sha256"]
            and rerun["utc_seconds"]["started"] > summary["receipt"], "wrong repeat")
    transitions = {}
    for arm, rows in before.items():
        records = Counter()
        for a, b in zip(rows, after[arm]):
            require(all(a[k] == b[k] for k in ("worker", "block", "arm", "id", "repeat")), "misaligned repeat")
            records[a["status"] + "->" + b["status"]] += 1
        require(sum(records.values()) == len(rows), "truncated repeat")
        transitions[arm] = records
    return dict(format="crj-recovered-prefix", job=JOB, previous_sha256=prior_hash,
                recovery_sha256=prefix_hash, rerun_sha256=full_hash, observed_to_rerun=transitions, **summary)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--capture", type=Path)
    output.add_argument("--verify", type=Path)
    args = parser.parse_args()
    base = args.folder / "extensions"
    if args.capture:
        data = capture(args.capture)
        before, _ = ext.read_run(base / (PREVIOUS + ".json.gz"), PREVIOUS)
        validate(data, corpus.load(args.folder)[0][corpus.OBSERVER], before)
        out = base / "interrupted"
        out.mkdir(exist_ok=True)
        cp.publish(out, RECOVERY, data)
        return
    raw = encoded(report(args.folder))
    if args.verify:
        require(args.verify.read_bytes() == raw, "recovered prefix drift")
    else:
        sys.stdout.buffer.write(raw)


if __name__ == "__main__":
    main()
