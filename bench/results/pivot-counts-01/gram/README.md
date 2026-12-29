# Exact counts for two-edge joins on Linux

Deferring products at pivots with many distinct directional features saved time on every cold build. **Every cold and reopened batch became slower.** E0 also produced the smallest file. These results concern a detached statistics experiment on one existing snapshot. They do not establish an ingestion rate, planner benefit or production default.

| Treatment | Build time vs E0 | Cold batch vs E0 | Reopened batch vs E0 | File |
|---|---|---|---|---|
| E0 computes all products during the build | Reference | Reference | Reference | 12.04 MiB |
| H16 defers off-diagonal products above width 16 | −18.72% | +179.98% | +306.93% | 125.54 MiB |
| T64 defers off-diagonal products above width 64 | −10.51% | +7.67% | +11.66% | 17.56 MiB |

Changes use geometric means of six paired elapsed-time ratios. The [results](RESULTS.md) give every block, costs, accuracy and an exploratory calculation for repeated use. H16's median reopened batch spent 2.432 s loading and 2.130 s answering. E0 spent 0.190 s loading and 0.0013 s answering. T64 used slightly less charged core than E0 despite writing a larger file. Every build came within 1% of its 12 GiB cgroup limit.

## What was counted

A fragment has two constant-predicate edges sharing one pivot variable with distinct free leaf variables. For directional feature i and pivot x, let dᵢ(x) count edges of that predicate and direction. The bag count is the Gram entry

```
G(i,j) = Σₓ dᵢ(x) dⱼ(x).
```

Leaf values may coincide. A repeated feature contributes a square. The builder performs a predicate census by PSO seeks and prefix counts, then combines full SPO and OSP streams. Each stream visits 1,253,567,798 triples. All 8,604 predicates were retained. Width is the number of nonzero directional features at a pivot, with an observed maximum of 716. Every arm stores the diagonal. For each pivot with width above a positive cutoff, the builder stores its nonzero degrees in feature columns and skips its strict products. A read adds the dot product of those columns to the precomputed entry. E0 disables deferral.

The frozen census found 769 fragment occurrences in 356 of 2,658 requests. The test panel deduplicated them into **308 distinct fragments, only 32 of which describe whole queries**. The independent reference checked bag counts, with no comparison of complete binding tables or evaluation of surrounding expressions. The batch is unweighted by workload frequency.

## Measurement protocol

Six fixed blocks used all treatment permutations once. All 18 fresh builds completed before the read services ran in reverse assignment order on the same boot. Each file had its own read service with two successive fresh processes. Cold means zero observed resident pages across two guarded snapshots and, on reads, the sidecar. Only one snapshot was passed to the executable. Before each reopen, the service observed 206,208 resident source pages and the entire sidecar in the OS cache. Reopening still pays for process setup, snapshot access, sidecar validation and reconstruction. There was no device-cache control or long-lived process trial.

Services used eight allowed logical CPUs, one Rayon worker, a 64 MiB cache target, 1,600 MiB of accounted Gram core, a 12 GiB cgroup with swap disabled and a 2 GiB file limit. Each launch required more than 3 GiB free and used a 900 s internal deadline with a 960 s service limit. The primary trace starts before cache setup and ends after the final flush. The outer observation adds process creation, teardown and polling. Setup outside the process window includes cold preparation and identity checks. The schedule balances position without random sampling. No uncertainty interval or per-request tail latency is inferred.

## Accuracy and evidence limits

Separate checks compared all 36 batch transcripts to a reference computed directly from the underlying HDT representation with the same mapping. The oracle used separate code and no synopsis. A private replay checked the captured reference, all ordered comparisons and the earlier moment intervals. A separate decoder recovered the 308 E0 counts directly from the stored triangle and diagonal. The moment and Gram builders share a degree scan. Agreement of their summaries cannot rule out a shared scan error.

The older six-flag moment screen settled 104 of 308 limit decisions and 13 of 32 whole cases. It gave two point intervals among those 32, both in the six cases that previously had threshold-only controls. The new count checks include those six cases. The earlier run had one build and screen in a different cache protocol. Its times are given for context only.

The builder received the snapshot, destination, cutoff and budget. Query inputs went to the later process. The acquisition does not prove that earlier files were inaccessible on the machine. All emitted measurements are aggregate or deidentified process observations. No graph, query, result row or source commitment is required for public verification.

## Reproduce the tables

Use Python 3.12 or 3.14 with the standard library in this directory.

```sh
python3.12 -IBS -Werror verify.py
python3.12 -IBS -Werror test_verify.py
```

The verifier checks the local [release manifest](SHA256SUMS), validates the [observations](aggregates.json) and regenerates the tables in memory. The [field guide](FIELDS.md) gives units and formulas. The public checks establish internal consistency. Repeating the measurements, inspecting individual counts or authenticating the underlying inputs requires private records.
