# What changes at 1,253,567,798 triples

**E cuts the index by 68.36% and finishes each admitted cold batch sooner.
Its 120 request clocks tell a different story.** E takes longer in 77 slots
in each comparison, including every two-key expansion. A single lower-bound
seek in a missing native order reverses the sign of both summed differences.
Warm A never passes the page check. There is no matched warm comparison.

This secondary analysis keeps the [registered](protocol.json) population
and reports each start. The directions, paired subsets, geometric means and
sensitivity calculations below are post hoc. All sizes use bytes and decimal
GB unless labeled otherwise. A is the production snapshot, E the adaptive
tile image, F the grammar image. See the [original protocol notes](README.md)
for commands and the exact in-process operators.

## Counting bytes before and after migration

| Layout | Index bytes | Index B/triple | With terms | With terms B/triple | Index saved | With terms saved |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A | 23,365,420,672 | 18.639 | 26,451,598,094 | 21.101 | — | — |
| E | 7,392,328,556 | 5.897 | 10,478,505,978 | 8.359 | 68.36% | 60.39% |
| F | 12,601,877,533 | 10.053 | 15,688,054,955 | 12.515 | 46.07% | 40.69% |

A stores SPO, POS, PSO and OSP. E and F include payload, navigation,
replicas and framing. The last two totals add the original 3,086,177,252
dictionary bytes and 170 manifest bytes as an accounting proxy. Only A
is a bootable store here. F has no six-order point or prefix comparison.
The evidence does not establish a production replacement for A.

The following elapsed times bill complete process groups, including ordered
native reads. RSS columns show the largest sampled process-group sum, the
largest individual high-water mark and the sum of individual high-water
marks. They answer different questions. The monitor sampled about every
20 ms, can miss brief spikes and can count shared pages more than once.
The two Linux accounting methods can differ slightly even when peaks
overlap. The last column is the worker's own high-water mark.

| Phase | Wall s | CPU s | Group GB | Largest GB | Sum GB | Worker GB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Reference filter | 281.36 | 299.82 | 2.294 | 2.291 | 2.320 | 0.029 |
| E migration | 555.37 | 566.61 | 2.514 | 2.291 | 2.514 | 0.222 |
| F migration | 1,708.09 | 1,777.48 | 12.634 | 12.605 | 17.187 | 12.605 |
| E SPO check | 1,601.48 | 1,411.17 | 2.501 | 2.291 | 2.501 | 0.210 |
| E POS check | 570.23 | 580.68 | 2.452 | 2.291 | 2.452 | 0.161 |
| F SPO check | 1,432.59 | 1,485.89 | 17.854 | 15.563 | 17.854 | 15.563 |

E migrates 2,257,166 logical rows/s from one SPO feed. F takes two
independently checked feeds (SPO and POS), giving 733,902 logical rows/s
or 1,467,803 input rows/s. Neither pays for parsing, sorting raw RDF or
building the dictionary. The migration pipes avoid materializing a
30,085,627,152-byte raw SPO file. No temporary allocation appeared in the
scratch samples. The retained images are separate and transient usage
between samples cannot be excluded.

Both SPO checks and E's additional POS check compare complete ordered
rows. For F the 642.10 s cycle-walk open is included in its SPO phase.
The 6 GiB sweep budget limits an internal workspace only. Measured RSS
covers substantially more. For E each direction visits 4,896,750 leaves,
decodes every row and charges the same 7,392,328,556 file bytes, including
279,192,564 directory bytes. The [local decoder counters][pipe] show why
file size alone is insufficient.

| E order | Local bytes charged | Rows sorted | Peak queued rows | Queue bytes | Peak heads |
| --- | ---: | ---: | ---: | ---: | ---: |
| SPO | 228,135,604,409 | 1,396,207,344 | 7,657,273 | 207,775,744 | 34,619 |
| POS | 127,342,944,082 | 532,314,064 | 3,534,134 | 150,077,440 | 41,506 |

POS needs more peak heads despite the smaller queue. These byte charges
are implementation work counters. Physical device traffic and latency
causation cannot be inferred from them. Each phase ran once in its fixed
position, with a different ordered producer and page history.

## Preserve the two admission failures

Each intended probe batch contains 120 requests. Page preparation and
`mincore` inspection precede process launch and are outside batch wall
time. Successful starts meet their declared condition across every required
file page. A checks all 6,457,914 pages in its six files. E checks 1,804,768
pages in one file. Nearest ranks are 60, 114 and 119. They omit the maximum
at rank 120. Rows below are in launch order.

| Start | Prep s | Wall s | Sum s | p50 μs | p95 ms | p99 s | Max s | RSS MB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 A cold | 1.58 | 14.913 | 6.279 | 6.694 | 4.237 | 1.277 | 4.440 | 3,788.2 |
| 0 E cold | 1.03 | 6.056 | 6.052 | 94.283 | 39.784 | 1.908 | 2.818 | 28.6 |
| 1 E warm | 29.09 | 3.948 | 3.944 | 90.208 | 7.142 | 1.908 | 1.914 | 28.6 |
| 1 A warm | 104.11 | refused | — | — | — | — | — | — |
| 2 A warm | 9.03 | refused | — | — | — | — | — | — |
| 2 E warm | 26.69 | 3.959 | 3.956 | 87.570 | 6.976 | 1.917 | 1.919 | 28.6 |
| 3 E cold | 0.50 | 5.801 | 5.798 | 91.116 | 41.106 | 1.897 | 2.760 | 28.6 |
| 3 A cold | 1.78 | 14.710 | 6.268 | 9.495 | 4.039 | 1.232 | 4.457 | 3,788.4 |

A's first warm attempt lacked 217,362 resident pages across five files.
The second lacked 32,192 dictionary pages. Both stopped before process
launch with `failed ValueError page cache unverified`. Six batches ran,
720 of 960 planned slots. The complete 14-phase campaign has status 1.
Host file residency at start says nothing about CPU caches, storage-device
caches or residency at a later request. Every batch uses the same order.

A pays 7.890 and 7.817 s to [open the snapshot][aopen] once, outside
its request clocks. E [opens a file][eopen] per request, starts each
clock after the operating system file open and includes archive opening
and navigation in that clock. The process wall includes both kinds of
opening. Residual wall after clock sums and A's reported open is 745
and 625 ms on A, under 4 ms on E. The A/E wall ratios of 2.463 and
2.536 bill this lifecycle. They do not estimate steady-state speed.
Likewise E's low per-process RSS excludes the separately priced term
store and any downstream SPARQL evaluation.

## What drives the cold comparison

Pair each request with the same order, zero-based anchor and operation.
The number of faster E slots is the same in both starts in every row
below. Times sum individual request clocks in milliseconds. Each order has
20 slots and each operation has 24. The order and operation rows overlap.

| Group | E faster | A start 0 | E start 0 | A start 3 | E start 3 |
| --- | ---: | ---: | ---: | ---: | ---: |
| SPO | 0 | 3.921 | 101.960 | 3.058 | 92.293 |
| SOP | 7 | 2.368 | 167.527 | 2.779 | 155.403 |
| PSO | 10 | 10.364 | 22.449 | 10.102 | 22.911 |
| POS | 11 | 1,291.972 | 3,812.369 | 1,245.651 | 3,590.108 |
| OSP | 5 | 3.878 | 9.068 | 3.228 | 9.139 |
| OPS | 10 | 4,966.081 | 1,938.773 | 5,003.091 | 1,927.757 |
| Hit | 12 | 10.851 | 18.940 | 9.964 | 17.675 |
| Miss | 17 | 1.951 | 0.110 | 1.956 | 0.109 |
| Pair | 0 | 1,664.873 | 6,002.634 | 1,625.297 | 5,750.111 |
| Unit | 3 | 133.520 | 1.992 | 147.215 | 2.008 |
| Seek | 11 | 4,467.389 | 28.471 | 4,483.476 | 27.708 |

E is faster on the same 42 requests in both starts, slower on the same
76 and changes sign on two. The geometric mean of the 120 paired A/E
ratios is 0.114 then 0.133. This weights short and long requests equally.
Ratios of sums favor E by 1.037 and 1.081. Restricting to A's four
stored orders gives ratios of sums of 0.332 and 0.340. On the two
orders A derives they are 2.359 and 2.403.

The key distinction is how many IDs are fixed. On a missing order,
[A remaps two- and three-key prefixes][route] by swapping the first
two dimensions. [Lower-bound scans][lower] on missing orders use the
[prefix scan fallback][core]. A seek with only the object fixed in
OPS can require regrouping its OSP neighborhood to emit one successor.
This explains a possible source of work. The clocks cannot assign
specific time to regrouping, spill, page faults or copying.

* **One-slot sensitivity.** Removing `OPS/3/seek` from 120 observed
  clocks is the only single deletion reversing either sum. A spends
  4.440 and 4.457 s on that request, E 74.392 and 76.159 μs. For the
  other 119 slots A/E drops to 0.304 and 0.312. Giving just that one
  observation weight `w` and the others weight one, the summed times
  cross at `w = 0.9490` and `0.8945`. Each crossing is the negated
  A−E sum of the other requests divided by A−E on the removed slot.
  This reweights recorded times without predicting a new cache trajectory.
* **One-anchor sensitivity.** The POS and OPS pair calls on anchor 3
  each return 37,280,216 subjects for the same predicate and object.
  Together they account for 99.71% of the 74,780,488 occurrences folded
  per batch. Omitting all 30 slots of that anchor gives A/E ratios of
  sums 0.034 and 0.038. Omitting any other anchor leaves both ratios above
  one. The [ledger](analysis.json) also retains leave-one-order and
  leave-one-operation results.
* **Work and ranking.** The 13 E work counters agree slot by slot over
  all four completed E batches. Each charges 208,642,208 file bytes and
  311,444 seeks. Pair expansions alone charge 201,217,496 bytes and
  308,554 seeks. A's p99 is the POS pair and E's p99 is the OPS pair on
  anchor 3. The maximum slot changes from A's OPS seek to E's POS pair.
  A smaller maximum, larger p99 and more losing requests can coexist.

Four anchor draws, repeated equivalent outputs and two cold starts
provide neither 120 independent data draws nor an estimate of between-host
variation. We report descriptive contrasts only. No missing clocks are
imputed. The negative keys flip one fixed object bit. These primitives
do not characterize arbitrary misses, repeated SPARQL workloads or
performance on a second graph.

## Replay

```mermaid
flowchart LR
  subgraph registered["Registered run"]
    R[14 launch receipts] --> P[Primary report]
  end
  subgraph audit["Independent replay"]
    C[Archive and inventory] --> V[Check phases and answers]
    V --> S[Pair cold clocks]
    V --> F[Retain admission failures]
    S --> D[Deletion sensitivity]
  end
  P --> V
```

From the repository root with Python 3.11 or later, run the following.

```sh
python3 -B -m unittest bench.vldb.unified.flow_audit.test_analysis
python3 -B -m bench.vldb.unified.flow_audit | cmp - bench/results/unified-flow-01/analysis.json
```

The [secondary reader](../../vldb/unified/flow_audit/capture.py) accepts
the four frozen input digests, checks every archive member in memory,
and requires the two large image entries to remain explicitly omitted.
It never imports the original phase runner. It checks admission, stream
digests, output accounting, limits, computed metrics and clock coverage.
For [probe results](../../vldb/unified/flow_audit/answers.py) it recomputes
singleton folds from the four encoded anchors, checks pair and seek
symmetries, then compares every measured result with the independently
filtered SPO reference. Matching a row count and ordered 64-bit fold
can miss a collision. Full-stream row equality is a separate worker
check. The portable audit verifies the receipts without regenerating
the private relation, re-reading its large images or re-running workers.

[aopen]: https://github.com/odysa/triplelight/blob/a2577cd77c8f468a55d6651c8edcc500993947de/bench/vldb/unified/production/src/bin/native-probes.rs#L206-L225
[eopen]: https://github.com/odysa/triplelight/blob/9e5818156c2b768364fa2c262abe0f03fe1172fc/bench/vldb/unified/adaptive/diagnostics/prefix.rs#L51-L72
[pipe]: https://github.com/odysa/triplelight/blob/9e5818156c2b768364fa2c262abe0f03fe1172fc/bench/vldb/unified/adaptive/diagnostics/pipe.rs#L89-L126
[route]: https://github.com/odysa/triplelight/blob/a2577cd77c8f468a55d6651c8edcc500993947de/crates/triplelight-storage/src/derived_order.rs#L130-L166
[lower]: https://github.com/odysa/triplelight/blob/a2577cd77c8f468a55d6651c8edcc500993947de/crates/triplelight-storage/src/disk_snapshot/mod.rs#L829-L838
[core]: https://github.com/odysa/triplelight/blob/a2577cd77c8f468a55d6651c8edcc500993947de/crates/triplelight-core/src/storage.rs
