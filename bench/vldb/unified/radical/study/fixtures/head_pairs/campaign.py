"""Freeze all direct head-graph searches and audit every result independently."""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import re
import resource
import shutil
import subprocess
import tempfile

import audit

HERE = Path(__file__).resolve().parent
TIMEOUT = 180
MAXFILE = 32_000_000
EXE = "rustc +1.100.0 --edition=2021 -O -D warnings -C overflow-checks=on"
SCHEMA = "paired-heads-1"


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def physical(root, name):
    return root / f"l4-{name}" / "rows.bin"


def check_space(where):
    if shutil.disk_usage(where).free < audit.RESERVE:
        raise ValueError("required free reserve")


def command(args, parse=audit.fields):
    def protect():
        resource.setrlimit(resource.RLIMIT_FSIZE, (MAXFILE, MAXFILE))

    mac = platform.system() == "Darwin"
    started = now()
    cmd = ["/usr/bin/time", "-lp" if mac else "-v", *map(str, args)]
    env = {**os.environ, "LC_ALL": "C"}
    # Run until timeout inside the timing wrapper. Put the wrapper and
    # the child in a separate process group so neither is orphaned.
    with subprocess.Popen(
        cmd,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        preexec_fn=protect,
        start_new_session=True,
        env=env,
    ) as child:
        try:
            output, error = child.communicate(timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            os.killpg(child.pid, 9)
            child.communicate()
            raise ValueError("worker timed out") from None
    if child.returncode:
        raise ValueError(f"worker exit {child.returncode}")
    if mac:
        peak = int(re.search(r"(\d+)\s+maximum resident set size", error)[1])
    else:
        peak = 1024 * int(
            re.search(r"Maximum resident set size \(kbytes\):\s*(\d+)", error)[1]
        )
    if not 0 < peak < audit.RSS:
        raise ValueError(f"peak outside policy {peak}")
    return dict(start=started, peak=peak, counters=parse(output))


def query(exe, image, packet, mode, policy):
    def arg(key):
        return ",".join(str(v) for pair in packet[key] for v in pair)

    return command(
        [
            exe,
            mode,
            policy,
            image,
            audit.LIMIT,
            packet["predicate"],
            arg("left"),
            arg("right"),
        ]
    )


def assemble(args, name, root, event, rows):
    check_space(root)
    raw = (args.packets / f"{name}.json").read_text()
    source_hash, packet_hash = audit.PANELS[name]
    if (
        audit.digest(rows) != source_hash
        or sha256(raw.encode()).hexdigest() != packet_hash
    ):
        raise ValueError("unexpected input")
    event.update(source=source_hash, packet=raw)
    packet = json.loads(raw)
    result = command([args.oracle, rows, packet["predicate"]], json.loads)
    if result.pop("counters") != packet:
        raise ValueError("reverse BFS differs from frozen distance matrix")
    event["oracle"] = result
    if name == "10m-adaptive":
        image = args.image
        if audit.digest(image) != audit.BIG:
            raise ValueError("changed large image")
    else:
        image = root / "graph"
        event["built"] = command([args.exe, "build", rows, image])
    event["image"] = audit.digest(image)
    event["bytes"] = image.stat().st_size
    return image, packet


def trial(args, name, schedules):
    event = dict(name=name, start=now(), cases={})
    rows = physical(args.sources, name)
    try:
        with tempfile.TemporaryDirectory(dir=args.out.parent) as directory:
            root = Path(directory)
            image, packet = assemble(args, name, root, event, rows)
            for schedule in schedules:
                for mode in ("cache", "product"):
                    check_space(root)
                    key = f"{schedule}_{mode}"
                    try:
                        event["cases"][key] = query(
                            args.exe, image, packet, mode, schedule
                        )
                    except ValueError as error:
                        event["cases"][key] = dict(error=str(error))
            edges = checks(event, packet, schedules)
            audit.validate_rows(rows, packet, edges)
            if (
                audit.digest(rows) != event["source"]
                or audit.digest(image) != event["image"]
            ):
                raise ValueError("input changed while running")
            event["edges"] = dict(verified=len(edges), sha256=audit.edge_digest(edges))
    except (ValueError, OSError, KeyError, TypeError, IndexError) as error:
        event["error"] = (
            type(error).__name__ if isinstance(error, OSError) else str(error)
        )
    return event


def checks(record, packet, schedules):
    edges = set()
    baseline = None
    if len(record["cases"]) != 2 * len(schedules):
        raise ValueError("missing schedule")
    for schedule in schedules:
        pair = []
        for mode in ("cache", "product"):
            report = record["cases"][f"{schedule}_{mode}"]
            if not 0 < report["peak"] < audit.RSS:
                raise ValueError("peak")
            answer = report["counters"]
            if answer["open"]["image"] != record["bytes"]:
                raise ValueError("image size")
            if baseline is None:
                baseline = answer["open"]
            if answer["open"] != baseline:
                raise ValueError("inconsistent opening")
            pair.append(answer)
        edges.update(audit.compare(packet, schedule, *pair))
    return edges


def verify(path, sources=None, schedules=audit.SCHEDULES):
    meta, *events, end = map(json.loads, path.read_text().splitlines())
    if (
        meta["schema"] != SCHEMA
        or meta["limit"] != audit.LIMIT
        or meta["schedules"] != list(schedules)
        or end["failed"]
        or not end["unchanged"]
    ):
        raise ValueError("incomplete campaign")
    for name, event in zip(audit.PANELS, events, strict=True):
        a, b = audit.PANELS[name]
        raw = event["packet"]
        if (
            event["name"] != name
            or event["source"] != a
            or sha256(raw.encode()).hexdigest() != b
        ):
            raise ValueError("wrong graph or demand packet")
        if not 0 < event["oracle"]["peak"] < audit.RSS:
            raise ValueError("oracle peak")
        packet = json.loads(raw)
        if name == "10m-adaptive":
            if event["image"] != audit.BIG or "built" in event:
                raise ValueError("expected archived image")
        else:
            task = event["built"]
            if not 0 < task["peak"] < audit.RSS or task["counters"]["built"] != dict(
                rows=packet["rows"], input=packet["rows"] * 24, bytes=event["bytes"]
            ):
                raise ValueError("changed small build")
        edges = checks(event, packet, schedules)
        if event["edges"] != dict(verified=len(edges), sha256=audit.edge_digest(edges)):
            raise ValueError("coverage ledger mismatch")
        if sources is not None:
            source = physical(sources, name)
            if audit.digest(source) != a:
                raise ValueError("changed source")
            audit.validate_rows(source, packet, edges)
    return events


def run(args, schedules=audit.SCHEDULES, supplemental=None):
    sources = [HERE / f for f in ("audit.py", "campaign.py")]
    sources += [HERE.parent / "registry.rs", HERE.parent.parent / "paired.rs"]
    meta = dict(
        schema=SCHEMA,
        start=now(),
        platform=platform.system(),
        machine=platform.machine(),
        revision=subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True, cwd=HERE
        ).strip(),
        sources={f.name: audit.digest(f) for f in sources},
        compiler=EXE,
        footprint=True,
        oracle=audit.digest(args.oracle),
        executable=audit.digest(args.exe),
        reserve=audit.RESERVE,
        limit=audit.LIMIT,
        rss_less=audit.RSS,
        schedules=schedules,
        timeout=TIMEOUT,
        conditions="one low-priority worker, shared host, structural diagnostics only",
    )
    if supplemental is not None:
        meta["supplemental"] = supplemental
    with args.out.open("x") as ledger:

        def save(item):
            print(json.dumps(item, separators=(",", ":")), file=ledger, flush=True)

        save(meta)
        failed = 0
        for name in audit.PANELS:
            event = trial(args, name, schedules)
            failed += int("error" in event)
            save(event)
            print(name, event.get("error", "pass"), flush=True)
        ok = meta["oracle"] == audit.digest(args.oracle) and meta[
            "executable"
        ] == audit.digest(args.exe)
        save(dict(failed=failed, unchanged=ok, finish=now()))


def main():
    cmd = argparse.ArgumentParser(description=__doc__)
    cmd.add_argument("out", type=Path)
    for option in ("exe", "image", "sources", "packets", "oracle"):
        cmd.add_argument("--" + option, type=Path)
    args = cmd.parse_args()
    if args.exe:
        if not all([args.image, args.sources, args.packets, args.oracle]):
            cmd.error("missing graph, oracle, packets or immutable image")
        run(args)
    events = verify(args.out, None if args.exe else args.sources)
    print(len(events), "graphs", sum(len(e["cases"]) for e in events), "audited calls")


if __name__ == "__main__":
    main()
