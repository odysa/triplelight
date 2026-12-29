"""Reconstruct the historical source and fixture offline. No engine or Jena invocation."""

import argparse
import contextlib
import csv
import io
import json
import sys
import tempfile
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import revision
from revision import panel as p

sys.path.insert(0, str(Path(__file__).resolve().parent / "model"))
import predict
import model
import balance
import grade
import generate
import truth

HERE = Path(__file__).resolve().parent


def kit():
    files = p.checked_files()
    actual = {
        str(v.relative_to(HERE))
        for v in HERE.rglob("*")
        if (v.is_file() or v.is_symlink()) and "__pycache__" not in v.parts
    }
    assert files.keys() == actual, "source inventory"
    pinned = p.manifest(HERE / "guarded.sha256")
    for name, h in pinned.items():
        assert p.sha(p.PANEL / name) == h, name
    assert revision.fingerprint({name: pinned[name] for name in p.PANEL_FILES}) == p.PANEL_PIN
    assert p.guard_model()


def history():
    def table(name):
        with (HERE / "history" / name).open("r", encoding="ascii", newline="") as stream:
            return list(csv.DictReader(stream, delimiter="\t", strict=True))

    checks = table("checks.tsv")
    assert len(checks) == 22
    failures = [(r["revision"], r["check"], r["exit"]) for r in checks if r["exit"] != "0"]
    assert failures == [("first", "clippy", "101")]
    assert not any(r["phase"] == "release" and r["revision"] == "first" for r in checks)
    rust = table("rust.tsv")
    assert len({r["name"] for r in rust}) == len(rust) == 788
    assert Counter(r["measured_exec"] for r in rust) == {"ok": 773, "ignored": 15}
    assert all(r["first_focused"] == r["measured_focused"] for r in rust)
    assert Counter(r["first_focused"] for r in rust) == {"ok": 24, "": 764}
    suites = table("w3c.tsv")
    assert len({(r["suite"], r["test"], r["type"]) for r in suites}) == len(suites) == 353
    for arm in ("base", "weighted", "guarded", "banded", "binned"):
        assert Counter(r[arm] for r in suites) == {"pass": 352, "fail": 1}
        assert [(r["suite"], r["test"]) for r in suites if r[arm] == "fail"] == [("cast", "cast-decimal")]
    prior = json.loads((HERE / "history/receipts.json").read_bytes())
    assert prior["original_driver"]["scores.py"] == p.sha(p.KIT / "scores.py")
    tables, recorded = prior["report"], prior["recorded"]
    assert len(tables) == 16
    for name, key in (
        ("losses", "all_contrast_losses"),
        ("block_losses", "slower_block_totals"),
        ("timed", "responses"),
        ("diagnostic", "diagnostic_responses"),
        ("workers", "workers"),
    ):
        assert tables[name]["rows"] == recorded[key]
    return prior


def jena_body(columns, rows):
    """Reproduce ARQ 5.4.0 ResultSetFormatter whitespace for this ASCII, fully bound IRI panel only."""
    out = io.BytesIO()
    columns_json = " , ".join(map(json.dumps, columns))
    out.write(
        (
            '{ "head": {\n    "vars": [ ' + columns_json + " ]\n  } ,\n"
            '  "results": {\n    "bindings": [\n      '
        ).encode("ascii")
    )
    cached = {}
    for i, row in enumerate(rows):
        if i:
            out.write(b" ,\n      ")
        if row not in cached:
            fields = [
                f'"{k}": {{ "type": "uri" , "value": "{v}" }}' for k, v in zip(columns, row, strict=True)
            ]
            cached[row] = ("{ \n        " + " ,\n        ".join(fields) + "\n      }").encode("ascii")
        out.write(cached[row])
    out.write(b"\n    ]\n  }\n}\n")
    return out.getvalue()


def strict_inputs(files):
    hashes = {k: p.digest(v) for k, v in files.items()}
    p.equal(hashes, p.manifest(p.PANEL / "inputs.sha256"))
    snapshot = json.loads(files["manifest.json"])
    assert (snapshot["triples"], snapshot["cases"], snapshot["rows"], snapshot["body_bytes"]) == (
        73976,
        12,
        179577,
        23525259,
    )
    assert hashes["manifest.json"] == p.MANIFEST
    for k in ("requests.tsv", "timed.tsv", "expected.tsv", "diagnostics.tsv", "manifest.json"):
        assert (p.PANEL / "data" / k).read_bytes() == files[k]
    graph = truth.Graph(files["graph.nt"])
    status = ["name\tstatus\tbytes\tsha256\n"]
    jena = {}
    for line in files["requests.tsv"].decode().splitlines():
        name, text = line.split("\t")
        query = truth.parse(text)
        rows, _ = truth.answer(graph, query)
        raw = jena_body(query.columns, rows)
        h = p.digest(raw)
        jena["answers/" + name + ".json"] = h
        status.append(f"{name}\tok\t{len(raw)}\t{h}\n")
    raw = "".join(status).encode("ascii")
    complete = f"ARQ 5.4.0\t{hashes['graph.nt']}\t{hashes['requests.tsv']}\t12\t{p.digest(raw)}\n".encode(
        "ascii"
    )
    for k, v in (("status.tsv", raw), ("complete", complete)):
        assert v == (p.PANEL / "jena" / k).read_bytes()
        jena[k] = p.digest(v)
    inputs = dict(data=hashes, jena=jena, store=p.manifest(p.PANEL / "store.sha256"))
    assert revision.fingerprint(inputs) == p.INPUT_PIN, "prior store, generated data or Jena bytes differ"


def regenerate(out):
    files = generate.payload()
    strict_inputs(files)
    with tempfile.TemporaryDirectory() as tmp:
        data = Path(tmp) / "data"
        generate.write(data, files)
        grade.inputs(data)
        refs = p.cases(data.parent)
        balance.order_test(refs)
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            predict.panel(data)
        assert output.getvalue().encode("ascii") == (p.GUARD / "predictions.tsv").read_bytes()
    assert all(v["band"]["direct"] == 0 for v in refs.values())
    assert Counter(v["band"]["bins"] for v in refs.values()) == {2116: 2, 1849: 2, 0: 8}
    if out is not None:
        generate.write(out, files)
        p.equal(p.inventory(out), p.manifest(p.PANEL / "inputs.sha256"))
    return refs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--repository",
        type=Path,
        help="also read all original source blobs from a clone containing the pinned commit",
    )
    parser.add_argument("--out", type=Path, help="write the complete fixture to a new directory")
    parser.add_argument(
        "--exhaustive",
        action="store_true",
        help="compare the bounded two-group model with fully sorted rows",
    )
    parser.add_argument(
        "--measurements", type=Path, help="replay the five tables emitted by normalize.py"
    )
    parser.add_argument(
        "--historical", action="store_true", help="also require exact historical table hashes"
    )
    args = parser.parse_args()
    if args.historical and args.measurements is None:
        parser.error("--historical requires --measurements")
    kit()
    prior = history()
    ledger = revision.verify(args.repository)
    print("Verified both six-file patches and the measured source", ledger[revision.MEASURED]["source"])
    print(
        "Historical failures include Clippy on the first patch and cast/cast-decimal in all five W3C runs."
    )
    refs = regenerate(args.out)
    print(
        "Verified 73,976 triples, 12 ordered answers, 179,577 rows, Jena receipts, band predictions and 610 assignments."
    )
    model.edges()
    if args.exhaustive:
        results = model.exhaustive()
        assert results == dict(instances=46620, rows=621600, buffered=3968, dense=448, mixed=18648)
        print("Bounded model", results)
    if args.measurements:
        # Prefer this study's reducer when the guarded generator has updated the import path.
        sys.path.insert(0, str(HERE))
        import replay_tables

        replay_tables.verify(args.measurements, refs, prior if args.historical else None)
        print("Replayed 240 diagnostic and 14,400 timed commitments and fourteen report tables.")


if __name__ == "__main__":
    main()
