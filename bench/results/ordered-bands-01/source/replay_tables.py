"""Read the five public tables and reconstitute every admitted per-call record."""

import csv
import math
from collections import Counter

import normalize
from normalize import panel as p, receipts


def read(root, name):
    with (root / (name + ".tsv")).open(encoding="ascii", newline="") as f:
        data = csv.DictReader(f, delimiter="\t", strict=True)
        assert data.fieldnames == normalize.FIELDS[name].split()
        for row in data:
            assert None not in row and None not in row.values()
            yield row


def dictionary(rows, name):
    entries = {}
    for index, row in enumerate(rows):
        assert row[name] == str(index)
        entries[str(index)] = {k: v for k, v in row.items() if k != name}
    assert len({tuple(e.values()) for e in entries.values()}) == len(entries)
    return entries


def labels(names, values):
    return " ".join(k + "=" + v for k, v in zip(names.split(), values.split(","), strict=True))


def expand(row):
    route = row["route"]
    lines = ["BRIDGE190 Bits Few " + row["bridge"].replace(",", " ")]
    if row["packed"]:
        lines.append(
            "ORDERED223 packed " + labels("rows runs keys distinct varying passes", row["packed"])
        )
    names = "rows matches encoded"
    if route == "weighted" or route.endswith("-packed"):
        names += " weighted pushes"
    else:
        names += " inner runs mixed"
        if route == "binned":
            names += " bins"
    lines.append("GROUP253 " + route + " " + labels(names, row["group"]))
    assert normalize.counters(lines) == tuple(row.values())
    return lines


def parse_int(value):
    n = int(value)
    assert value == str(n)
    return n


def session(row, phase, job):
    assert row["phase"] == phase
    assert all(row[key] == str(value) for key, value in job.items() if key != "tag")
    wait = {k: parse_int(row[k]) for k in ("exit", "peak_bytes", "wall_ns")}
    assert wait["exit"] == (0 if job["api"] == "ids" else -15)
    assert 0 < wait["wall_ns"] <= 90 * 10**9 and wait["peak_bytes"] > 0
    for field in ("user_s", "sys_s"):
        value = float(row[field])
        assert math.isfinite(value) and value >= 0
        wait[field] = value
    return wait


def decode(job, refs, calls, workers, diag, bodies, markers):
    phase = "diagnostic" if diag else "timed"
    session_row = next(workers)
    wait = session(session_row, phase, job)
    order = p.keys(refs, job["block"])
    api = job["api"]
    native = api == "ids"
    samples, lines = [], []
    for ordinal, key in enumerate(order * 2):
        row = next(calls)
        fields = phase, str(job["block"]), api, job["arm"], str(ordinal // 12), str(ordinal % 12), key
        assert tuple(row.values())[:7] == fields
        receipt = bodies[row["receipt"]]
        expected = tuple(map(str, normalize.response(api, refs[key])))
        assert tuple(receipt.values()) == expected
        if diag:
            lines.extend(expand(markers[row["marker"]]))
        else:
            assert not row["marker"]
        samples.append(
            dict(
                code=None if native else parse_int(receipt["http"]),
                media=None if native else receipt["media"],
                rows=parse_int(receipt["native_rows"]) if native else None,
                ordinal=ordinal,
                key=key,
                size=parse_int(receipt["size"]),
                sha256=receipt["sha256"],
                ns=parse_int(row["ns"]),
                drop_ns=parse_int(row["drop_ns"]),
                ok=True,
            )
        )
    for field, records in (("samples_sha256", map(p.canonical, samples)), ("markers_sha256", lines)):
        digest = p.digest("".join(t + "\n" for t in records).encode("ascii"))
        assert digest == session_row[field], field
    trace = p.match_trace(lines, order, refs, job["arm"], diag)
    history, worker = receipts.assemble(job, refs, wait, samples, trace)
    for field in ("calls", "query_ns", "drop_ns"):
        assert str(worker[field]) == session_row[field]
    for field in ("serial_qps", "worker_qps"):
        assert float(session_row[field]) == worker[field]
    return history, worker


def replay(tables, refs, prior=None):
    bodies = dictionary(tables["receipts"], "receipt")
    markers = dictionary(tables["markers"], "marker")
    assert len(bodies) == 24 and 0 < len(markers) <= 240
    assert set(bodies) == {r["receipt"] for r in tables["calls"]}
    assert set(markers) == {r["marker"] for r in tables["calls"] if r["marker"]}
    calls, workers = iter(tables["calls"]), iter(tables["sessions"])
    phases = {}
    for diag in (True, False):
        history, processes = [], []
        for job in p.jobs(diag):
            # Stored registration JSON sorted the keys. TSV field order depends on this.
            records, worker = decode(
                dict(sorted(job.items())), refs, calls, workers, diag, bodies, markers
            )
            history.extend(records)
            processes.append(worker)
        if diag:
            receipts.check_routes(history)
            actions = Counter((r["observed_action"], r["trace_bins"]) for r in history if r["arm"] == "D")
            assert actions == {
                ("binned", 2116): 8,
                ("binned", 1849): 8,
                ("binned", 0): 28,
                ("binned-packed", None): 4,
            }
        phases["diagnostic" if diag else "timed"] = (history, processes)
    assert next(calls, None) is next(workers, None) is None
    expected = {k: dict(rows=str(n), sha256=h) for k, n, h in normalize.references(phases)}
    assert len(tables["references"]) == len(expected)
    actual = {r["table"]: dict(rows=r["rows"], sha256=r["sha256"]) for r in tables["references"]}
    p.equal(actual, expected)
    if prior:
        saved = prior["report"]
        p.equal(
            expected, {k: dict(rows=str(saved[k]["rows"]), sha256=saved[k]["sha256"]) for k in expected}
        )


def table_digests(tables):
    """Ignore TSV quoting and reference ordering. Retain every field and assignment."""

    def rows(name):
        for row in tables[name]:
            if name == "sessions":
                row = dict(row)
                for key in ("serial_qps", "worker_qps", "user_s", "sys_s"):
                    row[key] = float(row[key])
            yield p.canonical(row)

    def fingerprint(name):
        lines = rows(name)
        if name == "references":
            lines = sorted(lines)
        return p.digest("".join(line + "\n" for line in lines).encode("ascii"))

    return {name: fingerprint(name) for name in normalize.FIELDS}


def verify(root, refs, prior):
    manifest = root / "SHA256SUMS"
    entries = p.manifest(manifest)
    required = {k + ".tsv" for k in normalize.FIELDS}
    assert required <= set(entries)
    for path, h in entries.items():
        assert p.sha(root / path) == h, path
    tables = {k: list(read(root, k)) for k in normalize.FIELDS}
    if prior is not None:
        p.equal(table_digests(tables), prior["normalized_rows"])
    replay(tables, refs, prior)
