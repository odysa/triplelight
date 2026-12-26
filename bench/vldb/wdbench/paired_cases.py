"""Export pinned ID panels offline. The worker only needs the selected JSON file."""

import argparse
import csv
import io
import json
from pathlib import Path
import sys

from prepare import cases, digest, manifest

FULL = "29e281fee6dd4002e6dfa561afade14c37754ac20996f8edaf96fceb633ef44e"
COVERAGE = "03a06529c1b3f7b8d9f151e7677cac9f411ed0d10d36ce2eecbc9ee9c32ed0fc"
INTENTS = "07ae1b603b42ba78a1780f94a2804c2ea806359ac80855b37b7878db4bb34d5d"
BINDINGS = {"c2rpqs/462", "c2rpqs/176", "paths/128"}
MEMORY = {"multiple_bgps/139"}
# Post-selected from the reproduced stock IDs full schedule, after observing its outcomes.
REFERENCE_LIMITS = {
    "multiple_bgps/171", "c2rpqs/273", "paths/201", "multiple_bgps/139", "c2rpqs/6", "c2rpqs/462",
    "c2rpqs/217", "paths/128", "c2rpqs/464", "c2rpqs/176", "c2rpqs/152",
}
SELECTION = dict(
    baseline="Full-Ai-c01", mode="ids", status="memory_limit", max_reference_rows=100_000,
    samples_sha256="448358cc12a7f6a7d0e1328d27a52a23ff35e730f19f18aac19d16d2fccb6813",
    coverage_sha256="7405aee453472f8aefc00c446d7424ec8e4f71de7ff7f257c5841ec46e7be865",
    reference_sha256="c234608778c83fe0476dc99a43a6a4b986178caef9758aec30cabe50b5ad1504",
)
PINS = {
    "reference-limits": "d692391c92a9a87882603d1e80183d82328079b08d2179dafa8ce156928f9fb7",
    "bindings": "75e2e2af1139e9b0d5c2f5fb1067aed26b549af04b94ad96c7479eb91622bdc7",
    "memory": "a79b9b13737bb44f07018df45eeb7c69f3772b834ecb98ee7ed61f422c5176a8",
    "anchors": "b16ec0fd5e06c62486405a496cd2111c96933d08cf734fecfe87bcb3ae89092a",
    "anchors-forced": "74ac43d2bbb354898aaf2ae232ebea29c5ea4a4b0ef98e0df90458541a44df61",
    "crj": "2c8085b0604c0a6ba47d00ceac0c0c2a0b8236d5c5c2bbaf8df82a2cce440811",
}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def encoded(data):
    return (json.dumps(data, indent=2) + "\n").encode()


def registration(name, hashes):
    basis = (dict(post_selection=SELECTION) if name == "reference-limits"
             else dict(coverage_sha256=COVERAGE, intents_sha256=INTENTS))
    return dict(format="wdbench-subset-cases-v1", panel=name, full_manifest_sha256=FULL, **basis,
                query_sha256=hashes)


def validate(name, hashes):
    require(name in PINS and digest(encoded(registration(name, hashes))) == PINS[name], "unregistered subset")


def source_cases(source):
    selected = cases(source, "full")
    require(digest(encoded(manifest(selected, "full"))) == FULL, "WDBench source manifest")
    return selected


def select(source, case_list):
    path = Path(__file__).with_name("paired_cases") / (case_list + ".json") if case_list in PINS else Path(case_list)
    raw = path.read_bytes()
    require(digest(raw) in PINS.values(), "unknown case-list SHA-256")
    data = json.loads(raw)
    expected = data["query_sha256"]
    selected = [case for case in source_cases(source) if case.key in expected]
    validate(data["panel"], {case.key: digest(case.query) for case in selected})
    return data["panel"], selected


def check_reference(meta):
    if meta["panel"] == "reference-limits" and "reference_sha256" in meta:
        require(meta.get("blank_node_check") == "isolated-v1" and meta.get("cross_variant") is False
                and meta.get("reference_variant") == "derived-55-v1"
                and meta["reference_sha256"] == SELECTION["reference_sha256"],
                "reference-limits requires the isolated V3 reference for answer checks")


def verify_limits(samples, coverage, reference):
    """Optional offline replay from the original, private, byte-pinned inputs."""
    for name, raw in (("samples", samples), ("coverage", coverage), ("reference", reference)):
        require(digest(raw) == SELECTION[name + "_sha256"], "different post-selection " + name)
    ref = json.loads(reference)
    rows = list(map(json.loads, samples.splitlines()))
    require([r["case"] for r in rows] == list(ref["query_sha256"])
            and all(r["mode"] == SELECTION["mode"] for r in rows)
            and json.loads(coverage)["all"]["selected"] == len(rows), "incomplete IDs baseline")
    expected = {}
    for row in rows:
        key = row["case"]
        answer = ref["answers"].get(key)
        if row["status"] == SELECTION["status"] and answer and answer[0] <= SELECTION["max_reference_rows"]:
            expected[key] = ref["query_sha256"][key]
    validate("reference-limits", expected)


def export(source, root):
    """Regeneration alone needs the full repository and the prior eligibility classifier."""
    coverage = (root / "bench/results/wd-output-limits/coverage.json").read_bytes()
    intent_data = (root / "docs/vldb/wd-funnel/intents.tsv").read_bytes()
    require(digest(coverage) == COVERAGE and digest(intent_data) == INTENTS, "changed audit inputs")
    sys.path[:0] = [str(root), str(root / "bench/vldb/wdbench")]
    from anchor_eligibility import projected, steps

    selected = source_cases(source)
    rows = list(csv.DictReader(io.StringIO(intent_data.decode()), delimiter="\t"))
    require([r["case"] for r in rows] == [c.key for c in selected], "different census order")
    anchors = {c.key for c in selected if c.category in ("paths", "c2rpqs", "single_bgps")
               and projected(list(steps(c)))}
    crj = {r["case"] for r in rows if "eligible/" in r["observer"]}
    audit = json.loads(coverage)["projected_reverse_star"]
    forced = set(audit["must_stop"])
    require(len(anchors) == audit["candidates"] == 182 and forced < anchors
            and len(crj) == len(forced) == 10, "unexpected panel sizes")
    # These named diagnostic targets came from the previous ten schedules.
    # The non-path BGP remains a separate control.
    refusals = {r["case"] for r in rows if list(r.values())[5:] == ["unsupported/memory_limit"] * 10}
    require(BINDINGS | MEMORY <= refusals, "unconfirmed memory refusal")
    for name, keys in (("anchors", anchors), ("anchors-forced", forced), ("crj", crj),
                       ("bindings", BINDINGS), ("memory", MEMORY), ("reference-limits", REFERENCE_LIMITS)):
        hashes = {c.key: digest(c.query) for c in selected if c.key in keys}
        yield name, encoded(registration(name, hashes))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("output", type=Path, help="new directory")
    cli.add_argument("--audit-root", type=Path, default=Path(__file__).resolve().parents[3])
    cli.add_argument("--verify-limits", nargs=2, type=Path, metavar=("BASELINE_DIR", "V3_REFERENCE"),
                     help="also reproduce selection from the original IDs samples and coverage")
    args = cli.parse_args()
    if args.verify_limits:
        baseline, reference = args.verify_limits
        verify_limits((baseline / "samples.jsonl").read_bytes(), (baseline / "coverage.json").read_bytes(),
                      reference.read_bytes())
    outputs = dict(export(args.source, args.audit_root.resolve()))
    require({name: digest(raw) for name, raw in outputs.items()} == PINS, "changed registration")
    args.output.mkdir()
    for name, raw in outputs.items():
        (args.output / (name + ".json")).write_bytes(raw)
