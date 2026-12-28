"""Recover a historical trial as an exact patch without touching the checkout."""
import argparse
import gzip
import hashlib
import os
from pathlib import Path
import re
import subprocess
import tempfile

BASE = "d94f7a5afe4982f8903a14f231c12c4370e32341"
RELEASE = "9591f562641cb6a94aff158ff98849a77e05f57b"
MEASURED = "6b474b5218b08c1a2e08d0c723745edd545eda6b"
TREE = "57da17ce7b6f45d97787eca0765a8d13c164d42f"
ROOT = Path(__file__).resolve().parent
CHECKOUT = ROOT.parents[3]
FILES = [
    ".github/workflows/ci.yml",
    "bench/vldb/path-reducers/PathChallenge.java",
    "bench/vldb/path-reducers/README.md",
    "bench/vldb/path-reducers/oracle.py",
    "bench/vldb/path-reducers/packet.py",
    "bench/vldb/path-reducers/suite.py",
    "crates/triplelight-exec/src/path/mod.rs",
    "crates/triplelight-exec/src/path/physical/mod.rs",
    "crates/triplelight-exec/src/path/source.rs",
    "crates/triplelight-exec/src/path/source/anchor.rs",
    "crates/triplelight-exec/src/path/source/chain.rs",
    "crates/triplelight-exec/src/path/source/grouped.rs",
    "crates/triplelight-exec/src/path/source/grouped/tests.rs",
    "crates/triplelight-exec/src/path/source/powers.rs",
    "crates/triplelight-exec/src/path/source/powers/tests.rs",
    "tests/query/paths/mod.rs",
    "tests/query/paths/order.rs"
]


def require(condition, label):
    if not condition:
        raise ValueError(label)


def git(*argv, env, data=b""):
    return subprocess.run(
        ["git", *argv], cwd=CHECKOUT, env=env, input=data, check=True, stdout=subprocess.PIPE
    ).stdout


def recover():
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env["GIT_OPTIONAL_LOCKS"] = "0"
    env["GIT_NO_LAZY_FETCH"] = "1"
    env["GIT_NO_REPLACE_OBJECTS"] = "1"
    original = git("rev-parse", "--path-format=absolute", "--git-path", "objects", env=env)
    path = Path(os.fsdecode(original.rstrip(b"\n")))
    require(path.is_absolute() and path.is_dir() and os.pathsep not in str(path), "alternate path")
    # Populate only the 17 changed paths from the released code. Reverse
    # the post-measurement edits on those paths. All other files come from
    # the exact historical baseline, including the rest of the workspace.
    with tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory)
        (tmp/"objects").mkdir()
        env.update(
            GIT_INDEX_FILE=str(tmp/"index"),
            GIT_OBJECT_DIRECTORY=str(tmp/"objects"),
            GIT_ALTERNATE_OBJECT_DIRECTORIES=str(path),
        )
        git("read-tree", BASE, env=env)
        entries = git("ls-tree", "-rz", "--full-tree", RELEASE, "--", *FILES, env=env)
        require(entries.endswith(b"\0"), "missing entries")
        seen = []
        for entry in entries[:-1].split(b"\0"):
            label, filename = entry.split(b"\t", 1)
            require(re.fullmatch(rb"100644 blob [a-f0-9]{40}", label), "unexpected mode")
            seen.append(filename.decode("ascii"))
        require(sorted(seen)==sorted(FILES), "exact input paths")
        git("update-index", "-z", "--index-info", env=env, data=entries)
        delta = (ROOT / "to-measured.patch.gz").read_bytes()
        require(hashlib.sha256(delta).hexdigest() == "4f437eb3df750b37c261b2269e4a52e117a556fc87ab170a584c28c8f74e15c2", "edit commitment")
        git("apply", "--cached", "--whitespace=error", "-", env=env, data=gzip.decompress(delta))
        digest = git("write-tree", env=env).decode().strip()
        require(digest == TREE, "trial tree")
        final = git("diff", "--cached", "--no-ext-diff", "--no-textconv", "--no-color",
                    "--no-renames", "--full-index", "--binary", "--src-prefix=a/", "--dst-prefix=b/",
                    BASE, "--", env=env)
        git("read-tree", BASE, env=env)
        git("apply", "--cached", "--whitespace=error", "-", env=env, data=final)
        require(git("write-tree", env=env).strip() == TREE.encode(), "round trip")
        return final


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--patch", type=Path, help="new output file for application at the baseline")
    options = p.parse_args()
    changes = recover()
    if options.patch:
        with options.patch.open("xb") as f:
            f.write(changes)
    print("base", BASE)
    print("measured", MEASURED)
    print("recovered tree", TREE)


if __name__ == "__main__":
    main()
