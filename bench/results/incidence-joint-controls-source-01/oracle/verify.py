"""Use Python 3.12+ with -IBS. Never opens a live endpoint."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent


def trust(root, pin):
    require_pin = re.fullmatch("[0-9a-f]{64}", pin)
    path = root/"SHA256SUMS"
    if not require_pin or not path.is_file() or path.is_symlink() or path.stat().st_size > 16_384:
        raise ValueError("inventory pin required")
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != pin:
        raise ValueError("manifest drift")
    rows = []
    for p in sorted(root.iterdir()):
        if p == path:
            continue
        if p.is_symlink() or not p.is_file() or p.stat().st_size > 4 << 20:
            raise ValueError("unexpected file or directory")
        rows.append(f"{sha256(p.read_bytes()).hexdigest()}  {p.name}\n")
    if "".join(rows).encode() != raw:
        raise ValueError("directory drift")


def cli():
    top = argparse.ArgumentParser(allow_abbrev=False)
    top.add_argument("--pin", required=True)
    sub = top.add_subparsers(dest="op", required=True)
    sub.add_parser("check")
    sub.add_parser("stage").add_argument("out", type=Path)
    emit = sub.add_parser("emit")
    emit.add_argument("predicate")
    emit.add_argument("out", type=Path)
    compare = sub.add_parser("compare")
    compare.add_argument("answers", type=Path)
    compare.add_argument("out", type=Path)
    for op in ("census", "replay-census", "case"):
        cmd = sub.add_parser(op)
        cmd.add_argument("queries", type=Path)
        if op == "case":
            cmd.add_argument("mode", choices=("count", "new-q11"))
            cmd.add_argument("key")
            cmd.add_argument("middle", type=int)
        else:
            cmd.add_argument("out", type=Path)
            if op == "replay-census":
                cmd.add_argument("census_pin")
    return top.parse_args()


def main():
    if not (sys.version_info >= (3, 12) and sys.flags.isolated and sys.flags.no_site
            and sys.flags.dont_write_bytecode):
        raise RuntimeError("Python 3.12+ -IBS required")
    os.umask(0o077)
    args = cli()
    trust(ROOT, args.pin)
    sys.path.insert(0, str(ROOT))
    from common import SCORE, digest, manifest, read, require, write_fresh
    from census import census, selection
    import fixtures
    if args.op == "case":
        sys.stdout.buffer.write(selection(args.queries, args.key, args.middle, args.mode))
        return 0
    if args.op == "check":
        import checks
        checks.run()
        expected = fixtures.produce()
        for name, raw in expected.items():
            require(read(ROOT/name) == raw, "generated fixture mismatch "+name)
        print(json.dumps(dict(checked=True, enumerated_3x3=512, explicit_bag_2x2=16,
                              queries=len(expected["answers.tsv"].splitlines())-1,
                              fixture_pin=digest(manifest(expected))), sort_keys=True))
        return 0
    summary = {}
    if args.op == "stage":
        outputs = fixtures.query_files()
    elif args.op == "emit":
        from controls import EXTRA, query
        outputs = {k+".rq": query(args.predicate, k).encode() for k in SCORE + EXTRA}
    elif args.op == "compare":
        from judge import compare
        require(not args.out.resolve().is_relative_to(args.answers.resolve()), "separate audit output")
        summary, outputs = compare(args.answers)
    else:
        require(not args.out.resolve().is_relative_to(args.queries.resolve()), "separate census output")
        outputs = census(args.queries)
        summary = json.loads(outputs["summary.json"])
        if args.op == "replay-census":
            trust(args.out, args.census_pin)
            require(read(args.out/"SHA256SUMS") == manifest(outputs), "census replay mismatch")
            print(json.dumps(dict(replayed=True, **summary), sort_keys=True))
            return 0
    commitment = write_fresh(args.out, outputs)
    print(json.dumps(dict(manifest=commitment, files=len(outputs), **summary), sort_keys=True))
    return int(not summary.get("complete", True))


if __name__ == "__main__":
    sys.exit(main())
