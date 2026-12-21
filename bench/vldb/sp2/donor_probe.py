"""Independently enumerate every exact whole-frame POS reference on the frozen stores."""
import argparse
from bisect import bisect_left
from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from audit import policy
from focus import schedule
from prepare import require
from runtime import Measured, Receipt, controls, storage
from trial import BINS, build, query_args, release
from verify_frames import BLOCK, Index, REFERENCE, ROW


def locate(osp, ends, rows):
    """The first triple fixes the unique OSP start. Compare the entire interval."""
    target = [(o, s, p) for p, o, s in rows]
    first = bisect_left(ends, target[0])
    require(first < osp.blocks, "missing OSP key")
    block = osp.read(first)
    offset = bisect_left(block, target[0])
    require(offset < len(block) and block[offset] == target[0], "missing OSP row")
    if len(block) - offset < len(target) and first + 1 < osp.blocks:
        block.extend(osp.read(first + 1))
    return first * BLOCK + offset if block[offset:offset + len(target)] == target else None


def scan(inline, shared, osp):
    require(inline.magic == osp.magic == b"RDFIDX06" and shared.magic == b"RDFPOS02",
            "unexpected adaptive versions")
    require(inline.count == shared.count == osp.count, "different cardinalities")
    ends = [osp.entry(i)[:3] for i in range(osp.blocks)]
    lengths = [osp.entry(i)[4] for i in range(osp.blocks)]
    content = sha256()
    blocks = []
    for i in range(inline.blocks):
        rows = inline.read(i)
        content.update(b"".join(ROW.pack(*row) for row in rows))
        rank = locate(osp, ends, rows)
        size = inline.entry(i)[4]
        old, new = inline.offsets[i], shared.offsets[i]
        projected = shared.entry(i)[4] & 0xffffffff == REFERENCE.size
        if projected:
            offset, skip, *_ = REFERENCE.unpack_from(shared.data, new)
            require(rank is not None and divmod(rank, BLOCK) == (shared.source(offset)[1], skip),
                    "candidate omitted or shifted")
            require(shared.read(i) == rows, "projection changed a row")
        else:
            require(shared.entry(i)[4] & 0xffffffff == size and
                    shared.data[new:new + size] == inline.data[old:old + size], "different inline encoding")
        blocks.append([size, rank, projected])
    return dict(pos=blocks, osp=lengths, sha256=content.hexdigest())


def run(system, scale, output):
    ledger = Receipt(scale, output)
    settings = policy()["build"]
    ledger.save("release", system=release("system", system))
    with TemporaryDirectory(dir=scale) as work, ExitStack() as stack:
        a, shared = Path(work) / "A", Path(work) / "AS"
        snapshots = []
        for label, folder in (("A", a), ("AS", shared)):
            keys = ["TL_ADAPTIVE"] + (["TL_SHARED_POS", "TL_POS_CALL_BYTES"] if label == "AS" else [])
            flags = {k: settings[k] for k in keys}
            snapshots.append(build(ledger, system, folder, flags, engine="system", cell=label, controls=flags))
        require(snapshots[0]["osp"] == snapshots[1]["osp"], "different OSP snapshots")
        ledger.save("candidates", **scan(Index(a / "pos", stack), Index(shared / "pos", stack),
                                         Index(a / "osp", stack)))
    ledger.save("complete")


def unpriced(system, scale, output):
    """Check candidate completeness using the native writer with the debit unset."""
    ledger = Receipt(scale, output)
    settings = policy()["build"]
    flags = {k: settings[k] for k in ("TL_ADAPTIVE", "TL_SHARED_POS")}
    ledger.save("release", system=release("system", system))
    with TemporaryDirectory(dir=scale) as work, ExitStack() as stack:
        store = Path(work) / "all"
        snapshot = build(ledger, system, store, flags, engine="system", cell="all", controls=flags)
        pos = Index(store / "pos", stack)
        require(pos.magic == b"RDFPOS02", "wrong unpriced format")
        ranks, content = [], sha256()
        for i in range(pos.blocks):
            content.update(b"".join(ROW.pack(*row) for row in pos.read(i)))
            if pos.entry(i)[4] & 0xffffffff == REFERENCE.size:
                offset, skip, *_ = REFERENCE.unpack_from(pos.data, pos.offsets[i])
                ranks.append([i, pos.source(offset)[1] * BLOCK + skip])
        ledger.save("enumerated", ranks=ranks, sha256=content.hexdigest())
        with controls({}):
            limits = query_args(ledger.graph["triples"], store, {})
            for mode, exe in BINS.items():
                ledger.run(mode, system / exe, limits, Measured, schedule()[:2], engine="system", mode=mode)
        require(snapshot == {k: v["sha256"] for k, v in storage.store_files(store, 4).items()}, "store changed")
    ledger.save("complete")


def lanes(system, scale, output):
    """Anonymous (P,O) equality classes over full OSP frames and physical lane tags."""
    ledger = Receipt(scale, output)
    settings = policy()["build"]
    flags = {k: settings[k] for k in ("TL_ADAPTIVE", "TL_SHARED_POS", "TL_POS_CALL_BYTES")}
    ledger.save("release", system=release("system", system))
    with TemporaryDirectory(dir=scale) as work, ExitStack() as stack:
        store = Path(work) / "AS"
        build(ledger, system, store, flags, engine="system", cell="AS", controls=flags)
        osp = Index(store / "osp", stack)
        labels, records = {}, []
        for i, offset in enumerate(osp.offsets):
            rows = osp.read(i)
            keys = {(p, o) for o, _, p in rows}
            key = labels.setdefault(next(iter(keys)), len(labels) + 1) if len(keys) == 1 else 0
            records.append([key, *osp.data[offset + 24:offset + 27]])
        ledger.save("lanes", frames=records)
    ledger.save("complete")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("system", "scale", "output"):
        parser.add_argument(field, type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--unpriced", dest="task", action="store_const", const=unpriced)
    mode.add_argument("--lanes", dest="task", action="store_const", const=lanes)
    parser.set_defaults(task=run)
    params = parser.parse_args()
    params.task(params.system, params.scale, params.output)
