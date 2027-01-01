"""Recompute comparisons from every archived process without trusting summary rows."""
import contextlib
import io
import json
from decimal import Decimal
from pathlib import Path
import sys
import tempfile
from zipfile import ZipFile
from check import oracle, check, require
from summary import summarize


def verify(sample=None):
    with tempfile.TemporaryDirectory() as tmp, ZipFile(Path(__file__).with_name("raw.zip")) as z:
        z.extractall(tmp)
        base = Path(tmp)
        references = {}
        for p, case, op, expected in json.loads((base / "expected.json").read_text()):
            references[p, case, op] = set(expected) if isinstance(expected, list) else Decimal(expected)
        require(len(references) == 48, "incomplete expected results")
        if sample is not None:
            require(references == oracle(Path(sample)), "witness mismatch")
        for label in ("first-run", "test1", "test2", "final1", "final2", "a", "b"):
            folder = base / label
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                check(folder, references)
            out = base / (label + ".txt")
            out.write_text(buf.getvalue())
            summarize(out)
            print("peak MiB", *(peak(folder / (mode + ".txt")) for mode in
                               ("arena", "inline", "split")))


def peak(path):
    rss, = [int(line.split()[0]) for line in path.read_text().splitlines()
            if "maximum resident set size" in line]
    return round(rss / 2**20, 2)


if __name__ == "__main__":
    verify(*sys.argv[1:])
