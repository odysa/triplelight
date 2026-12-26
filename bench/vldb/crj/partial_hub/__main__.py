"""Prepare a synthetic N-Triples file or check fresh embedded workers without timing."""
import argparse
import json
from pathlib import Path
import sys
from .cases import digest, real, require, synthetic
from .driver import collect


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("generate", "probe"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--n", type=int, default=8)
    parser.add_argument("--h", type=int, default=16)
    parser.add_argument("--ids", type=Path)
    parser.add_argument("--store", type=Path)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--wd", type=Path)
    source.add_argument("--nt", type=Path)
    parser.add_argument("--caps", type=int, nargs="+", default=[1024])
    parser.add_argument("--only", nargs="+", default=[])
    parser.add_argument("--trace", action="store_true")
    parser.add_argument("--require-budget", action="store_true")
    args = parser.parse_args()
    require(not args.output.exists(), "use a new output")
    if args.action == "generate":
        require(not args.wd and not args.nt, "generation uses synthetic data")
        graph, triples, cases = synthetic(args.n, args.h)
        with args.output.open("xb") as stream:
            stream.write(graph)
        print(json.dumps(dict(sha256=digest(graph), triples=triples, cases=len(cases))))
        return 0
    require(args.store and args.ids and (args.wd or args.nt), "need store, ids and one of nt or wd")
    require(min(args.caps) > 0 and len(set(args.caps)) == len(args.caps), "invalid caps")
    if args.wd:
        triples, cases = real(args.wd, args.store)
        pin = None
    else:
        graph, triples, cases = synthetic(args.n, args.h)
        require(args.nt.read_bytes() == graph, "different synthetic input")
        pin = digest(graph)
    result = collect(args, triples, cases, pin)
    raw = (json.dumps(result, indent=2, sort_keys=True) + "\n").encode()
    with args.output.open("xb") as stream:
        stream.write(raw)
    print(json.dumps(dict(sha256=digest(raw), assigned=len(result["samples"]), matches=result["matches"],
                          statuses=result["statuses"], clean=result["clean"],
                          pressure=result["pressure"], issues=result["issues"])))
    return int(not result["clean"])


if __name__ == "__main__":
    sys.exit(main())
