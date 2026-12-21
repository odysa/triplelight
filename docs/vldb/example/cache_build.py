"""Link only the standalone counter worker against the registered engine revision."""

from pathlib import Path
import json
import os
import subprocess
import sys

from .integrated import HERE, SOURCE, as_json, checksum

WORKER = HERE / "cache_worker.rs"


def compile_worker(repo, worker):
    repo = repo.resolve(strict=True)
    worker = worker.resolve()
    env = os.environ | dict(CARGO_INCREMENTAL="0", CARGO_PROFILE_DEV_DEBUG="0")
    subtree = ["Cargo.toml", "Cargo.lock", "rust-toolchain.toml", "build.rs", "src", "crates", "vendor"]
    subprocess.run(["git", "diff", "--quiet", SOURCE, "--", *subtree], cwd=repo, check=True)
    data = subprocess.check_output(
        ["cargo", "build", "--offline", "--locked", "--profile", "dev", "-j1",
         "--lib", "--bin", "triplelight", "--message-format=json"], cwd=repo, env=env)
    records = [json.loads(line) for line in data.splitlines()]
    files = [Path(f) for record in records for f in record.get("filenames", [])]
    lib, = [f for f in files if f.name == "libtriplelight.rlib"]
    cli, = [Path(row["executable"]) for row in records
            if row.get("executable") and row["target"]["name"] == "triplelight"]
    paths = sorted({f.parent for f in files})
    search = ["-L" + str(p) for p in paths]
    search += ["-L" + p for record in records for p in record.get("linked_paths", [])]
    subprocess.run(["rustc", "--edition=2024", "-Dwarnings", "-C", "overflow-checks=yes",
                    "-C", "debuginfo=0", "--extern", "triplelight=" + str(lib), *search,
                    WORKER.resolve(), "-o", worker], cwd=repo, env=env, check=True)
    artifacts = {"library": lib, "cli": cli, "source": WORKER, "worker": worker}
    return dict(revision=SOURCE, rustc=subprocess.check_output(["rustc", "-Vv"], cwd=repo).decode(),
                sha256={k: checksum(p.read_bytes()) for k, p in artifacts.items()})


if __name__ == "__main__":
    print(as_json(compile_worker(*map(Path, sys.argv[1:]))))
