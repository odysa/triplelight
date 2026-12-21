"""Project fully verified CRJ archives without upgrading any recorded status."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
import re

from .. import full_logs
from ..rescore import RESULTS
from audit_pack import FAILURES, LIMITS, SUPPORT, ordered, parse, require, same, sha, uint
from prepare import digest

OUT = RESULTS / "wd-cardinality"
OBSERVER = "full-crjobserve-ids-observe"
MAIN = "full-crjmain-ids-base"
ORDER = tuple(c.key for c in ordered("full"))
ID_COUNTS = {"oversized_rows", "oversized_bytes", "unsupported_bnode"}


def canonical(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()


def http_length(raw):
    """The old verifier parsed the header and binding array before a row refusal.

    This only recovers array length. No term validators ran beyond the cap.
    An abandoned byte-limited response never has a usable size.
    """
    if raw["mode"] == "http" and raw["status"] == "oversized_rows":
        n = raw.get("observed_rows")
        require(uint(n, LIMITS["max_rows"] + 1) and uint(raw.get("bytes"), 1)
                and raw["bytes"] <= LIMITS["max_bytes"] and uint(raw.get("http_ns"), 1)
                and not {"aborted", "worker_exit", "typed", "http_status"} & raw.keys(),
                "missing complete HTTP binding array")
        return n
    require("observed_rows" not in raw, "unexpected row observation")


def slot(attempt, length=None):
    typed = isinstance(attempt.outcome, list)
    return ["ok" if typed else attempt.outcome, attempt.rows, attempt.outcome[1] if typed else None, length]


def classes(rows):
    """Distinguish a negative observation from an absent dispatch."""
    reasons = Counter()
    membership = []
    for batches in rows:
        reasons.update(b["reason"] for b in batches)
        membership.append("eligible" if any(b["eligible"] for b in batches)
                          else "ineligible" if batches else "no_hook")
    return dict(queries=membership, batches=reasons)


def project(marker):
    tag = marker.stem
    info, attempts = full_logs.crj_run(marker, tag, True)
    signature, files = full_logs.crj.archive(marker.parent, tag, info["diagnostic"])
    require(signature == info["archive_sha256"] and tuple(a.case for a in attempts) == ORDER,
            "changed transfer or schedule")
    rows = []
    for attempt, body in zip(attempts, files["samples.jsonl"].splitlines(), strict=True):
        sample = parse(body)
        entry = slot(attempt, http_length(sample))
        require((sample["case"], sample["mode"], sample["status"]) == (attempt.case, info["mode"], entry[0]),
                "misaligned sample")
        rows.append(entry)
    dispatch = None
    if info["diagnostic"]:
        entries = [parse(line) for line in files["crj.jsonl"].splitlines()]
        require(tuple(e["id"] for e in entries) == ORDER, "misaligned observer")
        dispatch = classes(e["batches"] for e in entries)
    return dict(**info, samples_sha256=digest(files["samples.jsonl"]), profile=digest(canonical(rows))), rows, dispatch


def validate_slots(rows, mode):
    require(type(rows) is list and len(rows) == len(ORDER), "wrong slot count")
    for entry in rows:
        require(type(entry) is list and len(entry) == 4, "bad slot")
        status, n, fingerprint, observation = entry
        if status == "ok":
            require(uint(n) and n <= LIMITS["max_rows"] and sha(fingerprint) and observation is None,
                    "invalid typed answer")
            continue
        require(status in FAILURES and fingerprint is None, "invalid incomplete answer")
        if mode == "ids" and status in ID_COUNTS:
            require(uint(n, 1) and (n > LIMITS["max_rows"]) == (status == "oversized_rows"),
                    "invalid ID count")
        else:
            require(n is None, "unexpected worker count")
        if mode == "http" and status == "oversized_rows":
            require(uint(observation, LIMITS["max_rows"] + 1), "missing HTTP array length")
        else:
            require(observation is None, "unsafe HTTP length")


def validate(packet):
    jobs, profiles = packet["jobs"], packet["profiles"]
    require(packet["format"] == "wd-cardinality-v1" and packet["manifest"] == SUPPORT["full_manifest_sha256"]
            and packet["order_sha256"] == digest(canonical(ORDER)) and packet["slots"] == len(ORDER)
            and {MAIN, OBSERVER} <= jobs.keys(), "capture header")
    require({job["profile"] for job in jobs.values()} == profiles.keys(), "missing or unlinked profile")
    for key, rows in profiles.items():
        require(key == digest(canonical(rows)), "wrong profile digest")
    require(len({job["archive_sha256"] for job in jobs.values()}) == len(jobs), "duplicate archive")
    require(len({job["boot_sha256"] for job in jobs.values()}) == 1, "mixed boot comparison")
    for tag, job in jobs.items():
        suite, _, mode, policy = full_logs.crj.identity(tag)
        require(suite == "full" and mode == job["mode"] and policy == job["policy"]
                and job["diagnostic"] is (tag == OBSERVER) and job["protocol"] == "crj-corpus-v1"
                and same(job["settings"], full_logs.crj.flags(policy)) and re.fullmatch("[0-9a-f]{40}", job["revision"])
                and all(sha(job[k]) for k in ("archive_sha256", "boot_sha256", "samples_sha256", "binary_sha256")),
                "invalid archive identity")
        validate_slots(profiles[job["profile"]], mode)
    census = packet["observer"]["queries"]
    require(len(census) == len(ORDER) and set(census) <= {"no_hook", "ineligible", "eligible"}, "invalid observer")


def capture(root, roster=None):
    jobs, profiles = {}, {}
    names = sorted(roster if roster is not None else (p.stem for p in root.glob("full-crj*.verified")))
    packet = dict(format="wd-cardinality-v1", manifest=SUPPORT["full_manifest_sha256"],
                  order_sha256=digest(canonical(ORDER)), slots=len(ORDER), jobs=jobs, profiles=profiles)
    for name in names:
        require(re.fullmatch("full-crj[a-z0-9]+-(http|ids)-[a-z]+", name) and name not in jobs, "unexpected name")
        job, profile, dispatch = project(root / f"{name}.verified")
        jobs[name] = job
        profiles[job["profile"]] = profile
        if dispatch is not None:
            require(name == OBSERVER, "multiple observers")
            packet["observer"] = dispatch
    validate(packet)
    return packet


def published(packet, directory):
    """Cross-check all overlapping public packs. They omit HTTP observed_rows."""
    checked = []
    for name, job in packet["jobs"].items():
        source = directory / f"{name}.json.gz"
        if not source.is_file():
            continue
        info, attempts = full_logs.crj_run(source, name, False)
        old = parse(gzip.decompress(source.read_bytes()))
        require(all(same(job[k], v) for k, v in info.items()) and tuple(a.case for a in attempts) == ORDER
                and old["evidence"]["inputs_sha256"]["samples.jsonl"] == job["samples_sha256"],
                "inconsistent public header")
        rows = packet["profiles"][job["profile"]]
        for attempt, entry in zip(attempts, rows, strict=True):
            require(same(slot(attempt)[:3], entry[:3]), "inconsistent public slots")
        if name == OBSERVER:
            require(same(packet["observer"], classes(old["observations"].values())), "different census")
        checked.append(name)
    require({MAIN, OBSERVER, "full-crjmain-http-base"} <= set(checked), "missing public controls")
    return checked


def load(path):
    packet = parse(gzip.decompress(path.read_bytes()))
    validate(packet)
    return packet


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("crj", type=Path, help="directory of verified full CRJ transfers")
    parser.add_argument("output", type=Path, help="new .json.gz file")
    parser.add_argument("--match", type=Path, help="require the exact roster and rows of a prior projection")
    args = parser.parse_args()
    prior = load(args.match) if args.match else None
    projection = capture(args.crj, prior["jobs"] if prior else None)
    if prior:
        require(same(prior, projection), "different audited projection")
    with args.output.open("xb") as f, gzip.GzipFile(filename="", fileobj=f, mode="wb", mtime=0) as stream:
        stream.write(canonical(projection))
