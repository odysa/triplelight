"""Create a new portable release from one or more closed, independently pinned sessions."""

import argparse
import os
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
import normalize
import protocol as p
import replay
import routes


def assemble(out, panels, activation=None):
    out = out.resolve()
    p.check(not out.is_relative_to(p.HERE) and not out.exists(), "new external packet directory required")
    sources = {}
    for raw,pin,close,audited,report in panels:
        directory, results = Path(raw).resolve(strict=True), Path(audited).resolve(strict=True)
        p.check(not out.is_relative_to(directory) and not out.is_relative_to(results), "output inside input")
        meta, workers, calls = normalize.load(directory, pin, close, results, report)
        name = meta["panel"]
        p.check(name not in sources, "one registration per panel per packet")
        sources[name] = replay.inputs(meta, workers, calls)
    if activation:
        normalize.same_boot(panels)
    markers = routes.collect(activation) if activation else None
    files, _ = replay.compile_files(sources, markers)
    replay.save(out, files)
    return p.sha(files["SHA256SUMS"])


if __name__ == "__main__":
    os.umask(0o077)
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out", type=Path)
    ap.add_argument("--add", action="append", required=True, nargs=5,
                    metavar=("RAW", "PLAN_SHA", "CLOSE_SHA", "AUDIT_DIR", "REPORT_SHA"))
    ap.add_argument("--activation", type=Path, help="separate A/B diagnostic archive")
    args = ap.parse_args()
    print(assemble(args.out, args.add, args.activation))
