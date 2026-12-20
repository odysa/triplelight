# Compressed-domain counting on closed prefixes

See the [same-boot GCP ablation](crj-packing-ablation.md) for the controlled comparison.

This experiment keeps the [closed-prefix support](crj-closed.md) and its
SPARQL eligibility checks. It changes what happens **after** cyclic
components have been found, and only for a global `COUNT(*)`. All five
policies use native SCC ranks to isolate this change from the
[packed rank experiment](crj-packed-ranks.md). They require an explicit
`TL_CRJ_CLOSED` selection. Ordinary row queries keep the ordered, bag-valued
`components` plan under these policies. No environment variable is needed
to get the default behavior of TripleLight.

| Selection | Unit of evaluation | Interval proof | Uniform-degree proof |
|---|---|---|---|
| `count` | Entire sparse support | Off | Off |
| `grouped` | One cyclic component at a time | Off | Off |
| `interval` | One cyclic component at a time | On | Off |
| `regular` | One cyclic component at a time | Off | On |
| `compressed` | One cyclic component at a time | On | On |

```mermaid
flowchart LR
  A[Eligible global count] --> B[Candidate intersection and cyclic SCCs]
  B --> C[All internal edges]
  C --> D[Global sparse recurrence]
  B --> E[One sorted component]
  E --> F{Prove common degree?}
  F -->|yes| G[Checked power]
  F -->|no or disabled| H[Interval and sparse rows]
  H --> I[Local prefix sums]
  G --> J[Checked total]
  I --> J
  D --> J
```

## Exactness

Write $C$ for a retained strongly connected component. A prefix of $k$
fixed edges followed by a positive return succeeds exactly when its
vertices are in one such component. For a star return, the zero-length
case already requires a positive closed walk, since $k$ is positive.
Reversing the return expression and swapping the two endpoints denotes
the same test. Every choice of the fixed slots contributes once.
There is no multiplicity for choices of the returning walk. Only the
scalar aggregate may reorder components.

### Row certificate

All row operations use the same predicate, subject, active snapshot
and PSO cursor. They concern the **set** of distinct object IDs.
A merge of source graphs deduplicates common triples. A deletion or
insertion must be visible to the count and both seeks in exactly the
same way. The test uses an exact count, never an optimizer estimate.

Let $d$ be the row count and $f$ the first key. For $d>0$, compute
$b=f+d-1$ using checked arithmetic. If there is no key greater than
$b$, all $d$ keys belong to the integer interval $[f,b]$, which has
exactly $d$ points. Thus every point occurs. A singleton needs no
second seek, and the largest possible ID has no successor. A hole
falsifies the certificate, including a hole filled only by an edge
under a different predicate. A failed certificate uses ordinary sorted
intersection. The proof is sufficient and may miss rows that are dense
only after projection onto the component.

The interval may contain objects outside $C$, including possible
one-way bridges to other cyclic components. Two binary searches into
the sorted member IDs convert $[f,b]$ into a half-open range $[l,r)$
of **local** ranks. These are exactly the internal targets. A sparse
row instead stores the local ranks returned by co-seeking against this
same member list. A successful interval avoids decoding the intervening
object IDs during the support pass when the underlying index can count
and seek directly. A merged snapshot can implement an exact count by
scanning. The SCC pass still has its own probes.

### Local recurrence

Let $P_j(i)$ count all length-$j$ internal walks starting at ranks
strictly below $i$. Set $P_0(i)=i$. For each row $i$ compute

$$
P_{j+1}(i+1)=P_{j+1}(i)+
  \sum_{v\in N_C(i)} \big(P_j(v+1)-P_j(v)\big).
$$

The difference counts walks starting exactly at $v$. Choosing the
first edge and then such a walk is a bijection with the desired
assignments. For an interval the sum telescopes to $P_j(r)-P_j(l)$.
Two lanes suffice. The result is the sum of $P_k(|C|)$ over all
retained components. All summands are nonnegative. Every walk can
be extended within its component, so no intermediate total can
exceed a representable final result.

### Common-degree certificate

If every internal outdegree equals $d$, induction on the remaining
length gives exactly $d^k$ choices from every vertex. The contribution
is $|C|d^k$. A retained singleton necessarily has a self-loop and
contributes one. For larger components the optional degree pass uses
interval lengths when available, otherwise it counts exact intersections
without retaining the targets. A mismatch restarts that component
using the local recurrence. Late mismatches can duplicate most of the
support work. Components may have different degrees from each other.
No assumption of graph-wide regularity is needed.

### Limits and costs

All partial sums, products and powers are checked in unsigned 64-bit
arithmetic. An overflow or a declined query memory reservation discards
the attempt. Ordinary evaluation may then exceed its limits as well.
No partial answer is returned. Polling for cancellation occurs between
rows, on co-seeks, and periodically in the numerical loops. Individual
storage operations can take additional time.

For $m=|C|$ and $s$ stored sparse targets, each numerical step costs
$O(m+s)$. The retained data for that step are $m$ row descriptors,
$s$ sparse ranks and $m+1$ pairs of counters, subject to buffer
capacity rounding. A regular component skips these buffers. Component
buffers are released between groups. The global IDs, labels and
component order remain live. `component_bytes` is the largest capacity
sum for buffers reaching the recurrence. It excludes old/new overlap
during growth, buffers abandoned before the recurrence, the partition,
the SCC traversal, the storage cache and other process memory.
`interval_proofs` and `degree_probes` include repeated work after a
restart. `edges` counts internal edges once on success. `sparse_targets`
counts retained destinations across all groups.

## Tests and scope

Every directed three-vertex graph, with external sources, sinks,
a second predicate and ID gaps, was checked by enumerating every
assignment to one through four fixed links. The return test used an
independent transitive closure. All four local plans, global counting
and ordered row enumeration agreed. Additional tests cover the ID
ceiling, interleaved components, an irregular component with a hole,
budget refusal, an answer of $2^{63}$ and a larger answer requiring
fallback. Integration cases include inverse returns, named graph
unions with a shared edge, an overlay deletion, grouped and distinct
aggregates and a disabled count pushdown.

These optimizations combine known counting identities, component
decomposition and indexed range tests. The experiment asks how much
exact local structure is worth discovering before retaining post-join
edges. It does not establish novelty of those identities, a competitive
ratio, a storage-space gain or an ingestion-speed improvement. There
is no modification to the persistent index.

## Measurements

The [embedded Rust](../bench/results/crj-closed/interval/ids) and
[HTTP](../bench/results/crj-closed/interval/http) receipts cover
14,160 synthetic requests including warmups and instrumentation.
There were 14,080 checked answers and 80 memory-limit responses.
No answer differed from the independent formulas. Every failure
occurred in the memory sweeps. All successful instrumented requests
used the selected aggregate and reported zero enumerated prefixes.

The two modes had identical completion counts in the large-set
diagnostic runs. Each cell is the number answered out of 24 per
interface. Two mirrored workers each executed all twelve cases.

| Query limit | Count | Grouped | Interval | Regular | Compressed |
|---|---:|---:|---:|---:|---:|
| 1 MiB | 12 | 16 | 20 | 24 | 24 |
| 2 MiB | 20 | 20 | 24 | 24 | 24 |
| 3 MiB | 20 | 20 | 24 | 24 | 24 |
| 16 MiB | 24 | 24 | 24 | 24 | 24 |

At 1 MiB, processing one component at a time recovered both
`bridge-512` prefix lengths. Interval proofs also recovered both
`dense-512` lengths. The separated IDs of `dense-257` defeat the
interval test. Only the uniform-degree shortcut answered that graph
under the tightest cap. Failures include both the declined aggregate
and any subsequent attempt to enumerate rows.

### CPU and timing limitations

The following values are median milliseconds of child user plus system
CPU per entire worker, including startup, one warmup round, three
measured rounds, response serialization and teardown. Two mirrored blocks
yield four workers per cell. Each worker ran its selected mode as a single
client with two Rayon threads, a 16 MiB query budget, a 128 MiB disk
cache and an eight-second query timeout. Instrumentation was disabled
for the CPU runs.

| Interface and set | Count | Grouped | Interval | Regular | Compressed |
|---|---:|---:|---:|---:|---:|
| Embedded default | 38.65 | 37.47 | 30.24 | 38.49 | 36.42 |
| Embedded pressure | 173.09 | 161.57 | 126.66 | 156.26 | 123.97 |
| Embedded large | 305.03 | 325.35 | 200.63 | 290.91 | 182.74 |
| HTTP default | 66.92 | 64.54 | 59.45 | 59.77 | 60.41 |
| HTTP pressure | 154.86 | 156.29 | 126.02 | 149.51 | 133.60 |
| HTTP large | 331.02 | 320.43 | 204.57 | 290.16 | 171.21 |

Combining the proofs gave the lowest observed worker CPU on the large
set. The interval-only plan used less CPU on the default set in both
modes and on the HTTP pressure set. Grouping increased CPU on the large
embedded set. Local builds and other tasks ran concurrently on this
machine. There is no cold-cache control, process isolation or
same-boot cloud comparison in this experiment. Small timing differences
cannot be attributed to the algorithms.

### Two successes and three negative controls

* For `dense-512-6`, the verified answer is $512^7=2^{63}$. The global
  recurrence needed 262,144 support seeks. The combined plan used 1,024
  support seeks and 512 exact row counts, retained zero sparse targets
  and skipped all recurrence buffers. Median post-warmup latency fell
  from 16.56 to 1.71 ms embedded and from 19.33 to 2.18 ms over HTTP.
* For `bridge-512-6`, 256 of 512 global rows were certified intervals.
  The two components each have internal degree 256. Exact projection and
  co-seeking reduced 131,072 support seeks to 66,560 plus 512 counts.
* For `dense-257-2`, none of the 257 rows proved contiguous. The
  combined plan used 66,563 seeks and 257 counts compared with 66,049
  plain seeks. The embedded median rose from 4.38 to 6.08 ms. HTTP
  medians moved in the other direction, from 7.38 to 4.92 ms.
* Each large hub forces a failed common-degree pass. At 512 vertices
  the regular-only plan used 2,046 support seeks compared with 1,533
  plain seeks. The combined plan certified 514 intervals across 512
  rows because the first two rows were tested again after the mismatch.
* On [WDBench paths/201](../bench/results/crj-closed/interval/wd.json)
  all 20 requests across the original SELECT and derived COUNT matched
  the independent result of 92. This case has 89 cyclic components,
  including 86 singletons. The remaining three components are regular.
  The aggregate needed only ten plain support seeks. Adding interval
  proofs used fourteen seeks and six counts. All arms had already paid
  for 228,445 domain seeks and 53,599 SCC seeks. There is little scope
  for the new kernel to help on this query. These results support
  keeping the optimization opt-in.

## Replay

Generate and verify the [small, default and pressure inputs](crj-closed-counts.md).
Add the large input using the same builder. The graph contains 575,872
triples and uses a shared dictionary across sizes. Vertex names use
decimal notation. This makes numeric subsets diverge from the ID order.
Use fresh output paths. For each `mode` select the corresponding `worker`
from the [embedded and HTTP builds](crj-closed.md).

```bash
driver=bench/vldb/crj
python3 -B "$driver/workloads/closed_counts.py" "$work/large" \
    --sizes 257 512 --links 2 6 --families dense bridge hub
# Build and verify "$work/large/store" as for the other suites.
arms=(count grouped interval regular compressed)
report="$driver/reference/closed_report.py"
bench="$driver/reference/packed_cost.py"
for set in default pressure large; do
    suite="$work/$set"
    out="$work/$mode-$set.jsonl"
    python3 -B "$bench" "$suite" "$suite/store" "$worker" "$out" \
        --mode "$mode" --arms "${arms[@]}" --memory-mb 16 --blocks 2 --runs 3 --warmups 1
    python3 -B "$report" "$suite" "$out"
done
for set in small default pressure large; do
    suite="$work/$set"
    limits=(16)
    if [[ "$set" == large ]]; then limits+=(1 2 3); fi
    for cap in "${limits[@]}"; do
        out="$work/$mode-$set-trace-${cap}m.jsonl"
        python3 -B "$bench" "$suite" "$suite/store" "$worker" "$out" \
            --mode "$mode" --arms "${arms[@]}" --diagnostics \
            --memory-mb "$cap" --blocks 1 --runs 1 --warmups 0
        python3 -B "$report" "$suite" "$out"
    done
done
python3 -B "$driver/reference/closed_probe.py" "$store" "$wdbench" "$worker" \
    bench/results/crj-closed/independent.json "$work/wd-$mode" --mode "$mode" \
    --repeat 1 --include-count --arms "${arms[@]}" --memory-mb 1024
```

The [report tool](../bench/vldb/crj/reference/closed_report.py) takes the
generated suite and any matching JSONL receipts. It validates the input
manifest, complete mirrored blocks, query alignment, failure counts,
successful trace dispatch and exact expected multiplicities. It reports
worker CPU separately from successful request durations, with failures
counted in their own outcomes. With twelve post-warmup observations per
query and arm, nearest-rank p95 and p99 both equal the maximum. They
cannot estimate production tails here.
