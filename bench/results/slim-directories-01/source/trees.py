"""Reconstruct the two Git trees and three staged source selections entirely in memory."""

import hashlib
import io
import os
from pathlib import Path
import re
import subprocess


INDIVIDUAL = {
    b"Cargo.toml",
    b"Cargo.lock",
    b"rust-toolchain.toml",
    b"LICENSE",
    b"README.md",
    b"THIRD_PARTY_NOTICES.md",
    b"bench/vldb/passes.rs",
    b"bench/vldb/verify_frames.py",
}
DOC = b"docs/persistence.md"
HDT = b"bench/vldb/hdt/"
STORAGE = b"crates/triplelight-storage/src/"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def selected(path, importer):
    return (
        path in INDIVIDUAL
        or path.startswith((b"src/", b"crates/", b"tests/", b"examples/", b"vendor/"))
        or importer
        and path.startswith(HDT)
    )


def source_paths(entries):
    names = sorted(n for n in entries if n == DOC or selected(n, True))
    require(len(names) == 736 and all(entries[n][0] == b"100644" for n in names), "base selection")
    return names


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
    require(sections and sections[0] == 0, "empty patch or unexpected extra header")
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


def git_files(repository, commit, expected):
    require(re.fullmatch("[0-9a-f]{40}", commit), "invalid base commit")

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
        git("rev-parse", "--verify", commit + "^{tree}").strip().decode() == expected,
        "base tree",
    )
    entries = {}
    for line in git("ls-tree", "-r", "-z", "--full-tree", commit).split(b"\0")[:-1]:
        metadata, path = line.split(b"\t", 1)
        mode, _, oid = metadata.split()
        entries[path] = mode, oid.decode()
    require(tree_id(entries) == expected, "base inventory")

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
    return entries, original


def safe(name):
    return (
        name and not name.startswith(b"/") and not set(name.split(b"/")).intersection((b"", b".", b".."))
    )


def overlay(entries, contents, patch):
    """Handle edits, file additions and the version.rs rename without invoking Git apply."""
    updated, files = entries.copy(), contents.copy()
    changes = {}
    parts = re.split(rb"(?m)(?=^diff --git )", patch)
    require(not parts[0] and len(parts) > 1, "patch inventory")
    for part in parts[1:]:
        lines = part.splitlines(keepends=True)
        match = re.fullmatch(rb"diff --git a/([-./_a-z]+) b/([-./_a-z]+)\n", lines.pop(0))
        require(match, "invalid source header")
        left, right = match.groups()
        for name in (left, right):
            require(safe(name) and (name.startswith(STORAGE) or name == DOC), "unexpected file")
        require(right not in changes, "multiple changes to file")
        create = lines[0] == b"new file mode 100644\n"
        if create:
            require(left == right and right not in updated, "creation collision")
            lines.pop(0)
            original, before = b"", "0" * 40
        else:
            if left != right:
                require(right not in updated, "rename collision")
                require(re.fullmatch(rb"similarity index [0-9]{1,3}%\n", lines.pop(0)), "rename marker")
                require(lines.pop(0) == b"rename from " + left + b"\n", "rename origin")
                require(lines.pop(0) == b"rename to " + right + b"\n", "rename target")
            mode, before = updated.pop(left)
            original = files.pop(left)
            require(mode == b"100644" and object_id("blob", original) == before, "old bytes")
        hashes = re.fullmatch(rb"index ([a-f0-9]{9})\.\.([a-f0-9]{9})( 100644)?\n", lines.pop(0))
        require(hashes and bool(hashes[3]) != create, "blob header")
        require(before.startswith(hashes[1].decode()), "old blob prefix")
        require(lines.pop(0) == (b"--- /dev/null\n" if create else b"--- a/" + left + b"\n"), "old path")
        require(lines.pop(0) == b"+++ b/" + right + b"\n", "new path")
        body = apply_hunks(original, b"".join(lines))
        after = object_id("blob", body)
        require(after.startswith(hashes[2].decode()), "new blob prefix")
        updated[right] = b"100644", after
        files[right] = body
        changes[right] = {
            "from": None if create else left.decode(),
            "before": None if create else digest(original),
            "after": digest(body),
        }
    return updated, files, {name.decode(): info for name, info in changes.items()}


def inventory(files, importer):
    return {name: body for name, body in files.items() if selected(name, importer)}


def checksum_file(files, dotted):
    prefix = b"./" if dotted else b""
    return b"".join(digest(files[k]).encode() + b"  " + prefix + k + b"\n" for k in sorted(files))


def export(files, out):
    """The destination must be new. Keep a partial export for inspection if interrupted."""
    require(all(safe(name) for name in files), "output path")
    out.mkdir()
    for name, raw in sorted(files.items()):
        target = out / Path(name.decode())
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as dst:
            dst.write(raw)
        require(digest(target.read_bytes()) == digest(raw), "written file differs")
