"""Compare the hand-enumerated native controls with ARQ on a distinct generated HDT."""

import argparse
from collections import Counter
from io import BytesIO
from pathlib import Path

from . import comparison, controls, fixture, scope
from ..cardinality import java
from audit_pack import require
from factor_diagnostic import encoded, write
from prepare import digest


def questions():
    for case in controls.generated():
        yield case.label, case.request, case.signature
        if case.request.family == "eligible":
            _, query = next((m, q) for m, q in scope.order([case.request]) if q.scalar)
            yield case.label, query, None


def check(payload):
    stream = BytesIO(payload)
    require(stream.readline() == b"ready 12\n", "wrong size")
    checks, misses = [], []
    for name, request, answer in questions():
        status, elapsed, rows, length = stream.readline().decode().split()
        java.numeric(elapsed)
        size = java.numeric(length)
        body = stream.read(size)
        require(len(body) == size and (status == "ok") == bool(size), "truncated control")
        expected = "scalar" if request.scalar else "hdt_" + answer["status"]
        observed = comparison.compare(request, java.numeric(rows), body, answer) if size else status
        checks.append(observed.removeprefix("hdt_"))
        if expected != observed:
            misses.append(dict(name=name, scalar=request.scalar, outcome=observed))
    require(stream.read() == b"", "unexpected response")
    return dict(checks=Counter(checks), attempts=len(checks), failures=misses)


def run(tool, folder):
    folder.mkdir(mode=0o700)
    runtime = java.compile_java(tool, folder)
    nt, hdt = folder / "controls.nt", folder / "controls.hdt"
    nt.write_bytes(fixture.graph())
    java.execute(folder, "dataset", [*runtime, "TinyHdt", nt, hdt])
    raw = b"".join(job.query + b"\n" for _, job, _ in questions())
    bodies = java.execute(folder, "arq", [*runtime, "HdtReference", hdt, "12000", "2048", "8388608", "0"], raw)
    answers = [signature if signature else job.size for _, job, signature in questions()]
    _, jars = java.dependencies()
    return dict(graph=digest(fixture.graph()), order=digest(raw), oracle=digest(encoded(answers)),
                dependencies=digest(encoded(jars)), **check(bodies))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("tool", "private", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    write(args.output, run(args.tool, args.private))
