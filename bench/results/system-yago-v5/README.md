# YAGO HTTP diagnostic with positive joins and reachability

The same compact store and executable answered all 192 compact labels
under `auto`. Turning on that query policy recovered `typed-targets` and
accelerated 71 of 73 jointly completed path labels. There is a material
downside. On the expanded graph the follow-up experiment found slower
pooled warm medians for **97 of 106** positive ID operations. The data
support keeping this bundle experimental.

## Scope and replay

The two [YAGO projections](../../vldb/yago/README.md) contain
299,694 and 1,001,790 triples. They share a prefix and cannot represent
independent samples of YAGO. These results are a local diagnostic on a
shared ARM64 Darwin host. The ledger binds the boot fingerprint, binaries,
question order, flags and resource observations. No page eviction took
place. The opening request follows process startup and the operating
system can retain graph pages. The [protocol](../../vldb/yago_http/README.md)
includes source, attribution, pins, replay commands and separate Linux
transfer requirements.

* The [original ledger](ledger.json.gz) stores all 7,464 assignments and
  1,107 distinct HTTP entities, including complete error responses. The
  [summary](summary.json) gives every failure, warm median and query ratio.
* The [sensitivity ledger](sensitivity.json.gz) and
  [report](sensitivity.json) cover another 3,440 assignments. They are
  a separate, post-hoc experiment. No result replaces an earlier sample.
* [Compact](compact/) and [expanded](expanded/) contain the questions,
  manifests and independent reference journals. The [framing probe](framing/)
  records a rejected response on a separate synthetic graph.
* The source and adapted YAGO data, including projected answers, are
  from the YAGO team at Télécom Paris, under
  [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/).
  Cite [Suchanek et al., SIGIR 2024](https://doi.org/10.1145/3626772.3657876).

The 310 assignments include all 106 positive operations on each graph,
12 controls per graph, plus 74 reachability counts on compact.
The [packet reader](../../vldb/yago_http/positive_packets.py) rebuilds the
entire sorted ID stream from lexical RDF terms and checks all direct
answers before SPARQL. The SPARQL reference runs independently agree
on 611/620 answers against the direct targets. Each question has at
least one exact external confirmation. ARQ expired on compact
`typed-targets` and expanded `located`. Seven remaining discrepancies
are preserved below.

## Fresh builds

Native is `6970eab1` with defaults. Candidate is `b936ea84` with
adaptive encodings, shared POS with a 64-byte call debit, packed runs
and IRI compression. Both use a single loader and a 256 MiB advisory
budget. The candidate's three HTTP policies read the same files without
builder switches. A comparison across releases combines multiple changes.

| Graph | Build | B/triple | Triples/s | Peak memory MiB | Peak workspace MiB | Excess MiB |
|---|---|---:|---:|---:|---:|---:|
| Compact | Native | 30.934 | 436,920 | 42.6 | 26.2 | 17.4 |
| Compact | Candidate | 22.371 | 385,545 | 46.6 | 29.0 | 22.6 |
| Compact | Fuseki | 800.939 | 24,292 | 506.5 | 229.6 | 0.0 |
| Compact | QLever | 47.658 | 44,625 | 287.1 | 21.1 | 7.4 |
| Expanded | Native | 26.473 | 224,655 | 98.2 | 137.5 | 111.7 |
| Expanded | Candidate | 20.510 | 224,310 | 109.3 | 108.6 | 88.7 |
| Expanded | Fuseki | 397.544 | 38,270 | 621.4 | 380.6 | 0.0 |
| Expanded | QLever | 53.126 | 39,742 | 583.5 | 110.8 | 59.5 |

B/triple uses the sum of regular store file lengths. Ingestion includes
separate statistics creation where needed. Workspace is sampled allocated
space for the growing store and scratch every 50 ms. Excess is the
nonnegative difference between peak and final allocations. Zero indicates
no observed excess. Unlinked scratch, short peaks and container-internal
scratch can be missed. Local process memory is peak RSS, including the
larger of the two Fuseki build steps. QLever uses peak cgroup memory,
including cache, and local container networking. Different host and
memory controls limit cross-engine interpretation.

Store length fell 27.68% on compact and 22.52% on expanded. Build
throughput fell 11.76% and 0.15% respectively in this single pass.
There is no demonstrated simultaneous ingestion gain.

## HTTP completion and latency

Every arm opens a fresh process, measures `id-000`, checks graph count,
then runs the registered questions four times. A label needs four exact
typed responses to enter the latency cohort. Numeric agreement on the
graph count and predicate histogram is also required. The table uses
all three subsequent times per eligible label, with nearest-rank
quantiles. QPS is the reciprocal of mean sequential service time.
Validation and log writes are outside the service clock. The final QPS
column fixes the strict intersection of 60 compact or 59 expanded labels
across all arms. It contains no path-count comparisons on compact.

| Graph | Policy | Strict slots | Labels | Open ms | p50 ms | p95 ms | p99 ms | QPS | Common QPS | Server MiB |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Compact | Native | 766/770 | 191 | 2.70 | 1.722 | 405.541 | 1429.106 | 14.59 | 405.44 | 243.5 |
| Compact | Default | 766/770 | 191 | 8.61 | 1.309 | 384.194 | 1574.620 | 15.16 | 890.67 | 283.5 |
| Compact | Auto | 770/770 | 192 | 1.79 | 0.999 | 8.683 | 111.334 | 247.62 | 772.41 | 205.3 |
| Compact | Packed-product | 770/770 | 192 | 1.49 | 0.989 | 9.778 | 108.097 | 223.21 | 865.54 | 203.4 |
| Compact | Fuseki | 737/770 | 183 | 382.83 | 10.655 | 1558.360 | 4475.076 | 4.62 | 120.50 | 1657.3 |
| Compact | QLever | 249/770 | 62 | 12.16 | 16.704 | 58.430 | 67.422 | 44.05 | 44.91 | 133.3 |
| Expanded | Native | 474/474 | 118 | 2.47 | 0.767 | 4.784 | 23.671 | 63.51 | 704.87 | 109.2 |
| Expanded | Default | 474/474 | 118 | 10.37 | 0.700 | 15.905 | 106.141 | 58.00 | 392.10 | 109.5 |
| Expanded | Auto | 474/474 | 118 | 94.10 | 0.465 | 55.596 | 129.785 | 126.84 | 134.54 | 129.8 |
| Expanded | Packed-product | 474/474 | 118 | 39.98 | 0.393 | 41.490 | 119.110 | 149.49 | 151.79 | 130.5 |
| Expanded | Fuseki | 455/474 | 113 | 321.74 | 5.135 | 10.540 | 16.632 | 81.03 | 175.06 | 1435.4 |
| Expanded | QLever | 253/474 | 63 | 15.85 | 6.425 | 204.181 | 523.356 | 25.31 | 30.08 | 123.7 |

A service rate over unequal eligible sets can be dominated by one
expensive control. For example, expanded `located` took 1,657.3 ms
under default and 149.6 ms under auto by warm median. Fuseki had
three incomplete replies there. For full passes including validation
and logging, the three exact compact auto windows gave 177.7, 168.5
and 182.6 QPS. Expanded auto gave 93.1, 93.8 and 205.1 QPS. The
dispersion argues against a ranking from this local host.

## Which work got faster?

Each ratio is left warm median divided by right warm median over the
same label. Gains and losses count labels where the right arm was
faster and slower respectively. Total divides the two sums of medians.
This table conditions on exact completion on both sides.

| Graph | Comparison | Labels | Gains | Losses | Geometric mean | Total |
|---|---|---:|---:|---:|---:|---:|
| Compact | Native / auto | 191 | 153 | 38 | 2.599 | 17.695 |
| Compact | Default / auto | 191 | 129 | 62 | 2.269 | 19.210 |
| Compact | Default / auto, paths | 73 | 71 | 2 | 8.137 | 24.890 |
| Compact | Default / auto, positive | 106 | 53 | 53 | 0.996 | 0.983 |
| Compact | Packed-product / auto | 192 | 114 | 78 | 1.016 | 0.996 |
| Compact | Fuseki / auto | 183 | 183 | 0 | 13.705 | 74.499 |
| Compact | QLever / auto | 62 | 61 | 1 | 17.995 | 6.483 |
| Expanded | Native / auto | 118 | 90 | 28 | 1.363 | 5.725 |
| Expanded | Default / auto | 118 | 75 | 43 | 1.156 | 6.057 |
| Expanded | Default / auto, positive | 106 | 67 | 39 | 1.114 | 0.705 |
| Expanded | Packed-product / auto | 118 | 62 | 56 | 1.149 | 1.135 |
| Expanded | Fuseki / auto | 113 | 112 | 1 | 8.906 | 10.672 |
| Expanded | QLever / auto | 63 | 60 | 3 | 12.028 | 6.446 |

On the same compact store, `typed-forward` and `typed-reverse` were
the path losses. Default refused `typed-targets` on all four passes
at the 128 MiB query budget. Auto and packed-product completed it at
30.75 and 27.97 ms warm median. Their joint path speed ratio was
1.077 by geometric mean and 0.986 by total. Both bundles enable
several changes, including paired traversal, factor handling and packed
intersections. These data cannot assign the wins to any one change.

## Expanded tail sensitivity

The largest expanded positive loss was a one-row intersection,
`id-030`. Warm default times were 0.324, 0.242 and 1.139 ms. Auto
took 47.668, 55.596 and 0.278 ms. Its median accounts for 47.668
of 123.623 ms summed across positive labels. An exploratory omission
of this one label changes the ratio of totals from 0.705 to 1.144.
The primary estimate retains all labels.

A post-hoc run held the host boot, executable digest, six snapshot file
digests and HTTP protocol fixed. Eight fresh processes in default, auto,
auto, default, auto, default, default, auto order each served all 106
positive operations and the predicate histogram, with opening and graph
checks. No servers overlapped. All 3,440 answers were strict. The four
adjacent-pair geometric means were 1.009, 0.918, 0.852 and 0.678.
Pooling 12 warm observations per label per policy before taking medians
gave default/auto **0.844** geometrically and **0.838** by total. Only
nine labels improved. The ratio on `id-030` became 0.876.
Mean server CPU per process, including startup, histogram and shutdown,
rose from 150.53 to 157.27 ms. The outlying latency did not repeat at its
earlier magnitude. Broader regressions remained. Repeated labels on one
shared host cannot identify a cause or establish independent-trial error bars.

## Correctness and excluded cases

All 7,464 original slots are accounted for. There were 6,662 exact,
730 COUNT representation differences, 40 other typed differences,
17 ordinary HTTP timeouts, seven incomplete JSON results after server
timeouts and eight memory refusals. Neither retries nor partial
result credit are used.

* Both native and same-store default failed all four compact
  `typed-targets` attempts. All other TripleLight answers were exact.
* QLever returned `xsd:int` where `xsd:integer` was expected on 513
  compact and 217 expanded answers. Replacing only that datatype after
  checking numeric range and spelling restores exact bags. The graph
  and predicate guards pass numerically. This excludes all 74 compact
  path counts from strict pairwise QLever comparisons.
* Compact `id-014` and both `population` controls had source decimals
  `+14` and `+11584008`. Oxigraph returned the digits alone. Fuseki
  and QLever returned a trailing `.0` and dropped the plus sign.
  These spelling differences remain in the strict ledger.
* On expanded, lowercasing two language tags in `id-104` and 23 in
  `labels` restores the direct target for Fuseki. ARQ has the same
  typed digests. These case differences are reported separately
  from wrong cardinalities.
* On `literal-identity`, Fuseki and ARQ gave all five input occurrences
  as zero-length identities, including duplicates. The graph-restricted
  target and Oxigraph give three compact and four expanded rows.
  The ledger preserves the semantic disagreement.
* Fuseki timed out on compact `capital-points`, `located-count`,
  `typed-targets` and `zone-01` on all four passes and once on
  `class-01-grand`. Four compact and three expanded `located`
  responses were HTTP 200 with a framed body ending in a cancellation
  message and incomplete JSON. They are failures.

The local comparison cannot establish a billion-scale, concurrent,
device-cold or hardware-normalized advantage. The HTTP packet is a
bridge from the exact ID operation to end-to-end typed responses.
Its largest gains come from the path-heavy cohort. The positive-only
sensitivity result is a reason to investigate the query policy further.
