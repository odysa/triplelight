"""Recreate the registered numeric SPO stream, or validate an existing one."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys

SOURCE = Path(__file__).resolve().parent / "source"
sys.path.insert(0, str(SOURCE))
import raw
import relations

PANEL = raw.PINS["panels"]["s158"]
DICTIONARY = json.loads((SOURCE / "predicates.json").read_bytes())


def decode(data):
    """Read only the pinned 16-string front-coded predicate blocks."""
    cursor, previous, result = 0, b"", {}
    for ordinal in range(1, 8605):
        length = 0
        if (ordinal - 1) % 16:
            for shift in range(0, 64, 7):
                byte = data[cursor]
                cursor += 1
                length |= (byte & 127) << shift
                if byte >= 128:
                    break
            else:
                raise ValueError("unterminated common prefix")
        raw.require(length <= len(previous), "prefix beyond previous term")
        end = data.index(0, cursor)
        value = previous[:length] + data[cursor:end]
        raw.require(value > previous, "predicate dictionary order")
        result[value.decode("utf-8")] = ordinal
        previous, cursor = value, end + 1
    raw.require(cursor == len(data), "excess dictionary bytes")
    return result


def predicate_ids(path):
    raw.require(path.stat().st_size == raw.PINS["graph"]["hdt_bytes"], "HDT size")
    with path.open("rb") as stream:
        stream.seek(DICTIONARY["offset"])
        data = stream.read(DICTIONARY["bytes"])
    raw.require(hashlib.sha256(data).hexdigest() == DICTIONARY["sha256"], "predicate payload")
    values = decode(data)
    ids = {iri: values[iri] for iri in DICTIONARY["ids"]}
    raw.require(ids == DICTIONARY["ids"], "HDT predicates changed")
    return ids


def check(path):
    result = raw.check(path, PANEL, "SPO", raw.PINS)
    return dict(result, reverse_tables=raw.PINS["tables"])


def derive(args):
    if args.mode == "ids":
        return dict(scope="predicate payload only", ids=predicate_ids(args.hdt))
    if args.mode == "raw":
        return check(args.file)
    root = args.out.resolve()
    root.mkdir(mode=0o700)
    if args.mode == "hdt":
        predicate_ids(args.hdt)
        tables = root / "tables"
        ledger = SOURCE / "variant.json"
        relations.tables(args.jdk, args.lib, tables, args.hdt, ledger)
        raw.source(args.hdt, ledger)
    else:
        tables = args.tables
    part = root / "rows.incomplete"
    raw.export(tables, part, PANEL, raw.PINS)
    receipt = check(part)
    # Link inside the fresh directory only after read-back and both SO checks.
    os.link(part, root / "rows.bin")
    part.unlink()
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="mode", required=True)
    ids = actions.add_parser("ids", help="check only the HDT predicate payload and ordinal mapping")
    ids.add_argument("hdt", type=Path)
    verify = actions.add_parser("raw", help="check an existing registered SPO file")
    verify.add_argument("file", type=Path)
    merge = actions.add_parser("tables", help="merge precomputed P106.so and P279.so")
    merge.add_argument("tables", type=Path)
    merge.add_argument("out", type=Path)
    graph = actions.add_parser("hdt", help="scan the original HDT and derive the SPO file")
    graph.add_argument("hdt", type=Path)
    graph.add_argument("out", type=Path)
    graph.add_argument("--jdk", type=Path, required=True)
    graph.add_argument("--lib", type=Path, required=True)
    print(json.dumps(derive(parser.parse_args()), sort_keys=True))


if __name__ == "__main__":
    main()
