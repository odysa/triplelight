"""Publish anonymous paired telemetry separately from shared-host CPU and RSS samples."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from role_archive import lines, read, store, unique
from role_checks import records, require
from role_release import digest


def redact_events(raw):
    keep = []
    for line in raw.decode().splitlines():
        if line.startswith(("packed_", "role_io ")):
            keep.append(line)
        elif line.startswith("plan_trace strategy=optional-mass "):
            keep.append(re.sub(r" us=[0-9]+ ", " ", line))
    records(keep)
    return keep


def reply(sample):
    fields = sample["reply"]
    clean = {k: fields[k] for k in ("status", "id_rows", "aborted", "start") if k in fields}
    if sample.get("body") is not None:
        body = bytes.fromhex(sample["body"])
        try:
            clean["document"] = json.loads(body, object_pairs_hook=unique)
        except (ValueError, UnicodeError):
            clean["invalid_sha256"] = sha256(body).hexdigest()
    return clean


def project(folder, i, arm):
    base = folder / f"{i}-{arm}"
    packet = read(base.with_suffix(".json"))
    require((packet["mode"], packet["i"]) == (arm, i) and len(packet["samples"]) == 2, "pair mismatch")
    data = (base / "trace").read_bytes()
    cursor = 0
    logical, host = [], []
    for j, sample in enumerate(packet["samples"]):
        limit = sample.get("offset", len(data))
        require(cursor <= limit <= len(data), "trace split")
        logical.append(dict(reply=reply(sample), events=redact_events(data[cursor:limit])))
        cursor = limit
        host.append({k: sample.get(k) for k in ("before", "after", "samples")})
    require(not redact_events(data[cursor:]), "unexpected final telemetry")

    def ledger(file):
        return [json.loads(line, object_pairs_hook=unique) for line in lines(base / file)]
    record = dict(i=i, arm=arm, query=packet["query"], starts=packet["starts"], options=packet["options"],
                  shutdown=packet["shutdown"], samples=logical, decisions=ledger("decisions"),
                  budgets=ledger("budget-1"))
    if "reason" in packet:
        record["failure_digest"] = sha256(packet["reason"].encode()).hexdigest()
    return record, host


def archive(folder, output, host):
    fixed = read(folder / "registration.json")
    pairs, samples = zip(*(project(folder, i, arm) for i in range(len(fixed["queries"])) for arm in fixed["arms"]))
    require(2 * len(pairs) == fixed["attempts"], "truncated panel")
    study = dict(registration=fixed, setup=read(folder / "setup.json"), pairs=pairs,
                 complete=read(folder / "complete.json"))
    store(study, output)
    store(dict(schedule=fixed["schedule"], logical=digest(study), observations=samples), host)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("folder", "output", "host"):
        parser.add_argument(argument, type=Path)
    archive(**vars(parser.parse_args()))
