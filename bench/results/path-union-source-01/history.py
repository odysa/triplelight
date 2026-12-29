"""Read pinned Git objects without checkout. Export only the validated source set."""

from io import BytesIO
import os
from pathlib import PurePosixPath
import re
import subprocess

from overlay import digest, manifest, need

ROOTS = ("Cargo.lock", "Cargo.toml", "LICENSE", "README.md", "THIRD_PARTY_NOTICES.md",
         "rust-toolchain.toml", "src", "crates", "vendor", "examples",
         "bench/vldb/wdbench/Cargo.toml", "bench/vldb/wdbench/Cargo.lock",
         "bench/vldb/wdbench/src", "bench/vldb/wdbench/worker.py", "bench/vldb/wdbench/framed.py")


def git(repo, *args, stdin=b""):
    env = {"PATH": os.environ.get("PATH", os.defpath), "GIT_OPTIONAL_LOCKS": "0",
           "GIT_NO_REPLACE_OBJECTS": "1", "GIT_NO_LAZY_FETCH": "1", "GIT_ALLOW_PROTOCOL": ""}
    return subprocess.check_output(["git", "-C", str(repo), *args], env=env, input=stdin)


def safe(name):
    path = PurePosixPath(name)
    return (path.parts and not path.is_absolute() and path.as_posix() == name and
            ".." not in path.parts and ".git" not in path.parts and
            all(c.isprintable() and c not in "\\:" for c in name))


def read(repo, sources):
    def listing(key):
        return git(repo, "ls-tree", "-r", "-z", sources[key], "--", *ROOTS)

    base = listing("base")
    need(base == listing("later"), "different selected Git trees")
    names = {}
    for row in base.removesuffix(b"\0").split(b"\0"):
        header, path = row.split(b"\t", 1)
        m = re.fullmatch(rb"100644 blob ([0-9a-f]{40})", header)
        name = path.decode()
        need(m and safe(name) and name not in names, "selected Git entry")
        names[name] = m[1]
    need(len(names) == 632, "stock coverage")
    batch = b"".join(h + b"\n" for h in names.values())
    stream = BytesIO(git(repo, "cat-file", "--batch", stdin=batch))
    files = {}
    for path, oid in names.items():
        found, kind, size = stream.readline().split()
        need(found == oid and kind == b"blob" and size.isdigit(), "missing Git object")
        files[path] = stream.read(int(size))
        need(len(files[path]) == int(size) and stream.read(1) == b"\n", "Git framing")
    need(not stream.read() and digest(manifest(files)) == sources["variants"]["stock"]["source_sha256"],
         "stock inventory")
    need(all(digest(files[p]) == h for p, h in sources["locks"].items()), "Cargo locks")
    return files


def write(out, files, baseline, patch):
    """All validation happens first. Use a new directory and never replace a path."""
    need(all(safe(name) for name in files), "unsafe output")
    out.mkdir(mode=0o700)
    tree = out / "tree"
    tree.mkdir()
    for name, data in files.items():
        path = tree / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as handle:
            handle.write(data)
    if patch is not None:
        changes = {p: data for p, data in files.items() if data != baseline.get(p)}
        with (out / "treatment.diff").open("xb") as handle:
            handle.write(patch)
        with (out / "SOURCE.sha256").open("xb") as handle:
            handle.write(manifest(changes))
    # This last inventory serves as a completion marker.
    with (out / "inputs.sha256").open("xb") as handle:
        handle.write(manifest(files))
