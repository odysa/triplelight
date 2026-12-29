"""Offline crosscheck of one Jena capture against three immutable request ledgers."""

import argparse
import csv
import gzip
import hashlib
import io
import json
import lzma
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REQUEST, CROSS, CAPACITY = "merge-request-01", "merge-crossover-01", "merge-capacity-01"
CASES = ("types4", "feature7", "types3", "feature3")
VARS = ["country", "products", "makers"]
SOURCE = "88f32b2df02698ec24bc630f49a3296d5026273899846163a17e7965c1f99c8a"
CAPTURE = "ad7a3720d60ca72117077cfc6c6087542a3939ed64f404b1a17af66594f30dd6"
INPUTS = "89ca371d65cf3aac6d0fa5766ff41421f37f88463d751f9d51e4287f6bacc514"
GRAPH = "9f39847f0d8dd263991e47b8147121fe54b6a67e2aad1cc6f7a925b59fd23ca9"
GENERATOR = "0972f4e694f7d30926985b69743c81d10f4d7c43a1e2388493d04fa2e638bbf8"
PHASES = ("before", "timed", "after")
TOTALS = {REQUEST: (72, 864, 72), CROSS: (144, 768, 144), CAPACITY: (54, 864, 54)}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def pins(name, expected):
    data = (ROOT / name).read_bytes()
    require(sha(data) == expected, name)
    return {
        path: digest
        for digest, path in (line.split("  ") for line in data.decode().splitlines())
    }


def inventory():
    items = sorted(ROOT.rglob("*"), key=lambda p: p.relative_to(ROOT).as_posix())
    require(not any(p.is_symlink() for p in items), "symlink in packet")
    require(
        {p.relative_to(ROOT).as_posix() for p in items if p.is_dir()}
        == {"queries", "capture", "capture/answers"},
        "unexpected directory",
    )
    require(all(p.is_file() or p.is_dir() for p in items), "unexpected file type")
    manifest = "".join(
        f"{sha(p.read_bytes())}  {p.relative_to(ROOT).as_posix()}\n"
        for p in items
        if p.is_file() and p != ROOT / "SHA256SUMS"
    )
    require((ROOT / "SHA256SUMS").read_bytes() == manifest.encode(), "packet inventory")


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "duplicate JSON field")
    return result


def invalid(value):
    raise ValueError(f"invalid JSON number {value}")


def decode(data):
    return json.loads(
        data.decode("utf-8"), object_pairs_hook=unique, parse_constant=invalid
    )


def wire(obj):
    return (
        json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n"
    ).encode()


def result(data):
    require(0 < len(data) <= 65536, "answer size")
    root = decode(data)
    require(
        type(root) is dict
        and set(root) == {"head", "results"}
        and root["head"] == {"vars": VARS},
        "head",
    )
    payload = root["results"]
    require(type(payload) is dict and set(payload) == {"bindings"}, "results")
    rows = payload["bindings"]
    require(type(rows) is list and 0 < len(rows) <= 128, "rows")
    for row in rows:
        require(type(row) is dict and set(row) == set(VARS), "binding keys")
        for name, term in row.items():
            require(
                type(term) is dict and type(term.get("value")) is str,
                "RDF lexical string",
            )
            value = term["value"]
            if name == "country":
                require(
                    term == {"type": "uri", "value": value}
                    and re.fullmatch(
                        r"http://downlode\.org/rdf/iso-3166/countries#[A-Z]{2}", value
                    ),
                    "country IRI",
                )
            else:
                require(
                    term
                    == {
                        "type": "literal",
                        "value": value,
                        "datatype": "http://www.w3.org/2001/XMLSchema#integer",
                    }
                    and re.fullmatch(r"[0-9]+", value),
                    "integer term",
                )
    return rows


def grade(raw, reference):
    rows = result(raw)
    require(rows == reference, "ordered RDF term mismatch")
    return sha(wire(rows)), sha(b"".join(sorted(map(wire, rows))))


def capture_file(name):
    if name in ("source.sha256", "Supplier.java"):
        return (ROOT / name).read_bytes()
    if name.endswith(".srj"):
        return gzip.decompress((ROOT / "capture" / (name + ".gz")).read_bytes())
    return (ROOT / "capture" / name).read_bytes()


def ledger(queries, answers):
    rows = [
        "engine\t5.4.0\t21\t1\ttrue",
        f"projection\t{GRAPH}\t4477080\t[96800000, 880080, 2596000, 880000, 121000]",
    ]
    for case in CASES:
        raw = answers[case]
        rows.append(
            f"query\t{case}\t{sha(queries[case])}\tok\t{sha(raw)}\t{len(raw)}\t-"
        )
    return ("\n".join(rows) + "\nend\t0\n").encode()


def reference():
    for path, digest in pins("source.sha256", SOURCE).items():
        require(sha((ROOT / path).read_bytes()) == digest, path)
    committed = pins("capture.sha256", CAPTURE)
    files = {name: capture_file(name) for name in committed}
    for name, digest in committed.items():
        require(sha(files[name]) == digest, name)
    queries = {name: (ROOT / "queries" / (name + ".rq")).read_bytes() for name in CASES}
    raw = {name: files["answers/" + name + ".srj"] for name in CASES}
    require(files["exit.tsv"] == b"java\t0\nzstd\t0\n", "capture exit")
    require(files["ledger.tsv"] == ledger(queries, raw), "Jena ledger")
    return queries, {name: result(data) for name, data in raw.items()}


def rerun(directory, answers):
    require(
        {p.name for p in directory.iterdir()} == {case + ".srj" for case in CASES},
        "rerun files",
    )
    for name in CASES:
        grade((directory / (name + ".srj")).read_bytes(), answers[name])


def load(results):
    inputs = {name: {} for name in TOTALS}
    for key, digest in pins("inputs.sha256", INPUTS).items():
        study, path = key.split("/", 1)
        data = (results / key).read_bytes()
        require(sha(data) == digest, key)
        inputs[study][path] = data
    graph = decode(inputs[REQUEST]["source/graph.json"])
    require(
        graph["nt_sha256"] == GRAPH
        and graph["generator"] == GENERATOR
        and graph["nt_bytes"] == 13974446481
        and graph["scale"] == 11
        and graph["triples"] == 101277080,
        "graph receipt",
    )
    require(
        graph == decode(inputs[CROSS]["source/graph.json"]), "graph receipts disagree"
    )
    for files in inputs.values():
        base = decode(files["acquire/base.json"])
        require(
            base["manifest"] == graph["files"]["MANIFEST"]["sha"]
            and {k: r[2] for k, r in base["stamps"].items()}
            == {k: r["bytes"] for k, r in graph["files"].items()},
            "image",
        )
    return inputs


def sessions(study, files):
    turns = {}
    for name, data in files.items():
        if not name.startswith("evidence/sessions"):
            continue
        if name.endswith(".xz"):
            data = lzma.decompress(data)
        if name.endswith(".gz"):
            data = gzip.decompress(data)
        for line in data.splitlines():
            record = decode(line)
            proc = record["receipt"]
            slot = str(proc["slot"])
            if study == REQUEST:
                cache = ""
            else:
                require(
                    record["index"]["errors"] == []
                    and record["index"]["slot"] == proc["slot"],
                    "session index",
                )
                cache = proc["launch"]["argv"][2]
            require(
                len(proc["calls"])
                in {REQUEST: (6,), CROSS: (2, 3, 4), CAPACITY: (3,)}[study],
                "turn count",
            )
            for i, call in enumerate(proc["calls"]):
                key = (cache, slot, i)
                require(key not in turns, "duplicate session")
                turns[key] = (call, proc["exit"])
    return turns


def sent(study, row, text):
    if study == REQUEST:
        return sha(text)
    require(row["choice"] in ("F", "O"), "policy")
    digest = sha(row["choice"].encode() + b"\t" + text)
    require(
        digest == row["frame_sha256" if study == CROSS else "request_sha256"], "frame"
    )
    return digest


def check_turn(study, row, text, turn, n):
    call, code = turn
    mode = row.get("mode", "ids")
    require(row["worker"] == "verified" and row["response"] == "ok", "call status")
    require(
        call["case"] == row["case"]
        and call["body"] == row["body"]
        and call["sent"] == sent(study, row, text)
        and call.get("choice") == row.get("choice")
        and call.get("role") == row.get("role"),
        "session identity",
    )
    response = call["result"]
    require(
        code == (-15 if mode == "http" else 0)
        and response["status"] == "ok"
        and str(response[mode + "_ns"]) == row["ns"]
        and str(response["wall_ns"]) == row["wall_ns"],
        "worker receipt",
    )
    if mode != "http":
        require(
            response["id_rows" if mode == "ids" else "owned_rows"] == n,
            "reported row count",
        )


def evaluate(study, files, queries, answers):
    counts = Counter()
    turns = sessions(study, files)
    calls = csv.DictReader(io.StringIO(files["calls.tsv"].decode()), delimiter="\t")
    for row in calls:
        case = row["case"]
        text = queries[case]
        source = files[f"acquire/queries/{case}.rq"]
        require(
            b" ".join(line.strip() for line in source.splitlines()) == text,
            "query bytes",
        )
        key = (
            row.get("cache_mb", ""),
            row["slot"],
            int(row["pos"]) + 3 * int(row.get("turn", 0)),
        )
        require(key in turns, "missing or reused assignment")
        check_turn(study, row, text, turns.pop(key), len(answers[case]))
        digest = row["body"]
        path = f"answers/{case}" if study == CAPACITY else f"bodies/{digest}"
        raw = files["evidence/" + path + ".json"]
        require(sha(raw) == digest, "body commitment")
        require(
            grade(raw, answers[case]) == (row["ordered"], row["bag"]), "result digests"
        )
        counts[row.get("mode", "ids"), case, row["phase"]] += 1
    require(not turns, "unmatched receipt")
    phases = Counter()
    for (_, _, phase), n in counts.items():
        phases[phase] += n
    require(phases == dict(zip(PHASES, TOTALS[study])), "coverage")
    return counts


def summaries(inputs, queries, answers):
    rows = ["case\tposition\tcountry\tproducts\tmakers"]
    for case, bindings in answers.items():
        for i, binding in enumerate(bindings, 1):
            rows.append("\t".join([case, str(i)] + [binding[v]["value"] for v in VARS]))
    lines = ["study\tmode\tcase\tbefore\ttimed\tafter\tmatched\trows_compared"]
    total = Counter()
    comparisons = 0
    for study, files in inputs.items():
        counts = evaluate(study, files, queries, answers)
        for mode, case in sorted({(m, c) for m, c, _ in counts}):
            phases = [counts[mode, case, p] for p in PHASES]
            n = sum(phases)
            compared = n * len(answers[case])
            lines.append("\t".join(map(str, [study, mode, case, *phases, n, compared])))
            total[case] += n
            comparisons += compared
    require(
        total == dict(zip(CASES, (728, 1560, 532, 216))) and comparisons == 16368,
        "totals",
    )
    return {
        path: ("\n".join(data) + "\n").encode()
        for path, data in [("coverage.tsv", lines), ("answers.tsv", rows)]
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--results",
        type=Path,
        default=ROOT.parent,
        help="parent of the three packet directories",
    )
    parser.add_argument(
        "--answers",
        type=Path,
        help="optional additional directory of four uncompressed .srj files",
    )
    args = parser.parse_args()
    inventory()
    queries, answers = reference()
    for path, data in summaries(load(args.results), queries, answers).items():
        require((ROOT / path).read_bytes() == data, path)
    if args.answers:
        rerun(args.answers, answers)
        print("Additional SRJ bodies agree for all four queries")
    print(
        "Jena 5.4.0 matched 3036/3036 assignments, 16368 ordered rows, 49104 RDF terms"
    )


if __name__ == "__main__":
    main()
