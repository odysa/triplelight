#!/usr/bin/env python3
"""Verify and inspect one redacted CLI input-route comparison. No binary is run."""
import argparse
from contextlib import redirect_stdout
from hashlib import sha256
import importlib.util
import io
from itertools import permutations
from pathlib import Path
import re
import sys

HOME = Path(__file__).resolve().parent
KIT = "5ff2ddde18d3ad2c5c02652108f92d9ace26dd3342072d0b812fcb9a7bc233bb"
PLAN = "e0df1396144233927594a82593d6b4dcb400d91c17165ac790f27d553aefa4b2"
RECEIPT = "9f10169b8464c582c636be5ef29592afb3a619ab42e650dbf62d3a64638b8bf3"
CHECK = "17c3fc647bc3669baefb467d13f8770ec7097e4a5ce644b9bf7566dc295018fd"
EMPTY = sha256(b"").hexdigest()
EXPORTS = ("pre-srj", "pre-nt", "post-srj", "post-nt")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def seal(root):
    paths = sorted(f for f in root.rglob("*") if f.is_file() and f != root / "SHA256SUMS")
    encoded = "".join(sha256(f.read_bytes()).hexdigest() + "  " + f.relative_to(root).as_posix()
                      + "\n" for f in paths).encode()
    require(encoded == (root / "SHA256SUMS").read_bytes(), "file inventory or digest")
    return sha256(encoded).hexdigest()


def load():
    kit = HOME / "kit"
    require(seal(kit) == KIT, "changed probe kit")
    spec = importlib.util.spec_from_file_location("probe", kit / "probe.py")
    probe = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(probe)
    return probe


def canonical(rows):
    """Represent the whole bag. Repeated named rows enter the digest repeatedly."""
    named = []
    edges = []
    labels = set()
    for triple in rows:
        blanks = {term for term in triple if term.startswith("_:")}
        if blanks:
            edges.append(triple)
            labels.update(blanks)
        else:
            named.append(triple)
    require(len(labels) <= 6 and len(edges) <= 9, "unexpected anonymous subgraph")
    tokens = [f"_:v{i}" for i in range(len(labels))]

    def rename(order):
        table = dict(zip(order, tokens, strict=True))
        return sorted([[table.get(t, t) for t in edge] for edge in edges])

    return {
        "named_count": len(named), "named_sha256": p.digest(p.encode(sorted(named))),
        "blank_rows": min(rename(order) for order in permutations(sorted(labels))),
    }


def extract(root, design, inputs):
    """Read-only projection of the original sealed run, when privately available."""
    require((root / "plan.json").read_bytes() == p.encode(design), "original plan")
    inventory = p.inventory(root, design)
    require((root / "SHA256SUMS").read_bytes() == inventory and
            p.digest(inventory) == RECEIPT, "original receipt")
    result = p.process(root, design, inputs)
    require((root / "report.json").read_bytes() == p.encode(result), "original verdicts")
    graphs, records = {}, []
    for job, scored in zip(design["jobs"], result["jobs"], strict=True):
        ident = job["id"]
        require(scored["id"] == ident, "job order")
        for action in EXPORTS:
            raw = (root / "raw" / ident / (action + ".out")).read_bytes()
            mode = p.srj if action.endswith("-srj") else p.nt
            graph = canonical(mode(raw))
            tag = p.digest(p.encode(graph))
            graphs[tag] = graph
            records.append({"store": ident, "export": action, "graph": tag, "wire": p.digest(raw)})
    packet = {
        "format": "graph-route-projection-1", "graphs": graphs, "observations": records,
        "load_stderr": result["jobs"][0]["events"]["load"]["stderr"],
    }
    require(p.encode(replay(packet, design, inputs)) == p.encode(result), "redaction changed verdict")
    return packet


def restore(graph, reference):
    """Use the corresponding source for named triples only after validating its digest."""
    named = [r for r in reference if not any(t.startswith("_:") for t in r)]
    require(len(named) == graph["named_count"] and
            p.digest(p.encode(sorted(named))) == graph["named_sha256"], "named multiset")
    lines = "".join(" ".join(row) + " .\n" for row in graph["blank_rows"])
    rows = named + p.nt(lines.encode())
    require(p.encode(canonical(rows)) == p.encode(graph), "noncanonical graph")
    return rows


def command(files, prefix, argv, source, pipe, out, err):
    """Recover the historical successful process receipts. Graph status is separate."""
    for value in (out, err):
        require(re.fullmatch("[0-9a-f]{64}", value), "stream digest")
    info = {"status": "exit", "code": 0}
    meta = dict(info, argv=argv, graph_sha256=source, stdin_sha256=source if pipe else None)
    files[prefix + ".json"] = p.digest(p.encode(meta))
    files[prefix + ".out"] = out
    files[prefix + ".err"] = err
    return dict(info, stdout=out, stderr=err)


def replay(packet, design, inputs):
    require(set(packet) == {"format", "graphs", "observations", "load_stderr"} and
            packet["format"] == "graph-route-projection-1", "projection schema")
    graphs = packet["graphs"]
    records = packet["observations"]
    require(len(records) == len(design["jobs"]) * len(EXPORTS), "observation count")
    require({obs["graph"] for obs in records} == set(graphs), "observation dictionary")
    for key, obj in graphs.items():
        require(p.digest(p.encode(obj)) == key, "dictionary hash")
    files = {"plan.json": PLAN}
    version = command(files, "raw/version", design["version_argv"], None, False,
                      p.digest((design["version"] + "\n").encode()), EMPTY)
    position = exact = 0
    jobs = []
    for job in design["jobs"]:
        case, route, ident = job["case"], job["route"], job["id"]
        baseline = p.nt(inputs[case])
        target = canonical(baseline)
        checks, events = {}, {}
        for action in design["order"]:
            out = EMPTY
            if action in EXPORTS:
                record = records[position]
                position += 1
                require(set(record) == {"store", "export", "graph", "wire"} and
                        (record["store"], record["export"]) == (ident, action), "export order")
                out = record["wire"]
                observed = graphs[record["graph"]]
                result = p.match(baseline, restore(observed, baseline))
                require(result["pass"] == (observed == target), "canonical and bijection disagreement")
                checks[action] = result
                exact += int(result["pass"])
            argv = design["operations"][route][action]
            err = packet["load_stderr"] if action == "load" else EMPTY
            events[action] = command(files, f"raw/{ident}/{action}", argv, p.digest(inputs[case]),
                                     action == "load" and route == "stdin", out, err)
        jobs.append({"id": ident, "events": events, "checks": checks})
    report = {"version": version, "version_ok": True, "jobs": jobs, "checks": position,
              "exact": exact, "failed_steps": 0, "skipped_steps": 0, "pass": position == exact}
    files["report.json"] = p.digest(p.encode(report))
    inventory = "".join(f"{files[name]}  {name}\n" for name in sorted(files)).encode()
    require(p.digest(inventory) == RECEIPT, "historical manifest mismatch")
    verify_check(report, files)
    return report


def verify_check(report, files):
    logged = io.StringIO()
    with redirect_stdout(logged):
        print("receipt_sha256=" + RECEIPT)
        p.summarize(report)
    expected = {}
    for suffix, digest in (("log", p.digest(logged.getvalue().encode())), ("err", EMPTY),
                           ("rc", p.digest(b"0\n" if report["pass"] else b"3\n"))):
        for mode in ("replay", "run"):
            expected[mode + "." + suffix] = digest
    expected["first/report.json"] = files["report.json"]
    expected["first/plan.json"] = PLAN
    expected["first/SHA256SUMS"] = RECEIPT
    checked = "".join(f"{digest}  {name}\n" for name, digest in expected.items()).encode()
    require(p.digest(checked) == CHECK and checked == (HOME / "evidence/CHECK").read_bytes(),
            "original outer seal")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("verify", "report", "extract"),
                        help="check public packet, emit reconstructed JSON, or project sealed captures")
    parser.add_argument("--raw", type=Path, metavar="FIRST",
                        help="also verify the privately retained first/ directory, required for extract")
    args = parser.parse_args()
    if args.action == "extract" and args.raw is None:
        parser.error("extract requires --raw FIRST")
    if args.action != "extract":
        seal(HOME)
    global p
    p = load()
    inputs = p.graphs()
    design = p.plan(inputs, p.BINARY)
    require(p.digest(p.encode(design)) == PLAN, "registration digest")
    if args.action == "extract":
        sys.stdout.buffer.write(p.encode(extract(args.raw, design, inputs)))
        return
    data = (HOME / "evidence/observations.json").read_bytes()
    if args.raw is not None:
        require(p.encode(extract(args.raw, design, inputs)) == data, "raw projection")
    packet = p.decode(data)
    require(p.encode(packet) == data, "observation serialization")
    report = replay(packet, design, inputs)
    if args.action == "report":
        sys.stdout.buffer.write(p.encode(report))
    else:
        p.summarize(report)
        print("verified historical record", RECEIPT)


if __name__ == "__main__":
    try:
        main()
    except (KeyError, ValueError, TypeError, IndexError, OSError, RecursionError) as exc:
        print("invalid or incomplete packet", exc, file=sys.stderr)
        sys.exit(2)
