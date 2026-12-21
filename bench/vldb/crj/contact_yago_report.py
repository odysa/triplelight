"""Recheck every diagnostic, independent reference and warm timing before rendering."""

import argparse
import gzip
import json
from pathlib import Path

from contact_demo import checksum, require
from contact_report import table
import contact_yago as study
import contact_yago_external as external
import contact_yago_metrics as metrics
import contact_yago_timing as timing

DIGESTS = {
    "ledger": "1597eaef9330eee360ac638e95919ca9f1733d281e98dc8b560a41cc1517bd9b",
    "times": "cbf176cec6c86d84f15f8c0066dfa5058c9e975eaea50345199f173d9491ded9",
}


def receipt(root, tag):
    raw = (root / (tag + ".json.gz")).read_bytes()
    require(checksum(raw) == DIGESTS[tag], "unregistered receipt")
    return json.loads(gzip.decompress(raw))


def extra(rows):
    for ref in rows:
        if ref["group"] == "control":
            yield ref["name"], ref["distinct"], ref["answer"], ref["sha256"]


def report(root):
    diagnostic = receipt(root, "ledger")
    counts = study.verify(diagnostic)
    refs = diagnostic["meta"]["requests"]
    checks = external.verify(root, refs)
    measured = receipt(root, "times")
    clocks = timing.verify(measured, diagnostic)
    trials = list(metrics.trials(measured, metrics.panels(diagnostic)))
    print("# Weighted path counts on compact YAGO 4.5\n")
    print(f"Worker source `{diagnostic['meta']['source']}`. Graph SHA-256 `{study.GRAPH}`.")
    print(f"Diagnostic receipt `{DIGESTS['ledger']}`. Timing receipt `{DIGESTS['times']}`.\n")
    print(f"Diagnostic requests {sum(counts.values()):,} with {counts['ok']:,} typed agreements,")
    print(f"{counts.get('memory_limit', 0)} memory limits and {counts.get('timeout', 0)} timeouts.")
    print(f"The warm study recorded {clocks['ok']:,} agreements on {sum(clocks.values()):,} attempts")
    print("including warmups. The original 74 and the extra 18 labels remain separate.\n")
    print("## Diagnostics\n")
    print("Two requests per label in each row. Memory and timeout names can recur across plans.\n")
    table(
        "Mode Plan Sweep Attempts Typed Memory Timeout Memory-labels Timeout-labels".split(),
        metrics.outcomes(diagnostic),
    )
    print("\n## Additional controls\n")
    print("Distinct counts positive endpoint pairs or projected triangle targets.")
    print("Bag counts include witness multiplicities. Original targets remain in the archive.\n")
    table("Label Distinct Bag SHA-256".split(), extra(refs))
    print("\nIndependent engines checked these controls. The 60 second ARQ follow-up")
    print("uses exactly the labels that expired under the initial eight second deadline.\n")
    table("Journal Agreements Timeouts".split(), ((e, c["ok"], c["timeout"]) for e, c in checks.items()))
    print("\n## Successful factor dispatches\n")
    print("One first IDs call per label. Non-clock work is identical across both modes and repeats.")
    print("Cells counts all distinct endpoint products. Scanned comes from the factor receipt.")
    print("Events include list ends. Scheduler reports total nanoseconds. Checks counts")
    print("ordinal probes. Promotions and charged peak bytes are maxima over requests.")
    print("Unsupported counters contribute zero.\n")
    table(
        "Panel Sweep Plan Labels Cells Scanned Events Edges Scheduler Checks Alternations Promotions Peak-B".split(),
        metrics.work(diagnostic),
    )
    print("\n## The typed-targets recovery\n")
    print("Expanded includes the endpoint multiplicities before the path test.")
    print("Default execution reached the query memory limit on all four diagnostic calls.\n")
    table(
        "Sweep Plan Count Sources Targets Expanded Scanned Events Edges Peak-B".split(),
        metrics.detail(diagnostic),
    )
    print("\n## Warm timing\n")
    print("All 81 factorized labels, 72 original and nine extra. Request clocks in ms")
    print("exclude warmups. Common requires successful warmup and timed calls in every")
    print("plan on the corresponding interface and sweep. Rate is successes per timed")
    print("wall second, including time spent on failed attempts.\n")
    table("Panel Mode Sweep Plan Attempts Typed Common Rate p50 p95 p99".split(), metrics.latency(trials))
    print("\n## Within-block comparisons\n")
    print("For each label and block take the left median over the right median across")
    print("four timed requests per plan. Values above one favor the right. Block columns")
    print("are geometric means. Losses are slower right-hand label-blocks. Worst gives")
    print("the minimum ratio and its label/block. These are local sequential trials.\n")
    table(
        "Panel Mode Sweep Left Right Block0 Block1 Losses Total Worst Label/block".split(),
        metrics.contrasts(trials),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    report(parser.parse_args().root)
