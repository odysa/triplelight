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


def check_route(case, markers, d):
    category = "capacity" if d["inner"] > 128 else "cross" if d["strict_crossings"] else "admit"
    require(case.category == category, case.name + " route")
    require(markers["F"] == markers["S"] and markers["T"][1] == markers["F"][1], "packed route mismatch")
    require((case.category == "cross") == bool(d["strict_crossings"]), "capacity and crossing mixed")
    require((case.category == "admit") == markers["Z"][-1].startswith("GROUP253 guarded "), "guarded route")
    require((case.profile in ("stride", "fringe")) == (d["weighted"] < d["matches"]), "uniformity")
    if case.profile == "single":
        require(d["weighted"] == d["pushes"] == d["full_rows"], "singleton negative control")
    if case.profile == "tight":
        require((d["inner"], d["candidates"]) == (129, (1 << 19) - 32), "capacity guard")
    if case.profile == "stride":
        require(d["candidates"] == 1 << 19, "candidate limit")


def measure(graph, cases):
    expected, details = [], []
    controls = {}
    for case in cases:
        q = truth.parse(case.text())
        rows, slots = truth.answer(graph, q)
        markers, d, margins = diagnostics.evaluate(graph, q, rows, slots)
        check_route(case, markers, d)
        nbytes, digest = truth.commitment(rows, q.columns)
        require(0 < nbytes <= 3 << 20, "body exceeds panel limit")
        bag = truth.commitment(sorted(rows), q.columns)[1]
        if case.variant == 0:
            controls[case.profile] = (bag, digest, nbytes, d, margins)
        else:
            original, sequence, size, base, signature = controls[case.profile]
            require(margins == signature, "endpoint degrees or weighted marginals changed")
            require((bag, nbytes) == (original, size) and digest != sequence, "ordered pair discrimination")
            for key in (
                "matches",
                "candidates",
                "outer",
                "inner",
                "mixed",
                "runs",
                "visits",
                "weighted",
                "pushes",
                "singletons",
                "max_weight",
            ):
                require(base[key] == d[key], "changed " + key)
            require(d["strict_crossings"] == 1, "late crossing count")
            difference = 2 if case.profile == "fringe" else 0
            require(d["unique_keys"] == base["unique_keys"] + difference, "full key count")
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
                timed=1,
                cohort=case.cohort,
            )
        )
        details.append(dict(name=case.name, rows=len(rows), bag_sha256=bag, **d))
    return expected, details


def payload():
    cases = list(fixtures.requests())
    require(len(cases) == len({c.name for c in cases}) == 12, "case inventory")
    raw = fixtures.graph_bytes()
    graph = truth.Graph(raw)
    expected, details = measure(graph, cases)
    roster = "".join(f"{c.name}\t{c.text()}\n" for c in cases).encode("ascii")
    old_graph = b"".join(line for line in raw.splitlines(True) if b"urn:ox:" in line)
    old_queries = b"".join(roster.splitlines(True)[6:])
    require(
        sha(old_graph) == "1eecfdb28d1ff7b15ab52fcc39e4397fc0bd5d76d08044e5c2ce63da86f4da3b",
        "secondary subgraph drift",
    )
    require(
        sha(old_queries) == "98651526aaa7921cf10e1669b81bf92f6e7d8afbc3efbf4591677fccfab5e762",
        "secondary queries drift",
    )
    files = {
        "graph.nt": raw,
        "requests.tsv": roster,
        "timed.tsv": roster,
        "expected.tsv": table(expected),
        "diagnostics.tsv": table(details),
    }
    summary = dict(
        scale="weighted",
        cases=len(cases),
        timed_cases=len(cases),
        triples=graph.count,
        graph_bytes=len(raw),
        rows=sum(r["rows"] for r in expected),
        body_bytes=sum(r["body_bytes"] for r in expected),
        categories=dict(Counter(c.category for c in cases)),
        cohorts=dict(Counter(c.cohort for c in cases)),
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
