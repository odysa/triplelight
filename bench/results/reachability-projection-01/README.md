# Positive-length reachability replay

This package reconstructs five tables from every recorded call in a
single-threaded, in-process Rust experiment. Python 3.12 or later and the
standard library suffice. Run these commands here.

```sh
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror replay.py --self-test
```

Add `--output NEW_DIRECTORY` to save a fresh copy of each table. The replay
checks the uncompressed packet digest, regenerates every assignment, checks
accounting identities and compares all five tables byte for byte. Eight
corruption tests cover truncation, a changed duration, invalid eligibility,
an inconsistent oracle, a cost below its bound, broken transpose symmetry,
a wrong assignment and a zero duration.

## What the measurements show

The preselected candidates cleared the elapsed-time screen on J, M and N.
Ratios below one favor the candidate. Each row compares against full CRJ
(mode 4) on the same layout. All six process totals were lower in each row.

| Group | Mode | Layout | Total | p95 | p99 | Slower predicates |
| --- | ---: | --- | ---: | ---: | ---: | ---: |
| Primary | 11 | J | 0.495 | 0.649 | 0.839 | 2/384 |
| Primary | 11 | M | 0.550 | 0.741 | 1.092 | 9/384 |
| Primary | 11 | N | 0.499 | 0.561 | 0.786 | 5/384 |
| Continuation | 7 | J | 0.681 | 0.607 | 0.798 | 0/28 |
| Continuation | 7 | M | 0.981 | 0.842 | 1.901 | 4/28 |
| Continuation | 7 | N | 0.738 | 0.892 | 0.734 | 0/28 |

**The maximum continuation cost on M rose by 90%** under the paired
p99 comparison. Against the degree heuristic, mode 7 on that group and
layout lost all six totals and 15 of 28 predicates. On the primary group,
mode 11 lost all six totals to direct membership (mode 9) on M and N.
Sequential filtering (6) and leaps (7) each consumed 32,436 primary events.
Their elapsed totals on M were respectively 1.774 and 0.864 times full CRJ.
Event savings alone cannot establish elapsed-time gains.

## Denominators and interpretation

- The primary group covers 384 whole predicates in six strata of 64, with
  2,953,293 directed edges in total. The sample excludes predicates above
  65,536 edges. S and O use subject-first and object-first anchor orders.
  Each occurs on the original graph and its transpose with reversed demands.
  The 1,536 panels preserve all 30,720 slots, including repeats.
- A bridge vertex has both a non-loop predecessor and a non-loop successor.
  The continuation supplement uses both CS and CO anchor orders on both
  views of all 28 eligible predicates, giving 112 panels and 2,240 slots.
  These are additional workloads on a subset of the primary predicates.
  The other 356 predicates let modes 9–11 replace traversal with a terminal
  operator. The original bridge sidecar added 182,024 bytes including its
  header, directory and 21,983 rank pairs. Its construction was untimed.
- Each of six processes executed the same three passes over 1,648 panels,
  12 modes and three layouts. Each pass has 59,328 calls per process, one
  per cell. Pass zero contributes 355,968 warmups across processes. The two
  scored passes contribute 711,936 calls. All 1,067,904 durations are present.
  The unit of analysis is a predicate. Slots, transposes and repeated calls
  share data and must stay together.
- The measured interval includes instrumented solving, local translation
  and result production for one 20-slot panel. Image loading, input
  preparation, sidecar construction, oracle checks and logging are outside.
  Results describe warm in-process execution on a single machine. Ambient
  load and order effects remain possible. The study establishes no cold
  cache, endpoint, ingestion, large-scale, competitor or default-policy result.

## Reading the tables

`blocks.tsv` averages the two scored durations per panel and sums the four
equally weighted panels per predicate. Each row reports the group sum and
nearest-rank percentiles across predicates in nanoseconds. The supplement's
p99 is its maximum. `modes.tsv` reports the median of each statistic over
six processes. Fractional nanoseconds arise from averaging and medians.

`contrasts.tsv` contains every ordered comparison within each layout and
each M or N mode against the same J mode. Each ratio is the geometric mean
of six paired candidate/reference ratios, one per process. The minimum
and maximum refer to the six total ratios. Losses count strictly slower
process totals and predicates with strictly positive median paired time
difference. Penalty averages the sum of positive predicate differences
divided by the reference total in each process. The declared screen requires
a total ratio below one and p95 ratio at most 1.05 on every layout.
`screen.tsv` selects the six declared rows. All other contrasts are descriptive.

`counters.tsv` counts each panel once per mode. Work is the sum of logical
adjacency replies and row ends. Calls count traversal visits, reads count
underlying reader calls or membership probes, labels count reader callbacks
and degrees count metadata probes. Zero traversal work can still involve
reads. Peak is a per-panel scratch capacity bound in bytes for scheduler,
result and translation vectors. It omits stacks, allocator overhead,
instrumentation, prepared inputs and resident images. Opt is the recorded
minimum mixed prefix cost in the applicable domain for modes 4–7. The
work/opt quantiles use panel ratios. Dashes mark nonadditive fields.

## Physical layouts and mode numbers

J uses two frame-packed adjacency orders. M uses a single wavelet matrix.
N uses a single bit-sliced adjacency with an occupancy guide. All three
use compressed role dictionaries.

| Modes | Operation |
| --- | --- |
| 0, 1, 2 | Shared one-way forward, reverse or smaller start degree |
| 3 | Independent bidirectional searches per slot |
| 4, 5 | Shared CRJ and its deferred variant |
| 6, 7 | CRJ over bridges and request endpoints, with filtering or leaps |
| 8 | Forward scan over the same reduced domain with leaps |
| 9, 10, 11 | For empty bridges, direct membership, forward rows or lower aggregate degree rows. Otherwise run mode 7 |

## Packet format and verification boundary

`receipts.gz` expands to 5,537,672 bytes. The eight ASCII bytes `TLPROJ01`
precede 384 one-byte eligibility flags in case order. Each subsequent record
is seven little-endian unsigned 32-bit integers.

1. The first 19,776 records contain work, calls, peak, reads, labels,
   degrees and opt, ordered by case, available policy (S, O, CS, CO), view
   (original, transpose), then mode. An absent oracle is encoded as zero.
2. The next 177,984 records give one job ordinal and six durations in
   process order, grouped by pass and then by actual execution position.
   Ordinals encode case, policy, view, layout and mode in mixed radix
   (384, 4, 2, 3, 12), starting at zero. The schedule uses seeds 81901 and
   81902. The final pass reverses the first scored pass and swaps its first
   two positions. The replay also applies the original boundary checks.
   `observations(packet, flags)` yields the pass, decoded job and durations.

Before packing, each timed observation matched the corresponding untimed
answer mask and counters. The masks matched independent graph traversal
truth. Counters agreed across all layouts, passes and processes, allowing a
single stored copy. The public replay tests recorded bounds and identities.
It cannot reconstruct graph data or answers, rerun the Rust solver, compute
a fresh exact oracle or repeat the separate Jena ARQ qualification.
