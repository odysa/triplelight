#!/usr/bin/env python3
r"""Generate eight rows with five distinct maximum-size literal terms.

Run from the checkout root with two paths to release binaries in A and B.

    python3 bench/vldb/build_wide.py wide.nt
    for m in 1 4; do
        python3 bench/vldb/storage.py "$A" "$B" wide.nt "wide-$m.json" \
            --low-memory "$m" --sample-space-ms 100
    done

Each report includes the default build and the specified advisory MiB budget.
"""
import argparse
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("output", type=Path, help="new .nt file (128 MiB plus 160 bytes)")
    output = parser.parse_args().output
    if output.suffix != ".nt":
        parser.error("output must have a .nt extension")
    with output.open("xb") as out:
        for i in range(8):
            out.write(b'<urn:s%d> <urn:p> "' % i)
            # The two quotes count toward the 16 MiB canonical term limit.
            out.write(bytes([ord("A") + i % 5]) * (16 * 1024 * 1024 - 2))
            out.write(b'" .\n')


if __name__ == "__main__":
    main()
