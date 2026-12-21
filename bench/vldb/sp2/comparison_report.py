"""Keep the initial comparison failures separate from follow-up release checks."""
import argparse
from collections import Counter
import csv
import gzip
from hashlib import sha256
import io
import json
from pathlib import Path

from audit import audit_fixture, event, finish, policy, references, verdict
from comparison import OPS, assignments, manifest
from request_cost import replay as check_cost
from prepare import CASES, require
from trial import BINS, PINS
from windows import expected


FIXES = {"first": "5c838df5b9725d0ee24ce96ec23cebbe1f9074d1",
         "second": "2239b075b6d66bd417cfca537db66f069cb14eff"}
LABELS = (*PINS, *FIXES)


def read(folder):
    def events(name):
        return list(map(json.loads, (folder / (name + ".jsonl")).read_bytes().splitlines()))
    data = {kind: {key: events(kind + "-" + key) for key in ("ref", *LABELS)}
            for kind in ("cmp", "windows")}
    data["equality"] = {key: events("eq-" + key) for key in FIXES}
    data["correction"] = events("correction")
    return data


def responses(rows, label, windows, releases):
    stream = iter(rows)
    require(next(stream) == manifest(windows), "changed comparison fixture")
    meta = next(stream)
    require(meta["subjects"] == releases[label], "different release")
    subjects = [("arq", "ref"), ("ox", "ref")]
    if label != "ref":
        engine = "system" if label == "system" else "main"
        flags = policy() if engine == "system" else {"build": {}, "query": {}}
        require(meta["policy"] == flags, "comparison policy mismatch")
        subjects = [(engine, mode) for mode in BINS]
    for engine, mode in subjects:
        for source, case, query in assignments(windows):
            point = next(stream)
            key = ("engine", "mode", "source", "case", "request")
            require(tuple(point[k] for k in key) == (engine, mode, source, case, sha256(query.encode()).hexdigest()),
                    "changed comparison assignment")
            result = point["result"]
            if result["status"] == "ok":
                require(len(result["body_sha256"]) == 64, "incomplete response")
                if not windows:
                    require(len(result["vector"]) == len(OPS) and set(result["vector"]) <= set("YNE"),
                            "invalid boolean vector")
            else:
                require("vector" not in result and "answer" not in result, "failed response has a result")
            yield engine if label == "ref" else mode, source, case, result
    require(next(stream, None) is None, "extra assignment")


def matrices(data, releases):
    vectors = {}
    counts, calendar = {}, {}
    for label in ("ref", *LABELS):
        counters, mismatches = Counter(), []
        for mode, source, case, result in responses(data["windows"][label], label, True, releases):
            status = result["status"]
            if status == "ok":
                status = "match" if result["answer"] == expected(case) else "difference"
            if status != "match":
                mismatches.append([mode, source, case, status])
            counters[status] += 1
        calendar[label] = dict(status=dict(counters), exceptions=mismatches)
        for mode, source, case, result in responses(data["cmp"][label], label, False, releases):
            key = mode if label == "ref" else f"{label}-{mode}"
            vectors.setdefault((source, case), {})[key] = result.get("vector", "?" * len(OPS))
    output = io.StringIO()
    table = csv.writer(output, lineterminator="\n")
    columns = [f"{name}-{mode}" for name in LABELS for mode in BINS]
    table.writerow(["source", "case", "arq", "ox", *columns])
    for (source, case), row in vectors.items():
        table.writerow([source, case, row["arq"], row["ox"], *(row[k] for k in columns)])
    for col in columns:
        stats = Counter()
        for row in vectors.values():
            for i in range(len(OPS)):
                value, arq, ox = row[col][i], row["arq"][i], row["ox"][i]
                if "?" in (arq, ox, value):
                    stats["missing"] += 1
                elif arq != ox:
                    stats["reference_split"] += 1
                elif arq == value:
                    stats["agrees"] += 1
                else:
                    stats["differs"] += 1
        counts[col] = dict(stats)
    return dict(columns=list(OPS), matrix=counts, windows=calendar), output.getvalue()


def correction(rows, trial, release):
    expected_answers, _ = references(trial)
    stream = iter(rows)
    event(stream, "graph", graph=trial["trial"][0]["graph"])
    baseline = trial["trial"][1]
    event(stream, "correction", release=release, flags=baseline["flags"], limits=baseline["limits"])
    initial = event(stream, "build", engine="correction")
    require(initial["files"] == trial["trial"][2]["files"], "corrected build changed the baseline graph")
    event(stream, "verify", engine="correction")
    results = {}
    for mode in BINS:
        outcomes = Counter()
        for q in CASES:
            row = event(stream, "attempt", mode=mode, query=q, phase="check", engine="correction")
            outcomes[verdict(row, expected_answers[q])] += 1
        event(stream, "worker", mode=mode, engine="correction")
        results[mode] = dict(outcomes)
    finish(stream)
    return results


def summarize(root, archive):
    data = json.loads(gzip.decompress(archive))
    primary = json.loads(gzip.decompress((root / "observations.json.gz").read_bytes()))
    releases = dict(primary["10000"]["trial"][1]["releases"])
    releases["ref"] = primary["equality"]["ref"][0]["subjects"]
    equality = {}
    for label, pin in FIXES.items():
        rows = data["equality"][label]
        meta = rows[0]["subjects"]
        require(meta["revision"] == pin and set(meta["files"]) == {"revision", *BINS.values()}
                and meta["files"]["revision"] == sha256((pin + "\n").encode()).hexdigest(),
                "wrong follow-up release")
        releases[label] = meta
        equality[label] = audit_fixture(rows, "main", meta)
    summary, csv_text = matrices(data, releases)
    original = correction(data["correction"], primary["10000"], releases["second"])
    summary.update(equality=equality, followups=FIXES, correction=original, sha256=sha256(archive).hexdigest())
    return {"comparison.json": json.dumps(summary, indent=2, sort_keys=True) + "\n", "comparison.csv": csv_text}


def replay(root, source=None):
    check_cost(root)
    path = root / "comparison.json.gz"
    if source:
        raw = json.dumps(read(source), sort_keys=True, separators=(",", ":")).encode()
        archive = gzip.compress(raw, mtime=0)
    else:
        archive = path.read_bytes()
    files = summarize(root, archive)
    if source:
        require(not path.exists() and not any((root / p).exists() for p in files), "comparison receipts exist")
        path.write_bytes(archive)
        for name, text in files.items():
            (root / name).write_text(text)
    for name, text in files.items():
        require((root / name).read_text() == text, "stale " + name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--seal", type=Path)
    args = parser.parse_args()
    replay(args.root, args.seal)
