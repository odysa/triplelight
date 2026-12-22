# Which costs survive at 100 million RDF edges?

**E-anchors-fold cut index size by 48.76% against A.** It built 1.73×
as many rows per second on the slower start of each arm. Its warm operation
sum rose from 0.856 to 1.421 seconds and build RSS rose from 2.32 to
4.55 GiB. G-build-ranked produced the smallest image at 5.222 bytes per
edge and took over 98 seconds on one warm batch. None of D, E, F or G
finished the separate broad-scan proof within its budget.

These are frozen, opt-in ID-level experiments. They do not establish a
total-store target, an HTTP gain or a SPARQL speedup. No arm wins
simultaneously on space, construction, memory and queries.

## Scope and controls

The source contains 1,253,567,798 triples. Its actual four indexes occupy
23,365,420,672 bytes. Dictionary and manifest add 3,086,177,252 and 170
bytes, giving 26,451,598,094 bytes (21.101 B/triple) on the **full graph**.
We drew a systematic projection from the entire SPO stream at the same
opaque IDs. This retains the domain, changes degrees and can change
locality. Every arm receives the same 2,400,000,000-byte projected SPO
file. We charge *index* bytes to these 100,000,000 triples. No standalone
dictionary was built for this sample.

```mermaid
flowchart LR
    S[Read-only WDBench store] --> P[Systematic SPO sample]
    S --> C[Complete paired SPO and POS censuses]
    P --> Q[Independent request answers]
    P --> R[Independent six-order sort]
    P --> B[11 builders in opposite orders]
    B --> I[22 persisted images]
    I --> T[697 operations]
    I --> W[58 additional scans]
    Q --> T
    R --> W
    T --> D[Proof then cold and warm if complete]
    W --> D
    D --> F[Report timeouts and eligible frontiers]
    I --> G[Ranked image identity]
    G --> H[8 separate builder checks]
```

All starts ran on one GCP boot, Linux x86-64, four logical CPUs (Intel
Xeon at 2.80 GHz), one Rayon thread, 24 GiB process address-space cap.
The [registration](protocol.json) fixes settings, worker hashes and source
revisions. The trial at `a44025e88490064349b08208b640163865b54dde` predates
later optimizations. A is the four-index production adapter, B materializes
six, and C permits POS references to OSP. A and C have equal section sizes
here. We have no positive space result for sharing on this input.
See the [adapter](../../vldb/unified/production/README.md) and
[operation contract](../../../docs/vldb/unified.md).

## Construction

Both builds of every arm completed. Tables report the less favorable
observation **per column** over the two starts in opposite order.
Index bytes include payload, framing, navigation and declared replicas.
These categories reflect each serializer's accounting. Zero replicas
does not certify zero information redundancy. Wall covers loading the
ID file, construction and persistence. CPU is user plus system time.
RSS is the process high-water mark. Zero sampled temporary use means
no space observed by the scratch sampler. Brief allocations, output
images, page cache and the original store are outside this column.

| Arm | Index B/t | Nav B/t | Replicas B/t | Wall s | M rows/s | CPU s | RSS GiB | Temp GiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A | 20.759 | 0.562 | 14.005 | 120.53 | 0.830 | 104.24 | 2.32 | 5.76 |
| B | 31.877 | 0.844 | 24.842 | 186.09 | 0.537 | 165.49 | 2.35 | 6.79 |
| C | 20.759 | 0.562 | 14.005 | 121.36 | 0.824 | 106.01 | 2.34 | 5.76 |
| D-span | 5.918 | 1.029 | 0.000 | 117.92 | 0.848 | 109.27 | 5.91 | 0.00 |
| D-fixed | 5.918 | 1.029 | 0.000 | 117.34 | 0.852 | 108.59 | 5.91 | 0.00 |
| E | 11.693 | 3.359 | 0.000 | 60.12 | 1.663 | 49.11 | 4.65 | 0.00 |
| E-anchors-fold | 10.637 | 2.368 | 0.000 | 69.62 | 1.436 | 59.00 | 4.55 | 0.00 |
| F | 20.148 | 1.706 | 5.303 | 76.42 | 1.309 | 61.68 | 11.85 | 0.00 |
| F-runs-reverse | 19.182 | 5.660 | 0.209 | 96.23 | 1.039 | 82.21 | 10.91 | 0.00 |
| G-build-ranked | 5.222 | 1.102 | 0.000 | 217.22 | 0.460 | 208.83 | 4.94 | 0.00 |
| G-joint-span-bounded | 5.362 | 1.152 | 0.000 | 203.53 | 0.491 | 194.64 | 11.16 | 0.00 |

The independent construction ablation held the ranked image digest
fixed. Wall seconds in first / reversed order were 288.20 / 298.53
(subjects), 237.68 / 239.58 (refine), 236.88 / 237.28 (bands) and
228.31 / 226.57 (ranked). All eight reproduced the image. These runs
supply no extra query repetitions.

## Mixed operations

Seventeen draws with replacement (seed 21764) generated 697 calls.
The panel covers exact lookup, bound scans, prefix counts, seeks,
range enumeration, adjacency in both directions, predicate enumeration,
intersection, intersection count, join and aggregate. The
[report](report.json) breaks down each launch by operation, including
nearest-rank quantiles, work counters and process charges.

Each fresh process first opens an image. At timed launch, all its file
pages were absent (cold) or resident (warm). Each builder began with a
cold input. This controls file residency only. Reopen and earlier calls
can warm later calls. Proof cache state was uncontrolled. Sum and
percentiles use per-call clocks. Wall throughput divides 697 by the
entire process time, including reopen. For example, E-anchors-fold had
a lower cold wall cost than A despite its larger in-process sum.

| Arm and image cache | Sum s | p50 µs | p95 µs | p99 µs | Wall QPS |
| --- | ---: | ---: | ---: | ---: | ---: |
| A cold | 0.844 | 0.689 | 58.90 | 71224.8 | 66.98 |
| A warm | 0.856 | 0.666 | 55.78 | 72416.9 | 242.66 |
| B cold | 0.908 | 0.750 | 72.75 | 78677.4 | 44.02 |
| B warm | 0.799 | 0.795 | 66.10 | 72553.1 | 174.56 |
| C cold | 0.905 | 0.719 | 62.23 | 73533.6 | 66.38 |
| C warm | 0.867 | 0.688 | 58.17 | 71586.9 | 236.65 |
| D-span cold | 58.605 | 5.241 | 65.27 | 54754.4 | 11.36 |
| D-span warm | 58.742 | 5.105 | 68.45 | 54245.5 | 11.73 |
| D-fixed cold | 58.535 | 5.076 | 70.18 | 55269.7 | 11.37 |
| D-fixed warm | 58.384 | 5.087 | 62.58 | 52586.0 | 11.80 |
| E cold | 5.438 | 3.088 | 3624.17 | 359243.3 | 54.98 |
| E warm | 5.429 | 3.014 | 3716.64 | 363683.6 | 81.87 |
| E-anchors-fold cold | 1.453 | 3.449 | 4330.99 | 76317.3 | 85.74 |
| E-anchors-fold warm | 1.421 | 3.720 | 3807.78 | 76004.8 | 160.83 |
| F cold | 2.117 | 1.699 | 378.36 | 167469.0 | 16.54 |
| F warm | 2.145 | 1.682 | 341.01 | 171231.0 | 20.43 |
| F-runs-reverse cold † | 10.440 | 3.901 | 2049.68 | 691779.3 | 2.12 |
| F-runs-reverse warm † | 10.733 | 4.413 | 1960.06 | 706963.3 | 2.12 |
| G-build-ranked cold | 98.588 | 8.755 | 12356.09 | 9931899.7 | 5.80 |
| G-build-ranked warm | 98.169 | 10.327 | 11855.03 | 9823417.3 | 5.88 |
| G-joint-span-bounded cold | 115.949 | 9.014 | 15463.24 | 10599380.9 | 5.24 |
| G-joint-span-bounded warm | 116.313 | 9.032 | 15789.12 | 10605954.5 | 5.33 |

† Only the first start completed. A 360 s proof timeout on the second
F-runs-reverse start prevented 1,394 timed calls. It emitted 612
matching digests. Slot 612, a 2,975,397-row reverse query, was the first
missing answer. Overall, 21/22 proofs completed and 29,274/30,668
planned timed calls matched. No incomplete phase supplies a latency.

### A tail that p99 misses

Slots 430 and 478 are the same two-bound scan. Slots 540 and 612
request its reverse adjacency list. Each emits 2,975,397 IDs.
For D-fixed these four calls consumed 57.955/58.384 and 57.931/58.371
seconds warm. They fall above the empirical p99 rank. Each recorded
19,293,959,304 nominal bytes visited, over 32 image lengths. Repeated
touches count repeatedly. This is logical work, and the production
adapter lacks this meter. Physical reads cannot be inferred from it.

Deleting all four **post hoc** would leave just 0.429 and 0.440 s for
D-fixed versus 0.547 and 0.573 s for A. That comparison locates a
problem. It cannot replace the predeclared workload. Dropping exact
duplicate requests retains one instance of each spelling and leaves the
primary frontier unchanged.

## Separate broad scans

Each pass requires 791,225,867 emitted rows. There are 51 one-bound
scans, six complete ordered ranges and one unbound scan. The second
start reverses request order. The additional 180 s limit applies per
phase on each retained image. An independent sort supplies the answers.
Only 6/22 proofs finished. All 696 timed operations launched matched.
The other 1,856 timed operations never started.

| Arm | Successful proofs | Warm sums (s) | First missing answer in each incomplete start |
| --- | ---: | --- | --- |
| A | 2 | 35.739 / 35.369 | — |
| B | 2 | 24.834 / 25.608 | — |
| C | 2 | 35.977 / 36.296 | — |
| D-span | 0 | — | predicate (3,161,298 rows) / unbound |
| D-fixed | 0 | — | predicate (20,134,879 rows) / unbound |
| E | 0 | — | full-3 / full-3 |
| E-anchors-fold | 0 | — | full-1 / full-2 |
| F | 0 | — | full-2 / full-3 |
| F-runs-reverse | 0 | — | no header / no header |
| Both G images | 0 | — | predicate (10,744,218 rows) / unbound |

The 264 flushed answers in interrupted broad proofs matched the
reference. A missing answer identifies the first unverified slot.
Earlier work may have consumed the budget. An absent header gives no
per-operation evidence. A and C warned about derived-order scratch
placement. These diagnostics remain in the capture.

## Pareto analysis

Minimize six costs jointly. For each arm take the coordinate-wise
maximum of index bytes, build wall time, peak RSS, sampled scratch
peak, and cold and warm sums on the mixed packet. Require both starts.
Keep ties unless another arm is no worse on every coordinate and
strictly better on at least one.

* On all 697 calls, A, B, D-fixed, E, E-anchors-fold and both G
  variants survive. The same holds for 693 unique requests.
* Removing the four expensive calls also admits D-span. No other arm
  changes membership.
* Requiring both broad proofs while leaving the six costs unchanged
  admits only A, B and C for consideration. A and B survive.

With two launches, small gaps between nearby policies are descriptive.
The main frontier assigns no price to failed broad scans, query-process
RSS or dictionary construction. The last filter is essential when all
orders are required under these limits.

## Reproduction

From the repository root with Python 3.11 or later, run

```sh
cd bench/vldb/unified/trial
d=../../../results/unified-scale-01
python3 -B -W error -m unittest discover -p 'test_scale*.py'
python3 -B scale_public.py | cmp - "$d/report.json"
```

The replay validates the registered tools, manifest, cold and warm
page counts, scope, section totals, independent answers and timeout
accounting. Completed proof calls check SHA-256, count, fold and scalar.
Timed calls check counts, order-sensitive folds and scalars. This is
a transcript audit. Regenerating the reference or repeating the timing
also requires the original store and the registered Linux binaries.
Use [scale_linux.sh](../../vldb/unified/trial/scale_linux.sh) with the
frozen drivers, suite directory, store path and a fresh output path.
The projected graph and images are excluded. Their identities are
retained. Do not replace the frozen executables with the latest release
when reproducing this comparison.

The original run exited 1. The first export also failed because the
output name collided with the staged input `scale.tgz`. The retained
[export-only recovery](wd2-field-receipts) used a separate destination
for the scale receipts. No measurement was repeated or replaced.
The public gzip contains an inventory and 380 text files. The
[capture code](../../vldb/unified/trial/scale_capture.py) pins the raw
archive, inventory and normalized payload independently. It replaces
home paths in twelve warnings and the host name in two kernel reports.
Original hashes remain in the inventory. The journal and alternative
constructor experiments registered on the same VM are separate studies.
