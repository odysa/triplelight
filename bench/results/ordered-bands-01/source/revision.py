"""Offline SHA-256 and Git checks for both variants of the six-file experiment."""

import gzip
import io
import json
import lzma
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "driver"))
import panel

sys.path.insert(0, str(panel.PANEL))
import patch

HERE = Path(__file__).resolve().parent

BASE = "f81b2a0388d8c4965bda80ebb66141f4fbb8d17a"
BASE_TREE = "f4d6a85ea4bc38643b013dc68a36c1ef1a2dfd2a"
PREFIX = "crates/triplelight-exec/src/"
PROJ = PREFIX + "expr/sort/iri_rank/project"
MASK = PROJ + "/lanes/mask.rs"
FILES = {
    PROJ + ".rs",
    PROJ + "/lanes.rs",
    MASK,
    PROJ + "/lanes/mask_cases.rs",
    PREFIX + "sequence/ordered.rs",
    PREFIX + "sequence/ordered/tests/dispatch.rs",
}
HELPERS = {
    "bench/vldb/passes.rs": "3d439571ee89683908fbdf5a49b679b417b483c442665da3b1f6e815bbab05d4",
    "examples/embedded_bench.rs": "4095f61f0f0ddd0fd4a494892c376c222b2f831c5c01309486512adccdd666ff",
}
FIRST = "history/first.patch.gz"
MEASURED = "bands.patch.gz"
PINS = {
    FIRST: "a7d7ba914de93547fb8dadc6104f568cffb0f10fa353c4d47666c2fdecd94bbc",
    MEASURED: "f232524f97fbf311bad4d60c51fdb7655b2d38b85f42094d0b5a2c3636627660",
}


def fingerprint(files):
    return panel.digest(panel.canonical(files).encode("ascii"))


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
        return patch.object_id("tree", b"".join(chunks[k] for k in sorted(chunks)))

    return visit(root)


def git_source(repository):
    """The optional full check reads object data, with replacements and lazy fetching disabled."""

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

    commit = git("cat-file", "commit", BASE)
    assert patch.object_id("commit", commit) == BASE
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
    names = patch.source_paths(k.encode() for k in entries)
    ids = [entries[k.decode()][1] for k in names]
    stream = io.BytesIO(git("cat-file", "--batch", stdin=("\n".join(ids) + "\n").encode()))
    hashes, sources = {}, {}
    for key, oid in zip(names, ids, strict=True):
        head = stream.readline().split()
        assert len(head) == 3 and head[:2] == [oid.encode(), b"blob"]
        data = stream.read(int(head[2]))
        assert stream.read(1) == b"\n" and patch.object_id("blob", data) == oid
        path = key.decode()
        hashes[path] = panel.digest(data)
        if path in FILES:
            sources[path] = data.decode()
    assert not stream.read(1)
    return dict(entries=entries, hashes=hashes, sources=sources)


def check_base(base):
    entries, hashes, files = base["entries"], base["hashes"], base["sources"]
    assert merkle(entries) == BASE_TREE and set(files) == FILES
    assert all(
        entries[k][0] != "40000"
        for k in entries
        if k in ("src", "crates", "vendor", "examples", ".cargo", "bench", "bench/vldb")
    )
    names = patch.source_paths(k.encode() for k in entries)
    assert set(hashes) == {k.decode() for k in names} and len(hashes) == 612
    for path, sha in hashes.items():
        assert re.fullmatch("[0-9a-f]{64}", sha)
        assert entries[path][0] in ("100644", "100755")
    for path, source in files.items():
        data = source.encode()
        assert panel.digest(data) == hashes[path]
        assert entries[path] == ["100644", patch.object_id("blob", data)]
    assert all(hashes[name] == h for name, h in HELPERS.items())


def overlay(base, pieces):
    entries = base["entries"].copy()
    hashes = base["hashes"].copy()
    applied = {}
    for piece in pieces:
        first, index, before, after, _ = piece.split(b"\n", 4)
        name = before.removeprefix(b"--- a/").decode()
        assert name in FILES and name not in applied
        assert first == f"diff --git a/{name} b/{name}".encode()
        assert before == f"--- a/{name}".encode() and after == f"+++ b/{name}".encode()
        original = base["sources"][name].encode()
        raw = patch.apply_hunks(original, piece)
        oid = patch.object_id("blob", raw)
        mode, old = entries[name]
        assert index == f"index {old[:9]}..{oid[:9]} 100644".encode() and raw != original
        hashes[name] = panel.digest(raw)
        entries[name] = [mode, oid]
        applied[name] = raw
    assert set(applied) == FILES
    return applied, dict(
        tree=merkle(entries),
        source=fingerprint(hashes),
        files={name: hashes[name] for name in sorted(FILES)},
    )


def history(first, measured):
    assert {k for k in FILES if first[k] != measured[k]} == {MASK}
    old = b"""        for i in start..end {
            if i.is_multiple_of(2048) {
                poll();
            }
            let key = rows.packed[i];
"""
    new = b"""        for (offset, &key) in rows.packed[start..end].iter().enumerate() {
            if (start + offset).is_multiple_of(2048) {
                poll();
            }
"""
    assert first[MASK].count(old) == 1 and first[MASK].replace(old, new) == measured[MASK]


def reconstruct(base):
    check_base(base)
    output = {}
    ledger = dict(commit=BASE, tree=BASE_TREE, source=fingerprint(base["hashes"]), helpers=HELPERS)
    for name, expected in PINS.items():
        raw = gzip.decompress((HERE / name).read_bytes())
        assert panel.digest(raw) == expected
        parts = re.split(rb"(?m)(?=^diff --git )", raw)
        assert len(parts) == 7 and not parts[0]
        output[name], item = overlay(base, parts[1:])
        item.update(patch=expected, bytes=len(raw))
        ledger[name] = item
    history(output[FIRST], output[MEASURED])
    assert ledger[MEASURED]["source"] == panel.SOURCE_PIN
    assert (HERE / "history/source02.pin").read_bytes() == (panel.SOURCE_PIN + "\n").encode()
    prior, witness = overlay(base, patch.read(patch.MEASURED))
    assert witness["source"] == patch.REVISION[patch.MEASURED][1]
    ledger["guarded_source"] = witness["source"]
    ledger["changed_from_guarded"] = sorted(k for k in FILES if prior[k] != output[MEASURED][k])
    return ledger


def verify(repository=None):
    with lzma.open(HERE / "base.json.xz") as f:
        base = json.loads(f.read(1 << 20))
    if repository is not None:
        panel.equal(git_source(repository), base)
    ledger = reconstruct(base)
    panel.equal(ledger, json.loads((HERE / "revisions.json").read_bytes()))
    return ledger
