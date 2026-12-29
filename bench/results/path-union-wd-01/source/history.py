"""Authenticate the source manifests or reconstruct a private patch entirely in memory."""

from collections import deque
import io
import lzma
from pathlib import PurePosixPath
import re
import tarfile

from answers import HERE, ORACLE, PLAN, ROWS, TYPED, bag, commitment, digest, need, parse, pinned

COMMIT = "c70db09a0247c7dffbc7c144d10b157cda04bc6e"
PATCH = "2ca841ad481aeef0ebdb3b84ae215b4c60916b2bbfa3983eba4d335fe58fdbf7"
ARCHIVE = "db1f74d5d73c3858252e398d8d404e1611b00d1a1164512554a654a526599d1f"
ROOT = "crates/triplelight-exec/src/path/"
MODIFIED = {ROOT + p for p in ("cycles/mod.rs", "mod.rs")}
ADDED = {ROOT + p for p in ("cycles/union.rs", "cycles/union/tests.rs")}


def table(entries):
    data = {}
    for name, checksum in entries:
        name = name.removeprefix("./")
        p = PurePosixPath(name)
        need(name and p.parts and name == str(p) and ".." not in p.parts and not p.is_absolute()
             and name not in data and re.fullmatch("[0-9a-f]{64}", checksum), "manifest entry")
        data[name] = checksum
    return data


def decode(raw):
    entries = [line.split("  ", 1) for line in raw.decode("utf-8").splitlines()]
    return table((name, h) for h, name in entries)


def encode(entries):
    return "".join(f"{h}  {name}\n" for name, h in entries).encode("utf-8")


def manifests(meta):
    source = meta["inputs"]
    need((source["commit"], source["patch"], source["archive"]) == (COMMIT, PATCH, ARCHIVE), "source identity")
    compressed = (HERE / "stock.sha.xz").read_bytes()
    reader = lzma.LZMADecompressor(format=lzma.FORMAT_XZ, memlimit=16 << 20)
    stock = reader.decompress(compressed, 1 << 20)
    need(reader.eof and not reader.unused_data, "compressed source list")
    baseline = decode(stock)
    need(len(baseline) == 632 and stock == encode(sorted(baseline.items())), "baseline coverage")
    changed = table(source["changes"].items())
    need(changed.keys() == MODIFIED | ADDED and baseline.keys() & changed.keys() == MODIFIED and
         all(baseline.get(k) != h for k, h in changed.items()), "patch footprint")
    patched = baseline | changed
    study = table(source["study"])
    need(digest(encode(source["study"])) == source["study_digest"], "study commitment")
    for name, files in (("stock", baseline), ("patch", patched)):
        need(digest(encode(sorted(files.items()))) == source["manifests"][name], "source inventory")
        selection = source["subsets"][name]
        need(len(set(selection)) == len(selection) == (12 if name == "stock" else 14), "focus subset")
        need(digest(encode((p, files[p]) for p in selection)) == study[f"{name}.sha256"], "focus commitment")
    need(set(source["subsets"]["patch"]) - set(source["subsets"]["stock"]) == ADDED, "focus additions")
    return baseline, patched


def history(path, baseline):
    """Validate a Git archive or a selected checkout. Return only the two patch inputs."""
    edits = {}
    if path.is_dir():
        for name, h in baseline.items():
            data = pinned(path / name, h)
            if name in MODIFIED:
                edits[name] = data
        need(not any((path / name).exists() for name in ADDED), "not a baseline tree")
        return edits
    with tarfile.open(fileobj=io.BytesIO(pinned(path, ARCHIVE)), mode="r:") as archive:
        need(archive.pax_headers.get("comment") == COMMIT, "archive revision")
        seen = set()
        for entry in archive:
            if entry.isdir():
                continue
            name = entry.name
            need(entry.isfile() and name in baseline and name not in seen, "archive inventory")
            with archive.extractfile(entry) as handle:
                data = handle.read()
            need(digest(data) == baseline[name], "archive bytes")
            seen.add(name)
            if name in MODIFIED:
                edits[name] = data
        need(seen == baseline.keys(), "archive coverage")
    return edits


def apply(source, hunks):
    hunks = deque(hunks)
    lines = source.splitlines(keepends=True)
    result = []
    cursor = 0
    while hunks:
        match = re.match(rb"^@@ -(\d+),(\d+) \+(\d+),(\d+) @@", hunks.popleft())
        need(match, "unified range")
        old, removed, new, written = map(int, match.groups())
        start = max(old - 1, 0)
        need(cursor <= start <= len(lines), "source position")
        result.extend(lines[cursor:start])
        cursor = start
        need(len(result) == new - 1, "destination position")
        while hunks and not hunks[0].startswith(b"@@ "):
            row = hunks.popleft()
            mark, body = row[:1], row[1:]
            need(mark in (b" ", b"+", b"-"), "unified prefix")
            if mark != b"+":
                need(cursor < len(lines) and lines[cursor] == body, "source context")
                cursor += 1
            if mark != b"-":
                result.append(body)
        need(cursor == start + removed and len(result) == new - 1 + written, "hunk lengths")
    return b"".join([*result, *lines[cursor:]])


def patch(raw, edits, patched):
    sections = raw.split(b"diff --git ")
    need(sections[0] == b"" and len(sections) == 5, "patch sections")
    for name, section in zip(sorted(MODIFIED | ADDED), sections[1:], strict=True):
        lines = section.splitlines(keepends=True)
        need(lines.pop(0) == f"a/{name} b/{name}\n".encode(), "patch file")
        if name in ADDED:
            need(lines.pop(0) == b"new file mode 100644\n", "new file mode")
        need(lines.pop(0).startswith(b"index "), "index")
        before = "/dev/null" if name in ADDED else f"a/{name}"
        need(lines.pop(0) == f"--- {before}\n".encode() and lines.pop(0) == f"+++ b/{name}\n".encode(),
             "file header")
        need(digest(apply(edits.get(name, b""), lines)) == patched[name], "patched file digest")


def bundle(folder, meta, inventories):
    """Read a custodian's complete input bundle, including its restricted queries."""
    source = meta["inputs"]
    kit = decode(pinned(folder / "KIT", source["kit"]))
    for name, h in kit.items():
        pinned(folder / name, h)
    for item in ("stock", "patch"):
        need(kit[item + ".sha"] == source["manifests"][item], "bundle inputs")
    need(kit["study/SHA256SUMS"] == source["study_digest"] and kit["commit"] == digest((COMMIT+"\n").encode()),
         "bundle revisions")
    for name, h in source["study"]:
        need(kit["study/" + name] == h, "registered acquisition code")
    edits = history(folder / "base.tar", inventories[0])
    patch(pinned(folder / "union.patch", PATCH), edits, inventories[1])
    private = folder / "study" / "private"
    trial = decode(pinned(private / "SHA256SUMS", kit["study/private/SHA256SUMS"]))
    need(trial["plan.json"] == PLAN and trial["receipt.json"] == ORACLE and
         trial["complete.json"] == meta["oracle"]["complete"], "answer inputs")
    graph = parse(pinned(private / "plan.json", PLAN))["graph"]
    replacements = [*graph["iri"]["object_ids"], graph["language"]["object_id"]]
    need(graph["variant"] == "derived-55-v1" and graph["hdt_sha256"] == meta["oracle"]["graph"]
         and graph["expected_triples"] == 1253567798 and len(set(replacements)) == len(replacements) == 55
         and all(33580954 < code <= 33580954 + 272296662 for code in replacements), "mapping ledger")
    for name, h in trial.items():
        need(kit["study/private/" + name] == h, "answer pack")
    receipt = parse(pinned(private / "receipt.json", ORACLE))
    bodies = {r["body"] for r in [receipt["target"], *receipt["controls"]]}
    results, query_pins = {}, {}
    for name, h in trial.items():
        if name.endswith(".srj"):
            value = bag(pinned(private / name, h))
            alias, = (k for k, n in ROWS.items() if n == len(value[1]))
            need(h in bodies and alias not in results, "reference assignment")
            results[alias] = value
            query_pins[alias] = trial[name[:-4] + ".rq"]
    need(commitment(results) == TYPED and len(set(query_pins.values())) == 4, "reference coverage")
    return results, query_pins
