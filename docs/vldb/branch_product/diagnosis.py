"""Audit every scheduled native response against independent masks, tails and available exact lengths."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re

from . import assignments as a, coefficients as c
from ..wildcard import chain_receipts as chain, chain_report, charge, experiment
from audit_pack import sha, uint
from factor_compressed_receipts import ABORTS, observed, read
from factor_compressed_trials import order
from factor_diagnostic import encoded, write
from factor_panel import expected_document
from factor_scope import digest, require
from run import unique_object
from worker import PIPE_STATUSES

RESULTS = Path(__file__).resolve().parents[3] / "bench/results/wd-chain-product"


def scalar(raw):
    try:
        payload = json.loads(raw, object_pairs_hook=unique_object)
        text = payload["results"]["bindings"][0]["n"]["value"]
        if re.fullmatch("0|[1-9][0-9]{0,38}", text):
            value = int(text)
            if value <= c.MAX and payload == expected_document(value):
                return value
    except (ValueError, KeyError, TypeError, IndexError, UnicodeError):
        pass
    return None


def verdict(packet, ref):
    reply = packet["reply"]
    if packet["shutdown"] != "complete" or reply["status"] != "ok":
        return "unavailable", None
    value = scalar(bytes.fromhex(packet["body"]))
    if value is None or not uint(reply.get("id_rows")) or reply["id_rows"] != 1:
        return "wrong_scalar", None
    return ref.judge(value), value


def verify(folder, mode, job, packet, ref, tails, singles):
    raw = folder / "trace"
    if mode == "chain":
        item = singles[job.key]
        require(item.query == job.query)
        row = chain.replay(folder, packet, mode, item, ref)
        if raw.exists() and c.PREFIX in raw.read_bytes():
            row["selection"] = "unexpected_product"
        return row
    require(mode in ("off", "chains") and packet["query"] == digest(job.query) and packet["mode"] == mode)
    status = packet["reply"]["status"]
    row = dict(status=status, tier=ref.tier, answer="unavailable")
    if status in chain.DISK_STOPS:
        require(not folder.exists() and set(packet) == {"query", "mode", "reply"})
        return row
    shutdown = packet["shutdown"]
    require(status in PIPE_STATUSES | ABORTS and shutdown in {"complete", "failed", "aborted"})
    require((shutdown == "aborted") == bool(packet["reply"].get("aborted")))
    require((packet["body"] is not None) == (status == "ok"))
    answer, count = verdict(packet, ref)
    memory = experiment.memory(folder, shutdown)
    row.update(shutdown=shutdown, answer=answer, number=count, memory=memory, process=observed(packet["samples"]))
    try:
        trace = raw.read_bytes()
        require(charge.PREFIX not in trace)
        decision, data = c.decode(trace, job, mode)
    except (ValueError, UnicodeError):
        row["selection"] = "invalid_trace"
        return row
    row["selection"] = decision
    if decision == "accepted":
        if count is not None and data.total() != count:
            row["answer"] = "contradiction"
        row.update(logical=data.work, support=data.summarize(tails[job.key], ref.projection),
                   bits=data.total().bit_length(), projected=digest(encoded(data.projected)),
                   coefficients=digest(encoded(data.coefficients)), correction=data.total() - ref.projection["lower"])
    if decision == "overflow":
        row["logical"] = data
        row["range"] = ("different_error" if status != "storage_error" else "proved" if ref.lower > c.MAX
                        else "contradiction" if ref.upper is not None and ref.upper <= c.MAX else "unknown")
    if "logical" in row and memory:
        require(row["logical"]["descriptor_bytes"] <= memory["peak_reserved_bytes"])
    if decision == "budget" and memory:
        require(memory["refusals"] > 0)
    return row


def replay(folder, plan, groups, refs, tails, singles):
    require((folder / "schedule.json").read_bytes() == encoded(plan))
    report = read(folder / "complete.json")
    worker = report["worker"]
    require(report.keys() == {"worker", "phases"} and worker.keys() == {"revision", "sha256"})
    require(worker["revision"] == plan["worker"] and sha(worker["sha256"]))
    require(report["phases"].keys() == a.STAGES.keys())
    source = dict(triples=plan["triples"], manifest=plan["store"])
    rows = {}
    blocked = None
    for key, modes in a.STAGES.items():
        jobs, stage, directory = groups[key], a.stage(plan, key), folder / key
        record = report["phases"][key]
        require(record["assigned"] == stage["attempts"])
        if record["blocked"]:
            if not blocked:
                require(record["blocked"] in chain.DISK_STOPS)
            blocked = blocked or record["blocked"]
            require(record.keys() == {"blocked", "assigned"} and blocked == record["blocked"])
            require(blocked in chain.DISK_STOPS | {"incomplete"} and not directory.exists())
            for job in jobs:
                for mode in modes:
                    rows[job, mode] = dict(status="blocked_" + blocked, tier=refs[job.key].tier, answer="unavailable")
            continue
        require(blocked is None and record["blocked"] is None)
        require(record.keys() == {"blocked", "assigned", "statuses"})
        require((directory / "schedule.json").read_bytes() == encoded(stage))
        require(read(directory / "complete.json") == dict(worker=worker, source=source))
        states = Counter()
        for i, (_, mode, job) in enumerate(order(jobs, modes)):
            private = directory / f"{i:03}"
            packet = read(private.with_suffix(".json"))
            outcome = verify(private, mode, job, packet, refs[job.key], tails, singles)
            tag = outcome["status"]
            require((job, mode) not in rows and (not blocked or blocked == tag))
            rows[job, mode] = outcome
            states[tag] += 1
            if tag in chain.DISK_STOPS:
                blocked = tag
        require(encoded(states) == encoded(record["statuses"]))
        if blocked:
            blocked = "incomplete"
    require(len(rows) == plan["attempts"])
    return report, rows

def summarize(key, jobs, rows, refs):
    left, right = a.STAGES[key]
    pairing = chain_report.pairs(jobs, rows, left, right)
    summaries = {}
    for mode in (left, right):
        attempts = [rows[j, mode] for j in jobs]
        summary = chain_report.breakdown(attempts)
        summary.update(widths=Counter(row["bits"] for row in attempts if "bits" in row),
                       correction=Counter("negative" if row["correction"] < 0 else
                                          "positive" if row["correction"] else "zero"
                                          for row in attempts if "correction" in row))
        summaries[mode] = summary
    return dict(assigned=len(jobs), tiers=Counter(refs[j.key].tier for j in jobs),
                modes=summaries, paired=pairing)


def report(checkout, folder, schedule, hdt, extra=None):
    groups = a.jobs(checkout)
    jobs = [j for group in groups.values() for j in group]
    plan = a.lock(groups, read(schedule)["worker"])
    require(schedule.read_bytes() == encoded(plan))
    registered = (RESULTS / "registration.json").read_bytes()
    require(registered == encoded(a.registration(groups)))
    signed, refs = chain.references(checkout, jobs, hdt, extra)
    tails = c.totals(checkout, hdt, signed["projection"])
    require(tails.keys() == {j.key for j in jobs if not j.longer})
    singles = {j.key: j for j in experiment.jobs(checkout)}
    manifest, rows = replay(folder, plan, groups, refs, tails, singles)
    files = [(str(p.relative_to(folder)), digest(p.read_bytes())) for p in sorted(folder.rglob("*")) if p.is_file()]
    replies = [(j.key, m, rows[j, m]) for j in jobs for m in a.STAGES[j.group]]
    groups = {k: summarize(k, v, rows, refs) for k, v in groups.items()}
    return dict(registration=digest(registered), schedule=digest(encoded(plan)), manifest=manifest,
                references=signed, archive=digest(encoded(files)), receipts=digest(encoded(replies)), groups=groups)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("checkout", "private", "schedule", "hdt", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    write(args.output, report(args.checkout, args.private, args.schedule, args.hdt))
