"""One immutable full-cohort acquisition. No timing claims."""

import json
import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from driver import (
    EXPECTED,
    HERE,
    MIB,
    ORDERS,
    PLAN,
    STREAMS,
    collect,
    inventory,
    native,
    peak,
    pin,
    reference,
    save,
    sha,
)


def identity(path):
    info = path.stat()
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def acquire(public, build, source, out):
    os.umask(0o077)
    plan, truth = reference(public)
    exe = build / "coarse"
    package = sha(HERE / "SHA256SUMS")
    assert (build / "package.sha256").read_text().strip() == package
    expected_exe = json.loads((build / "tests/passed.json").read_text())["exe"]
    pin(exe, expected_exe, 64 * MIB)
    out.mkdir()
    assert shutil.disk_usage(out).free >= 4 * EXPECTED["rows"] + 64 * MIB, (
        "need space for numeric image and logs"
    )
    original = identity(source)
    pin(source, EXPECTED["image"], EXPECTED["bytes"])
    assert original[2] == EXPECTED["bytes"] and original == identity(source)
    save(
        out / "registration.json",
        dict(
            expected=EXPECTED,
            plan=PLAN,
            exe=expected_exe,
            package=package,
            binary_tests=sha(build / "tests/passed.json"),
            toolchain=sha(build / "toolchain.txt"),
        ),
    )
    dest = out / "image.coarse"
    native([exe, "pack", source, HERE / "plan.tsv", dest], out, "pack")
    assert original == identity(source)
    image_id = identity(dest)
    receipt = inventory(out / "pack.tsv", plan, dest)
    assert receipt["bytes"] <= 4 * EXPECTED["rows"]
    save(out / "storage.json", receipt)
    digest = sha(dest)
    save(
        out / "encoded.json",
        dict(
            image=digest, pack=sha(out / "pack.tsv"), storage=sha(out / "storage.json")
        ),
    )

    def check(pipe):
        return collect(pipe, out, plan, truth)

    orders = native([exe, "audit", dest], out, "audit", check)
    assert image_id == identity(dest)
    assert original == identity(source)
    assert sha(exe) == expected_exe
    save(out / "orders.json", orders)
    pin(out / "orders.json", ORDERS)
    pin(out / "streams.tsv", STREAMS)
    assert all(orders[k] == EXPECTED[k] for k in ("PSO", "POS", "predicates", "rows"))
    inventory_bytes = sum(v.stat().st_size for v in out.iterdir())
    assert inventory_bytes < receipt["bytes"] + 64 * MIB - 65536
    save(
        out / "verified.json",
        dict(
            image_sha256=digest,
            orders=orders,
            bytes=receipt["bytes"],
            rss=peak(),
            artifacts_before_receipt_bytes=inventory_bytes,
            hashes={v.name: sha(v) for v in sorted(out.iterdir()) if v != dest},
        ),
    )


if __name__ == "__main__":
    if len(sys.argv) != 5:
        raise SystemExit("use run.py PUBLIC BUILD GRAPH.SEG FRESH_RUN")
    acquire(*[Path(p).resolve() for p in sys.argv[1:]])
