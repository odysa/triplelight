"""Reconstruct three cumulative source trees without changing a checkout or writing Git objects."""

import gzip
import hashlib
import io
import json
import lzma
import os
from pathlib import Path
import re
import subprocess


if not __debug__:
    raise RuntimeError("The verifier requires assertions")
HERE = Path(__file__).resolve().parent
BASE = "a32935266b2dd45a19705d61f82cba5309238ea2"
BASE_TREE = "3a5ba839e708ac9701dbf78977c2f8cae34792a5"
PREFIX = "crates/triplelight-exec/src/"
PROJ = PREFIX + "expr/sort/iri_rank/project"
LANES = PROJ + "/lanes.rs"
MASK = PROJ + "/lanes/mask.rs"
CASES = PROJ + "/lanes/mask_cases.rs"
PAGE = PROJ + "/lanes/mask/page.rs"
ORIGINAL = {PROJ + ".rs", LANES, MASK, CASES, PREFIX + "sequence/ordered.rs",
            PREFIX + "sequence/ordered/tests/dispatch.rs"}
FILES = ORIGINAL | {PAGE}
HELPERS = {
    "bench/vldb/passes.rs": "3d439571ee89683908fbdf5a49b679b417b483c442665da3b1f6e815bbab05d4",
    "examples/embedded_bench.rs": "4095f61f0f0ddd0fd4a494892c376c222b2f831c5c01309486512adccdd666ff",
}
FIRST = "history/intake01.patch.gz"
SECOND = "history/intake02.patch.gz"
MEASURED = "rank-pages.patch.gz"
PATCHES = {
    FIRST: "7ff99269ab009c95843511cac337b6d4dbd5055b0ed21db3e31f7eb96d5bf69a",
    SECOND: "8db475f01e1018da93915a2b21953d556447dbd6d57390fc89bec8a7993aa723",
    MEASURED: "3e17d83ff8c5e559b3a96e38f98f6fde769ce010a273b7896699f5543aa42976",
}
SOURCE = "d4d3315e38f6a952d1f92543bec2aa905241165a429187f143b9ced1119f5c83"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def fingerprint(files):
    return digest(canonical(files))


def object_id(kind, data):
    header = f"{kind} {len(data)}\0".encode()
    return hashlib.sha1(header + data, usedforsecurity=False).hexdigest()


def source_paths(entries):
    special = {b"Cargo.lock", b"Cargo.toml", b"bench/vldb/passes.rs", b"build.rs",
               b"rust-toolchain.toml", b".cargo/config.toml", b".cargo/config"}
    return sorted(p for p in entries if p in special or
                  p.startswith((b"src/", b"crates/", b"vendor/", b"examples/")))


def merkle(entries):
    """Hash a Git inventory with complete source subtrees and unopened non-source directories."""
    root = {}
    for path, entry in entries.items():
        parts = path.encode().split(b"/")
        assert all(n not in (b"", b".", b"..") for n in parts)
        branch = root
        for name in parts[:-1]:
            branch = branch.setdefault(name, {})
        assert parts[-1] not in branch
        branch[parts[-1]] = entry

    def visit(folder):
        chunks = {}
        for name, value in folder.items():
            mode, oid = ("40000", visit(value)) if isinstance(value, dict) else value
            assert mode in {"40000", "100644", "100755", "120000", "160000"}
            assert re.fullmatch("[0-9a-f]{40}", oid)
            order = name + b"/" if mode == "40000" else name
            chunks[order] = mode.encode() + b" " + name + b"\0" + bytes.fromhex(oid)
        return object_id("tree", b"".join(chunks[k] for k in sorted(chunks)))

    return visit(root)


def git_source(repository):
    """The optional full check reads object data, with replacements and lazy fetching disabled."""

    def git(*args, stdin=None):
        return subprocess.check_output(
            ["git", "--no-optional-locks", "-C", repository, *args],
            input=stdin,
            env={
                **{k:v for k, v in os.environ.items() if not k.startswith("GIT_")},
                "GIT_ALLOW_PROTOCOL": "",
                "GIT_NO_LAZY_FETCH": "1",
                "GIT_TERMINAL_PROMPT": "0",
                "GIT_NO_REPLACE_OBJECTS": "1",
            },
        )

    commit = git("cat-file", "commit", BASE)
    assert object_id("commit", commit) == BASE
    assert commit.splitlines()[0] == b"tree " + BASE_TREE.encode()
    # Only descend into directories containing compilation inputs.
    roots = ("crates", "vendor", "examples", "src", ".cargo", "bench", "bench/vldb")
    entries = {}
    for directory in ("", *roots):
        if directory and entries.pop(directory, None) is None:
            continue
        raw = git(
            "ls-tree", "-z", "-r" if directory in roots[:4] else "--full-tree", BASE + ":" + directory
        )
        for line in raw.split(b"\0")[:-1]:
            head, path = line.split(b"\t", 1)
            mode, _, oid = head.split()
            key = directory + "/" + path.decode() if directory else path.decode()
            entries[key] = [mode.decode().lstrip("0"), oid.decode()]
    assert merkle(entries) == BASE_TREE
    names = source_paths(k.encode() for k in entries)
    ids = [entries[k.decode()][1] for k in names]
    stream = io.BytesIO(git("cat-file", "--batch", stdin=("\n".join(ids) + "\n").encode()))
    hashes, sources = {}, {}
    for key, oid in zip(names, ids, strict=True):
        head = stream.readline().split()
        assert len(head) == 3 and head[:2] == [oid.encode(), b"blob"]
        data = stream.read(int(head[2]))
        assert stream.read(1) == b"\n" and object_id("blob", data) == oid
        path = key.decode()
        hashes[path] = digest(data)
        if path in ORIGINAL:
            sources[path] = data.decode()
    assert not stream.read(1)
    return dict(entries=entries, hashes=hashes, sources=sources)


def check_base(base):
    entries, hashes, files = base["entries"], base["hashes"], base["sources"]
    assert merkle(entries) == BASE_TREE and set(files) == ORIGINAL and PAGE not in entries
    assert all(
        entries[k][0] != "40000"
        for k in entries
        if k in ("src", "crates", "vendor", "examples", ".cargo", "bench", "bench/vldb")
    )
    names = source_paths(k.encode() for k in entries)
    assert set(hashes) == {k.decode() for k in names} and len(hashes) == 612
    for path, sha in hashes.items():
        assert re.fullmatch("[0-9a-f]{64}", sha)
        assert entries[path][0] in ("100644", "100755")
    for path, source in files.items():
        data = source.encode()
        assert digest(data) == hashes[path]
        assert entries[path] == ["100644", object_id("blob", data)]
    assert all(hashes[name] == h for name, h in HELPERS.items())


def apply_hunks(original, lines):
    """Validate coordinates on both sides without offset search or whitespace changes."""
    before = original.splitlines(keepends=True)
    cursor = pos = 0
    output = []
    assert lines
    while pos < len(lines):
        match = re.fullmatch(rb"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@[^\n]*\n", lines[pos])
        assert match, "hunk header"
        old, nold, new, nnew = map(int, match.groups(default=b"1"))
        offset = old - int(nold > 0)
        assert cursor <= offset <= len(before)
        output.extend(before[cursor:offset])
        assert new == len(output) + int(nnew > 0), "output coordinate"
        cursor = offset
        start = len(output)
        pos += 1
        while pos < len(lines) and not lines[pos].startswith(b"@@ "):
            line = lines[pos]
            assert line[:1] in (b" ", b"-", b"+") and line.endswith(b"\n")
            if line[:1] != b"+":
                assert cursor < len(before) and before[cursor] == line[1:], "context mismatch"
                cursor += 1
            if line[:1] != b"-":
                output.append(line[1:])
            pos += 1
        assert cursor == offset + nold and len(output) == start + nnew, "hunk length"
    output.extend(before[cursor:])
    return b"".join(output)


def overlay(base, raw):
    entries = base["entries"].copy()
    hashes = base["hashes"].copy()
    applied = {}
    pieces = re.split(rb"(?m)(?=^diff --git )", raw)
    assert len(pieces) == 1 + len(FILES) and not pieces[0], "patch format"
    for piece in pieces[1:]:
        header, *rest = piece.splitlines(keepends=True)
        name = header.split()[2].removeprefix(b"a/").decode()
        assert name in FILES and name not in applied
        assert header == f"diff --git a/{name} b/{name}\n".encode()
        if name == PAGE:
            assert rest.pop(0) == b"new file mode 100644\n"
            assert name not in entries
            original, old, suffix, left = b"", "0"*9, "", "/dev/null"
        else:
            original = base["sources"][name].encode()
            assert entries[name][0] == "100644"
            old, suffix, left = entries[name][1][:9], " 100644", "a/" + name
        index, before, after, *hunks = rest
        assert before == f"--- {left}\n".encode() and after == f"+++ b/{name}\n".encode()
        data = apply_hunks(original, hunks)
        oid = object_id("blob", data)
        assert index == f"index {old}..{oid[:9]}{suffix}\n".encode() and data != original
        applied[name] = data
        hashes[name] = digest(data)
        entries[name] = ["100644", oid]
    assert set(applied) == FILES and len(hashes) == 613
    return applied, hashes, dict(tree=merkle(entries), source=fingerprint(hashes), count=len(hashes),
                                 files={k: hashes[k] for k in sorted(FILES)}, bytes=len(raw), patch=digest(raw))


def history(first, second, measured):
    assert {k for k in FILES if first[k] != second[k]} == {CASES}
    old = b"""        assert_eq!(got.len(), 4096 * 3);
        for (i, row) in got.chunks_exact(3).enumerate() {
"""
    new = b"""        let (rows, remainder) = got.as_chunks::<3>();
        assert!(remainder.is_empty());
        assert_eq!(rows.len(), 4096);
        for (i, &row) in rows.iter().enumerate() {
"""
    assert first[CASES].count(old) == 1 and first[CASES].replace(old, new) == second[CASES]
    assert {k for k in FILES if second[k] != measured[k]} == {LANES, MASK, PAGE, CASES}
    assert b"impl Output<'_>" in second[PAGE] and b"impl Output<'_>" not in measured[PAGE]
    assert b"pub(super) use page::rank_page;" in measured[MASK]
    assert b"mask::rank_page(&output," in measured[LANES]
    assert b"rank_page_detects_incorrect_mass_past_the_last_row" in measured[PAGE]
    assert b"bad.rows += 1" in second[CASES] and b"bad.rows += 1" not in measured[CASES]


def unpack(name):
    with gzip.open(HERE / name) as f:
        raw = f.read(1 << 20)
    assert digest(raw) == PATCHES[name]
    return raw


def reconstruct(base):
    check_base(base)
    output = {}
    ledger = dict(commit=BASE, tree=BASE_TREE, source=fingerprint(base["hashes"]), helpers=HELPERS)
    for name in PATCHES:
        output[name], hashes, ledger[name] = overlay(base, unpack(name))
        if name == MEASURED:
            assert fingerprint(hashes) == SOURCE
            assert digest(canonical(hashes) + b"\n") == "a02201e7bb554d4e612ce0ec20249aa6aa57504b3e884a0f3e49fe1270205339"
    history(output[FIRST], output[SECOND], output[MEASURED])
    assert (HERE / "history/source03.pin").read_bytes() == (SOURCE + "\n").encode()
    return ledger


def read_base():
    with lzma.open(HERE / "base.json.xz") as f:
        raw = f.read(1 << 20)
        assert not f.peek(1)
    return json.loads(raw)


def verify(repository=None):
    base = read_base()
    if repository is not None:
        assert git_source(repository) == base, "base inventory does not match Git"
    ledger = reconstruct(base)
    assert ledger == json.loads((HERE / "revisions.json").read_bytes())
    return ledger
