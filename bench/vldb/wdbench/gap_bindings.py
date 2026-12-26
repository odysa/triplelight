"""Admit the registered HDT projection supplement separately from earlier frozen exports."""

import argparse
from pathlib import Path

from . import gap_reference
from docs.vldb.anchors import packet, runner, terms, verification
from docs.vldb.cardinality import java, volume_checked, volume_io
from docs.vldb.cardinality.capture import canonical
from audit_pack import encoded, parse, require, same, sha, uint
from factor_diagnostic import encoded as registration_bytes
from owned_protocol import reference
from prepare import digest
import run

RESULT = "12a7f4e22d6cf80d208d9412fa3eb9ed68fcbb9d9dfac46071608ee83f7dc6cd"
CONTROLS = "e1eab572bacaa629e6cfeb3002ff617b6c182a7947f06e68065b4b03e3b2786f"
EXPORTS = {
    None: "e16fec0ba9b6738b75bcd5243c102f1429312052cb55191ec335baf317356664",
    run.ISOLATED_BNODES: "6535fc77bd9f7f44c279d49c9e89fd4fcab259afe4db2ff7e602d42e617b8f66",
}


def registered():
    raw = verification.PLAN.read_bytes()
    verification.check_plan(raw)
    plan = parse(raw)
    graph, jars = java.dependencies()
    sources = {
        str(p.relative_to(java.BENCH)): digest(p.read_bytes()) for p in [*java.source_files(), *runner.files()]
    }
    require(same(plan["graph"], graph) and digest(canonical(jars)) == plan["dependencies"], "HDT identity")
    require(same(plan["java"], sources) and same(plan["limits"], verification.LIMITS), "verifier drift")
    return plan


def capture(source, root):
    """Replay the checked private transcript, exposing only counts, hashes and work totals."""
    for name in ("plan", "tiny"):
        published = "bindings-plan.json" if name == "plan" else "bindings-fixture.json"
        require(
            (root / (name + ".json")).read_bytes() == (runner.OUTPUT / published).read_bytes(),
            "registration or fixture differs",
        )
    folder = root / "pass"
    stages = b"".join(
        canonical(dict(stage=stage, state=state)) for stage in ("files", "typed") for state in ("start", "ok")
    )
    require((folder / "stages.jsonl").read_bytes() == stages, "unfinished input verification or acquisition")
    report = verification.summarize(source, folder)
    raw = registration_bytes(report)
    require(
        digest(raw) == RESULT
        and raw == (root / "answers.json").read_bytes() == (root / "review.json").read_bytes(),
        "different typed capture",
    )
    jobs, controls, targets = packet.choose(source)
    require(list(verification.accepted(source, report)) == list(targets), "missing independent projection")
    _, entries = terms.decode((folder / "typed.out").read_bytes(), [sorted(j.variables) for j in jobs.values()])
    extra = registration_bytes(dict(keys=list(jobs), controls=entries[: len(controls)]))
    require(digest(extra) == CONTROLS, "different controls")
    return raw, extra


def verify(plan, report, panel):
    """Reconstruct all 19 projected receipts, including the 16 prior Jena controls."""
    info = plan["packet"]
    keys = panel["keys"]
    split = info["checked"]
    require(
        len(keys) == len(set(keys)) == split + info["targets"]
        and digest(registration_bytes(keys)) == info["membership"],
        "changed job order",
    )
    jena = reference("full")
    controls = {k: jena[k] for k in keys[:split]}
    sizes = volume_checked.counts(include_repeat=True, include_secondary=True)
    targets = {k: sizes[k] for k in keys[split:]}
    require(
        digest(registration_bytes(controls)) == info["controls"]
        and digest(registration_bytes(targets)) == info["lengths"],
        "control or target mismatch",
    )
    graph = parse((volume_io.EVIDENCE / "capture.json").read_bytes())["graph"]
    require(
        same(report["graph"], graph) and report["plan"] == verification.PIN and sha(report["raw"]),
        "graph or plan",
    )
    entries = panel["controls"] + report["targets"]
    require(len(panel["controls"]) == split, "missing controls")
    for entry in entries:
        require(
            entry.keys() == {"status", "rows", "distinct", "blanks", "blank_cells", "sha256", "work"}
            and entry["status"] == "typed"
            and same([entry["blanks"], entry["blank_cells"]], [0, 0])
            and sha(entry["sha256"])
            and uint(entry["distinct"], 1)
            and uint(entry["rows"], entry["distinct"])
            and entry["rows"] <= plan["limits"]["rows"],
            "incomplete, renamed or invalid answer",
        )
        metrics = volume_io.performance([str(entry["work"][key]) for key in volume_io.METRICS], "complete")
        require(same(metrics, entry["work"]), "invalid work counters")
    graded = verification.grade(keys, controls, targets, entries)
    require(
        not graded["conflicts"]
        and same(report, dict(plan=verification.PIN, graph=graph, raw=report["raw"], **graded)),
        "typed gate closed",
    )
    return {k: [entry["rows"], entry["sha256"]] for k, entry in zip(targets, report["targets"], strict=True)}


def additions():
    raw = (runner.OUTPUT / "bindings-answers.json").read_bytes()
    extra = (runner.OUTPUT / "bindings-controls.json").read_bytes()
    require(digest(raw) == RESULT and digest(extra) == CONTROLS, "changed binding evidence")
    return verify(registered(), parse(raw), parse(extra))


def export(source, output, isolated=False):
    document, receipt = gap_reference.build(source, isolated)
    jobs, controls, primary = packet.choose(source)
    require(packet.describe(jobs, controls, primary) == registered()["packet"], "different projection packet")
    bags = additions()
    require(list(primary) == list(bags) and bags.keys().isdisjoint(document["answers"]), "duplicate reference")
    document["format"] = "wdbench-combined-v2"
    document["provenance"].update(
        bindings_plan=verification.PIN, bindings_capture=RESULT, bindings_controls=CONTROLS
    )
    document["answers"].update(bags)
    document["source_by_case"].update(dict.fromkeys(bags, "mapped_hdt_projected"))
    raw = encoded(document)
    expected = EXPORTS[document.get("blank_node_check")]
    require(digest(raw) == expected, "changed augmented export")
    with output.open("xb") as stream:
        stream.write(raw)
    checked = run.reference(output, receipt)
    require(not receipt["cross_variant"] and same(checked, document["answers"]), "different runner comparison")
    return len(checked), receipt["reference_sha256"]


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--isolated-bnodes", action="store_true")
    cli.add_argument("--replay", type=Path, help="also replay the private acquisition directory")
    args = cli.parse_args()
    if args.replay:
        capture(args.source, args.replay)
    print(*export(args.source, args.output, args.isolated_bnodes))
