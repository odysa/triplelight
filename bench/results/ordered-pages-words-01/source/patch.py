"""Verify the exact measured source tree in memory, without editing the repository or its index."""

import gzip
import hashlib
import os
import re
import subprocess

from pages import HERE, digest, require

BASE = "64575873e452cc7e86314b8fc1c01f542131d944"
BASE_TREE = "dbd7d87a9dfa4ca30f720ea20d7ab41cb6e546e4"
TREE = "1755c390127a9e3cce1c6ab0a18359b7cb763d7a"
PATCHES = {
    "combined": "282595feff51ac6ee222da56dc5a129cec0b0af24156f4730c08b8ee4234af5a",
    "instrument": "6d43f7dd132186ffe32f2a9d6d5fecaa2479eb534803f6fd96f9455b6ccfe9bc",
}
OPERATOR = "5957bafa9c6ca25cd3e9d063d73add3cff071860109ea652448f4c1dd8eb8c8b"


def read():
    with gzip.open(HERE / "differential.py.gz", "rb") as f:
        require(
            digest(f.read(1 << 20))
            == "e098e887daa4b164c1609849474595907aac241f9cf55def4abf4369b82ef5e6",
            "differential oracle",
        )
    content = {}
    for name, expected in PATCHES.items():
        with gzip.open(HERE / (name + ".patch.gz"), "rb") as f:
            body = f.read(1 << 20)
        require(digest(body) == expected, "source patch digest")
        content[name] = body
    sections = re.split(rb"(?m)(?=^diff --git )", content["combined"])[1:]
    require(
        len(sections) == 22 and sections[0] + sections[-1] == content["instrument"],
        "instrumentation",
    )
    require(digest(b"".join(sections[1:-1])) == OPERATOR, "operator diff")
    return sections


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
    for part in read():
        _, _, old, new = part.split(b"\n", 1)[0].split()
        old, new = old.removeprefix(b"a/"), new.removeprefix(b"b/")
        ids = re.search(rb"(?m)^index ([a-f0-9]{40})\.\.([a-f0-9]{40})", part)
        require(ids, "blob IDs")
        source, target = (s.decode() for s in ids.groups())
        raw = b""
        if source != "0" * 40:
            require(entries.pop(old) == (b"100644", source), "old blob")
            raw = git("cat-file", "blob", source)
            require(object_id("blob", raw) == source, "base bytes")
        require(new not in entries, "destination collision")
        require(object_id("blob", apply_hunks(raw, part)) == target, "new blob")
        entries[new] = b"100644", target
    require(tree_id(entries) == TREE, "measured tree")
