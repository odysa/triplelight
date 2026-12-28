"""Validate six new measurement files and apply the companion table estimators."""

import argparse
from contextlib import ExitStack
import gzip
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from verify import HEADER, audit_graphs, check, records


def pack(replay, flags, reference, streams):
    check(len(flags) == replay.CASES and sum(flags) == replay.SUPPLEMENT, "wrong design")
    check(len(streams) == replay.BLOCKS, "incomplete process set")
    packet = bytearray(replay.MAGIC + flags)
    for key in replay.panels(flags):
        for row in reference[key]:
            packet.extend(replay.RECORD.pack(*row[1:]))
    for t, order in enumerate(replay.passes(flags)):
        for job in order:
            c, m, p, f, _ = job
            expected = reference[c, p, f][m][:-1]
            durations = []
            for i, stream in enumerate(streams):
                row = next(stream, ())
                check(row[:6] == (t, *job), f"process {i} order mismatch at {(t, *job)}")
                check(row[7:-1] == expected and row[-1] == 0,
                      f"process {i} result mismatch at {(t, *job)}")
                check(0 < row[6] < 1 << 32, "duration outside packet range")
                durations.append(row[6])
            packet.extend(replay.RECORD.pack(replay.ordinal(*job), *durations))
    check(all(next(stream, None) is None for stream in streams), "trailing measurements")
    return packet


def save(folder, packet, tables):
    folder.mkdir()
    files = {**tables, "new-receipts.gz": gzip.compress(packet, mtime=0)}
    manifest = []
    for name, data in sorted(files.items()):
        (folder / name).write_bytes(data)
        manifest.append(f"{sha256(data).hexdigest()}  {name}\n")
    (folder / "SHA256SUMS").write_bytes("".join(manifest).encode("ascii"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replay", type=Path, required=True, help="trusted companion replay.py")
    parser.add_argument("source", type=Path)
    parser.add_argument("site", type=Path)
    parser.add_argument("audit", type=Path)
    parser.add_argument("runs", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    spec = spec_from_file_location("replay", args.replay)
    replay = module_from_spec(spec)
    spec.loader.exec_module(replay)
    flags, reference = audit_graphs(args.source, args.site, args.audit, False)
    with ExitStack() as stack:
        streams = [records(stack, args.runs / f"r{i}.tsv", HEADER) for i in range(replay.BLOCKS)]
        packet = pack(replay, flags, reference, streams)
    tables = replay.tables(*replay.decode(packet))
    save(args.output, packet, tables)
    print(tables["screen.tsv"].decode("ascii"), end="")


if __name__ == "__main__":
    main()
