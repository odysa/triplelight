"""Check all retained miniature worker records and the malformed-image exits."""

from collections import defaultdict
import csv
import io

from evidence import ARMS, DATA, Stage, csv_bytes, data, population, require
from work import costs, reconcile, records, validate


def reports():
    stage = Stage("mini")
    selected = population(stage)
    source = data("fixture")
    head, rest = source.split(b"\n", 1)
    header = head.split(b",", 1)[1] + b"\n"
    chunks = defaultdict(lambda: bytearray(header))
    for row in rest.splitlines(keepends=True):
        name, payload = row.split(b",", 1)
        chunks[name.decode("ascii")].extend(payload)
    failures = list(csv.DictReader(io.StringIO((DATA / "faults.csv").read_text("ascii"))))
    bad = {row["fault"]: row for row in failures}
    require(len(bad) == len(failures) == 12, "fault coverage")
    tables, rejected = {}, []
    for job, arm, mode, passes, fault in stage.reg["jobs"]:
        if fault is not None:
            rejected.append(fault)
            row = bad[fault]
            raw = header if fault != "extent" else b""
            stage.table(job, raw)
            stage.verify(job + ".err", (row["stderr"] + "\n").encode())
            require((row["exit"], int(row["stdout_bytes"])) == ("1", len(raw)), job)
        else:
            require(job in chunks, "missing worker")
            result = stage.records(job, selected, arm, passes, bytes(chunks.pop(job)))
            if mode == "trace":
                tables[arm] = records(result[0])
    require(list(bad) == rejected and not chunks and tuple(tables) == ARMS, "mini assignment")
    validate(stage, tables)
    negative = []
    for arm, rows in tables.items():
        case = next(r for r in rows if r.predicate == (1 << 60) + 48)
        require((case.n, case.g, case.answer) == (513, 257, 208193), "negative query")
        negative.append((arm, case.h_span, case.a_span, case.skipped_ones, *costs(case)))
    guard, anchors, joint = negative[1], negative[6], negative[7]
    for alternative in (anchors, joint):
        require(
            alternative[1:4] == (9, 3, 96)
            and guard[1] == 11
            and alternative[-2] == guard[-2] + 8
            and alternative[-1] < guard[-1],
            "negative span control",
        )
    return {
        "fixture-summary": reconcile(stage, selected, tables),
        "negative": csv_bytes("arm h_span a_span skipped_ones span_bytes fetches_bytes", negative),
    }
