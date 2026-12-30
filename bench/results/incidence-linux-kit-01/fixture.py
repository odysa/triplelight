"""Synthetic producer and cache observer, loaded only by test_kit.py in a temporary tree."""

import json
import os
from pathlib import Path
import struct

ROWS = ((1, 2, 258), (1, 3, 2), (7, 1, 6), (258, 2, 1))
ARM = {"A": "A-production", "B": "B-independent"}


def stream(order):
    fields = ["SPO".index(key) for key in order]
    tuples = sorted(tuple(row[i] for i in fields) for row in ROWS)
    return b"".join(struct.pack("<QQQ", *row) for row in tuples)


def root():
    return Path(os.environ["Z"])


def health():
    return dict(boot=os.environ["boot"], available=14 << 30, free=24 << 30)


def cache(files, state):
    verified = not ((root() / "mode").read_text() == "cache" and files[0].parent.name == "1-1")
    pages = [dict(file=f.name, pages=1, resident=int(state == "warm")) for f in files]
    return dict(pages=pages, state=state, verified=verified)


def answer(folder, lines, err="", status="ok"):
    (folder / "stdout").write_text("\n".join(lines) + "\n")
    (folder / "stderr").write_text(err)
    return dict(status=status, exit_code=0 if status == "ok" else 1, wall_ns=10, max_rss_bytes=1024)


def run(folder, cmd, options, seconds, *, sample):
    scratch = folder / "scratch"
    scratch.mkdir()
    if options != {"TRIPLELIGHT_SCRATCH_DIR": str(scratch.resolve())} or not sample:
        raise ValueError("measurement options")
    tool = Path(cmd[0]).name
    mode = (root() / "mode").read_text()
    if tool == "compare":
        _, source, order, target = cmd
        # Decode all four rows anew instead of trusting the producer's digest.
        xyz = list(struct.iter_unpack("<QQQ", Path(source).read_bytes()))
        expected = sorted(tuple(dict(zip("SPO", r, strict=True))[k] for k in order) for r in xyz)
        got = list(struct.iter_unpack("<QQQ", Path(target).read_bytes()))
        if got != expected or (mode == "posthoc" and folder.name == "OPS"):
            return answer(folder, [], "mismatch\n", "failed")
        return answer(
            folder, [f"reference\torder={order}\trows=4\tbytes=96", "ok\tindex=0\trows=4"]
        )
    native = tool == "cycle"
    if "build" in cmd:
        target = Path(cmd[4])
        arm = cmd[1] if native else cmd[2] + ":" + cmd[5]
        changed = (mode == "pair" and folder.name == "2-6") or (
            mode == "aligned" and folder.name == "1"
        )
        target.write_bytes((arm + ("!" if changed else "")).encode("ascii"))
        size = target.stat().st_size
        if seconds != 900 or Path(cmd[3]).read_bytes() != stream("SPO"):
            raise ValueError("build input")
        if native:
            return answer(
                folder, [json.dumps(dict(stage="build", engine=ARM[arm], input_rows=4, bytes=size))]
            )
        return answer(
            folder, [f"build\tlayout={cmd[2]}\tcodec={cmd[5]}", f"image\trows=4\tbytes={size}"]
        )
    source, order, target = cmd[-3:]
    arm = Path(source).read_text()
    if seconds != 480 or (native and arm != cmd[1]) or cmd[-4] != "scan":
        raise ValueError("scan arguments")
    trial = folder.parent.name
    data = stream(order)
    corrupt = (mode == "anchor" and trial == "SPO-2") or (mode == "mismatch" and trial == "PSO-3")
    Path(target).write_bytes(data[::-1] if corrupt else data)
    if mode == "timeout" and trial == "SPO-1":
        return answer(folder, [], status="timeout")
    err = ""
    if mode in ("historical", "posthoc", "warning") and trial in ("OPS-1", "SOP-1"):
        err = f"derived orders: no store scratch directory for {scratch}/tl-abc-1-0; large regroups spill to {scratch}\n"
        if mode == "warning":
            err = "unexpected diagnostic\n"
    line = (
        json.dumps(dict(stage="scan", rows=4, order=order))
        if native
        else f"scan\trows=4\torder={order}"
    )
    return answer(folder, [line], err)
