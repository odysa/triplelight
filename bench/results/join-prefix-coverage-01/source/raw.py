"""Rebuild and verify frozen numeric relation inputs. No graph data is bundled."""
import argparse
import hashlib
import heapq
import json
from pathlib import Path
from struct import Struct
import sys

HERE = Path(__file__).resolve().parent
PINS = json.loads((HERE / "pins.json").read_bytes())
TRIPLE = Struct("<QQQ")
PAIR = Struct("<Q")
BLOCK = 32_768


def require(ok, why):
    if not ok:
        raise ValueError(why)


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def source(hdt, variant):
    graph = PINS["graph"]
    require(digest(variant) == graph["mapping_sha256"], "variant ledger")
    require(hdt.is_file() and hdt.stat().st_size == graph["hdt_bytes"], "HDT size")
    require(digest(hdt) == graph["hdt_sha256"], "HDT digest")
    return graph


def feed_receipt(path, full_rows, panel):
    """Accept only a single producer receipt for a sampled SPO stream."""
    def members(items):
        result = dict(items)
        require(len(result) == len(items), "duplicate feed field")
        return result

    data = json.loads(path.read_bytes(), object_pairs_hook=members)
    expected = dict(schema="native-feed-v1", order="spo", encoding="u64le[3]",
                    rows=full_rows, sha256=panel["native_spo_sha256"],
                    sample=panel["rows"], sample_sha256=panel["sha256"]["SPO"])
    require(data == expected and type(data["sample"]) is int and type(data["rows"]) is int,
            "wrong native SPO feed")


def sample(src, out, n, panel, block=BLOCK):
    """Keep the one-based inverse ranks j of the cumulative rounded count."""
    k = panel["rows"]
    require(0 < k <= n and block > 0, "rank bounds")
    consumed = emitted = 0
    sha = hashlib.sha256()
    with out.open("xb") as dst:
        while consumed < n:
            rows = min(block, n - consumed)
            chunk = src.read(rows * TRIPLE.size)
            require(len(chunk) == rows * TRIPLE.size, "truncated native stream")
            sha.update(chunk)
            selected = bytearray()
            while emitted < k:
                rank = ((emitted + 1) * n - n // 2 + k - 1) // k
                if rank > consumed + rows:
                    break
                start = (rank - 1 - consumed) * TRIPLE.size
                selected.extend(chunk[start:start + TRIPLE.size])
                emitted += 1
            dst.write(selected)
            consumed += rows
    require(src.read(1) == b"" and emitted == k, "native stream length")
    require(sha.hexdigest() == panel["native_spo_sha256"], "full native stream digest")


def valid_pair(s, o, domain):
    size, shared = domain["subjects"], domain["shared"]
    require(0 < s <= size and (0 < o <= shared or size + shared < o <= size + domain["objects"]),
            "invalid mapped HDT node")


def pairs(folder, property_id, pins):
    """Each SO word is a little-endian packed integer, high half subject."""
    pin = pins["tables"][str(property_id)]
    file = folder / f"P{property_id}.so"
    require(file.stat().st_size == pin["rows"] * PAIR.size, "SO length")
    prev = 0
    sha = hashlib.sha256()
    with file.open("rb") as stream:
        while chunk := stream.read(BLOCK * PAIR.size):
            require(len(chunk) % PAIR.size == 0, "partial pair")
            sha.update(chunk)
            for (word,) in PAIR.iter_unpack(chunk):
                require(word > prev, "duplicate or unsorted SO")
                prev = word
                s, o = word >> 32, word & 0xffffffff
                valid_pair(s, o, pins["graph"]["domains"])
                yield s, property_id, o
    require(sha.hexdigest() == pin["sha256"], "SO digest")


def export(folder, out, panel, pins):
    props = sorted(set(panel["properties"]))
    streams = [pairs(folder, p, pins) for p in props]
    with out.open("xb") as f:
        buf = bytearray()
        for row in heapq.merge(*streams):
            buf.extend(TRIPLE.pack(*row))
            if len(buf) >= BLOCK * TRIPLE.size:
                f.write(buf)
                buf.clear()
        f.write(buf)


def check(path, panel, order, pins):
    require(order in panel["sha256"], "unregistered physical order")
    require(path.is_file() and path.stat().st_size == panel["bytes"] == panel["rows"] * TRIPLE.size,
            "raw length")
    previous = (0, 0, 0)
    so = {p: hashlib.sha256() for p in panel.get("properties", [])}
    counts = dict.fromkeys(so, 0)
    sha = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(BLOCK * TRIPLE.size):
            require(len(chunk) % TRIPLE.size == 0, "partial triple")
            sha.update(chunk)
            for row in TRIPLE.iter_unpack(chunk):
                if row <= previous or 0 in row:
                    raise ValueError("zero ID, duplicate or unsorted physical tuple")
                previous = row
                if so:
                    s, p, o = row
                    require(p in so, "unexpected direct property")
                    valid_pair(s, o, pins["graph"]["domains"])
                    so[p].update(PAIR.pack((s << 32) | o))
                    counts[p] += 1
    for p, h in so.items():
        pin = pins["tables"][str(p)]
        require(counts[p] == pin["rows"] and h.hexdigest() == pin["sha256"], "reverse SO check")
    require(sha.hexdigest() == panel["sha256"][order], "raw digest")
    return dict(order=order, rows=panel["rows"], bytes=panel["bytes"], sha256=sha.hexdigest())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="cmd", required=True)
    pre = actions.add_parser("source", help="check HDT and replay source pins")
    pre.add_argument("hdt", type=Path)
    pre.add_argument("repo", type=Path)
    sampler = actions.add_parser("sample", help="read full native SPO on stdin")
    sampler.add_argument("out", type=Path)
    dump = actions.add_parser("panel", help="merge complete mapped SO tables")
    dump.add_argument("panel", choices=["s155", "s158"])
    dump.add_argument("tables", type=Path)
    dump.add_argument("out", type=Path)
    test = actions.add_parser("check", help="verify physical order and exact bytes")
    test.add_argument("panel", choices=PINS["panels"])
    test.add_argument("out", type=Path)
    test.add_argument("--order", default="SPO")
    test.add_argument("--feed", type=Path)
    args = parser.parse_args()
    if args.cmd == "source":
        for name, sha in PINS["source"]["files"].items():
            require(digest(args.repo / name) == sha, "replay source mismatch " + name)
        return source(args.hdt, args.repo / "bench/vldb/wdbench/variant.json")
    name = getattr(args, "panel", "linux100")
    order = getattr(args, "order", "SPO")
    panel = PINS["panels"][name]
    full = PINS["graph"]["expected_triples"]
    if args.cmd == "panel":
        export(args.tables, args.out, panel, PINS)
    elif args.cmd == "sample":
        sample(sys.stdin.buffer, args.out, full, panel)
    elif args.feed is not None:
        require((name, order) == ("linux100", "SPO"), "feed only binds the SPO sample")
        feed_receipt(args.feed, full, panel)
    return dict(panel=name, **check(args.out, panel, order, PINS))


if __name__ == "__main__":
    try:
        print(json.dumps(main(), sort_keys=True))
    except (ValueError, OSError) as error:
        sys.exit(f"raw input rejected: {error}")
