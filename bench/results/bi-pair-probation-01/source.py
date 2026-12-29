"""Byte-exact reconstruction and consistency checks for the two probation intakes."""

from hashlib import sha256
import gzip
import json
import lzma
from pathlib import Path
import re
import runpy

HERE = Path(__file__).resolve().parent
BASE = "e2bd37c96d01721388d3878f0d349fba43295bdf"
ADAPTIVE = "3b99edf70e94a16b5e2ae2a5acf14bce77b8e14b9d74d68e42f2d343d1945c44"
PINS = {
    "probation459.patch": "3896a83762ef67b9b081c2e74e0f0046fac44a7bf3f483e9dc3c9dd03c4c4aae",
    "allphases.diff": "0dc7507b382a9017f10f16bc1ed980b8f299363a6e581a1e6d6027a2f6e7951c",
    "intake01.diff": "fe0d9c9d61689016bc00abc82e6ba77923bb69ac87107975eb346c8ac9f017a4",
    "intake02.diff": "c2d11a14cc3ed09867d1cd98f5af0418e68331fe1c8a4c7e200c492356fe6473",
}
ARCHIVE = "bd487ddb7f9de52dbfaaa024fa4ec85e9f5ca7c626ab7d9b99a0e3bd321f4e3a"


def require(value, label):
    if not value:
        raise ValueError(label)


def sha(raw):
    return sha256(raw).hexdigest()


def read(path, expected):
    require(path.is_file() and not path.is_symlink(), path.name + " file type")
    raw = path.read_bytes()
    require(sha(raw) == expected, path.name + " hash")
    return raw


def prior(gate, fold):
    helper = gate / "recover.py"
    read(helper, "5336010c5156eb01adeb1a6936b2a4de47c71dd203cc63b9a7b20531620c872d")
    old = runpy.run_path(str(helper))
    pins = old["commitments"]()
    require(pins["base"] == BASE and pins["candidate"]["patch_sha"] == ADAPTIVE, "base lineage")
    original = read(fold / "source/pair.patch.gz",
                    "01facf4fb695cf2daa7edb4553388a9a06154dcf314d4e2580decedb40b054b9")
    pair = old["checked"](gzip.decompress(original), pins["previous_patch"])
    upgrade = read(gate / "source/intakes.json.gz",
                   "af3e8f4f60b2422eef8b770c7b60fe13c3de193d9c9a6f07287809e49977471f")
    adaptive = old["revisions"](pair, json.loads(gzip.decompress(upgrade))[0])
    return old["checked"](adaptive, ADAPTIVE), old["revisions"]


def sections(patch):
    preamble, *parts = patch.split(b"diff --git ")
    require(not preamble and parts, "patch framing")
    files = {}
    for part in parts:
        path = part.split(b" ", 1)[0][2:].decode()
        require(path not in files and re.fullmatch(r"crates/[\w/-]+[.]rs", path)
                and part.startswith(f"a/{path} b/{path}\n".encode()), "diff file")
        files[path] = part
    return files


def changes(part):
    header, *blocks = re.split(rb"(?m)^@@ -", part)
    require(blocks, "empty edit")
    match = re.search(rb"\nindex ([a-f0-9]+)\.\.([a-f0-9]+)", header)
    require(match, "source identities")
    edits = []
    for block in blocks:
        line, body = block.split(b"\n", 1)
        span = re.match(rb"(\d+),(\d+) \+(\d+),(\d+) @@", line)
        require(span, "hunk range")
        start, n, final, m = map(int, span.groups())
        lines = body.splitlines(keepends=True)
        require(all(x[:1] in (b"+", b" ", b"-") for x in lines), "unknown edit")
        before = [x[1:] for x in lines if x[0:1] != b"+"]
        after = [x[1:] for x in lines if x[0:1] != b"-"]
        require(len(before) == n and len(after) == m, "hunk length")
        edits.append((max(start - 1, 0), before, max(final - 1, 0), after))
    return match.groups(), edits


def apply(lines, edits):
    result, pos = [], 0
    for i, old, j, new in edits:
        require(pos <= i and lines[i:i + len(old)] == old, "incompatible edit")
        result.extend(lines[pos:i])
        require(len(result) == j, "output position")
        result.extend(new)
        pos = i + len(old)
    return result + lines[pos:]


def constrain(lines, edits, original):
    """Bind only lines explicitly supplied by a hunk. Other lines retain distinct integers."""
    for i, old, _, _ in edits:
        for known, value in zip(lines[i:i + len(old)], old, strict=True):
            if type(known) is int:
                bound = original[known]
                require(bound == known or bound == value, "contradictory preimage")
                original[known] = value
            else:
                require(known == value, "inconsistent context")


def relation(before, after, delta):
    """Prove both routes to each file agree on any common applicable preimage."""
    left, right, patch = map(sections, (before, after, delta))
    require(left.keys() == right.keys() and {p for p in left if left[p] != right[p]} == patch.keys(),
            "file set")
    for p, section in patch.items():
        (base, a), old = changes(left[p])
        (other, b), new = changes(right[p])
        (x, y), step = changes(section)
        require(base == other and x.startswith(a) and y.startswith(b), "blob chain")
        length = max(i + len(lines) for i, lines, *_ in old + new)
        needed = max(i + len(lines) for i, lines, *_ in step)
        length = max(length, needed - sum(len(v) - len(u) for _, u, _, v in old))
        require(base.strip(b"0") or length == 0, "nonempty preimage of addition")
        original = list(range(length))
        constrain(original, old + new, original)
        constrain(apply(original, old), step, original)
        require(apply(apply(original, old), step) == apply(original, new), "noncommuting patches")


def unpack(gate, fold):
    reader = lzma.LZMADecompressor(format=lzma.FORMAT_XZ, memlimit=16 << 20)
    blob = reader.decompress(read(HERE / "deltas.xz", ARCHIVE), 256 << 10)
    require(reader.eof and not reader.unused_data, "delta framing")
    data = json.loads(blob)
    before, revise = prior(gate, fold)
    first = revise(before, data["initial"])
    final = revise(first, data["expanded"])
    primary, tests = data["change"].encode(), data["tests"].encode()
    files = {"probation459.patch": primary, "allphases.diff": tests,
             "intake01.diff": first, "intake02.diff": final}
    require({k: sha(v) for k, v in files.items()} == PINS, "patch identity")
    require(len(sections(primary)) == 7 and len(sections(tests)) == 1, "source scope")
    relation(before, first, primary)
    relation(first, final, tests)
    return files, data["blobs"]


def check_checkout(folder, files, pins, *, base=False):
    """Check all 13 output blobs from #795, or the seven edited adaptive blobs."""
    first, extra = sections(files["probation459.patch"]), sections(files["allphases.diff"])
    patch = sections(files["intake02.diff"]) if base else first
    require(len(pins) == 13 and (pins.keys() == patch.keys() if base else patch.keys() <= pins.keys()),
            "source inventory")
    for name, step in patch.items():
        original, predecessor, expected = pins[name]
        if base and not original:
            require(not (folder / name).exists() and not (folder / name).is_symlink(), "new path exists")
            pre = b""
        else:
            pre = read(folder / name, original if base else predecessor)
        lines = apply(pre.splitlines(True), changes(step)[1])
        if not base and name in extra:
            lines = apply(lines, changes(extra[name])[1])
        require(sha(b"".join(lines)) == expected, "target " + name)
