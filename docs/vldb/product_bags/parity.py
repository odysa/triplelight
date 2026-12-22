"""Supply an independent per-request scope oracle to the ignored Rust algebra check."""

import os
from pathlib import Path
import sys

from . import scope
from .partition import require
from factor_scope import pinned
from prepare import digest


def packet(checkout):
    candidates, _ = scope.selected(checkout)
    out = bytearray()
    for job in pinned(checkout):
        require(b"\n" not in job.query and b"\r" not in job.query, "ambiguous query boundary")
        out.extend(b"1\t" if job.key in candidates else b"0\t")
        out.extend(job.query + b"\n")
    return bytes(out)


if __name__ == "__main__":
    data = packet(Path(sys.argv[1]))
    with open(sys.argv[2], "xb", opener=lambda path, flags: os.open(path, flags, 0o600)) as output:
        output.write(data)
    print(digest(data))
