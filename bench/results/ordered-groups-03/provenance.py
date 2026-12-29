"""Check the recorded release inputs in memory. Never apply a patch to a checkout."""

import hashlib
import json
import re

from receipts import HERE, digest, require

PATCH = "7fde294ee02b3c566100fc8efbfb7f4636d39ae8c77540bfcc9cf277efc279a1"
BASE = "9234258f6a774cb24a5e51098f5f5fd240d76fc9c4ce8787357db11f643c9f83"
AFTER = "be4a2bce925914e6933b4ede9fffc0bdecc2f6859965c739c515e99cc96207d5"
TREE = "03eb4e6f3668ba003ee6678772b29010b46eb21496ecf7aa191f1310a6baba33"
HARNESS = {"bench/vldb/passes.rs", "examples/embedded_bench.rs"}


def pins(name, pin):
    raw = (HERE / name).read_bytes()
    require(digest(raw) == pin, "code digest table")
    values = {}
    for line in raw.decode("ascii").splitlines():
        h, path = line.split("  ")
        require(path not in values and re.fullmatch("[a-f0-9]{64}", h), "source pin")
        values[path] = h
    return values


def hunks(raw):
    """Read the fixed five-file unified diff, including blank context lines."""
    patches = {}
    name = None
    lines = iter(raw.splitlines(keepends=True))
    for line in lines:
        if line.startswith(b"--- a/"):
            name = line[6:-1].decode("ascii")
            require(next(lines, None) == b"+++ b/" + line[6:] and name not in patches, "patch name")
            patches[name] = []
        elif line.startswith(b"@@ "):
            m = re.fullmatch(rb"@@ -(\d+),(\d+) \+(\d+),(\d+) @@\n", line)
            require(m is not None and name is not None, "hunk header")
            left, n, right, k = map(int, m.groups())
            patches[name].append((left - 1, n, right - 1, k, []))
        else:
            require(
                name is not None and patches[name] and line[:1] in (b" ", b"+", b"-", b"\n"),
                "patch body",
            )
            patches[name][-1][-1].append(line if line != b"\n" else b" \n")
    for sections in patches.values():
        require(sections, "empty diff")
        for _, n, _, k, body in sections:
            require(
                sum(x[:1] != b"+" for x in body) == n and sum(x[:1] != b"-" for x in body) == k,
                "hunk size",
            )
    return patches


def patch(raw, sections, reverse):
    pieces = raw.splitlines(keepends=True)
    cursor = 0
    result = []
    for left, n, right, k, lines in sections:
        old = [line[1:] for line in lines if line[:1] != b"+"]
        new = [line[1:] for line in lines if line[:1] != b"-"]
        if reverse:
            left, n, right, k = right, k, left, n
            old, new = new, old
        require(left >= cursor and pieces[left : left + n] == old, "code context")
        result.extend(pieces[cursor:left])
        require(len(result) == right, "hunk position")
        result.extend(new)
        cursor = left + n
    return b"".join(result + pieces[cursor:])


def records():
    original = pins("originals.sha256", BASE)
    patched = pins("patched.sha256", AFTER)
    raw = (HERE / "list.patch").read_bytes()
    require(digest(raw) == PATCH, "changed list patch")
    diffs = hunks(raw)
    require(
        len(diffs) == 5
        and set(diffs).isdisjoint(HARNESS)
        and set(original) == set(patched) == set(diffs) | HARNESS,
        "changed file set",
    )
    require({k for k in original if original[k] == patched[k]} == HARNESS, "harness change")
    return original, patched, diffs


def inputs(root):
    names = ["Cargo.toml", "Cargo.lock", "bench/vldb/passes.rs"]
    for f in (
        "build.rs",
        "rust-toolchain",
        "rust-toolchain.toml",
        ".cargo/config",
        ".cargo/config.toml",
    ):
        if (root / f).exists():
            names.append(f)
    for part in ("src", "examples", "crates", "vendor"):
        base = root / part
        require(base.is_dir() and not base.is_symlink(), "expected source directory")
        for value in base.rglob("*"):
            require(
                not value.is_symlink() and (value.is_dir() or value.is_file()), "unexpected input"
            )
            if value.is_file():
                names.append(value.relative_to(root).as_posix())
    out = {}
    for name in names:
        path = root / name
        require(path.is_file() and not path.is_symlink(), "expected regular file")
        with path.open("rb") as f:
            out[name] = hashlib.file_digest(f, "sha256").hexdigest()
    return out


def tree(root):
    before, after, diffs = records()
    observed = inputs(root)
    selected = {k: observed[k] for k in after}
    require(selected in (before, after), "supply the original or complete patched tree")
    for name, sections in diffs.items():
        raw = (root / name).read_bytes()
        original = patch(raw, sections, True) if selected == after else raw
        require(digest(original) == before[name], "preimage")
        changed = patch(original, sections, False)
        require(digest(changed) == after[name], "postimage")
        observed[name] = after[name]
    chain = json.dumps(observed, sort_keys=True, separators=(",", ":")).encode()
    require(len(observed) == 612 and digest(chain) == TREE, "release source fingerprint")
