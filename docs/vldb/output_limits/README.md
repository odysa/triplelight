# Which WDBench failures can a better execution plan fix?

Among 2,658 original SELECTs, independent evidence places **832 answers above 100,000 rows**.
Even with unlimited computation the original output limits permit at most **1,826** deliveries.
The original comparator rejects another 28 answers containing blank terms, giving a ceiling of
**1,798** comparable answers. These ceilings include every unresolved case. Each of the
[four archived runs](../rescore.md) still earns **1,211** matched typed bags on its original
2,658 attempts.

```mermaid
flowchart LR
    subgraph Before
        A[Archived job] --> B[First recorded status per question]
        B --> C[Complete typed results compared by digest]
    end
    subgraph After
        D[Same job and statuses] --> E[Wall time and status by execution or delivery limit]
        F[Independent mapped graph runs] --> G[Exact length, threshold or unknown]
        H[Two syntax readers] --> I[Required fields and JSON floor]
        G --> I
        I --> J[Delivery upper bound]
        J --> E
        J --> K[Apply the original blank term rule once]
        D --> L[Separate unchecked sizes from the embedded worker]
    end
```

The [archived probe overlay](archived.md) adds four independent path counts,
keeps same-snapshot arithmetic separate and verifies later recoveries for all seven
small ordinary memory failures.

## Sources and scope

All comparisons use the derived 55-replacement graph and the frozen full query schedule.
The [published cut](../../../bench/results/wd-output-limits/public.json) combines 1,219
ordinary [typed references](../rescore_full.py), the separate single-blank reference for
`c2rpqs/526` and 28 complete Jena lengths rejected by the comparison policy. The
[Jena iterator](../../../bench/vldb/wdbench/jena/HdtReference.java) only signals
`oversized_rows` if it can supply another answer after row 100,000.
This certifies at least 100,001 rows for each of 816 further cases. A Jena byte refusal alone
supplies no portable size guarantee. The public cut has 1,248 exact lengths, two of them
above the cap, 816 thresholds and 594 unknowns. This already excludes 818 deliveries.

The [extended cut](../../../bench/results/wd-output-limits/optional.json) replays the
[47 independent HDT counts](../../../bench/vldb/wdbench/factor_hdt.md).
The dictionary applies all replacements. No constant or returned search hit in this
47-query traversal encountered a changed object. Of the 47 answers, 29 confirm existing
lengths, four replace thresholds and 14 resolve previously unknown counts. All 18 updates
exceed 100,000. Counts certify cardinality only. There were no conflicts. A disagreement
on an exact count or contradiction with a threshold removes the case from the lower bounds
and retains it in the denominator. The report records all source totals and overlaps in
`agreement`, with an ordered digest of the underlying evidence.

| Family | Assigned | Exact sizes | Thresholds only | Unknown | Excluded deliveries |
|---|---:|---:|---:|---:|---:|
| Single BGP | 280 | 204 | 76 | 0 | 76 |
| Multiple BGPs | 681 | 178 | 300 | 203 | 300 |
| OPTIONAL | 498 | 130 | 173 | 195 | 191 |
| Paths | 660 | 413 | 187 | 60 | 187 |
| C2RPQs | 539 | 341 | 76 | 122 | 78 |
| Full | 2,658 | 1,266 | 812 | 580 | 832 |

Of the 832, 20 have an exact reference and 812 have a strict lower bound only.
Twelve exact answers also exceed 32 MiB even under a relaxed JSON encoding.
The [original comparator](../../../bench/vldb/wdbench/run.py) rejects any blank-node term.
Its 28 non-overlapping independent rejections come from the completed Jena bodies.
The normalized `/526` result already exceeds both delivery caps. The other 16 of each
job's 44 blank statuses have no independent blank witness in this cut.
Renaming blank terms in a separate diagnostic leaves this accounting unchanged.

## Recorded status and the required answer

Each fraction gives independently excluded deliveries among attempts with that recorded
failure type. Execution failures are query memory refusals or timeouts. Delivery limits
are row or body-byte rejections. The remaining 1,255 attempts per job are 1,211 matched
bags and 44 blank rejections.

| Historical job | Execution failures | Delivery limits | Execution wall s | Delivery wall s | Typed wall s | Blank wall s |
|---|---:|---:|---:|---:|---:|---:|
| Base IDs | 346/757 | 486/646 | 1,222.954 | 999.060 | 420.496 | 57.574 |
| Base HTTP | 345/756 | 487/647 | 1,016.559 | 1,300.180 | 353.252 | 40.791 |
| Meeting IDs | 345/756 | 487/647 | 1,073.754 | 916.261 | 316.416 | 44.129 |
| Meeting HTTP | 344/755 | 488/648 | 947.913 | 1,309.441 | 307.523 | 39.765 |

Wall columns sum end-to-end request clocks in each status group. A byte refusal may include
nearly all query work. These sums neither isolate serializer CPU nor estimate time a different
plan could save. The ID worker can report the complete length even on a rejected response.
HTTP can stop at a byte cap before checking rows. The [reducer](report.py) retains
per-status clocks and length evidence on each original job.

In both ID runs, 650 completed native lengths have no matching exact independent reference.
Of these, 474 agree with an independent threshold and 176 have no independent lower bound.
The latter include 159 native lengths above the row limit. They enter
`extra_native_exclusions` only. The independent ceiling does not rely on the ID operator
under study. An unmeasured size supplies no exact-length observation. Missing counter fields
denote zero events. `checked` counts observations and threshold costs use 100,001 as a floor.

## Controls for execution and delivery

Every job hit the memory limit on 344 independently oversized answers and seven answers
whose exact lengths pass both output floor tests. The remaining 400 memory refusals in
base IDs and 401 in each other job have unresolved lengths. Passing a floor test alone
does not ensure the full answer can fit. The [separate path experiment](../../../bench/vldb/crj/unary_factors.md)
provides two controls. The reducer revalidates all 38 rows of its schedule before reporting
these contrasts.

* `c2rpqs/464` hit the memory limit in all four jobs. With the same 1 GiB query cap and
  standard delivery limits, the later diagnostic at `407d531f` hit the memory limit in
  both unset mirrors. The point operator finished one and timed out once. The full unary
  path factor returned the independent **15,953-row typed bag** in both mirrors, peaking at
  **1,158,992 charged bytes** each. A charged peak excludes process memory outside that ledger.
* `c2rpqs/526` has **1,193,507 rows** and one blank cell. Both strategies exceeded the
  standard row cap in both mirrors. The four wide mirrors completed under 2,000,000 rows
  and 256 MiB with separate blank normalization. Neither wider delivery nor a correct
  length changes the original failure.

## Byte calculation and cap sensitivity

A [token walk](columns.py) and independent [ARQ traversal](Required.java) agree on every
projected and required name for the pinned SELECT * patterns. Only groups, triples, paths
and OPTIONAL occur. [SPARQL joins and left joins](https://www.w3.org/TR/sparql11-query/#sparqlAlgebra)
preserve bindings already supplied by a mandatory triple or path. A variable used solely
inside an OPTIONAL can be absent. Even a zero-length path match binds a variable endpoint.
Six queries project no names.

Let $N$ be the bag length and $V$ the distinct required names, omitting the question marks.
The [SPARQL 1.1 JSON format](https://www.w3.org/TR/sparql11-results-json/) requires a
head listing projected names, a bindings array and one object per solution.
Take the compact envelope with an empty bindings array and subtract its two brackets.
Add the following minimum array cost in uncompressed UTF-8 bytes.

* For $N=0$ add two bytes.
* For $N>0$ and empty $V$ add $1+3N$ bytes for empty objects and punctuation.
* Otherwise add $1+N(2+\sum_{v\in V}(29+|v|))$ bytes. The relaxation uses the shortest
  type name `uri`, empty value text, ASCII names and no optional-only fields.
  Commas and braces remain. This bound needs no assumption that an empty URI is legal.

A separate full-buffer model uses $N(24+8P)$ for $P$ projected columns, including
unbound slots, under the [64-bit executor accounting](../../../crates/triplelight-exec/src/lib.rs).
Seven answers exceed 1 GiB in that model. This test applies only to plans that retain a
complete buffer of these rows. A streaming plan can avoid retaining them.

| Row cap | Byte cap | Row only | Byte only | Both | Delivery ceiling |
|---:|---:|---:|---:|---:|---:|
| 100,000 | 1 MiB | 0 | 149 | 832 | 1,677 |
| 100,000 | 32 MiB | 820 | 0 | 12 | 1,826 |
| 1,000,000 | 32 MiB | 0 | 1 | 11 | 2,646 |
| Unlimited | 32 MiB | 0 | 12 | 0 | 2,646 |

For each limit pair subtract the union of both exclusions from 2,658. Larger caps
can make an old threshold inconclusive. The ceiling jump therefore predicts no increase
in actual completions. The JSON files retain all twelve combinations, including unlimited
bytes, with `null` denoting an absent cap.

## Replay

The unit test rechecks the public 818 row exclusions, original clocks, four job partitions
and the controls without private queries or RDF data. For all 832 row exclusions and the
four status partitions, the [public replay](bridge.py) uses only archived aggregates and the
[pinned WDBench checkout](https://github.com/MillenniumDB/WDBench/tree/6767ee2612ad0cde510c3e2791f4ad7acf7794ab).
It reconstructs the registered 47 questions, then checks that every member of the two
oversized tiers exceeded the cap. Four of those 18 were already excluded by Jena.
The replay transfers the common threshold alone. It needs no RDF store or private
answer sizes. For a fresh syntax crosscheck use Java 17 with the 32 verified ARQ/HDT jars under
`$TOOL/lib`. The [independent procedure](../../../bench/vldb/wdbench/factor_hdt.md)
explains how to regenerate the separate `$OPTIONAL` capture. The last command requires
that private capture and rechecks its public certificate before reading any lengths.
Keep source queries, terms and per-case private outputs outside Git.

```sh
P=bench/results/wd-output-limits
OUT=$(mktemp -d)
python3 -B -m unittest docs.vldb.output_limits.test_limits
python3 -B -m docs.vldb.output_limits.bridge "$CHECKOUT"
python3 -B -m docs.vldb.output_limits.columns "$CHECKOUT" "$TOOL" "$OUT/syntax.json"
cmp "$P/syntax.json" "$OUT/syntax.json"
python3 -B -m docs.vldb.output_limits.report "$CHECKOUT" "$OUT/public.json"
cmp "$P/public.json" "$OUT/public.json"
python3 -B -m docs.vldb.output_limits.report "$CHECKOUT" "$OUT/optional.json" --optional "$OPTIONAL"
cmp "$P/optional.json" "$OUT/optional.json"
```
