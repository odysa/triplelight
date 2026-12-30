"""One experiment or one offline replay. No live activity in check, verify or export."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import signal
import sys

ROOT = Path(__file__).resolve().parent
ORACLE = "3f407eabf46913994dee6df688cc58bd2cf29538c390392af5645f3f94a33ccd"


def trust(folder, pin):
    manifest = folder/"SHA256SUMS"
    if (not re.fullmatch("[0-9a-f]{64}", pin) or not manifest.is_file() or manifest.is_symlink()
            or manifest.stat().st_size > 16384):
        raise ValueError("invalid source manifest")
    raw = manifest.read_bytes()
    if sha256(raw).hexdigest() != pin:
        raise ValueError("wrong source pin")
    lines = []
    for path in sorted(folder.iterdir()):
        if path == manifest:
            continue
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 1 << 20:
            raise ValueError("source folder")
        lines.append(f"{sha256(path.read_bytes()).hexdigest()}  {path.name}\n")
    if "".join(lines).encode() != raw:
        raise ValueError("changed source")


def inventory(folder, files):
    from spec import read, sha
    return "".join(f"{sha(read(folder/k, 32 << 20))}  {k}\n" for k in sorted(files)).encode()


def seal(folder, rows, source, kit):
    import audit
    from spec import need, emit, sha
    names, output, summary, _ = audit.derive(folder, rows, source, kit)
    need({p.name for p in folder.iterdir()} == names, "pre-seal inventory")
    for k, raw in output.items():
        emit(folder/k, raw)
    listing = inventory(folder, names | set(output))
    emit(folder/"EVIDENCE.sha256", listing)
    return sha(listing)


def replay(folder, rows, source, args, mark):
    import audit
    from spec import need, pin, read, sha
    folder = folder.resolve(strict=True)
    def validate():
        recorded = read(folder/"EVIDENCE.sha256", 16 << 10)
        need(sha(recorded) == pin(mark), "outer evidence pin")
        files = {p.name for p in folder.iterdir()} - {"EVIDENCE.sha256"}
        need(recorded == inventory(folder, files), "evidence inventory")
        return files
    present = validate()
    anchors = dict(ids=args.ids_sha, http=args.http_sha, build=args.build_pin)
    names, output, summary, bodies = audit.derive(folder, rows, source, args.kit, anchors)
    need(names | set(output) == present and all(read(folder/k) == buf for k, buf in output.items()),
         "summary drift")
    validate()
    return summary, bodies


def cli():
    top = argparse.ArgumentParser(allow_abbrev=False)
    top.add_argument("--kit", required=True)
    top.add_argument("--queries", type=Path, default=ROOT.parent/"jointqueries1298")
    commands = top.add_subparsers(dest="action", required=True)
    commands.add_parser("check")
    for key in ("run", "verify", "export"):
        cmd = commands.add_parser(key, allow_abbrev=False)
        cmd.add_argument("--ids-sha", required=True)
        cmd.add_argument("--http-sha", required=True)
        cmd.add_argument("--build-pin")
        if key == "run":
            cmd.add_argument("--ids", type=Path, required=True)
            cmd.add_argument("--http", type=Path, required=True)
        else:
            cmd.add_argument("--seal", required=True)
            cmd.add_argument("--evidence", type=Path, required=True)
        if key != "verify":
            cmd.add_argument("--out", type=Path, required=True)
    return top.parse_args()


def run(args, rows, source):
    import acquire
    def interrupt(*_):
        raise acquire.Cancelled()
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, interrupt)
    try:
        dest = acquire.collect(args, rows, source)
        trust(ROOT, args.kit)
        trust(source, ORACLE)
        mark = seal(dest, rows, source, args.kit)
        print("SEALED", mark, flush=True)
        return dest, mark
    except BaseException as exc:
        dest = args.out/"evidence"
        # Keep the original exception and an unaccepted prefix. No repair in place.
        if dest.is_dir() and not dest.is_symlink() and not (dest/"EVIDENCE.sha256").exists():
            print("NO_SEAL", type(exc).__name__, file=sys.stderr)
        raise


def main():
    if not (sys.flags.isolated and sys.flags.dont_write_bytecode and sys.flags.no_site
            and sys.version_info >= (3, 12)):
        raise RuntimeError("Python 3.12+ -IBS required")
    os.umask(0o077)
    args = cli()
    source = args.queries.resolve(strict=True)
    trust(ROOT, args.kit)
    trust(source, ORACLE)
    sys.path[:0] = [str(ROOT), str(source)]
    from spec import cases, emit, need
    rows = cases(source)
    if args.action == "check":
        import synthetic
        synthetic.check(rows, source, args.kit)
        return 0
    folder, mark = (run(args, rows, source) if args.action == "run" else (args.evidence, args.seal))
    summary, bodies = replay(folder, rows, source, args, mark)
    if args.action == "export":
        out = args.out.resolve()
        need(not out.exists() and not args.out.is_symlink() and out.parent.is_dir()
             and all(not out.is_relative_to(p) for p in (source, ROOT, folder.resolve())), "fresh export")
        out.mkdir()
        for mode, responses in bodies.items():
            (out/mode).mkdir()
            for name, body in responses.items():
                emit(out/mode/name, body)
    print(json.dumps(summary, sort_keys=True))
    return int(not summary["accepted"])


if __name__ == "__main__":
    sys.exit(main())
