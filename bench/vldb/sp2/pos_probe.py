"""Rebuild the two shared POS cells and independently decode every logical block."""
import argparse
from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from audit import policy
from prepare import require
from runtime import Receipt
from trial import build, release
from verify_frames import Index, REFERENCE, ROW


def inspect(store):
    content = sha256()
    references = projected = count = 0
    with ExitStack() as stack:
        pos = Index(store / "pos", stack)
        require(pos.projected and not pos.filtered, "wrong reference format")
        for i in range(pos.blocks):
            rows = pos.read(i)
            if (pos.entry(i)[4] & 0xffffffff) < 27:
                references += 1
                projected += len(rows)
            count += len(rows)
            content.update(b"".join(ROW.pack(*row) for row in rows))
        require(count == pos.count, "short POS")
        return dict(blocks=pos.blocks, triples=count, references=references, referenced_rows=projected,
                    sha256=content.hexdigest())


def requests(store):
    # Same whole-frame case as verify_frames.pos_requests. That helper's
    # public entry point requires sliced POS, which this revision predates.
    with ExitStack() as stack:
        pos = Index(store / "pos", stack)
        require(pos.magic == b"RDFPOS02", "unexpected POS format")
        donors = []
        for index, offset in enumerate(pos.offsets):
            length = pos.entry(index)[4] & 0xffffffff
            if length == REFERENCE.size:
                whole = REFERENCE.unpack_from(pos.data, offset)
                donors.append([index, whole[3], whole[5]])
        return donors


def run(args):
    ledger = Receipt(args.scale, args.output)
    settings = policy()["build"]
    ledger.save("release", system=release("system", args.system))
    for name in (("AS",) if args.requests else ("S", "AS")):
        keys = ["TL_SHARED_POS", "TL_POS_CALL_BYTES"]
        if name == "AS":
            keys.append("TL_ADAPTIVE")
        with TemporaryDirectory(dir=args.scale) as work:
            store = Path(work) / "db"
            build(ledger, args.system, store, {k: settings[k] for k in keys}, engine="system", cell=name)
            if args.requests:
                ledger.save("requests", cell=name, donors=requests(store))
            else:
                ledger.save("frames", cell=name, **inspect(store))
    ledger.save("complete")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("system", "scale", "output"):
        parser.add_argument(field, type=Path)
    parser.add_argument("--requests", action="store_true")
    run(parser.parse_args())
