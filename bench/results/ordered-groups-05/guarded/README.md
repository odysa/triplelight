# Weighted ordering and recovery after a failed order check

A reachability join may have thousands of witness pairs that all contribute the same complete sort
key. The engine can append that key once with a multiplicity. A second optimization keeps the join
results available when an attempt to emit the projected rows in order fails.

**Weighting removed 53.28% of tuple pushes on the six new queries. Query time changed by much less.**
Relative to the grouped packed implementation F, the registered estimates ranged from a 1.50%
reduction to a 0.39% increase. Guarded recovery cost far less than restarting the join on the full
cohort. Direct weighted packing was at least as competitive on each of the four primary estimates.

This is one controlled experiment on a synthetic graph of 73,976 triples. All 240 diagnostic and
14,400 timed responses matched their ordered answer commitments. There were zero recorded timeouts,
wrong answers or missing calls. The [full tables](TABLES.md) retain all contrasts and both packed
controls. A separate [W3C check](source/history/README.md) passed 352 of 353 cases in each tested
configuration. `cast/cast-decimal` failed throughout.

## What changed

| Arm | Behavior |
|---|---|
| F | Pack every witness product, coalesce adjacent equal keys, then sort the resulting runs |
| T | Use one weighted push for a uniform hit and keep all witness products for other hits |
| X | Test for direct ordered emission and restart ordinary evaluation on refusal |
| Z | Try direct ordered emission and use weighted packing of retained hits on a recoverable refusal |
| S | Run the same packed implementation as F in a separate process |

The three registered comparisons are T/F for weighting, Z/T for adding the direct order check and
recovery, and Z/X for replacing a strategy that can restart. X/F shows the cost of the old policy
relative to packing. S/F measures variation between the two identical packed configurations. T/S, Z/F
and Z/S check conclusions against both references.

## Primary results

Each entry is a geometric mean of 60 paired ratios of six-query block totals. Lower than one favors
the numerator. The repeat runs in the same process as the first pass. Neither pass establishes a cold
OS cache.

| API and pass | T/F | Z/T | Z/X | X/F | S/F | T/S | Z/F | Z/S |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Rust first | 0.995823 | 1.000048 | 0.060457 | 16.472407 | 0.999023 | 0.996797 | 0.995870 | 0.996844 |
| Rust repeat | 0.986546 | 1.017341 | 0.068455 | 14.661525 | 1.000356 | 0.986194 | 1.003654 | 1.003296 |
| HTTP first | 0.984951 | 1.002110 | 0.128626 | 7.673647 | 1.011438 | 0.973812 | 0.987029 | 0.975867 |
| HTTP repeat | 1.003873 | 1.029714 | 0.153161 | 6.749111 | 1.001176 | 1.002694 | 1.033703 | 1.032488 |

**The large Z/X result depends on the baseline.** Z beat X in all 60 primary block totals in each API
and pass. T/X ranged from 0.060454 to 0.148742. Adding the guard to T gave a Z/T estimate above one
in all four cells, from an effective tie on the first Rust pass to a 2.97% increase on repeated HTTP.
Repeated HTTP also had a p99 of 8.928 ms on Z, compared with 4.391 ms on T, 4.284 ms on F and 4.235
ms on S. Three of Z’s four largest observations in this cell came from block 55. All remain in the
estimates.

**The packed controls make small differences hard to interpret.** T beat both F and S in 31, 39, 28
and 22 of the 60 blocks in table order. It lost to both in 9, 5, 16 and 18. The remaining
observations lay between the two controls or tied. The geometric mean of the larger of S/F and F/S in
each block ranged from 1.017058 to 1.072160. This spread is descriptive. It provides no significance
threshold.

## Work, counterexamples and controls

* In diagnostics T needed 41,921 pushes for 89,721 logical rows per primary pass. For every case F, S
  and T produced identical packed run and distribution pass counts. F already coalesced adjacent
  equal keys. All logical occurrences still had to reach the caller.
* `singleok` has no redundant pushes to remove. Its T/F estimates were 1.013909–1.042728, slower in
  all four cells. T/S also exceeded one throughout. Z/T was 0.844439–0.947284. The direct route is
  worth testing separately on this shape.
* Stride reaches the 524,288-product ceiling. The capacity control `tightwide` is 32 products below
  it but has 129 inner occurrences. X declined that control even without an order crossing. On
  repeated HTTP, T/F was 1.000457 while T/S was 0.987260. Choosing one packed reference would change
  the sign.
* The two mixed crossing cases together gave Z/T of 1.065108–1.117007. In every diagnostic refusal Z
  reported T’s weighted counts. On direct admission it reported X’s emission counts. Traces were off
  during timing. These observations establish no per-call execution route, cache hit or causal cost
  breakdown.
* Median peak resident memory over whole Rust processes was 305.12 MiB for X, 19.54 MiB for Z and
  19.33 MiB for F. The HTTP medians were 327.92, 18.26 and 18.30 MiB. Each process handled both
  cohorts and passes, so the peaks cannot be attributed to one case.
* Background processes had high CPU usage at both timing boundaries. On the first Rust pass T/F was
  1.008719 when T launched before F and 0.983091 when T followed F. The
  [order splits](TABLES.md#order-sensitivity) retain both directions and show the range after
  omitting each reversal pair.

## Secondary results and limits

The six requests from the prior observed-order experiment were repeated on this store. Their
measurements are separate from the new cohort. All four overall T/F estimates were lower, ranging
from 0.929231 to 0.977427. T/S ranged from 0.919663 to 0.977020. This cohort required only 16,640
weighted pushes for 89,856 logical rows. Its stronger reductions do not establish how often the
favorable shapes occur.

An [exploratory calculation](TABLES.md#exploratory-fixed-choice-bounds) tries all 64 ways to assign T
or Z once per query on the recorded clocks. Even with hindsight and zero selection cost, the most
favorable primary repeat HTTP ratio was 0.997336 against F and 0.996165 against S. This bounds the
arithmetic exercise only. A new implementation, changed execution order or different workload could
change the clocks. These data support testing a cheaper dispatch decision on unseen shapes. They do
not justify enabling either experimental setting by default.

## Reproduce offline

Run from the result directory with Python 3.12 and the standard library. The
[source packet](source/README.md) checks the graph and answer commitments. The
[measurement notes](METHOD.md) specify scheduling, eligibility, proof boundaries and controls. The
timing replay reconstructs the original sample digests and twelve archived analysis tables.

```sh
python3.12 -IBS -Werror source/verify.py
python3.12 -IBS -Werror replay.py
python3.12 -IBS -Werror tests.py
python3.12 -IBS -Werror tables.py --check
```

To inspect all positions, individual regressions and the separate exploratory choices, export to
fresh directories.

```sh
RUN="$(mktemp -d)"
python3.12 -IBS -Werror replay.py --out "$RUN/results"
python3.12 -IBS -Werror headroom.py --out "$RUN/choices"
```

There were 13,467 slower individual comparisons and four exact ties among 28,800 matched pairs. There
were 10,335 slower block totals among 21,600 comparisons and no block ties. A successful call can
appear in several contrasts and overlapping subsets. The release preserves the exact query times and
assignments behind every loss.
