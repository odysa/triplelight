"""Pack canonical typed evidence or reconstruct one record per question and method."""
import argparse
import gzip
from pathlib import Path

from . import matrix, matrix_arq, matrix_probe
from ..cardinality.capture import canonical
from audit_pack import parse, require
from prepare import digest

ROOT = matrix_probe.PLAN.parent


def pack(path, value):
    with path.open("xb") as output, gzip.GzipFile(filename="", fileobj=output, mode="wb", mtime=0) as stream:
        stream.write(canonical(value))


def load(path):
    raw = gzip.decompress(path.read_bytes()) if path.suffix == ".gz" else path.read_bytes()
    return parse(raw)


def controls():
    questions = load(ROOT / "queries.json.gz")
    plan = matrix_probe.PLAN.read_bytes()
    require(canonical(questions) == canonical(matrix.packet()) and digest(plan) == matrix_probe.PIN
            and parse(plan) == matrix.manifest(), "wrong matrix")
    return questions


def results(data, items):
    require(data["plan"] == matrix_probe.PIN, "wrong capture plan")
    if "modes" in data:
        for mode, report in data["modes"].items():
            yield mode, matrix_probe.archives(report, items)
    else:
        require(data["evaluator"] == digest(matrix_arq.SOURCE.read_bytes()), "different evaluator")
        required = list(matrix_arq.local())
        require(data["local"] == digest(canonical(matrix.expected(required))), "wrong right operands")
        for mode, report in data["results"].items():
            matrix_probe.archives(report["alone"], required)
            yield mode, matrix_probe.archives(report["full"], items)


def expand(path):
    items = controls()
    columns = dict(results(load(path), items))
    for key, text, expected in items:
        yield dict(key=key, query=text, expected=expected,
                   outcomes={name: cells[key] for name, cells in columns.items()})


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("source", type=Path)
    args.add_argument("--pack", type=Path)
    options = args.parse_args()
    if options.pack:
        pack(options.pack, load(options.source))
    else:
        for record in expand(options.source):
            print(canonical(record).decode().strip())
