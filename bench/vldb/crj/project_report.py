"""Render the independent coverage and projection check on the same-boot matrix."""

import argparse
from pathlib import Path

from project_ledger import RECEIPT, replay
from project_metrics import cold, contrasts, dense_prices, diagnostics, exception_cases, failures, warm


def table(header, rows):
    print("| " + " | ".join(header.split()) + " |")
    print("|" + "---|" * len(header.split()))
    for row in rows:
        print("| " + " | ".join(map(str, row)) + " |")


def storage(images):
    for (split, variant), d in images.items():
        yield (
            split,
            variant,
            d["store_bytes"],
            f"{d['bytes_per_triple']:.3f}",
            round(d["triples_per_s"]),
            d["peak_rss_bytes"],
            d["peak_temporary_bytes"],
            f"{d['verify']['wall_s']:.4f}",
        )


def report(path):
    summary, images, tableau = replay(path)
    record = summary["campaign"]
    outcomes = summary["outcomes"]
    print("# Paired cover and projected adjacency measurements\n")
    print(f"Archive SHA-256 `{RECEIPT}`. Boot digest `{record['boot_sha256']}`.")
    print(f"Baseline `{record['baseline']}` and candidate `{record['candidate']}`.\n")
    print(f"{len(tableau)} jobs, {sum(outcomes.values()):,} requests across HTTP and embedded IDs.")
    print(
        f"{outcomes['ok']:,} complete typed agreements, {outcomes.get('memory_limit', 0):,} memory limits,"
    )
    print(f"{outcomes.get('timeout', 0):,} timeouts. Totals include warmups.\n")
    print("## Store construction\n")
    print("One build per graph and variant. Store includes dictionary and metadata. Temporary")
    print("space is the sampled maximum on disk. Throughput excludes separate verification.\n")
    table("Suite Build Bytes B/triple Triples/s RSS-B Temp-B Verify-s", storage(images))
    print("\n## Failures and dispatch refusals\n")
    print("All nonempty categories, including warmups. A refused traversal can still return")
    print("a correct answer through fallback or consume memory before a request fails.\n")
    table("Suite Layout Mode Phase MiB Arm Total Memory Timeout Fallback", failures(tableau))
    print("\nIdentical exception lists are grouped below. Strata counts the observed")
    print("layout, mode and arm combinations. Some refusals also appear as failures.\n")
    table("Suite Phase MiB Strata Layouts Modes Arms Failed Refused", exception_cases(tableau))
    print("\n## Warm requests\n")
    print("Percentiles in ms use complete cases common to all arms on that suite, layout")
    print("and surface. Rate divides the number of successes by timed wall seconds")
    print("including failed attempts. HWM is the largest observed worker high-water RSS")
    print("in bytes, including warmups. Neither rate nor percentiles include launches.\n")
    table("Suite Layout Mode Arm Attempts Common Rate p50 p95 p99 HWM", warm(tableau))
    print("\n## Matched ratios\n")
    print("Each comparison uses cases complete for those two arms in both blocks. Divide")
    print("the left arm median by the right within case and block, across mirrored starts.")
    print("Block columns give geometric means. A value below one means the right arm was")
    print("slower. Losses are case-block regressions. Worst identifies the minimum ratio.")
    print("The held suite compares search policies. Frame rows ordinarily hold layout fixed.")
    print("A left arm beginning with control/ instead fixes the reader and varies layout.\n")
    table("Suite Layout Mode Left Right Cases Block0 Block1 Losses Worst Case/block", contrasts(tableau))
    print("\n## Cache pairs\n")
    print("Only confirmed zero-residency starts without worker restart count. Median ms")
    print("for process startup, first request and immediate repeat use positions valid for")
    print("every arm. Resident, restarted and incomplete record excluded positions by arm.\n")
    table("Layout Mode Arm Starts Resident Restarted Incomplete Common Startup First Warm", cold(tableau))
    print("\n## Dense separation\n")
    print("The exact meeting-prefix price on this held family is 2n+2. The ratio uses")
    print("events including end-of-list tokens. See [the proof](../../../docs/crj-native-cover.md).\n")
    table("Mode Arm n Events OPT Ratio", dense_prices(tableau))
    print("\n## Instrumented work\n")
    print("Successful eligible batches without fallback. Clock fields are total nanoseconds.")
    print("Reads are lane frame reads. Probes count enabled reader directions. Read")
    print("attempts can end with a Plain, Gap, Shared or Declined projection. Peak is")
    print("the maximum charged operator memory in bytes. See the archive for rejected work.\n")
    table(
        "Suite Layout Mode MiB Arm Batches Events Edges Scheduler Matching Seeks Advances Reads "
        "Probes Plain Gap Shared Declined Peak",
        diagnostics(tableau),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    report(parser.parse_args().archive)
