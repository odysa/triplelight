#!/usr/bin/env python3
"""Generate three deterministic N-Triples stress inputs. See build_pressure.md."""
import argparse
import hashlib
from pathlib import Path


# The first six-way primary-slot collision found by enumerating decimal
# suffixes on little-endian hosts. Freeze the strings so a change of hash
# in the builder does not silently change the inputs used for comparison.
ONE_MIB = (
    b"<urn:collision-004367> <urn:collision-027963> <urn:collision-044013> .\n"
    b"<urn:collision-051039> <urn:collision-059831> <urn:collision-069342> .\n"
)
EIGHT_MIB = (
    b"<urn:collision-0006950> <urn:collision-0078721> <urn:collision-0190832> .\n"
    b"<urn:collision-0215729> <urn:collision-0390224> <urn:collision-0424531> .\n"
)


def high_cardinality(scale):
    for i in range(4300 * scale):
        yield b"<urn:s%08d> <urn:p> <urn:o%08d> .\n" % (i, i)


def seeded(scale):
    # Two byte-identical halves put the same unique prefix in each worker.
    for _ in range(2):
        for i in range(400 * scale):
            yield b"<urn:s%d> <urn:p%d> <urn:o%d> .\n" % (i, i, i)
        yield from repeated(ONE_MIB, 250, scale)


def repeated(pair, count, scale):
    block = pair * count
    for _ in range(scale):
        yield block


def write(path, chunks):
    digest = hashlib.sha256()
    with path.open("xb") as stream:
        for chunk in chunks:
            stream.write(chunk)
            digest.update(chunk)
    print(f"{digest.hexdigest()}  {path.name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new directory for the three input files")
    parser.add_argument("--smoke", action="store_true", help="write 1/1000 of the rows for a plumbing check")
    args = parser.parse_args()
    scale = 1 if args.smoke else 1000
    args.output.mkdir(parents=True)
    write(args.output / "high-cardinality.nt", high_cardinality(scale))
    write(args.output / "seeded.nt", seeded(scale))
    write(args.output / "auto.nt", repeated(EIGHT_MIB, 600, scale))


if __name__ == "__main__":
    main()
