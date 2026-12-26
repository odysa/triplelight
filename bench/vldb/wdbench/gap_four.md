# W1 native clocks on a common verified set

The [paired replay](gap_compare.md) counts every outcome and compares
verified pairs per interface. A query can qualify for the IDs pair and
fail over HTTP. This audit fixes one set of query IDs for both interfaces.

```mermaid
flowchart LR
    subgraph Existing
        R[Locked four-slot roster] --> V[Replay and verify all four archives]
        V --> P[Paired timing report]
    end
    subgraph Common set
        P --> S[Intersect four verified sets]
        S --> I[IDs A to P]
        S --> H[HTTP A to P]
        P --> D[Full per-slot denominators]
    end
```

Run from the repository root on Python 3.10 or later. Pin the independent
roster digest. The optional `PAIRED` pin is the digest printed by
`gap_compare --timing` on the same archives.

```sh
set -- "$RUNS/A-ids.json.gz" "$RUNS/P-ids.json.gz" "$RUNS/P-http.json.gz" "$RUNS/A-http.json.gz" \
  --roster "$ROSTER" --roster-sha256 "$LOCK" --paired-sha256 "$PAIRED"
python3 -B -m bench.vldb.wdbench.gap_four "$@" --output "$FRESH"
python3 -B -m bench.vldb.wdbench.gap_four "$@" --check "$REPORT" --sha256 "$SHA"
python3 -B -m unittest bench.vldb.wdbench.test_gap_four
```

* The locked replay requires one boot, store, schedule, V3 reference and
  resource protocol. It checks requested controls, workers and per-slot
  commitments before timing. Exit 0 means a clean replay. A conflict or
  primary issue retains the report and returns 1. Invalid evidence or a
  stale report returns 2.
* Each slot partitions all 2,658 assignments into common verified,
  verified outside the common set, mismatch, complete without reference,
  unattempted, limits and other blocked attempts. Limits retain memory
  refusals and row and byte caps separately. Blocked attempts retain every
  other reason including deadlines and worker OOM. The 1,249 primary V3
  references are fixed. No supplementary grades enter this analysis.
* `pair_verified` records the full within-mode left (A) and right (P)
  match counts, gains, losses, changed IDs and signed net P minus A. Only
  cases verified with equal typed answers in **all four** slots enter the
  native clocks. `common_ids` follows frozen manifest order. Its digest
  uses `audit_pack.encoded`. Each mode's `p_minus_a_ns` follows that same
  order. Positive is slower, negative is faster. Each integer distribution
  reports n, sum and nearest-rank p50, p95 and p99. Signed percentiles are
  computed on paired differences. Empty samples have null percentiles.
  `right_over_1_5x` retains all common cases strictly over the threshold.
* Timing comparisons always use A to P, even though HTTP ran P first.
  HTTP includes response transfer. IDs end before serialization. The audit
  never pools those clocks. The common set is conditioned on success and
  cannot establish performance on excluded cases, causality, or run-to-run
  variance from a single sweep.
