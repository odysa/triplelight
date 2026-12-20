# When does buying fewer postings pay?

The ten active WDBench queries let us ask a narrower question than a
wall-clock benchmark. For which relative prices would a **fixed recorded
execution** have the lowest work among the recorded alternatives?
The answer depends on the query, the orientation policy and the choice
of a sum or a per-query guarantee. This pilot compares counters across
five local embedded builds. A controlled same-build comparison remains
necessary.

The [redacted ledger](../bench/results/crj-posting-crossover/ledger.json.gz)
covers 26 policy/build combinations. Each has ten typed answers matching
the [independent HDT bags](../bench/results/crj-reference/independent-v1.json),
732,075 result rows in total, with duplicates retained. All 260 attempts
completed. Each combination has ten eligible dispatch records and one
fixed-endpoint record on `c2rpqs/125`. The latter has 257 rows and no
traversal. The verifier rejects missing, extra, partial or reordered
attempts, restarts and disagreement with the separate dispatch stream
during packing.

```mermaid
flowchart LR
    subgraph Before
      U[Frozen posting worker] --> O[Posting oracle]
      W[Frozen priced worker] --> M[Mixed oracle]
    end
    subgraph After
      O --> D[Checked counters]
      M --> D
      R[Seal, balanced and arena workers] --> D
      H[Ten independent typed bags] --> D
      D --> P[Exact intersection of price constraints]
      D --> B[Repeat checks and charged memory]
    end
```

The original [posting](../bench/results/crj-posting-oracle/dispatch.json)
and [mixed](../bench/results/crj-posting-oracle/mixed/dispatch.json)
receipts cover 120 of these attempts. Their binary digests, private
attempt-file digests, typed answers and every projected counter agree
exactly. Their independent forecast checks run again in the offline
verifier. The remaining 140 attempts have independent typed answers,
meter identities and repeat checks where available. Their event
sequences lack independent replay here.

## Exact intervals on the observed work

Let \(E_a\) count delivered traversal events and \(U_a\) count distinct
posting purchases, including exhaustion markers. The evaluated cost is
\(C_a(p)=E_a+pU_a\), where \(p\ge 0\) is the price of one purchase in
delivery units. For candidate \(a\), each rival \(b\) imposes

\[
   p(U_a-U_b)\ \le\ E_b-E_a.
\]

A positive coefficient gives an upper endpoint. A negative coefficient
gives a lower endpoint. A zero coefficient either imposes no constraint
or excludes the candidate. Intersecting these closed half-lines with
the nonnegative axis gives exactly the prices at which the candidate
ties for or attains the minimum. We use rational arithmetic. The
[analysis](../bench/vldb/crj/posting_envelope.py) stores both binding
constraints, retains single-point ties, and reports an empty interval
as JSON null. A null upper endpoint inside an interval means no finite
upper limit.

Summing each candidate's event and posting counts first gives the
aggregate criterion. Intersecting all per-query constraints gives the
stricter simultaneous criterion. The six alternatives in each model
are memo, union, seal and the three fixed weighted runs. Here the
weighted policy's internal parameter is distinct from the evaluation
price \(p\). The [replayable report](../bench/results/crj-posting-crossover/report.json)
also adds the adaptive balanced run in a separate comparison.

| Model | Aggregate tie between weighted4 and seal | Seal weakly best on every query from | Binding rival and query |
|---|---:|---:|---|
| Paired | 549 / 8,099 | 4,617 / 14,213 | weighted16 on c2rpqs/143 |
| Meeting | 2,164 / 40,451 | 4,675 / 14,137 | weighted16 on c2rpqs/143 |

Below the aggregate tie weighted4 wins the sum. Above it seal wins.
Until the simultaneous threshold, at least one query prefers a different
policy to seal. For example, meeting on c2rpqs/143 records 559,621
deliveries and 68,446 purchases with seal versus 554,946 deliveries and
82,583 purchases with weighted16. The 4,675 extra deliveries trade
against 14,137 saved purchases. On c2rpqs/234 all alternatives record
358 deliveries and 358 purchases and tie for every price. Adding
balanced changes neither threshold. The cost minima are empirical
comparisons over these executions. They give no competitive ratio to
an unrestricted offline algorithm.

## Counter results and reversals

| Meeting policy | Events | Purchases | Cost at 1 | Cost at 4 | Cost at 16 |
|---|---:|---:|---:|---:|---:|
| Memo | 666,578 | 217,989 | 884,567 | 1,538,534 | 4,154,402 |
| Union | 602,923 | 70,890 | 673,813 | 886,483 | 1,737,163 |
| Seal | 571,694 | 70,890 | 642,584 | 855,254 | 1,705,934 |
| Weighted1 | 601,519 | 156,365 | 757,884 | 1,226,979 | 3,103,359 |
| Weighted4 | 569,530 | 111,341 | 680,871 | 1,014,894 | 2,350,986 |
| Weighted16 | 572,040 | 85,111 | 657,151 | 912,484 | 1,933,816 |
| Balanced | 595,955 | 74,769 | 670,724 | 895,031 | 1,792,259 |

At all three integer prices, seal attains each query minimum, including
ties. Negative certificate reuse saves 31,229 deliveries relative to
union on meeting, with exactly the same number of purchases. Weighted4
uses 2,164 fewer deliveries than seal, but it purchases 40,451 more
postings. Balanced purchases fewer postings than the three fixed
weighted policies on aggregate and still loses all three aggregate
comparisons with seal.

Increasing the optimizer's internal price from 1 to 4 to 16 yields
nonmonotone meeting event counts. On c2rpqs/143 the sequence is
582,592, 551,313 and 554,946. Four queries have nonmonotone purchase
counts in each model. On c2rpqs/129 both models purchase 326, 330
and 322 postings. These reversals concern the policy choice. Pricing
one execution more highly cannot lower its cost.

## Repeat and memory checks

The union policy agrees on every event and purchase counter across
the union, seal and arena workers. Seal agrees on those counters across
its two builds. In the arena worker, replay through the adjacency arena
preserves the compared counters in all 40 matched comparisons. The
charged peak falls by 2,560 to 1,310,720 bytes. Under meeting with seal,
the largest charge falls from 762,805,048 to 762,018,616 bytes.
These are internal charges. Process RSS, cgroup peaks, server startup,
elapsed time, scheduler overhead and system load are outside this
comparison. The timing fields in the original probes were discarded.
The local scripts used two Rayon threads, 1,024 MiB each for cache and
query memory, 60 s timeout plus 2 s grace and a 512 MiB / 1,000,000 row
answer limit. The order is the fixed ten-query census order. The graph
manifest binds the 1,253,567,798-triple derived store. No same-boot or
cache-state assertion is made for these historical probes.

## Replay and new captures

```sh
c=bench/vldb/crj
r=bench/results/crj-posting-crossover
python3 -B "$c/posting_crossover.py" report "$r/ledger.json.gz" --verify "$r/report.json"
python3 -B -m unittest discover -s "$c" -p 'test_posting_*.py'
python3 -B -m unittest bench.vldb.crj.postings.test_receipts
```

For a fresh capture, use separate checkouts at the five source
revisions in the report. For each label build the release
`wdbench-ids` executable with Cargo using the manifest
`bench/vldb/wdbench/Cargo.toml` and place it in the worker
directory under the name `ids-<label>`. The source parameter points to
the WDBench checkout and the store parameter points to the existing
derived store. Choose a new private directory and a new ledger file.

```sh
python3 -B "$c/posting_crossover.py" capture --source "$source" --store "$store" \
    --workers "$workers" --private "$private" "$ledger"
python3 -B "$c/posting_crossover.py" report "$ledger"
```

Capture checks the query and store digests and hashes each binary before
and after use. The independent typed reference covers all ten queries.
Fresh receipts retain their own hashes and compare the earlier forecast
counters without requiring byte-identical builds or memory charges.
The separate pack command accepts the original private logs and pinned
binaries. The archived ledger contains no query text, raw identifiers
from traversal traces, timings, local paths or response bodies.
