"""Verify the product probe transcripts and re-run the de-identified score projection."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path

from . import product_exhaust, product_ledger, product_rdf, product_timeline, product_trial
from ..cardinality import java, volume_arq, volume_packet, volume_probe
from ..cardinality.capture import canonical
from audit_pack import parse, require, same, sha
from prepare import digest

OUT = java.RESULTS / "wd-product-probes"
ORIGINAL = "3637012a80b451af254efdb57ebb8f230d917b22"
PINS = {"pilot": ORIGINAL, "all": ORIGINAL, "before": "2176211f385d6502e418da059dff46ef29a305c8",
        "after": "a3403f6b4903e1339634ddc3fd6027254005ea1d"}


def verify(cases, result):
    """Matches carry digests, failures additionally carry full bodies."""
    evidence, differences = [], {}
    require(result["interrupted"] is None and result["source_accepted"] is True,
            "incomplete trial or wrong graph")
    classes, status = Counter(), Counter()
    for key, kind, query, expected in cases:
        if key in result["details"]:
            failure = result["details"][key]
            actual = volume_packet.typed(bytes.fromhex(failure["body_hex"]), False)
            require(failure["question"] == digest(query.encode()) and same(expected, failure["expected"])
                    and same(actual, failure["observed"]) and actual != expected
                    and failure["status"] == "different" and key != "graph", "failure drift")
            mark = "different"
            differences[key] = 1
        else:
            mark, actual = "match", expected
        classes[f"{kind}/{mark}"] += 1
        status[mark] += 1
        evidence.append([key, mark, actual])
    require(result["details"].keys() == differences.keys() and digest(canonical(evidence)) == result["answers_sha256"]
            and same(result["status"], status) and same(result["classes"], classes), "changed typed roster")
    return differences


def summary(role, receipt, *, suites=product_rdf.suites):
    revision, binaries = receipt["revision"], receipt["binaries"]
    require(revision == PINS[role] and digest((revision + "\n").encode()) == binaries["revision"]
            and same(receipt["policies"], product_trial.POLICIES) and same(receipt["limits"], volume_probe.LIMITS)
            and all(sha(binaries[k]) for k in volume_probe.MODES.values()), "native setup")
    require(receipt["jars"] == java.PIN and receipt["arq"] == "4.3.2"
            and receipt["memory_sha256"] == digest(volume_arq.MEMORY.read_bytes()), "reference setup")
    modes = {f"{p}_{s}" for p in product_trial.POLICIES for s in volume_probe.MODES} | {"arq", "arq_hdt"}
    totals, failed, traces = {}, {}, {}
    selected = []
    for name, _, cases, meta in suites():
        if role == "pilot" and name != "leaf-hit-0":
            continue
        selected.append(name)
        trial = receipt["graphs"][name]
        require(same(trial["metadata"], meta) and trial["arms"].keys() == modes, "input drift")
        for arm, result in trial["arms"].items():
            failed.setdefault(arm, Counter()).update(verify(cases, result))
            stats = totals.setdefault(arm, dict(graphs=0, accepted=0, status=Counter(), classes=Counter()))
            stats["graphs"] += 1
            stats["accepted"] += 1
            stats["status"].update(result["status"])
            stats["classes"].update(result["classes"])
            if arm.startswith("bound_"):
                report = result["trace"]
                require(report["status"] == "present" and report["activity"]["records"] ==
                        sum(report["reasons"].values()), "invalid trace")
                traces.setdefault(arm, Counter()).update(report["activity"])
    require(receipt["graphs"].keys() == set(selected) and same(receipt["totals"], totals), "total drift")
    return dict(failures=failed, totals=totals, traces=traces)


def replay(source=None):
    theory = parse((OUT / "exhaustive.json").read_bytes())
    require(same(product_exhaust.run(True), theory), "small oracle mismatch")
    scores = parse((OUT / "scores.json").read_bytes())
    legacy = parse((OUT / "first.json").read_bytes())
    require(same(legacy, {k: v for k, v in scores.items() if k != "conditional"}), "changed earlier score")
    timeline = parse((OUT / "timeline.json").read_bytes())
    for stage in timeline["stages"].values():
        all_debit = scores["diagnostic_ledger"]["all_debit"]
        require(stage["conditioned"]["failed_debit"] + stage["conditioned"]["successful_debit"] == all_debit,
                "lost a priced attempt")
        for kind in ("from_scratch", "with_prior"):
            totals = stage[kind]
            require(totals["paid"] + totals["spared"] == all_debit and not totals["failures_by_key"].get("unconfirmed"),
                    "unconfirmed label or charge")
    if source:
        require(same(timeline, product_timeline.panel(source)), "changed order or attempt debit")
        require(same(scores, product_ledger.panel(source)), "changed public score")
    runs = {k: parse(gzip.decompress((OUT / (k + ".json.gz")).read_bytes())) for k in PINS}
    require(same(runs["pilot"]["graphs"]["leaf-hit-0"], runs["all"]["graphs"]["leaf-hit-0"]),
            "discovery did not reproduce")
    return {k: summary(k, v) for k, v in runs.items()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path)
    args = parser.parse_args()
    print(json.dumps(replay(args.source), sort_keys=True, indent=2))
