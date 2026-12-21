"""Independent reads of each tiny TripleLight snapshot in the peer ledger."""
from contextlib import ExitStack
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from peers import digest, require
from storage import store_files
from verify_frames import Index

ORDERS = ("spo", "pso", "pos", "osp")
FILES = {"MANIFEST", "dictionary.unified", *ORDERS}


def tags(raw):
    """Check tagged dictionary block boundaries and hashes without decoding compressed terms."""
    require(raw.startswith(b"RDFDID04"), "dictionary version")
    length, = struct.unpack_from("<Q", raw, len(raw) - 40)
    start = len(raw) - 40 - length
    require(8 <= start and digest(raw[:8] + raw[start:-40]) == raw[-32:].hex(), "dictionary directory")
    blocks, = struct.unpack_from("<I", raw, start)
    cursor, expected, compressed = start + 4, 8, 0
    for _ in range(blocks):
        offset, size, width = struct.unpack_from("<QII", raw, cursor)
        require(offset == expected and width == 8 and size >= 2 and offset + size <= start, "dictionary block")
        cursor += 16 + width
        text, = struct.unpack_from("<I", raw, cursor)
        cursor += 4 + text
        expected += size
        require(digest(raw[offset:expected]) == raw[cursor:cursor+32].hex(), "dictionary payload hash")
        cursor += 32
        require(raw[offset] in (0, 1), "unknown dictionary tag")
        compressed += raw[offset]
    require(expected == start and cursor == len(raw) - 40, "dictionary extent")
    return dict(blocks=blocks, zstd=compressed)


def inspect(root):
    """Decode every block and compare PSO, POS and OSP as permutations of the complete SPO."""
    summary = dict(dictionary=tags((root / "dictionary.unified").read_bytes()),
                   references=0, reference_rows=0, adaptive_gap_lanes=0, dictionary_lanes=0)
    base = []
    with ExitStack() as stack:
        for order in ORDERS:
            index = Index(root / order, stack)
            require(not index.filtered, "unsupported shared frame version")
            rows = []
            for i, offset in enumerate(index.offsets):
                block = index.read(i)
                rows.extend(block)
                if index.projected and (index.entry(i)[4] & 0xffffffff) < 27:
                    summary["references"] += 1
                    summary["reference_rows"] += len(block)
                elif index.adaptive:
                    flags = index.data[offset+24:offset+27]
                    summary["adaptive_gap_lanes"] += sum(65 <= f <= 127 for f in flags)
                    summary["dictionary_lanes"] += flags.count(193)
            if order == "spo":
                base = rows
                summary.update(triples=len(base), frames_per_order=index.blocks)
            else:
                slots = ["spo".index(c) for c in order]
                require(rows == sorted(tuple(row[k] for k in slots) for row in base), "inconsistent permutations")
    return summary


def capture(root, archive):
    files = store_files(root, 4)
    for name, row in files.items():
        raw = (root / name).read_bytes()
        row["magic"] = raw[:8].decode("ascii")
        require(digest(raw) == row["sha256"], "changed snapshot")
        target = archive / row["sha256"]
        if not target.exists():
            with target.open("xb") as sink:
                sink.write(raw)
    return files


def replay(starts, stores, graphs):
    seen, layouts = set(), {}
    for row in starts:
        info = row["build"]
        if row["arm"] not in ("base", "candidate") or "files" not in info:
            continue
        require(info["files"].keys() == FILES, "unexpected store file")
        with TemporaryDirectory() as folder:
            root = Path(folder)
            for name, meta in info["files"].items():
                key = meta["sha256"]
                raw = stores[key]
                seen.add(key)
                require(len(raw) == meta["bytes"] and raw[:8].decode("ascii") == meta["magic"], "store file changed")
                (root / name).write_bytes(raw)
            result = inspect(root)
            if "cause" not in row:
                require(result["triples"] == graphs[row["family"]]["cases"][0]["typed"][0], "physical population drift")
            layouts[str(row["index"])] = dict(result, logical_bytes=sum(v["bytes"] for v in info["files"].values()))
    require(stores.keys() == seen, "orphaned store file")
    return layouts
