"""Check both revisions and their complete compilation input inventories in memory, without editing the repository or its index."""

import gzip
import hashlib
import io
import json
import os
import re
import subprocess

from pathlib import Path
from truth import require
from fixtures import sha as digest

HERE = Path(__file__).resolve().parent

BASE = "4e5f3b3b7d0338440f83c8d9bd400ecc7e965207"
BASE_TREE = "477a87d032d4d3938a0aff198e37b8609c06faa5"
TREE = "9c1ae16f4be014991492659d9481fbaf7c0956f4"
FIRST_TREE = "758b307344f473e5352ab6c28618a285abd1cf25"
MEASURED = "weighted.patch.gz"
FIRST = "history/first.patch.gz"
REVISION = {
    MEASURED: (
        "0a251f76d906c093344a575e3f0725141977ccacab80c4f2cc5a499dbbc5f62e",
        "d50d6dbe60138a683aa094c9d18c912db45c33bc0508e15cb09034f69f550da7",
        TREE,
    ),
    FIRST: (
        "f98353dd3f33285432aad777a90593eabecea6754412b33048bb9d8fd9557b06",
        "71a6c70b80284d48a7f5430301825ea0d1178f142e387be14575741fe03452a2",
        FIRST_TREE,
    ),
}


def read(name):
    with gzip.open(HERE / name, "rb") as stream:
        raw = stream.read(1 << 20)
    require(digest(raw) == REVISION[name][0], "decompressed patch")
    pieces = re.split(rb"(?m)(?=^diff --git )", raw)
    require(len(pieces) == 7 and not pieces[0], "six file changes")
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
    def git(*args, stdin=None):
        return subprocess.check_output(
            ["git", "--no-optional-locks", "-C", repository, *args],
            input=stdin,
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

    files = source_paths(entries)
    ids = [entries[p][1] for p in files]
    data = io.BytesIO(git("cat-file", "--batch", stdin=("\n".join(ids) + "\n").encode("ascii")))
    original = {}
    for path, oid in zip(files, ids, strict=True):
        header = data.readline().split()
        require(len(header) == 3 and header[:2] == [oid.encode("ascii"), b"blob"], "Git batch entry")
        raw = data.read(int(header[2]))
        require(data.read(1) == b"\n" and object_id("blob", raw) == oid, "Git blob contents")
        original[path] = raw
    require(not data.read(1), "extra Git object")
    fingerprints = {name: overlay(entries, original, name) for name in REVISION}
    changed = {path for path in files if fingerprints[FIRST][path] != fingerprints[MEASURED][path]}
    require(
        {Path(p.decode()).name for p in changed} == {"lanes.rs", "mask_cases.rs"} and len(changed) == 2,
        "unexpected revision differences",
    )


def source_paths(entries):
    individual = {
        b"Cargo.toml",
        b"Cargo.lock",
        b"build.rs",
        b"bench/vldb/passes.rs",
        b"rust-toolchain.toml",
        b".cargo/config.toml",
        b".cargo/config",
    }
    files = sorted(
        p
        for p in entries
        if p in individual or p.startswith((b"src/", b"crates/", b"vendor/", b"examples/"))
    )
    require(len(files) == 612, "compilation input count")
    return files


def overlay(base, original, name):
    entries = base.copy()
    files = original.copy()
    modified = set()
    for part in read(name):
        _, _, old, new = part.split(b"\n", 1)[0].split()
        old, new = old.removeprefix(b"a/"), new.removeprefix(b"b/")
        require(old == new and new not in modified, "modified file identity")
        modified.add(new)
        ids = re.search(rb"(?m)^index ([a-f0-9]{9})\.\.([a-f0-9]{9}) 100644$", part)
        require(ids, "blob prefixes")
        mode, source = entries[old]
        require(mode == b"100644" and source.startswith(ids[1].decode()), "base blob")
        target = apply_hunks(original[old], part)
        oid = object_id("blob", target)
        require(oid.startswith(ids[2].decode()), "patched blob")
        files[new] = target
        entries[new] = mode, oid
    hashes = {k.decode("utf-8"): digest(v) for k, v in files.items()}
    require(
        digest(json.dumps(hashes, sort_keys=True, separators=(",", ":")).encode("ascii"))
        == REVISION[name][1],
        "complete source fingerprint",
    )
    if name == MEASURED:
        expected = {
            path: h
            for h, path in (
                line.split("  ", 1) for line in (HERE / "applied.sha256").read_text().splitlines()
            )
        }
        important = modified | {b"bench/vldb/passes.rs", b"examples/embedded_bench.rs"}
        require(
            {key.decode("utf-8"): hashes[key.decode("utf-8")] for key in important} == expected,
            "applied files",
        )
    tree = tree_id(entries)
    require(tree == REVISION[name][2], f"unexpected tree for {name} {tree}")
    return files
