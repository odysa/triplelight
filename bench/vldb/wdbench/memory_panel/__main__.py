"""Validate one memory-panel release or regenerate it from its original private ledger."""
import argparse
import gzip
import json
from pathlib import Path
import sys
import zlib

from audit_pack import encoded, parse, require
from prepare import digest
from .project import project
from .replay import replay


def check(raw, expected):
    require(digest(raw) == expected, "archive commitment")
    payload = gzip.decompress(raw)
    data = parse(payload)
    require(encoded(data) == payload, "noncanonical projection")
    return replay(data)


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("archive", type=Path)
    cli.add_argument("summary", type=Path)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--sha256", help="independent archive pin for public replay")
    mode.add_argument("--project", type=Path, help="private input directory, writes two new files")
    args = cli.parse_args(argv)
    if args.project:
        data = project(args.project)
        raw = gzip.compress(encoded(data), mtime=0)
        summary = check(raw, digest(raw))
        require(not args.archive.exists() and not args.summary.exists(), "use fresh output paths")
        for path, content in ((args.archive, raw), (args.summary, encoded(summary))):
            with path.open("xb") as stream:
                stream.write(content)
    else:
        raw = args.archive.read_bytes()
        summary = check(raw, args.sha256)
        require(encoded(summary) == args.summary.read_bytes(), "summary differs from replay")
    print(json.dumps(dict(archive_sha256=digest(raw), assigned=summary["assigned"], outcomes=summary["outcomes"],
                          cold_slots=summary["cold_slots"], active_slots=summary["active_slots"]), sort_keys=True))
    return int(any(slot.get("issues") for slot in summary["slots"]))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, EOFError, AttributeError, IndexError, KeyError, TypeError, ValueError, zlib.error) as error:
        print(f"Memory panel rejected ({type(error).__name__})", file=sys.stderr)
        sys.exit(2)
