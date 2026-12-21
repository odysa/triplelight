"""Structural wire trial on the frozen 10M training control."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import re
import resource
import shutil
import struct
import subprocess
import tempfile
from time import monotonic

HERE = Path(__file__).resolve()
PRIOR = HERE.parents[2] / "results/spans/scans/walk-large.jsonl"
SOURCE = "b0d7756e3f2c3268fa4f3c4d382a7c1345d7ddeb"
ROWS = 10_000_000
SUBJECTS = 500_000
PREDICATES = 128
CAP = 65536
RESERVE = 15 << 30
SCRATCH = 310_000_000
MEMORY = 2 << 30
POS = ROWS * 24
LIMIT = 48_000_000
SCAN = 6 << 30


def digest(path):
    with path.open("rb") as f:
        h = sha256()
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
        return h.hexdigest()


def run_phase(exe, command, limit, start):
    # A separate OS limit protects the lease if an incorrect worker
    # were to exceed the known wire size of this frozen control.
    def protect():
        resource.setrlimit(resource.RLIMIT_FSIZE, (limit, limit))

    option = "-lp" if platform.system() == "Darwin" else "-v"
    run = subprocess.run(
        ["/usr/bin/time", option, exe, *map(str, command)],
        text=True,
        capture_output=True,
        timeout=min(120, max(1, 300 - (monotonic() - start))),
        preexec_fn=protect,
    )
    if run.returncode:
        raise ValueError((command[0], run.returncode, run.stderr[:720]))
    parsed = dict(word.split("=") for word in run.stdout.split())
    values = {key: int(value) for key, value in parsed.items()}
    if platform.system() == "Darwin":
        rss = int(re.search(r"(\d+)\s+maximum resident set size", run.stderr)[1])
    else:
        rss = 1024 * int(
            re.search(r"Maximum resident set size \(kbytes\):\s*(\d+)", run.stderr)[1]
        )
    return dict(stage=command[0], counters=values, peak=rss)


def control():
    _, record, footer = map(json.loads, PRIOR.read_text().splitlines())
    if (
        record["graph"] != "adaptive"
        or record["image"] != 42_515_517
        or footer.get("failed")
    ):
        raise ValueError("missing independent frozen image")
    return record


def audit_pos(path):
    # Derive run starts and O extent from physical POS, without using
    # the wire image, its new metadata or the builder's accounting.
    starts = []
    least, largest, d = 1 << 64, 0, 0
    prior = None
    checksum = sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(65536 * 24), b""):
            checksum.update(block)
            for row in struct.iter_unpack("<QQQ", block):
                p, o, _ = row
                if prior is not None and prior >= row:
                    raise ValueError("expected distinct ascending POS")
                if prior is None or p != prior[0]:
                    starts.append(d)
                if prior is None or (p, o) != prior[:2]:
                    d += 1
                    least = min(least, o)
                    largest = max(largest, o)
                prior = row
    if path.stat().st_size != POS or len(starts) != PREDICATES:
        raise ValueError("incorrect POS control")
    return dict(
        stage="independent-pos",
        pos_hash=checksum.hexdigest(),
        starts=starts,
        labels=d,
        width=(largest - least).bit_length(),
    )


def accounting(pos):
    d, width, starts = pos["labels"], pos["width"], pos["starts"]
    lengths = []
    for a, b in zip(starts, starts[1:] + [d], strict=True):
        lengths.append(8 * ((b * width + 63) // 64 - (a * width) // 64))
    return dict(
        moved=8 * ((d * width + 63) // 64),
        object_reads=sum(lengths),
        refills=sum((size + 16383) // 16384 for size in lengths),
    )


def compare(image, prior):
    left, right = sha256(), sha256()
    with image.open("rb") as a, prior.open("rb") as b:
        while True:
            x, y = a.read(1 << 20), b.read(1 << 20)
            if x != y:
                raise ValueError("wire bytes differ")
            left.update(x)
            right.update(y)
            if not x:
                break
    return dict(
        stage="compare",
        bytes=image.stat().st_size,
        actual=left.hexdigest(),
        expected=right.hexdigest(),
    )


def require(row, expected):
    for key, value in expected.items():
        if row[key] != value:
            raise ValueError((key, row[key], value))


def check(path):
    meta, plan, prepare, pos, build, same, replay, end = map(
        json.loads, path.read_text().splitlines()
    )
    old = control()
    require(
        meta,
        dict(
            schema="native-wire-1",
            source=SOURCE,
            rows_hash=old["input_hash"],
            reference=digest(PRIOR),
            harness=digest(HERE),
            cap=CAP,
        ),
    )
    require(end, dict(failed=0, unchanged=True))
    for event, tag in (
        (plan, "wire-plan"),
        (prepare, "prepare"),
        (build, "native-wire"),
        (replay, "walk-smaller-spo"),
    ):
        if event["stage"] != tag or not 0 < event["peak"] < MEMORY:
            raise ValueError("dispatch or memory")
    require(prepare["counters"], dict(sorted_rows=ROWS, ordered_bytes=POS))
    require(plan["counters"], dict(vector_ceiling=112781080, image_ceiling=289814837))
    require(
        same,
        dict(
            stage="compare",
            bytes=old["image"],
            actual=old["image_hash"],
            expected=old["image_hash"],
        ),
    )
    require(
        pos, dict(stage="independent-pos", width=19, labels=old["replay"]["labels"])
    )
    if (
        len(pos["starts"]) != PREDICATES
        or pos["starts"][0]
        or pos["starts"] != sorted(set(pos["starts"]))
        or pos["starts"][-1] >= pos["labels"]
    ):
        raise ValueError("run directory")
    require(
        build["counters"],
        plan["counters"]
        | accounting(pos)
        | dict(
            source=ROWS,
            pos_source=ROWS,
            rows=ROWS,
            subjects=SUBJECTS,
            predicates=PREDICATES,
            labels=pos["labels"],
            heads=old["replay"]["heads"],
            tokens=old["replay"]["tokens"],
            giants=0,
            bytes=old["image"],
        ),
    )
    shared = (
        "heads",
        "labels",
        "tokens",
        "rows",
        "read_bytes",
        "reserved",
        "peak",
        "blocks",
        "complete",
        "verified",
        "distinct",
        "probes",
        "incidence_bytes",
        "cycle_workspace",
    )
    require(replay["counters"], {k: old["replay"][k] for k in shared})
    if POS + same["bytes"] >= SCRATCH or sum(meta["out_cap"]) >= SCRATCH:
        raise ValueError("scratch overlap")
    print(
        "verified",
        same["bytes"],
        accounting(pos),
        [e["peak"] for e in (plan, prepare, build, replay)],
    )


def campaign(a):
    old = control()
    start = monotonic()
    revision = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=HERE.parent, text=True
    ).strip()
    meta = dict(
        schema="native-wire-1",
        revision=revision,
        source=SOURCE,
        executable=digest(a.exe),
        harness=digest(HERE),
        compiler="rustc +1.100.0 --edition=2021 -O -D warnings",
        platform=platform.system(),
        machine=platform.machine(),
        reference=digest(PRIOR),
        cap=CAP,
        out_cap=[POS, LIMIT],
        reserve=RESERVE,
        conditions="one shared-host worker, structural diagnostics, no elapsed-time inference",
    )
    with a.out.open("x") as log:

        def write(event):
            print(json.dumps(event, separators=(",", ":")), file=log, flush=True)
            print(event.get("stage", "metadata"), flush=True)

        def worker(command, limit=LIMIT):
            if (
                shutil.disk_usage(a.out.parent).free < RESERVE + limit
                or monotonic() - start > 300
            ):
                raise ValueError("budget")
            event = run_phase(a.exe, command, limit, start)
            write(event)
            if not 0 < event["peak"] < MEMORY:
                raise ValueError("process high water")
            return event["counters"]

        try:
            meta["rows_hash"] = digest(a.rows)
            write(meta)
            if (
                os.getpriority(os.PRIO_PROCESS, 0) < 1
                or meta["rows_hash"] != old["input_hash"]
                or digest(a.prior) != old["image_hash"]
            ):
                raise ValueError("priority, input or prior mismatch")
            if shutil.disk_usage(a.out.parent).free < RESERVE + SCRATCH:
                raise ValueError("disk reserve")
            dims = [ROWS, SUBJECTS, PREDICATES]
            limits = worker(["wire-plan", CAP, *dims])
            with tempfile.TemporaryDirectory(dir=a.out.parent) as tmp:
                pos, image = Path(tmp) / "pos", Path(tmp) / "image"
                worker(["prepare", "file", a.rows, CAP, "unused", pos], POS)
                write(audit_pos(pos))
                worker(
                    [
                        "native-wire",
                        "file",
                        a.rows,
                        CAP,
                        pos,
                        image,
                        *dims,
                        limits["vector_ceiling"],
                        limits["image_ceiling"],
                    ]
                )
                write(compare(image, a.prior))
                worker(["walk-smaller-spo", a.rows, image, SCAN])
            write(
                dict(
                    failed=0,
                    unchanged=digest(a.exe) == meta["executable"]
                    and digest(a.rows) == meta["rows_hash"],
                )
            )
        except Exception as error:
            write(
                dict(failed=1, detail=re.sub(r"/[^\s,']+", "<path>", str(error))[:1000])
            )
            raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    for flag in ("exe", "rows", "prior"):
        parser.add_argument("--" + flag, type=Path)
    a = parser.parse_args()
    if a.exe:
        if not a.rows or not a.prior:
            parser.error("provide pinned rows and image")
        campaign(a)
    check(a.out)


if __name__ == "__main__":
    main()
