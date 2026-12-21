"""Audit the fixed score packet with both original and additional numerical evidence."""
import argparse
from collections import Counter
import json
from pathlib import Path

from . import acquire, calibration, capture, comparison, followup, java, report
from audit_pack import require, uint
from prepare import digest


def assess(folder, packet, *, include_diagnostic):
    """Preserve all original statuses and record the exact scope of each reading."""
    frozen = acquire.registration()
    counts = calibration.counts(folder, include_diagnostic=include_diagnostic)
    receipt, stages = comparison.collect(folder, frozen)
    if include_diagnostic:
        stages["diagnostic"] = followup.read(folder, folder)
    values = comparison.combine(stages)[0]
    require({k: v for k, (_, v) in values.items()} == counts, "wrong evidence mix")
    extras = {k: pair for k, pair in values.items() if uint(pair[1])}
    profile = packet["profiles"][packet["jobs"][capture.MAIN]["profile"]]
    base = dict(zip(capture.ORDER, profile, strict=True))
    families = {}
    for family in acquire.plan.FAMILIES:
        keys = [k for k in frozen["focus"] if k.startswith(family + "/")]
        families[family] = comparison.group(keys, values, base)
    return dict(format="wd-direct-ledger-v2", receipt=receipt, include_diagnostic=include_diagnostic,
                evidence_sha256=digest(capture.canonical(counts)), methods=Counter(src for src, _ in values.values()),
                wide_sizes={k: v for k, v in values.items() if k not in extras}, focus=families,
                all_direct=comparison.group(acquire.plan.DIRECT, values, base), ledger=report.score(packet, extras))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path, nargs="?", default=java.EVIDENCE)
    cli.add_argument("--packet", type=Path, default=capture.OUT / "observations.json.gz")
    cli.add_argument("--include-diagnostic", action="store_true")
    args = cli.parse_args()
    result = assess(args.folder, capture.load(args.packet), include_diagnostic=args.include_diagnostic)
    print(json.dumps(result, indent=2, sort_keys=True))
    raise SystemExit(int(bool(result["all_direct"]["disagreements"] or report.errors(result["ledger"]))))
