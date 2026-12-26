"""Observe a dedicated immutable WDBench snapshot without touching unrelated files."""

from argparse import ArgumentParser
from hashlib import sha256
import json
import mmap
import os
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from layout_trials import FILES, evict, resident_pages  # noqa: E402


def observe(store):
    result = {}
    for name in FILES:
        path = store / name
        with path.open("rb") as f:
            size = path.stat().st_size
            n = resident_pages(f.fileno())
        pages = (size + mmap.PAGESIZE - 1) // mmap.PAGESIZE
        result[name] = dict(bytes=size, pages=pages, resident=n)
    return result


def capture(store, cold):
    if sys.platform != "linux" or (store / "CURRENT").exists():
        raise ValueError("Linux and a bare immutable snapshot required")
    for name in FILES:
        path = store / name
        if path.is_symlink() or not path.is_file() or path.stat().st_uid != os.getuid():
            raise ValueError("expected dedicated regular files owned by the caller")
    identity = sha256((store / "MANIFEST").read_bytes()).hexdigest()
    start = time.monotonic_ns()
    remaining = evict(store) if cold else None
    files = observe(store)
    return dict(
        boot=sha256(Path("/proc/sys/kernel/random/boot_id").read_bytes()).hexdigest(),
        manifest_sha256=identity,
        start_ns=start,
        end_ns=time.monotonic_ns(),
        page_size=mmap.PAGESIZE,
        advise_requested=cold,
        bytes_after_advice=remaining,
        files=files,
        observed_cold=all(not f["resident"] for f in files.values()),
        observed_resident=all(f["resident"] == f["pages"] for f in files.values()),
    )


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("store", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--cold", action="store_true", help="advise only these six store files"
    )
    args = parser.parse_args()
    with args.output.open("x") as out:
        result = capture(args.store, args.cold)
        json.dump(result, out, sort_keys=True, indent=2)
        out.write("\n")
    print(sum(f["resident"] for f in result["files"].values()), "resident pages")


if __name__ == "__main__":
    main()
