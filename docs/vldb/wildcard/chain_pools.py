"""Audit separate storage reservations on completed chain traces with a packed request."""

import argparse
from collections import Counter
from pathlib import Path

from . import charge, experiment
from audit_pack import sha, uint
from bench.vldb.packed_study.role_checks import records
from factor_compressed_receipts import read
from factor_compressed_verified import distribution
from factor_diagnostic import encoded, write
from factor_scope import digest, require


def one(events, name, fields):
    rows = events[name]
    if not rows:
        return None
    row, = rows
    require(set(row) == set(fields))
    return row


def reserve(events):
    """A source read retains its independent grant only during its callbacks."""
    pool = events["packed_pool"]
    require(pool)
    for p in pool:
        require(set(p) == {"bytes", "directory", "posting_header", "slots"})
        require(all(uint(v, 1) for v in p.values()) and p["directory"] < p["bytes"])
    capacities = [p["bytes"] - p["directory"] for p in pool]
    row = dict(pools=len(capacities), net=sum(capacities), largest=max(capacities),
               directory=sum(p["directory"] for p in pool))
    for event in events["packed_workspace"]:
        require(set(event) == {"state", "retained", "scratch"})
        require(event["state"] in ("admitted", "declined"))
        require(uint(event["retained"], 1) and uint(event["scratch"], 1))
        tag = "posting_" + event["state"]
        row[tag] = row.get(tag, 0) + 1
    stream = one(events, "packed_source", ("state", "scratch"))
    if stream:
        require(stream["state"] in ("admitted", "declined") and uint(stream["scratch"], 1))
        row["resident_source_" + stream["state"]] = stream["scratch"]
    return row, capacities


def split_debit(record, source, amount, capacities):
    """Check gross debits and refund on one serial reservation, without inferring lender identities."""
    require(all(uint(n) for n in record.values()))
    total, parts, own, lent, refund = (record[k] for k in ("charged", "parts", "owner", "borrowed", "rollback"))
    require(record["requested"] == amount and own + lent == total <= amount)
    peers = parts - int(bool(own))
    require(0 <= peers < len(capacities) and peers <= lent and bool(peers) == bool(lent))
    require(any(own <= capacity and lent <= sum(sorted(capacities[:i] + capacities[i + 1:],
                                                      reverse=True)[:peers])
                for i, capacity in enumerate(capacities)))
    if source == "split":
        require(total == amount and refund == 0 and parts >= 2)
    else:
        require(source == "declined" and total < amount and refund == total)
    return dict(parts=parts, owner=own, borrowed=lent, partial=total, rollback=refund)


def inspect(raw):
    """Only a complete admitted or declined chain source is eligible here."""
    tracked = {b"packed_" + k for k in (b"pool", b"source", b"workspace", b"roles", b"scratch", b"split")}
    rows = records(line.decode("ascii") for line in raw.splitlines() if line.partition(b" ")[0] in tracked)
    result, capacities = reserve(rows)
    role = one(rows, "packed_roles", ("source", "targets"))
    scratch = one(rows, "packed_scratch", ("source", "requested"))
    split = one(rows, "packed_split", ("requested", "charged", "parts", "owner", "borrowed", "rollback"))
    if not scratch:
        require(not role and not split)
        return dict(result, route="no_filter_debit")
    require(role is not None and uint(role["source"], 1) and uint(role["targets"]))
    amount, source = scratch["requested"], scratch["source"]
    require(source in ("local", "borrowed", "split", "declined"))
    require(amount == role["source"] + role["targets"])
    result.update(route=source, requested=amount, source=role["source"], targets=role["targets"])
    if source in ("local", "borrowed"):
        require(not split and amount <= max(capacities))
        require(source == "local" or len(capacities) >= 2)
        result.update(parts=1, owner=amount if source == "local" else 0,
                      borrowed=amount if source == "borrowed" else 0)
    else:
        require(split is not None)
        result.update(split_debit(split, source, amount, capacities))
    result["admitted"] = 0 if source == "declined" else amount
    return result


def group(rows):
    selected = [r for r in rows if "route" in r]
    fields = sorted(set().union(*(r.keys() for r in selected)) - {"route", "status"})
    return dict(assigned=len(rows), status=Counter(r["status"] for r in rows),
                routes=Counter(r["route"] for r in selected),
                distributions={k: distribution(r[k] for r in selected if k in r) for k in fields})


def compare(folder, source):
    packet = read(folder)
    require(packet["query"] == digest(source.query) and packet["mode"] == "packed")
    if packet.get("shutdown") != "complete":
        return dict(status="unfinished")
    raw = (folder.with_suffix("") / "trace").read_bytes()
    try:
        route, metrics = charge.trace(raw, "packed")
        if route not in ("accepted", "overflow"):
            return dict(status=route)
        if not metrics["root_requests"]:
            return dict(status="no_request")
        status = "declined" if metrics["root_declines"] else "accepted"
        return dict(inspect(raw), status=status)
    except (ValueError, UnicodeError):
        return dict(status="invalid_trace")


def summary(checkout, folder, schedule):
    jobs = list(experiment.jobs(checkout))
    frozen = experiment.lock(jobs, read(schedule)["worker"])
    require(schedule.read_bytes() == encoded(frozen) == (folder / "schedule.json").read_bytes())
    complete = read(folder / "complete.json")
    require(complete["worker"]["revision"] == frozen["worker"] and sha(complete["worker"]["sha256"]))
    blocked = complete["phases"]["packed"]["blocked"]
    group_dir = folder / "packed"
    if blocked:
        require(not group_dir.exists() and blocked in ("space", "window", "incomplete"))
        return dict(assigned=len(jobs), blocked=blocked)
    require((group_dir / "schedule.json").read_bytes() == encoded(experiment.stage(frozen, "packed")))
    worker = complete["worker"]
    store = dict(triples=frozen["triples"], manifest=frozen["store"])
    require(read(group_dir / "complete.json") == dict(worker=worker, source=store))
    rows = [compare(group_dir / f"{i:03}.json", job) for i, job in enumerate(jobs)]
    files = [(str(f.relative_to(group_dir)), digest(f.read_bytes())) for f in sorted(group_dir.rglob("*"))
             if f.is_file()]
    return dict(schedule=digest(encoded(frozen)), worker=worker, receipts=digest(encoded(rows)),
                archive=digest(encoded(files)), overall=group(rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("checkout", "private", "schedule", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    write(args.output, summary(args.checkout, args.private, args.schedule))
