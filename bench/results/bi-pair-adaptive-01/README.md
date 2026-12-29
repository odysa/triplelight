# When should a repeated join get its own projection?

The adaptive rule asks whether the existing columns can compute this query. In the two generated BSBM BI graphs tested, that decision avoided an unnecessary projection at scale 1 and filled a missing access path at scale 11. **The smaller graph still regressed against ordinary execution in six of eight blocks. Keep the selector off by default.**

**Strict correctness failed.** All 768 timed Q3 answers matched the independent reference. Every scale-11 Q4 answer, including stock, reproduced the same historical error. The registered exception allows separate Q3 analysis. Scale-11 Q4, whole-run and peak-memory comparisons are withheld.

![Elapsed time of stock, ordinary and forced projection divided by adaptive time, for the first six Q3 calls in each block.](gate.svg)

## The decision

Q3 computes two counts of reviews per product in different date ranges, divides the counts and returns ten products in score order with an IRI tie-breaker. The [earlier study](../bi-pair-fold-01/) projected matching product and date values once per review. That projection consumed cache space even when ordinary columns already handled the query. This follow-up changes the admission rule, keeps the paired representation and uses ordinary ranking throughout. All measurements here come from a new crossover.

| Arm | Executable | `TL_PAIR_FOLD` | Question |
|---|---|---|---|
| S | Stock | absent | How does the original engine perform? |
| O | Changed | absent | How does the changed binary perform without selection? |
| J | Changed | `projection` | What happens if we always request an eligible projection? |
| A | Changed | `adaptive` | What happens if we request a pair only when the columns cannot fold? |

```mermaid
flowchart TB
  subgraph J["Forced projection"]
    J1[Touch ordinary columns] --> J2{Pair eligible?}
    J2 -->|Yes| J3[Probe pair cache]
    J2 -->|No| J4[Ordinary path]
    J3 -->|First use or decline| J4
    J3 -->|Ready or hit| J5[Pair fold]
  end
  subgraph A["Adaptive"]
    A1[Touch ordinary columns] --> A2{Columns can fold?}
    A2 -->|Yes| A3[Column fold without probing pair]
    A2 -->|No| A4{Pair eligible?}
    A4 -->|Yes| A5[Probe pair cache]
    A4 -->|No| A6[Ordinary fallback]
    A5 -->|First use or decline| A6
    A5 -->|Ready or hit| A7[Pair fold]
  end
```

Both arms touch ordinary columns first. The first Q3 uses dense evaluation and registers initial interest in a pair. The adaptive selector reuses the ordinary fold predicate. The value edge bound must fit a 32-bit count and the scan work must fit the existing limit. Work is the length of aligned columns or the saturating sum of both edge bounds. The limit is 32 times the estimated row count, with saturation. The test can accept a feasible but slow fold. All prior guards remain, including the minimum work threshold, no explicit query memory budget, a complete IRI group tie-breaker, the key domain and the projection's own work and storage checks.

## What the paired trials establish

The primary clock sums the **first six Q3 calls**, including first touch and construction but excluding startup. Each range below spans four separate estimates for Rust IDs and HTTP, both fresh and reopened. Each estimate is the geometric mean of **two** matched block ratios. A ratio above one favors A. The loss count covers the eight individual blocks at that scale across the four conditions.

| Generated graph | Control | Control time ÷ A time | A losses | Interpretation |
|---|---|---:|---:|---|
| Scale 1, 9,207,080 triples | J | 1.1635–1.3978 | 0/8 | Avoiding the pair helped |
| Scale 1 | O | 0.9229–0.9985 | 6/8 | Ordinary execution still had the edge |
| Scale 1 | S | 0.8879–1.0807 | 6/8 | Mixed relative to stock |
| Scale 11, 101,277,080 triples | O | 3.3338–3.6769 | 0/8 | A filled a missing access path |
| Scale 11 | J | 0.9832–1.0799 | 4/8 | Opposite block signs in each condition |
| Scale 11 | S | 3.2678–3.6710 | 0/8 | Lower elapsed time than stock |

[Absolute times, losses and sensitivity](RESULTS.md) · [936 comparisons including every block](effects.tsv) · [264 alternative windows and weightings](sensitivity.tsv)

* **First call versus reuse.** A lost three first calls against J at scale 1 and three against O at scale 11. For both comparisons the cumulative first two calls favored A in all eight blocks. Including readiness with six calls narrowed the respective ranges to 1.052–1.317 and 1.925–3.535. Replacing the geometric mean by the ratio of sums preserved the direction of all three first-six comparisons with A in every condition.
* **Small losses merit attention.** Fresh HTTP at scale 1 showed O/A of 0.9229 and S/A of 0.8879. The S/O comparison itself spans 0.9154–1.1243 across both graphs. Binary layout, host variation and unselected code can affect the comparison. Two blocks cannot establish equivalence, significance or the cost of the selector alone.
* **The graph sizes change more than capacity.** At scale 1 all 80,000 products qualify. At scale 11 only 293,333 of 880,000 qualify, with equal scores. Encoding feasibility, selectivity and ties vary together. Scale 1 is a generated BI graph distinct from the captured Explore workload. These observations do not identify a size threshold or predict a concurrent workload.

## Activation and correctness

| Adaptive diagnostics | Second ordinary column access | Pair after probation | Charged bytes just after request two |
|---|---|---|---:|
| Scale 1 | Key and date ready | 44 eligible column folds, zero further pair probes | 13,442,704 |
| Scale 11 | Key rejected for encoding, date ready | 4 ready, 40 hits | 109,155,468 |

Across the four traced A workers per graph, each first touch recorded probation. Every eligible warm scale-1 call recorded `pair_gate=columns`, avoiding J's additional 3,552,772 bytes. At scale 11 the rejected key stayed rejected and 70,402,696 bytes of ordinary values coexisted with 38,752,772 bytes of paired entries. Each paired call proved its own selector, IRI ordering and disabled prefix option. Score-only ties, Q1 and Q4 never probed a pair. Diagnostic charges cover these caches at a specific point. They exclude other process allocations. The timed workers were untraced, so route attribution comes from separate replicas.

| Stage | Processes | Calls | Exact | Historical scale-11 Q4 errors | Missing |
|---|---:|---:|---:|---:|---:|
| Diagnostic | 32 | 512 | 496 | 16 | 0 |
| Timed | 64 | 1,024 | 960 | 64 | 0 |
| Total | 96 | 1,536 | 1,456 | 80 | 0 |

The Q4 discrepancy includes different terms and survives ignoring row order. Its cause remains unresolved. No failed answer receives speed credit. [All calls](calls.tsv), [process clocks and RSS](workers.tsv), [activation counts](diagnostics.tsv) and [ordered, bag and wire commitments](answers.tsv) retain the affected records.

## Check the packet

Run from this directory with [the previous packet](../bi-pair-fold-01/) alongside it. The standard library suffices. A successful check verifies the recorded outcome, including the failed correctness gate.

```sh
python3.12 -IBS -Werror verify.py --tests
python3.14 -IBS -Werror verify.py --tests
```

See [method, provenance, replay boundaries and fresh acquisition](METHOD.md). The patch is a research artifact. Installing these files leaves production behavior unchanged.
