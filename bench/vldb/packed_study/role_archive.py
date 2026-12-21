"""Redact the fixed generated roles panel, preserving every attempted request."""
import argparse
import gzip
import json
from pathlib import Path
import re


def unique(items):
    fields = dict(items)
    if len(fields) != len(items):
        raise ValueError("duplicate JSON field")
    return fields


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def lines(path):
    return path.read_text().splitlines() if path.is_file() else []


def project(folder, i, arm):
    base = folder / f"{i}-{arm}"
    packet = read(base.with_suffix(".json"))
    if packet["mode"] != arm:
        raise ValueError("assignment changed")
    reply = packet["reply"]
    kept = {k: reply[k] for k in ("status", "id_rows", "aborted") if k in reply}
    body = packet.get("body")
    if body is not None:
        kept["document"] = json.loads(bytes.fromhex(body), object_pairs_hook=unique)
    records = []
    for line in lines(base / "trace"):
        if line.startswith("packed_"):
            records.append(line)
        if line.startswith("plan_trace strategy=optional-mass "):
            records.append(re.sub(r" us=[0-9]+ ", " ", line))
    if any(not re.fullmatch(r"[a-z_]+(?: [a-z0-9_]+=[a-z0-9_-]+)+", line) for line in records):
        raise ValueError("unexpected telemetry")
    decisions = [json.loads(x, object_pairs_hook=unique) for x in lines(base / "decisions")]
    budgets = [json.loads(x, object_pairs_hook=unique) for x in lines(base / "budget-1")]
    return dict(i=i, arm=arm, query=packet["query"], reply=kept, shutdown=packet.get("shutdown"),
                events=records, decisions=decisions, budgets=budgets)


def archive(folder, dest, memory=None):
    registration = read(folder / "registration.json")
    samples = [project(folder, i, arm) for i in range(len(registration["queries"]))
               for arm in registration["arms"]]
    if len(samples) != registration["attempts"]:
        raise ValueError("incomplete schedule")
    data = dict(registration=registration, setup=read(folder / "setup.json"),
                complete=read(folder / "complete.json"), samples=samples)
    store(data, dest)
    if memory is not None:
        # Darwin samples are separate. Their number depends on polling.
        observations = [read(folder / f"{r['i']}-{r['arm']}.json").get("samples") for r in samples]
        store(dict(schedule=registration["schedule"], observations=observations), memory)


def store(data, dest):
    raw = json.dumps(data, sort_keys=True, separators=(",", ":")).encode() + b"\n"
    if any(marker in raw for marker in (b"/Users/", b"/private/", b"/tmp/", b"@")):
        raise ValueError("nonportable private data")
    with dest.open("xb") as out, gzip.GzipFile(filename="", mode="wb", fileobj=out, mtime=0) as sink:
        sink.write(raw)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipts", type=Path)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--memory", type=Path)
    args = parser.parse_args()
    archive(args.receipts, args.archive, args.memory)
