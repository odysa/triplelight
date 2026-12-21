"""Build an additional, benchmark-only executable from each exact subject revision."""
import argparse
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile

from prepare import digest
from trial import PINS


def compile_probe(root, revision, prefetch=False):
    root.mkdir()
    source = Path(__file__).with_name("ask.rs")
    archive = subprocess.check_output(["git", "archive", revision, "Cargo.toml", "Cargo.lock",
                                       "README.md", "rust-toolchain.toml", "src", "crates",
                                       "vendor", "bench/vldb/wdbench"])
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(root, filter="data")
    bench = root / "bench/vldb/wdbench"
    shutil.copyfile(source, bench / "src/bin/sp2-ask.rs")
    env = dict(os.environ, CARGO_TARGET_DIR=str(root.resolve() / "target"), CARGO_BUILD_JOBS="1",
               CARGO_INCREMENTAL="0", RUSTFLAGS="")
    flags = ["--release", "--offline", "--locked", "--bin", "sp2-ask"]
    if prefetch:
        subprocess.run(["cargo", "fetch", "--locked"], env=env, cwd=bench, check=True)
    for action in ("test", "build"):
        subprocess.run(["cargo", action, *flags], env=env, cwd=bench, check=True)
    meta = dict(revision=revision, helper=digest(source), lock=digest(bench / "Cargo.lock"),
                flags=flags, binary=digest(root / "target/release/sp2-ask"),
                rustc=subprocess.check_output(["rustc", "--version"], text=True, cwd=bench).strip())
    (root / "probe.json").write_text(json.dumps(meta, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--prefetch", action="store_true", help="fetch the locked WD dependencies first")
    args = parser.parse_args()
    args.root.mkdir(exist_ok=True)
    for label, pin in PINS.items():
        compile_probe(args.root / label, pin, args.prefetch)
