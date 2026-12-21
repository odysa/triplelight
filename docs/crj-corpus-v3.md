# Third WDBench subgroup experiment

[WD2 results](crj-corpus-v3-results.md) ·
[Independent offline cuts](crj-corpus-price-offline.md) ·
[Transfer and fit](crj-corpus-price-risk.md)

The [frozen plan](../bench/results/crj-corpus/v3/plan.json) defines
16 jobs on two machines and 346 scheduled worker sessions. There are 468 diagnostic
and 1,712 timed query slots. Restarts are additional launches.
The plan records inputs, worker fingerprints and configuration hashes.
The numbers in this section are **planned attempts**. Only a complete
receipt provides observations. No synthetic test slot is published.

The first ten jobs are assigned to WD2, with 660 slots in 162 sessions.
The last six timing jobs are assigned to WD1, with 1,520 slots in 184
sessions. Each machine has an independent boot, preparation and job
ledger. All comparisons below use one machine and one protocol. A delay
or omission in the second ledger cannot add attempts to the first.

```mermaid
flowchart LR
    subgraph Before
      A[Full dispatch census] --> V[Earlier subgroup trial]
      I[Independent typed bags] --> V
    end
    subgraph After
      A --> C[Ten core and five additional queries]
      I --> C
      C --> J[WD2 diagnostics and bridge and label timings]
      C --> W[WD1 late pricing and extra timings]
      B[Pinned binaries, controls and budgets] --> J
      J --> P[Transfer and receipt checks]
      W --> S[Separate WD1 transfers, gates and boot]
      P --> D[Dispatch replay and price intervals]
      P --> T[WD2 paired timing and all status transitions]
      S --> L[WD1 paired timing and all status transitions]
    end
```

| Task | Cases | Arms | Attempts per interface | Primary comparison |
|---|---:|---:|---:|---|
| bridge | 1 | 6 | 6 | Scalar against bit-parallel bridge, integrated against extended |
| labels | 3 | 6 | 18 | Meeting filter, scalar domain, bit-parallel domain |
| costs | 10 | 21 | 210 | Deferred, memoized, shared, sealed and priced postings |
| bridgeTime | 1 | 6 | 24 | Bridge controls |
| labelsTime | 3 | 6 | 72 | Domain controls |
| costTime | 10 | 9 | 360 | Fixed-build scheduling ablations |
| pricedTime | 10 | 6 | 240 | Shared and priced postings against meeting |
| extraTime | 5 | 8 | 160 | Support, closed and extended controls |

The ten core cases come from the observed eligible census. The five
additional cases come from earlier independent checks. The three label
cases overlap the core. The anchor case overlaps the five additional
cases. There are fifteen distinct queries. Selection looks at prior
activity, so these groups cannot estimate corpus completion rates.

## Controls and pairing

The [contract](../bench/vldb/crj/corpus_v3_controls.py) reconstructs
the selection from the earlier first-party receipts and four independent
HDT result sets. It fixes the exact worker hashes, all inactive switches
and the release investigated by each job. The control revision is
adf1826b. The domain and bridge candidate is 8b631bad. The pricing
candidate is 24c8d51d. The trial driver is 3b5a5550. The control in
the coverage sweep has a different revision. Effects are confined to
their own matched comparisons.

Each launch checks the graph manifest and boot. Replaying checks the
driver transfer, configuration, worker pins, UTC windows, boot bindings,
all scheduled slots, raw log attribution and worker cgroup segments.
The store has 1,253,567,798 triples. Each process gets four Rayon
threads, 6,144 MiB cache, 1,024 MiB query memory, a 12,288 MiB cgroup
and no swap. The answer caps are 1,000,000 rows and 512 MiB with a
180 s query timeout and 2 s grace. These expanded limits allow an
independent check of the 709,993-row result for c2rpqs/143. The
ordinary 100,000-row coverage result remains separate.

In timing jobs, each block orders the arms, then reverses them. The
second block rotates the initial order by one. Every arm therefore
appears twice per block with the same mean position. Each new process
receives the same query order, one run each, zero warmups. This leaves
the OS cache and fixed within-process order as confounds. Mirroring
does not produce independent replications. The two loops use separate
reports for HTTP and embedded IDs. The priced timing job includes no
main launch. Its denominator is meeting from the same release. The
[report](../bench/vldb/crj/corpus_v3.py) keeps support controls on
the three support queries and closed controls on paths/201. It also
reports all-arm common sets and pair-specific common sets.

For block \(b\) and query \(q\), the latency of each arm is the
median of both mirrored engine clocks. For a pair of arms, a query
enters the paired clock set only when both arms succeeded on every
slot. The block ratio is the geometric mean across those queries of
control median divided by treatment median. Above one favors the
treatment. Per-query deltas are treatment minus control across block
medians. Every status transition remains available, including two
failures in the same slot. An empty common set yields no ratio.
Per-arm exchange throughput excludes launches. Outer rates include
launches, checking and shutdown for all policies together. The latter
use second-resolution job markers. Neither rate estimates concurrent
server capacity.

The [subgroup sensitivity analysis](crj-corpus-extensions.md) also
applies here. Use the expanded 180 s horizon when charging failures.
The joint startup budget covers one entire job. The reproducible
appendix includes all four whole-launch choices per block, single-ID
omissions where defined, and a separate row for every timed pair,
including those with no common successful answer.

## Work accounting and limits

The [evidence checker](../bench/vldb/crj/corpus_v3_pack.py) keeps
the dispatch file and per-slot stream independently bound. The report
removes clocks and high-water marks for cross-interface work checks.
The original receipt retains them. A producer fallback keeps any work
already performed. A fallback cannot enter the completed-round
comparison.

* A completed deferred batch has \(E+D-R=2r\), for delivered events
  \(E\), deferred events \(D\), repaid events \(R\) and logical rounds
  \(r\). This aggregate equality does not verify individual root debt.
* For shared postings, events are purchases plus replayed deliveries.
  Edge events obey the analogous identity. Complete memoized controls
  deliver \(2r\) events. Complete union and sealed arms purchase
  \(2r\) postings. The checker also compares purchase and physical
  seek counts on this cohort.
* A complete fixed-price run has \(r\le E\le 2r\), purchases
  \(U\le F\) funded items, \(r\le Z\le (1+\alpha)r\) for recorded dual
  growth \(Z\), and \(E+\alpha F\le 2Z\). These necessary checks
  cannot certify per-posting credit allocation or dual feasibility.
* The earlier prefix oracle applies only to matching complete paired
  and meeting streams. Its event optimum cannot be transferred to a
  posting-price objective.

The price comparison separately requires a typed match, the earlier
ordered demand shape, one eligible batch and no fallback in all six
shared-posting alternatives. It lists every exclusion. For a recorded
event count \(E\) and purchase count \(U\), the evaluation cost is
\(E+pU\). The exact intervals solve
\(p(U_a-U_b)\le E_b-E_a\) against each alternative \(b\), intersected
with \(p\ge 0\). We report the optimum candidate for the summed
counts, and separately the candidates tying for best on every query.
An empty interval gives JSON null. An unbounded interval has a null
upper endpoint. The weighted strategy's internal parameter can vary
while \(p\) remains fixed. The report retains ties and nonmonotone
changes at settings 1, 4 and 16. These intervals describe observed
policy choices. They say nothing about the unobserved offline optimum
or the duration of an event. The
[offline comparison](crj-corpus-price-offline.md) rechecks five
ordinary schedules against exact mixed-price cuts on the matching
queries. Sealed frontiers have a separate posting-only check.

## Reproduce

```sh
c=bench/vldb/crj
b=bench/results/crj-corpus
python3 -B "$c/corpus_v3.py" "$b" --plan --verify "$b/v3/plan.json"
python3 -B -m unittest discover -s "$c" -p 'test_corpus*.py'
```

To reconstruct private driver inputs, set a new directory for inputs.
The packing command accepts exact campaign tags from the plan. It
checks the remote transfer and builds against the same local private
campaign root used for the coverage and earlier subgroup captures.
Once archives are available, replay can use the public folder alone.
This command projects the ten WD2 tags only. Its completion flag
requires the full earlier WD2 subgroup ledger and all ten assigned
receipts. The report identifies the six separately assigned WD1 tags.
Handing a WD1 receipt to the WD2 checker fails even when the
executable and configuration match.

```sh
python3 -B "$c/corpus_v3.py" "$b" --write-inputs "$inputs"
python3 -B "$c/corpus_v3_pack.py" "$campaign" "$b" "$tag"
python3 -B "$c/corpus_v3.py" "$b" --complete > "$b/v3/summary.json"
python3 -B "$c/corpus_trial_tables.py" "$b/v3/summary.json" > "$b/v3/tables.md"
python3 -B "$c/corpus_v3.py" "$b" --complete --verify "$b/v3/summary.json"
python3 -B "$c/corpus_trial_tables.py" "$b/v3/summary.json" --verify "$b/v3/tables.md"
```
