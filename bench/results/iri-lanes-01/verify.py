"""Check historical source overlays. Full materialization needs local Git history."""

import argparse
import hashlib
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
BASE = "adb91d49fff6a42568c1b910b3c25a908b6ee5b0"
RECIPES = {
    "first": ("3f7d08f10e338dc409340c795df573444ca84173",
              "af8dc3f833f31ec1c85ea3f32a1279ca4b5d0be09810895a8e8ce255e01a501c", 4, 6),
    "second": ("c29b375ef80691f4dc96575d49edddee740dfe7e",
               "ad0d7ae7151994e23e642ab4003bd3469a60d6803e92a757c55274fe059f07fc", 11, 19),
}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def byte_file(name):
    return (ROOT / name).read_bytes()


def rows(name):
    records = {}
    for line in byte_file(name).decode().splitlines():
        h, path = line.split("  ")
        check(len(bytes.fromhex(h)) == 32 and path not in records, line)
        records[path] = h
    return records


def git(folder, *args, data=None):
    return subprocess.run(["git", "-C", str(folder), *args], check=True,
                          input=data, stdout=subprocess.PIPE).stdout


def overlay(tag, repo):
    tree, pin, old_count, new_count = RECIPES[tag]
    data = byte_file(tag + ".diff")
    if tag == "second":
        data = b"".join(b" \n" if line == b"\n" else line
                        for line in data.splitlines(keepends=True))
    check(digest(data) == pin, tag + " patch")
    old, new = rows(tag + ".base"), rows(tag + ".after")
    check(len(old) == old_count and len(new) == new_count and old.keys() < new.keys(),
          tag + " paths")
    with tempfile.TemporaryDirectory() as tmp:
        delta = git(tmp, "apply", "--no-index", "--numstat", "-", data=data)
        check(delta == byte_file(tag + ".tsv"), tag + " counts")
        names = [line.split("\t")[2] for line in delta.decode().splitlines()]
        check(names == list(new), tag + " touched paths")
        if repo is not None:
            # This clone is local, short-lived and never checked out.
            git(tmp, "clone", "-q", "--shared", "--no-checkout",
                "--", str(repo.resolve()), "scratch")
            work = Path(tmp) / "scratch"
            git(work, "read-tree", BASE)
            for path, h in old.items():
                check(digest(git(work, "cat-file", "blob", ":" + path)) == h, path)
            git(work, "apply", "--cached", "--whitespace=error", "-", data=data)
            check(git(work, "write-tree").decode().strip() == tree, tag + " tree")
            for path, h in new.items():
                check(digest(git(work, "cat-file", "blob", ":" + path)) == h, path)
            if tag == "first":
                for name, root in [
                    ("callback", "08580037d2404b51abf61fb0a391664df0e727a5"),
                    ("guard", "af22c4e96addaadd9b9e1ae35364ca8dec8dd27e"),
                ]:
                    git(work, "apply", "--cached", "--unidiff-zero", "--whitespace=error",
                        "-", data=byte_file(name + ".diff"))
                    check(git(work, "write-tree").decode().strip() == root, name)
    print(tag, pin, len(names), "files", "tree verified" if repo else "shape verified")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, help="local clone containing the fixed base")
    args = parser.parse_args()
    transcripts = []
    for variant in ("01", "02"):
        for mode in ("off", "ids", "ordered", "postings"):
            bad = (variant, mode) == ("01", "postings")
            suffix = "urn:s1,urn:s0" if bad else "urn:s0,urn:s1"
            transcripts.append(f"{variant}\t{mode}\t{101 if bad else 0}\turn:s0,urn:s1,{suffix}")
    check(byte_file("callback.tsv").decode().splitlines() == transcripts, "observations")
    for name in RECIPES:
        overlay(name, args.repo)
