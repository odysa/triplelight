"""Rebuild graph, queries, semantic commitments and predicted dispatch diagnostics offline."""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import diagnostics
import fixtures
import truth
from fixtures import sha
from truth import compact, require


def table(records):
    fields = tuple(records[0])
    lines = ["\t".join(fields)]
    for row in records:
        require(tuple(row) == fields, "inconsistent fields")
        line = "\t".join(map(str, row.values()))
        require(line.count("\t") == len(fields) - 1 and "\n" not in line, "invalid TSV record")
        lines.append(line)
    return ("\n".join(lines) + "\n").encode("ascii")


def check_routes(case, markers, d):
    def admitted(arm):
        return any(line.startswith("GROUP253 ") for line in markers[arm])

    expected = {
        "admit": (False, True),
        "cross": (False, False),
        "visible": (True, True),
        "capacity": (False, False),
        "exposed": (False, False),
        "page": (False, False),
    }
    require((admitted("V"), admitted("X")) == expected[case.category], case.name + " route mismatch")
    if case.category == "cross":
        require(d["first_wrong"] >= 0 and d["strict_crossings"] > 0, "silent crossing")
    if case.category == "page":
        require(all(not v for v in markers.values()), "page dispatch")
    if case.category == "capacity":
        require(d["inner"] == 129 and d["first_wrong"] == -1, "capacity control")
    if case.category == "exposed":
        require(d["first_wrong"] == -2 and d["changed"] > 0, "exposed variation")
    if case.timed:
        require(d["mixed"] == 8 and d["inner"] == 128 and d["runs"] == 1024, "timing shape")


def measure(graph, cases):
    expected, details = [], []
    signatures = {}
    controls = {}
    full = {}
    for case in cases:
        q = truth.parse(case.text())
        rows, slots = truth.answer(graph, q)
        markers, d, margin = diagnostics.evaluate(graph, q, rows, slots)
        check_routes(case, markers, d)
        require(
            signatures.setdefault(case.profile, margin) == margin, "matched degrees and weighted marginals"
        )
        nbytes, digest = truth.commitment(rows, q.columns)
        bag = truth.commitment(sorted(rows), q.columns)[1]
        if case.page:
            offset, limit = case.page
            require(rows == full[case.profile, case.variant][offset : offset + limit], "page drift")
        elif case.suffix in ("ok", "late"):
            full[case.profile, case.variant] = rows
            if case.suffix == "ok":
                controls[case.profile] = (bag, digest, nbytes, d)
            else:
                original, sequence, size, base = controls[case.profile]
                require(
                    (bag, nbytes) == (original, size) and digest != sequence, "ordered pair discrimination"
                )
                for key in (
                    "matches",
                    "candidates",
                    "outer",
                    "inner",
                    "mixed",
                    "runs",
                    "visits",
                    "unique_keys",
                ):
                    require(base[key] == d[key], "changed " + key)
                require(d["strict_crossings"] == 1, "late crossing count")
        recipes = {"markers_" + k: compact(v).decode("ascii") for k, v in markers.items()}
        expected.append(
            dict(
                name=case.name,
                rows=len(rows),
                sha256=digest,
                body_bytes=nbytes,
                body_sha256=digest,
                **recipes,
                profile=case.profile,
                category=case.category,
                columns=",".join(q.columns),
                timed=int(case.timed),
            )
        )
        details.append(dict(name=case.name, rows=len(rows), bag_sha256=bag, **d))
    by_case = {r["name"]: r for r in expected}
    require(by_case["knotlate"]["sha256"] == by_case["knottwin"]["sha256"], "tie swap changed sequence")
    for a, b in [("knotdup", "knotflip"), ("ridgewin", "ridgeinv")]:
        require(by_case[a]["sha256"] != by_case[b]["sha256"], "window misses inversion")
    return expected, details


def payload():
    cases = list(fixtures.requests())
    require(len(cases) == len({c.name for c in cases}) == 36, "case inventory")
    raw = fixtures.graph_bytes()
    graph = truth.Graph(raw)
    expected, details = measure(graph, cases)

    def request_lines(cases):
        return "".join(f"{c.name}\t{c.text()}\n" for c in cases).encode("ascii")

    timed = [c for c in cases if c.timed]
    files = {
        "graph.nt": raw,
        "requests.tsv": request_lines(cases),
        "timed.tsv": request_lines(timed),
        "expected.tsv": table(expected),
        "diagnostics.tsv": table(details),
    }
    summary = dict(
        scale="observed",
        cases=len(cases),
        timed_cases=len(timed),
        triples=graph.count,
        graph_bytes=len(raw),
        rows=sum(r["rows"] for r in expected),
        body_bytes=sum(r["body_bytes"] for r in expected),
        timed_rows=sum(r["rows"] for r in expected if r["timed"]),
        timed_body_bytes=sum(r["body_bytes"] for r in expected if r["timed"]),
        categories=dict(Counter(c.category for c in cases)),
    )
    summary.update({Path(k).stem + "_sha256": sha(v) for k, v in files.items()})
    files["manifest.json"] = (json.dumps(summary, indent=2, sort_keys=True) + "\n").encode("ascii")
    for c in cases:
        files["queries/" + c.name + ".rq"] = (c.text() + "\n").encode("ascii")
    return files


def write(root, files):
    root.mkdir()
    (root / "queries").mkdir()
    for key, value in files.items():
        with (root / key).open("xb") as out:
            out.write(value)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", required=True, type=Path, help="fresh destination directory")
    args = p.parse_args()
    files = payload()
    write(args.out, files)
    print(files["manifest.json"].decode("ascii"), end="")
