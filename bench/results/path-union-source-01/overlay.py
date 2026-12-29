"""Recover exact cumulative Git patches from the 20 integrated files, in memory."""

from collections import deque
import hashlib
import json
import lzma
import re

VARIANTS = ("real", "adaptive", "span", "route", "sparse")
PREFIX = b" +-"


def need(ok, message):
    if not ok:
        raise ValueError(message)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def hashes(files):
    return {name: digest(raw) for name, raw in files.items()}


def manifest(files):
    return "".join(f"{h}  {p}\n" for p, h in sorted(hashes(files).items())).encode()


def dictionary(files):
    return sorted({line for raw in files.values() for line in raw.splitlines(True)})


def token_data(files, diffs):
    """Represent source lines by integer IDs. No patch lines are executed."""
    base = dictionary(files)
    lines = {k: diff.splitlines(True) for k, diff in diffs.items()}
    additions = sorted({line[1:] for seq in lines.values() for line in seq
                        if line[0] in PREFIX} - set(base))
    ids = {line: i for i, line in enumerate(base + additions)}

    def token(line):
        if line[0] in PREFIX:
            return 3 * ids[line[1:]] + PREFIX.index(line[0])
        return line.decode()

    content = {
        "extra": [line.decode() for line in additions],
        "diffs": {k: [token(row) for row in seq] for k, seq in lines.items()},
    }
    return json.dumps(content, sort_keys=True, separators=(",", ":")).encode()


def decode(files, archive, entries):
    reader = lzma.LZMADecompressor(format=lzma.FORMAT_XZ, memlimit=16 << 20)
    raw = reader.decompress(archive, 256 << 10)
    need(reader.eof and not reader.unused_data, "trailing, incomplete or large delta archive")
    content = json.loads(raw)
    extra = [line.encode() for line in content["extra"]]
    refs = dictionary(files) + extra
    need(content["diffs"].keys() == set(VARIANTS), "delta coverage")

    def line(t):
        if isinstance(t, str):
            return t.encode()
        need(type(t) is int and 0 <= t < len(refs) * 3, "delta line index")
        return bytes([PREFIX[t % 3]]) + refs[t // 3]

    result = {}
    for name in VARIANTS:
        rows = content["diffs"][name]
        diff = b"".join(map(line, rows))
        need(digest(diff) == entries[name]["patch_sha256"], name + " cumulative patch")
        result[name] = diff
    need(token_data(files, result) == raw, "noncanonical source dictionary")
    return result


def oid(raw):
    # The nine-character Git IDs are extra consistency checks, never the SHA-256 pins.
    if raw is None:
        return b"000000000"
    blob = f"blob {len(raw)}\0".encode() + raw
    return hashlib.sha1(blob, usedforsecurity=False).hexdigest()[:9].encode()


def edit(raw, rows, reverse):
    src = raw.splitlines(True)
    out, cursor = [], 0
    need(rows, "empty change")
    while rows:
        match = re.match(rb"^@@ -(\d+),(\d+) \+(\d+),(\d+) @@", rows.popleft())
        need(match, "range syntax")
        a, removed, b, added = map(int, match.groups())
        if reverse:
            a, b, removed, added = b, a, added, removed
        before = a - int(bool(removed))
        after = b - int(bool(added))
        need(cursor <= before <= len(src), "source position")
        out.extend(src[cursor:before])
        cursor = before
        need(len(out) == after, "target position")
        while rows and not rows[0].startswith(b"@@ "):
            row = rows.popleft()
            mark, text = row[:1], row[1:]
            need(mark in (b" ", b"+", b"-"), "hunk line")
            if mark != (b"-" if reverse else b"+"):
                need(cursor < len(src) and text == src[cursor], "diff context")
                cursor += 1
            if mark != (b"+" if reverse else b"-"):
                out.append(text)
        need(cursor == before + removed and len(out) == after + added, "hunk coverage")
    return b"".join(out + src[cursor:])


def apply(source, diff, allowed, *, reverse=False):
    """Exact regular-file modifications or additions only. Never search for nearby context."""
    header, *sections = diff.split(b"diff --git ")
    need(not header and sections, "unified diff")
    output = dict(source)
    seen = set()
    for section in sections:
        rows = deque(section.splitlines(True))
        name = rows.popleft().split(b" ", 1)[0][2:].decode()
        need(name in allowed and name not in seen and section.startswith(
            f"a/{name} b/{name}\n".encode()), "patch path")
        seen.add(name)
        new = rows[0] == b"new file mode 100644\n"
        if new:
            rows.popleft()
        index = re.fullmatch(rb"index ([a-f0-9]{9})\.\.([a-f0-9]{9})( 100644)?\n", rows.popleft())
        need(index and bool(index[3]) != new, "Git index or file mode")
        old_path = "/dev/null" if new else "a/" + name
        need(rows.popleft() == f"--- {old_path}\n".encode() and
             rows.popleft() == f"+++ b/{name}\n".encode(), "patch headers")
        before = source.get(name)
        need((before is None) == (new and not reverse), "file presence")
        after = edit(before or b"", rows, reverse)
        if reverse and new:
            need(not after, "partial new file")
            del output[name]
            after = None
        else:
            output[name] = after
        pair = (after, before) if reverse else (before, after)
        need(before != after and (oid(pair[0]), oid(pair[1])) == index.groups()[:2], "Git blob IDs")
    return output
