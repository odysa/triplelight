"""Check the source packet offline. Optionally recover the selected project files."""

import argparse
import hashlib
from io import BytesIO
import json
import lzma
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from changes import expand, inventory, need, restore, sha

META = "49260da990d859f6107d53c553f3d9ec0da84eefbbefa5b0a9c58924058cb324"
ROOTS = ("Cargo.lock", "Cargo.toml", "LICENSE", "README.md", "THIRD_PARTY_NOTICES.md",
         "rust-toolchain.toml", "src", "crates", "vendor", "examples",
         "bench/vldb/wdbench/Cargo.toml", "bench/vldb/wdbench/Cargo.lock",
         "bench/vldb/wdbench/src", "bench/vldb/wdbench/worker.py", "bench/vldb/wdbench/framed.py")


def index(raw):
    entries = [line.split("  ", 1) for line in raw.decode().splitlines()]
    result = {}
    for digest, name in entries:
        p = PurePosixPath(name)
        need(re.fullmatch("[0-9a-f]{64}", digest) and p.parts and name == p.as_posix()
             and not p.is_absolute() and ".." not in p.parts and ".git" not in p.parts
             and all(c.isprintable() and c not in "\\:" for c in name)
             and name not in result, "invalid inventory entry")
        result[name] = digest
    need(inventory(result) == raw, "inventory order")
    return result


def packet():
    seals = index((HERE / "SHA256SUMS").read_bytes())
    need(set(seals) == {"changes.py", "verify.py", "test_verify.py", "verify.sh", "README.md",
                        "lineage.json", "lineage.xz", "stock.xz", "synthetic/fixtures.py",
                        "synthetic/reference.py", "synthetic/native.py"}, "packet coverage")
    for path, digest in seals.items():
        need(sha((HERE / path).read_bytes()) == digest, "file mismatch " + path)
    raw = (HERE / "lineage.json").read_bytes()
    need(sha(raw) == META, "lineage record")
    return json.loads(raw)


def reconstruct(meta):
    raw = expand((HERE / "stock.xz").read_bytes())
    need(sha(raw) == meta["stock"], "stock inventory")
    stock = index(raw)
    patch, changed = restore((HERE / "lineage.xz").read_bytes(), meta)
    additions = {p: sha(data) for p, data in changed.items()}
    need(len(stock) == 632 and len(changed) == 11 and not stock.keys() & changed.keys(), "addition scope")
    need(stock["Cargo.lock"] == meta["cargo_lock"], "lockfile")
    patch_sha = inventory(additions)
    combined = inventory(stock | additions, "./")
    need(sha(patch_sha) == meta["additions"] and sha(combined) == meta["combined"], "source commitments")
    return stock, changed, {"stock.sha": raw, "gram.patch": patch, "patch.sha": patch_sha, "source.sha": combined}


def history(repo, commit, stock):
    def git(*args, stdin=b""):
        env = {"PATH": os.environ.get("PATH", os.defpath), "GIT_OPTIONAL_LOCKS": "0",
               "GIT_NO_REPLACE_OBJECTS": "1", "GIT_NO_LAZY_FETCH": "1", "GIT_ALLOW_PROTOCOL": ""}
        return subprocess.check_output(["git", "-C", str(repo), *args], input=stdin, env=env)

    listing = git("ls-tree", "-rz", commit, "--", *ROOTS)
    objects = {}
    for row in listing.removesuffix(b"\0").split(b"\0"):
        head, name = row.split(b"\t", 1)
        path = name.decode()
        match = re.fullmatch(rb"100644 blob ([0-9a-f]{40})", head)
        need(match and path in stock and path not in objects, "historical Git tree")
        objects[path] = match[1]
    need(stock.keys() == objects.keys(), "incomplete historical selection")
    batch = b"".join(oid + b"\n" for oid in objects.values())
    stream = BytesIO(git("cat-file", "--batch", stdin=batch))
    files = {}
    for path, expected in objects.items():
        oid, kind, size = stream.readline().split()
        need(oid == expected and kind == b"blob" and size.isdigit(), "Git object")
        body = stream.read(int(size))
        need(len(body) == int(size) and stream.read(1) == b"\n" and sha(body) == stock[path], "historical bytes")
        files[path] = body
    need(not stream.read(), "trailing Git object")
    return files


def export(dest, outputs, tree=None):
    dest.mkdir(mode=0o700)
    if tree is not None:
        for path, raw in tree.items():
            target = dest / "tree" / path
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as handle:
                handle.write(raw)
    for name, data in outputs.items():
        with (dest / name).open("xb") as handle:
            handle.write(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", type=Path, help="full clone with the baseline commit")
    parser.add_argument("--out", type=Path, help="new directory for the patch, manifests and optional tree")
    parser.add_argument("--binary", type=Path, help="compare a retained historical executable without running it")
    args = parser.parse_args()
    meta = packet()
    stock, changed, outputs = reconstruct(meta)
    tree = None
    if args.history:
        tree = history(args.history, meta["base"], stock) | changed
        need(inventory({k: sha(v) for k, v in tree.items()}, "./") == outputs["source.sha"], "source bytes")
    if args.binary:
        release = meta["release"]
        need(args.binary.stat().st_size == release["example_bytes"], "executable length")
        with args.binary.open("rb") as stream:
            need(hashlib.file_digest(stream, "sha256").hexdigest() == release["example_sha256"], "executable pin")
    if args.out:
        export(args.out, outputs, tree)
    scope = "643 files" if tree else "632 base commitments and 11 reconstructed files"
    print(f"Exact Gram source verified ({scope}).")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, IndexError, KeyError, TypeError, OSError, EOFError, lzma.LZMAError,
            subprocess.CalledProcessError) as e:
        sys.exit(f"Verification failed: {e}")
