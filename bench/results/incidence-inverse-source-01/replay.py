"""Rebuild a TLSKP001 sidecar and require every historical deterministic byte."""

import argparse
from hashlib import file_digest
import json
import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import release

EXPECTED = {
    "weave": (
        "97bc96b4111ad4db4b44cd8515ba0d2ce58dfcf9c334d4a27802378367d50954",
        198513992,
        "729a15cabda12a316a3c2f97ce290b9432fab014637c9b7ca778aa9ceb569e24",
    ),
    "adaptive": (
        "bc165995d73c46322eff80fc4154de8062c12f8f663475bfc3bf720e38abb6d6",
        192675000,
        "797d25b16e12e3d7ec171671e41ff8db464a20c4095a8ecb8dfdaef577ab3cd0",
    ),
}
BASE = "61068f8448415f67e2f9585ca8bf236f4c5253257d17c30efbbcc298005fcb50"
ORIGINAL = "279bbc2e6f1fcf223665582d4a007eb7059ea2343b909ff2562e9d7096e3ba0d"


def historical(path, mode):
    pin, n, digest = EXPECTED[mode]
    raw = release.checked(path / "verified.json", 8192, pin)
    data = json.loads(raw)
    assert data["sidecar_sha256"] == digest and data["sidecar_bytes"] == n
    assert data["image_sha256"] == BASE and data["worker_sha256"] == release.WORKER
    assert data["mode"] == mode and data["package_sha256"] == release.ACQUISITION
    assert data["numeric"] == 4814939928 + n <= data["numeric_cap"] == 5014271192
    assert data["totals"]["matched_slots"] == 937257820
    assert data["totals"]["worst"] == 14
    return raw


def compare(raw, mode, worker):
    """Allow the hash of the freshly built binary to differ, and nothing else."""
    pin, _, _ = EXPECTED[mode]
    from hashlib import sha256

    value = json.loads(raw)
    if value["mode"] != mode or value["worker_sha256"] != worker:
        raise ValueError("wrong run or worker")
    old = worker.encode("ascii")
    if (
        raw.count(old) != 1
        or sha256(raw.replace(old, release.WORKER.encode())).hexdigest() != pin
    ):
        raise ValueError("receipt differs from historical commitments")


def source(path, seal):
    proof = json.loads(release.checked(path / "verified.json", 65536, seal))
    assert proof["image_sha256"] == BASE and proof["bytes"] == 4814939928
    assert (
        proof["orders"]["rows"] == 1253567798 and proof["orders"]["predicates"] == 8604
    )
    assert (
        proof["hashes"]["streams.tsv"]
        == "bfc41992b575ef401823a4e7c6b7734659752faa58f2cdf8f84a3cce1a121405"
    )
    assert (
        proof["hashes"]["orders.json"]
        == "185a915a4728143a355f4b7b4b4a2e791fb67dfe3e4c3b26c74b7a1d229ba6df"
    )
    for name in ["orders.json", "pack.tsv", "storage.json"]:
        release.checked(path / name, 1 << 20, proof["hashes"][name])


def verified_index(out, mode, worker):
    _, extent, pin = EXPECTED[mode]
    names = {"audit.err", "build.err", "shortcut.idx", "verified.json"}
    if out.is_symlink() or {p.name for p in out.iterdir()} != names:
        raise ValueError("missing or extra run outputs")
    for name in ("build.err", "audit.err"):
        release.checked(out / name, 0)
    compare(release.checked(out / "verified.json", 8192), mode, worker)
    index = out / "shortcut.idx"
    if index.is_symlink() or not index.is_file() or index.stat().st_size != extent:
        raise ValueError("invalid sidecar extent")

    with index.open("rb") as f:
        if file_digest(f, "sha256").hexdigest() != pin:
            raise ValueError("sidecar digest mismatch")
    return pin


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("build", type=Path)
    parser.add_argument("mode", choices=EXPECTED)
    parser.add_argument("result", type=Path)
    parser.add_argument(
        "--seal", default=ORIGINAL, help="separately saved base verified.json SHA-256"
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="rehash an existing completed sidecar and check its receipt",
    )
    args = parser.parse_args()
    os.umask(0o077)
    release.files()
    source(args.source, args.seal)
    worker = release.native(args.build)
    exe = args.build / "worker"
    if not args.check:
        if os.path.lexists(args.result) or args.result.resolve().is_relative_to(
            release.ROOT
        ):
            raise ValueError("use a fresh output outside this release")
        subprocess.run(
            [
                sys.executable,
                "-IBS",
                "-Werror",
                args.build / "core/kit.py",
                args.source,
                exe,
                args.mode,
                args.result,
            ],
            check=True,
        )
        if release.native(args.build) != worker:
            raise ValueError("changed worker")
        source(args.source, args.seal)
    print("Reproduced", args.mode, verified_index(args.result, args.mode, worker))


if __name__ == "__main__":
    main()
