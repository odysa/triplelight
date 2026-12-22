"""Sealed root and predicate changes on four immutable training graphs."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import platform
import shutil
import tempfile
import time

import audit
import campaign
import credit
import demand
import funded


NAMES = ("pilot-compact", "pilot-expanded", "pilot-ontology", "pilot-citations")
SCHEDULES = audit.SCHEDULES + credit.SCHEDULES + funded.SCHEDULES
SCHEMA = "head-transfer-v1"
WORKER = "47f4df06b8cae3ebbe48f45f51f857b3bc6ef28a"


def charges(record):
    groups = []
    for modes in (audit.SCHEDULES, credit.SCHEDULES, funded.SCHEDULES):
        cases = {
            k: r for k, r in record["cases"].items() if k.partition("_")[0] in modes
        }
        groups.append({**record, "cases": cases})
    stats = credit.compare(groups[0], groups[1])
    stats.update(funded.compare(*groups))
    return stats


def saved(record):
    packet = record["packet"]
    edges = campaign.checks(record, packet, SCHEDULES)
    return edges, dict(
        edges=len(edges),
        edge_hash=audit.edge_digest(edges),
        work=charges(record),
    )


def guard(where, deadline):
    if shutil.disk_usage(where).free < audit.RESERVE + (200 << 20):
        raise ValueError("insufficient transfer margin")
    if time.monotonic() + campaign.TIMEOUT >= deadline:
        raise ValueError("insufficient remaining lease")


def exercise(event, exe, image, rows, deadline):
    for policy in SCHEDULES:
        for mode in ("cache", "product"):
            key = f"{policy}_{mode}"
            guard(image.parent, deadline)
            try:
                event["cases"][key] = campaign.query(
                    exe, image, event["packet"], mode, policy
                )
            except (ValueError, OSError) as error:
                event["cases"][key] = dict(error=str(error))
    edges, receipt = saved(event)
    audit.validate_rows(rows, event["packet"], edges)
    event["receipt"] = receipt


def trial(args, name, event, folder, deadline):
    rows = campaign.physical(args.sources, name)
    raw = (args.packets / f"{name}.json").read_text()
    event.update(source=audit.digest(rows), previous=raw)
    if (event["source"], sha256(raw.encode()).hexdigest()) != audit.PANELS[name]:
        raise ValueError("unknown training input")
    previous = json.loads(raw)
    guard(folder, deadline)
    image = folder / "reverse"
    event["build"] = campaign.command([args.exe, "build", rows, image])
    event.update(image=audit.digest(image), bytes=image.stat().st_size)
    for lane, (p, n) in zip(demand.LANES, demand.choose(rows, previous), strict=True):
        arm = dict(lane=lane, p=p, candidates=n, name=name)
        event["arms"].append(arm)
        if n < 16:
            arm["ineligible"] = True
            continue
        selected = demand.anchors(rows, previous, name, lane, p)
        arm.update(
            selected=selected,
            packet=demand.packet(rows, selected),
            source=event["source"],
            image=event["image"],
            bytes=event["bytes"],
            cases={},
        )
        try:
            exercise(arm, args.exe, image, rows, deadline)
        except (KeyError, ValueError, TypeError, IndexError, OSError) as error:
            arm["error"] = str(error)
    if audit.digest(image) != event["image"] or audit.digest(rows) != event["source"]:
        raise ValueError("mutation during campaign")


def run(args):
    deadline = time.monotonic() + 14 * 60
    exe = audit.digest(args.exe)
    if exe != args.exe_sha256:
        raise ValueError("unexpected executable")
    files = [
        campaign.HERE / f
        for f in (
            "transfer.py",
            "demand.py",
            "audit.py",
            "campaign.py",
            "credit.py",
            "funded.py",
        )
    ]
    with args.out.open("x") as ledger:

        def save(item):
            record = json.dumps(item, separators=(",", ":"))
            if ledger.tell() + len(record) + 1 > 128 << 20:
                raise ValueError("transfer ledger exceeds its disk allowance")
            print(record, file=ledger, flush=True)

        save(
            dict(
                schema=SCHEMA,
                start=campaign.now(),
                worker=WORKER,
                exe=exe,
                host=[platform.system(), platform.machine()],
                compiler=campaign.EXE,
                footprint=True,
                sources={f.name: audit.digest(f) for f in files},
                schedules=SCHEDULES,
                limit=audit.LIMIT,
                timeout=campaign.TIMEOUT,
                rss_less=audit.RSS,
                reserve=audit.RESERVE,
            )
        )
        failed = 0
        for name in NAMES:
            event = dict(name=name, start=campaign.now(), arms=[])
            try:
                with tempfile.TemporaryDirectory(dir=args.out.parent) as directory:
                    trial(args, name, event, Path(directory), deadline)
            except (KeyError, ValueError, TypeError, IndexError, OSError) as error:
                event["error"] = str(error)
            failed += int("error" in event or any("error" in a for a in event["arms"]))
            save(event)
            print(
                name,
                [(a["lane"], a.get("error", a["candidates"])) for a in event["arms"]],
                flush=True,
            )
        save(
            dict(
                failed=failed,
                finish=campaign.now(),
                stable=exe == audit.digest(args.exe),
            )
        )


def verify_arm(name, lane, arm, parent, prior, rows=None):
    p, n = arm["p"], arm["candidates"]
    if (
        "error" in arm
        or arm["lane"] != lane
        or arm["name"] != name
        or (p == prior["predicate"]) != (lane == demand.LANES[0])
        or n < 0
        or (p is None and n > 0)
    ):
        raise ValueError("invalid lane or predicate")
    if n < 16:
        if not arm.get("ineligible") or "cases" in arm or "packet" in arm:
            raise ValueError("missing refusal")
        return
    packet = arm["packet"]
    anchors = arm["selected"]
    if (
        "ineligible" in arm
        or any(arm[k] != parent[k] for k in ("source", "bytes", "image"))
        or any(t[1] != p for t in anchors)
        or packet["predicate"] != p
        or packet["rows"] != prior["rows"]
        or packet["predicate_edges"] < n
        or packet["pairs"] < 17
        or demand.terms(packet) & demand.terms(prior)
        or demand.axes(anchors) != (packet["left"], packet["right"])
    ):
        raise ValueError("old term, different image or incorrect packet")
    for s, _, o in anchors:
        i = next(i for i, (v, _) in enumerate(packet["left"]) if v == s)
        j = next(j for j, (v, _) in enumerate(packet["right"]) if v == o)
        if packet["distance"][i][j] != 1:
            raise ValueError("missing sampled edge")
    edges, bill = saved(arm)
    if bill != arm["receipt"]:
        raise ValueError("wrong ledger")
    if rows is not None:
        selected = demand.anchors(rows, prior, name, lane, p)
        if list(map(tuple, anchors)) != selected or packet != demand.packet(
            rows, selected
        ):
            raise ValueError("wrong sample or independent distance")
        audit.validate_rows(rows, packet, edges)


def verify(path, sources=None):
    meta, *events, end = map(json.loads, path.read_text().splitlines())
    if (
        meta["schema"] != SCHEMA
        or meta["worker"] != WORKER
        or meta["schedules"] != list(SCHEDULES)
        or meta["limit"] != audit.LIMIT
        or meta["rss_less"] != audit.RSS
        or end["failed"]
        or not end["stable"]
    ):
        raise ValueError("incomplete transfer study")
    for name, event in zip(NAMES, events, strict=True):
        raw = event["previous"]
        if (
            "error" in event
            or event["name"] != name
            or (event["source"], sha256(raw.encode()).hexdigest()) != audit.PANELS[name]
            or not 0 < event["build"]["peak"] < audit.RSS
        ):
            raise ValueError("invalid transfer source")
        prior = json.loads(raw)
        n = prior["rows"]
        if event["build"]["counters"]["built"] != dict(
            rows=n, input=n * 24, bytes=event["bytes"]
        ):
            raise ValueError("wrong build")
        rows = None if sources is None else campaign.physical(sources, name)
        if rows is not None and (
            audit.digest(rows) != event["source"]
            or demand.choose(rows, prior)
            != [(a["p"], a["candidates"]) for a in event["arms"]]
        ):
            raise ValueError("different candidates")
        for lane, arm in zip(demand.LANES, event["arms"], strict=True):
            verify_arm(name, lane, arm, event, prior, rows)
    return events


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    for k in ("exe", "packets", "sources"):
        parser.add_argument("--" + k, type=Path)
    parser.add_argument("--exe-sha256")
    args = parser.parse_args()
    if args.exe:
        if not args.packets or not args.sources or not args.exe_sha256:
            parser.error("missing packets, sources or executable digest")
        run(args)
    for event in verify(args.out, None if args.exe else args.sources):
        for a in event["arms"]:
            print(event["name"], a["lane"], a.get("receipt", "ineligible"))


if __name__ == "__main__":
    main()
