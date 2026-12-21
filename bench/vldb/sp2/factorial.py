"""Complete the 2³ design and decompose exact file bytes around all controls off."""
import argparse
import gzip
from hashlib import sha256
import json
from pathlib import Path

from audit import event, finish, references, verdict
from focus import missing, schedule
from focus_report import replay as check_focus
from prepare import require


def effects(files):
    # For each nonempty set, subtract savings already assigned to its
    # strict subsets. Positive values mean fewer bytes, including for
    # interactions (additional savings beyond lower-order effects).
    require(set(files) == {"off", "A", "S", "T", "AS", "AT", "ST", "AST"}, "incomplete factorial")
    deltas = {}
    for key in ("A", "S", "T", "AS", "AT", "ST", "AST"):
        previous = [row for k, row in deltas.items() if set(k) < set(key)]
        deltas[key] = {name: size - files[key][name] - sum(row[name] for row in previous)
                       for name, size in files["off"].items()}
    return deltas


def summarize(root, data):
    original = json.loads(gzip.decompress((root / "observations.json.gz").read_bytes()))["1000000"]
    answers, _ = references(original)
    focus = list(map(json.loads, gzip.decompress((root / "focus.jsonl.gz").read_bytes()).splitlines()))
    names = {"code": "off", "adaptive": "A", "sharing": "AS", "terms": "AST"}
    builds = {names[x["stage"]]: x["files"] for x in focus if x["event"] == "build" and x["stage"] in names}
    checks = []
    rows = iter(data["factorial"])
    graph = event(rows, "graph", graph=focus[0]["graph"], boot=focus[0]["boot"])["graph"]
    require(next(rows) == focus[1], "factorial contract changed")
    for order, stage, name, flags, _ in missing():
        label = dict(engine=name, order=order, stage=stage)
        event(rows, "layout", flags=flags, **label)
        builds[stage] = event(rows, "build", **label)["files"]
        event(rows, "verify", **label)
        for phase, q in schedule()[:2]:
            row = event(rows, "attempt", phase=phase, query=q, mode="ids", switch="off", **label)
            checks.append([stage, q, verdict(row, answers[q])])
        event(rows, "worker", mode="ids", switch="off", **label)
        event(rows, "unchanged", **label)
    finish(rows)
    rows = iter(data["pos"])
    event(rows, "graph", graph=graph, boot=focus[0]["boot"])
    event(rows, "release", system=focus[1]["releases"]["system"])
    decoded = {}
    for cell in ("S", "AS"):
        event(rows, "build", cell=cell, engine="system", files=builds[cell])
        event(rows, "verify", cell=cell, engine="system")
        decoded[cell] = event(rows, "frames", cell=cell, triples=graph["triples"])
    finish(rows)
    require(decoded["S"]["sha256"] == decoded["AS"]["sha256"], "logical POS differs")
    sizes = {}
    for key, files in builds.items():
        sizes[key] = {n: f["bytes"] for n, f in files.items()}
        sizes[key]["total"] = sum(sizes[key].values())
    return dict(checks=checks, decoded=decoded, files=sizes, bytes_saved=effects(sizes))


def replay(root, source=None):
    check_focus(root)
    archive = root / "factorial.json.gz"
    output = root / "factorial.json"
    if source:
        data = {key: list(map(json.loads, (source / (key + ".jsonl")).read_bytes().splitlines()))
                for key in ("factorial", "pos")}
        receipt = gzip.compress(json.dumps(data, sort_keys=True, separators=(",", ":")).encode(), mtime=0)
    else:
        receipt = archive.read_bytes()
    result = summarize(root, json.loads(gzip.decompress(receipt)))
    result["sha256"] = sha256(receipt).hexdigest()
    text = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if source:
        require(not archive.exists() and not output.exists(), "preserve existing receipts")
        archive.write_bytes(receipt)
        output.write_text(text)
    require(text == output.read_text(), "stale factorial")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--seal", type=Path)
    args = parser.parse_args()
    replay(args.root, args.seal)
