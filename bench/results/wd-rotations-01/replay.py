"""Rebuild the restricted aggregate from a separately pinned timing projection."""
from argparse import ArgumentParser
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lx_report import summarize
from lx_table import render
from lx_schema import decode, digest, encoded, require


def replay(raw, expected):
    require(digest(raw) == expected, "projection digest")
    panel = [decode(line) for line in raw.splitlines()]
    require(raw == b"".join(map(encoded, panel)), "non-canonical session stream")
    return encoded(summarize(panel))


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("sessions", type=Path)
    p.add_argument("--sessions-sha256", required=True)
    p.add_argument("--report-sha256", required=True)
    p.add_argument("--out", type=Path, help="write a fresh copy of the rebuilt report")
    p.add_argument("--markdown", type=Path, help="optional fresh compact tables")
    args = p.parse_args()
    report = replay(args.sessions.read_bytes(), args.sessions_sha256)
    require(digest(report) == args.report_sha256, "report digest")
    if args.out:
        with args.out.open("xb") as f:
            f.write(report)
    summary = decode(report)
    if args.markdown:
        with args.markdown.open("xb") as f:
            f.write(render(summary).encode())
    print(f"{summary['sessions']} sessions, {summary['attempted']} attempts, "
          f"{summary['verified']} V3 matches, mismatches={summary['reference'].get('mismatch', 0)}")


if __name__ == "__main__":
    main()
