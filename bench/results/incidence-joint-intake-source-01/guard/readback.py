"""Fresh independent TLCRS001 decoder on a completed direct build."""

import hashlib
import json
from pathlib import Path
import sys

if not __debug__ or len(sys.argv) != 6:
    raise SystemExit("readback.py CENSUS_PUBLIC COARSE_KIT BUILD IMAGE FRESH_CHECK")
public, coarse, build, image, out = map(lambda p: Path(p).resolve(), sys.argv[1:])
assert (
    hashlib.sha256((coarse / "SHA256SUMS").read_bytes()).hexdigest()
    == "d62bab4206cbf2f21fbc457e77f9dd97784c6acf82ea6228f161e9ee2650fa88"
)
for line in (coarse / "SHA256SUMS").read_text().splitlines():
    digest, filename = line.split()
    assert hashlib.sha256((coarse / filename).read_bytes()).hexdigest() == digest
sys.path.insert(0, str(coarse))


def main():
    from driver import ORDERS, STREAMS, collect, native, peak, pin, reference, save, sha

    assumed = json.loads(
        (Path(__file__).resolve().parent / "driver/forecast.json").read_text()
    )
    exe = build / "readback"
    pins = {
        name: h
        for h, name in (
            line.split() for line in (build / "BUILD").read_text().splitlines()
        )
    }
    pin(exe, pins["readback"], 64 << 20)
    plan, truth = reference(public)
    out.mkdir()
    before = image.stat()
    assert before.st_size == assumed["expected"]["bytes"]
    pin(image, assumed["archive_sha256"], before.st_size)

    def check(pipe):
        return collect(pipe, out, plan, truth)

    record = native([exe, "audit", image], out, "audit", check)
    after = image.stat()
    for name in ("st_dev", "st_ino", "st_ctime_ns", "st_mtime_ns", "st_size"):
        assert getattr(before, name) == getattr(after, name)
    save(out / "orders.json", record)
    pin(out / "orders.json", ORDERS)
    pin(out / "streams.tsv", STREAMS)
    save(
        out / "verified.json",
        dict(
            coarse=assumed["archive_sha256"],
            reader=sha(exe),
            orders=record,
            streams=STREAMS,
            rss=peak(),
        ),
    )


if __name__ == "__main__":
    main()
