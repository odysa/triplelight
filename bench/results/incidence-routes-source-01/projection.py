"""Reconstruct only the Rust build inputs for the route study."""

import argparse
import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import restore as source

LATIN = "d0d7b7f4ca4bdbbef479f79b99032350f9c150e4116f6ec6be114f1bedde5fb0"
TREE = "4795668c7cb30d8a0d44f9414743b8f55bfae06c"
PATCH = "9c3b5b645e683f848a798635027b2a39a740a038f2c151132bacd3c890ce0211"
INPUTS = "2b57c0dc67a9da56636f1c8f91b87bba121cf59e5bee3683067ef44a02c1c665"
DELTA = source.HERE / "worker.patch"


def projection():
    source.read(DELTA, PATCH)
    files = source.entries(source.read(source.HERE / "worker.sha256", INPUTS))
    source.require(len(files) == 674, "worker input count")
    return files


def ancestor(results):
    parent = results / "incidence-latin-tools-01/worker"
    source.require(parent == parent.resolve(), "linked worker parent")
    files = source.entries(source.read(parent / "SHA256SUMS", LATIN))
    source.verify_tree(parent, files | {"SHA256SUMS": LATIN})
    return parent


def extract(results, repo, target):
    source.require(
        not target.exists() and not target.is_symlink() and target.parent.is_dir()
        and not target.resolve().is_relative_to(repo)
        and not target.resolve().is_relative_to(source.HERE),
        "choose a fresh source directory outside the repository and packet",
    )
    parent = ancestor(results)
    # Parent reads public blobs and writes only into a new directory.
    subprocess.run(
        [sys.executable, "-IBS", "-Werror", parent / "restore.py", "extract", repo, target],
        check=True,
    )
    subprocess.run(
        ["git", "apply", "--no-index", "--unidiff-zero", "--whitespace=error-all", DELTA],
        cwd=target,
        env={
            "PATH": os.environ["PATH"],
            "GIT_CEILING_DIRECTORIES": str(target.parent.resolve()),
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_NO_LAZY_FETCH": "1",
            "GIT_ALLOW_PROTOCOL": "",
        },
        check=True,
    )


def main():
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="action", required=True)
    stage = sub.add_parser("extract")
    stage.add_argument("repo", type=Path)
    stage.add_argument("target", type=Path)
    stage.add_argument("--results", type=Path, default=source.HERE.parent)
    sub.add_parser("verify").add_argument("target", type=Path)
    args = cli.parse_args()
    source.archive()
    files = projection()
    if args.action == "extract":
        extract(args.results.resolve(strict=True), args.repo.resolve(strict=True), args.target)
    source.verify_tree(args.target, files)
    print("Verified 674 projected inputs for", TREE)


if __name__ == "__main__":
    main()
