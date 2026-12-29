"""Recover the cumulative, all-additions patch from the three original transitions."""

from collections import deque
import hashlib
import lzma
import re


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def expand(raw):
    decoder = lzma.LZMADecompressor(format=lzma.FORMAT_XZ, memlimit=16 << 20)
    data = decoder.decompress(raw, 256 << 10)
    need(decoder.eof and not decoder.unused_data, "incomplete or oversized archive")
    return data


def inventory(files, prefix=""):
    return "".join(f"{h}  {prefix}{p}\n" for p, h in sorted(files.items())).encode()


def oid(raw):
    if raw is None:
        return "000000000"
    frame = f"blob {len(raw)}\0".encode() + raw
    return hashlib.sha1(frame, usedforsecurity=False).hexdigest()[:9]


def edit(raw, diff):
    src = raw.splitlines(True)
    output, cursor = [], 0
    need(diff, "missing hunk")
    while diff:
        match = re.match(rb"^@@ -(\d+),(\d+) \+(\d+),(\d+) @@", diff.popleft())
        need(match, "hunk header")
        old, remove, new, add = map(int, match.groups())
        i, j = old - int(remove > 0), new - int(add > 0)
        need(cursor <= i <= len(src), "source position")
        output.extend(src[cursor:i])
        cursor = i
        need(len(output) == j, "target position")
        while diff and not diff[0].startswith(b"@@ "):
            row = diff.popleft()
            op, text = row[:1], row[1:]
            need(op in (b" ", b"-", b"+"), "hunk operation")
            if op != b"+":
                need(cursor < len(src) and src[cursor] == text, "context mismatch")
                cursor += 1
            if op != b"-":
                output.append(text)
        need(cursor == i + remove and len(output) == j + add, "hunk counts")
    return b"".join(output + src[cursor:])


def apply(before, raw):
    pre, *chunks = raw.split(b"diff --git ")
    need(not pre and chunks, "empty or prefixed patch")
    after = dict(before)
    seen = set()
    for chunk in chunks:
        rows = deque(chunk.splitlines(True))
        header = re.fullmatch(rb"a/(examples/pivot_stats/(?:[a-z]+/)*[a-z]+\.rs) b/\1\n", rows.popleft())
        need(header, "outside the example")
        name = header[1].decode()
        need(name not in seen, "duplicate file")
        seen.add(name)
        previous = before.get(name)
        new = previous is None
        if new:
            need(rows.popleft() == b"new file mode 100644\n", "new file mode")
        index = rows.popleft()
        old = "/dev/null" if new else "a/" + name
        need(rows.popleft() == f"--- {old}\n".encode() and
             rows.popleft() == f"+++ b/{name}\n".encode(), "file header")
        updated = edit(previous or b"", rows)
        marker = "" if new else " 100644"
        need(index == f"index {oid(previous)}..{oid(updated)}{marker}\n".encode(), "Git blob prefix")
        after[name] = updated
    return after


def cumulative(files):
    out = bytearray()
    for name, content in sorted(files.items()):
        lines = content.splitlines(True)
        need(content.endswith(b"\n"), "missing final newline")
        out.extend(f"diff --git a/{name} b/{name}\nnew file mode 100644\n"
                   f"index 000000000..{oid(content)}\n--- /dev/null\n+++ b/{name}\n"
                   f"@@ -0,0 +1,{len(lines)} @@\n".encode())
        for line in lines:
            out.extend(b"+" + line)
    return bytes(out)


def restore(stream, meta):
    moment, delta, trace = expand(stream).split(b"\0")
    need([sha(p) for p in (moment, delta, trace)] ==
         [meta[k] for k in ("moments_patch", "exact_delta", "trace_delta")], "transition pin")
    first = apply({}, moment)
    need(len(first) == 6 and cumulative(first) == moment, "moments precursor")
    exact = apply(first, delta)
    need(len(exact) == 11 and sha(cumulative(exact)) == meta["exact_patch"], "pre-trace source")
    measured = apply(exact, trace)
    main = "examples/pivot_stats/main.rs"
    need(exact.keys() == measured.keys() and {p for p in exact if exact[p] != measured[p]} == {main}
         and measured[main].count(b"\n") == exact[main].count(b"\n") + 6, "trace footprint")
    patch = cumulative(measured)
    need(sha(patch) == meta["measured_patch"] and apply({}, patch) == measured, "measured patch")
    return patch, measured
