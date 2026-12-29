# When does a positive path fit?

For `?x (:p|:q)+ ?x`, TripleLight can test membership in a directed cycle without enumerating reachable pairs. The adaptive variant collects possible return vertices in a single scan. Smaller ranks and reserving the search stacks as needed can admit more answers under a fixed budget. **The number of candidates alone does not predict whether a search fits.** See the [argument and counterexample](PROOF.md).

## What completed

The [registered experiment](evidence/PLAN.md) assigned 8,760 synthetic calls across ten profiles and 408 fresh workers. All ran, including 6,336 measured calls and 2,424 diagnostics. Independent checks found **8,584 matching answers and 176 explicit memory refusals**. No wrong, timed out, blocked or unverified calls remained. A refusal supplies no answer. The [coverage ledger](coverage.tsv) counts these separately from a fast path declining to take the query.

The following table counts only low-budget challenges, with both APIs together. Each cell is the number of complete answers out of the assigned calls per arm. The 64 MiB controls for the first four rows all completed. The guard had no high-budget run.

| Profile | Budget | Assigned per arm | Stock S | Disabled U | Packed P | Compact C | Single B | Adaptive A |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| pressure32 | 1 MiB | 6 | 0 | 0 | 0 | 6 | 0 | 6 |
| pressure40 | 1 MiB | 6 | 0 | 0 | 0 | 0 | 0 | 6 |
| boundary2 | 2 MiB | 8 | 0 | 0 | 0 | 8 | 0 | 8 |
| boundary1 | 1 MiB | 8 | 0 | 0 | 0 | 0 | 0 | 4 |
| guard1 | 1 MiB | 8 | 0 | 0 | 0 | 0 | 0 | 2 |

At 1 MiB and 65,535 candidates, A answered both shallow and depth-256 cases. At depth 8,194 it declined during search. At 65,536 it stopped during collection, before allocating wide ranks. The [challenge traces](pressure.tsv) preserve this distinction. No pressure call enters a speed ratio.

## Exploratory timing

Each timed panel covered eleven selected queries in twelve matched blocks. The [native overview](overview.tsv) gives geometric means of paired block totals, with ratios above one favoring the denominator. On the expanded graph, disabled/adaptive was 8.38 and 10.44 on embedded Rust IDs, 2.65 and 2.95 over HTTP, first and repeat respectively. The incremental single/adaptive comparison was 1.04 and 1.03 on IDs but 0.996 and 0.984 on HTTP. On small HTTP repeats, four of eleven queries regressed against disabled, worst ratio 0.914 for `eight`.

These two graphs have just 835 and 6,547 triples. File cache state was uncontrolled. [Before](evidence/before-run01) and [after](evidence/after-run01) samples show substantial OS background work on this arm64 Mac. These observations establish neither cold-cache performance nor a general speedup. All new modes remain opt-in.

## Replay offline

From this directory with CPython 3.12 or 3.14 and its standard library, verify the manifest against a trusted copy first.

```sh
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror test_replay.py
python3.12 -IBS -Werror verify.py --full
```

[Replay notes](REPLAY.md) cover raw records, hashes, independent answer checks and reproduction. Inspect [all comparisons](contrasts.tsv), [regressions](regressions.tsv) and [latency, QPS and RSS](clocks.tsv) by pass, API and clock.
