"""Verify the exact measured source tree in memory, without editing the repository or its index."""

import gzip
import hashlib
import os
import re
import subprocess

from pathlib import Path
from truth import require
from fixtures import sha as digest

HERE = Path(__file__).resolve().parent

BASE = "799baa1f914c002aadba277f1fc5f6147225a443"
BASE_TREE = "a6353a9ee4f94d2c7a3a5bf0cae358ee2cd30bb6"
TREE = "cf2f94d056bd111822b0c6dad4ea3d58b6d22c81"
DIFF = "2dee0fdde2709886577cd6477e305b4e758c5dc3994dc7f8e29d4b2ce9d33f0c"
SOURCE = "60542cf870fb2df9d37ded814d52d1f1dc507691899dab1941345edcbb778e3d"


def read():
    with gzip.open(HERE / "observed.patch.gz", "rb") as stream:
        raw = stream.read(1 << 20)
    require(digest(raw) == DIFF, "study patch")
    pieces = re.split(rb"(?m)(?=^diff --git )", raw)
    require(len(pieces) == 6 and not pieces[0], "five file changes")
    return pieces[1:]


def object_id(kind, raw):
    header = f"{kind} {len(raw)}\0".encode("ascii")
    return hashlib.sha1(header + raw, usedforsecurity=False).hexdigest()


def tree_id(entries):
    root = {}
    for path, entry in entries.items():
        node = root
        *parents, last = path.split(b"/")
        for part in parents:
            node = node.setdefault(part, {})
        node[last] = entry

    def encode(node):
        chunks = {}
        for name, value in node.items():
            if isinstance(value, dict):
                mode, hash_hex = b"40000", encode(value)
                order = name + b"/"
            else:
                mode, hash_hex = value
                order = name
            chunks[order] = mode + b" " + name + b"\0" + bytes.fromhex(hash_hex)
        return object_id("tree", b"".join(chunks[k] for k in sorted(chunks)))

    return encode(root)


def apply_hunks(original, patch):
    before = original.split(b"\n")
    require(before.pop() == b"", "source LF")
    lines = patch.split(b"\n")
    require(lines.pop() == b"", "patch LF")
    sections = [i for i, row in enumerate(lines) if row.startswith(b"@@ ")]
    require(sections, "empty patch")
    output = []
    cursor = 0
    for a, b in zip(sections, sections[1:] + [len(lines)], strict=True):
        header = re.match(rb"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", lines[a])
        require(header, "hunk header")
        old, nold, new, nnew = map(int, header.groups(default=b"1"))
        offset = old - int(nold > 0)
        require(cursor <= offset <= len(before), "hunk position")
        output.extend(before[cursor:offset])
        cursor = offset
        base = len(output)
        require(base == new - int(nnew > 0), "target position")
        for row in lines[a + 1 : b]:
            prefix, body = row[:1], row[1:]
            require(prefix in (b" ", b"+", b"-"), "unknown hunk line")
            if prefix != b"+":
                require(
                    cursor < len(before) and before[cursor] == body,
                    "source context mismatch",
                )
                cursor += 1
            if prefix != b"-":
                output.append(body)
        require(cursor - offset == nold and len(output) - base == nnew, "hunk counts")
    output.extend(before[cursor:])
    return b"\n".join(output) + b"\n"


def verify(repository):
    def git(*args):
        return subprocess.check_output(
            ["git", "--no-optional-locks", "-C", repository, *args],
            env={
                **os.environ,
                "GIT_NO_LAZY_FETCH": "1",
                "GIT_TERMINAL_PROMPT": "0",
                "GIT_NO_REPLACE_OBJECTS": "1",
            },
        )

    require(
        git("rev-parse", "--verify", BASE + "^{tree}").strip().decode() == BASE_TREE,
        "base tree",
    )
    entries = {}
    for line in git("ls-tree", "-r", "-z", "--full-tree", BASE).split(b"\0")[:-1]:
        metadata, path = line.split(b"\t", 1)
        mode, _, oid = metadata.split()
        entries[path] = mode, oid.decode()
    require(tree_id(entries) == BASE_TREE, "base inventory")
    files = {}
    receipts = {
        name.encode("ascii"): h
        for h, name in (
            row.split("  ", 1) for row in (HERE / "applied.sha256").read_text().splitlines()
        )
    }
    for part in read():
        _, _, old, new = part.split(b"\n", 1)[0].split()
        old, new = old.removeprefix(b"a/"), new.removeprefix(b"b/")
        require(old == new and new not in files, "modified file identity")
        ids = re.search(rb"(?m)^index ([a-f0-9]{9})\.\.([a-f0-9]{9}) 100644$", part)
        require(ids, "blob prefixes")
        mode, source = entries[old]
        require(mode == b"100644" and source.startswith(ids[1].decode()), "base blob")
        raw = git("cat-file", "blob", source)
        require(object_id("blob", raw) == source, "base bytes")
        target = apply_hunks(raw, part)
        oid = object_id("blob", target)
        require(oid.startswith(ids[2].decode()), "patched blob")
        files[new] = digest(target)
        entries[new] = mode, oid
    for name in (b"bench/vldb/passes.rs", b"examples/embedded_bench.rs"):
        mode, source = entries[name]
        raw = git("cat-file", "blob", source)
        require(mode == b"100644" and object_id("blob", raw) == source, "benchmark framing")
        files[name] = digest(raw)
    require(files == receipts, "applied file digests")
    got = tree_id(entries)
    require(got == TREE, f"patched tree differs {got}")
