# Transferring closed-walk certificates between roots

A bound repeated slot in `?x :p+ ?x` asks which of the occurring keys lie
on a nonempty directed cycle. An edge and an end-of-list observation each
cost one event. Each distinct demand has its own two roles, so merely
sharing endpoints between pairs cannot help. The useful information here
crosses **different** roots.

[Implementation](../crates/triplelight-exec/src/path/crj/rows/returns.rs) ·
[Frozen decision rule](crj-integrated-protocol.md) ·
[All samples](../bench/results/crj-returns/) ·
[Every paired median and independent cut comparison](../bench/results/crj-returns/effects.json)

## Scope and architecture

```mermaid
flowchart LR
  subgraph Before
    P[Path operator] --> Q{Two different bound slots?}
    Q -->|Yes| C[Shared CRJ searches]
    Q -->|No| G[General evaluator]
  end
  subgraph After
    A[Bound path filter] --> D{Single-link positive return?}
    D -->|Yes| T[Distinct demand table]
    T --> B[Two temporary BFS queues]
    B --> W[Parent chains on a meeting]
    B --> N[Gap scan after exhaustion]
    W --> T
    N --> T
    T --> R[Stable row filter]
    D -->|No| O[CRJ or existing evaluator]
    F[Independent count product] --> L[Budget and axis sizes]
    L --> I[Label or strip policy]
  end
```

This remains opt-in. Select `TL_CRJ=meeting` and one of
`TL_CRJ_DIAGONAL=base|walk|cut|both|prune` to isolate the changes.
`TL_CRJ=auto` selects pruning here. The same explicit switch enables
meeting for ordinary pair demands, producer filtering, and the
[documented product rule](crj-integrated-protocol.md). No query names,
sample counts or measured latencies enter the rule. A forced strip cap
precludes the specialized return operator. The operator needs two bound
occurrences of the same variable and a known predicate. Inversion preserves
the vertices of a closed walk. A missing predicate or a nullable path stays
outside this positive-return specialization.

One table of demanded keys, two queues and one record per reached vertex
per direction suffice. The queue index doubles as discovery rank. The
record stores the first parent and one right endpoint. Queue storage can
be reused between roots. The allocation and growth peaks are charged to
the query budget, including the original bindings. At a capacity failure
the speculative tables drop before ordinary evaluation resumes. No input
row has yet been moved. Once all verdicts are final a stable selection
retains each matching input row with its original payload. Multiple
walks cannot multiply a binding, while repeated bindings survive.

## Proof

**Positive transfer.** Start at a demanded root in both orientations.
Each round pays both events, even after a decisive first event. A common
discovery gives two parent paths whose concatenation is a closed walk.
The common seed alone is inadmissible. A positive-length arrival back at
the seed uses the parent chain of the incoming edge's **source**. Rotate
the walk at any vertex on either chain to prove a nonempty return there.
Only demanded vertices on these chains receive a positive verdict.

**Negative transfer.** In an exhausted sweep number vertices by discovery
rank. For every examined edge from rank $j$ to rank $i$ with $i\le j$,
cover $[i,j]$. Keep only the largest right endpoint per left endpoint.
The sweeps visit sources in increasing rank order, so the latest value
suffices. A prefix maximum gives the union of the covered intervals.

For any vertex of rank $r$ on a cycle, start the cycle there. If the
next rank is at most $r$, the first edge covers $r$. Otherwise follow the
cycle until it first re-enters the ranks at most $r$. That descending
edge covers $r$. This includes self-loops. The exhaustion hypothesis puts
the entire cycle and its outgoing edges inside the sweep. A gap therefore
proves nonmembership. A covered rank can still be acyclic. A partial
queue gives no such negative proof.

**Pruning.** Delete earlier proven negatives from both traversals, paying
for each edge into a deleted key without enqueuing it. Every vertex on a
closed walk has a nonempty return. Inductively no deleted vertex can lie
on a closed walk of the original graph, so the residual graph preserves
every such walk. The two preceding arguments apply to each residual graph.

**Dominance under fixed adjacency order.** Compare a root that still
needs a search to a fresh pair of unpruned queues. For a positive root,
every path from that root to another vertex in its strongly connected
component lies entirely inside that component. This holds in reverse as
well. The restricted discovery sequence inside the component is identical
by induction on breadth-first layers, since outside vertices cannot discover
a component vertex. Each processed component adjacency list retains all
its edge costs. The other processed vertices up to a given component
event need care. Deletion can delay the first discovery of an outside
vertex. It cannot move one earlier. In a fixed direction BFS orders keys
by the length and then lexicographic edge sequence of their first path.
Deleting paths preserves that order on component keys and only removes
or delays outside keys. Thus each necessary component arrival costs at
most its original rank. A meeting for the unpruned sweep is a component
vertex. The pruned pair therefore stops no later. For a negative root
the surviving reachable set is a subset and each of its lists has the
same cost. Exhaustion in the cheaper direction cannot be later. Earlier
verdicts can also skip a root entirely.

Consequently work never exceeds fresh paired meeting per distinct key,
hence at most twice the **sum of independent per-key prefix optima** by
the [paired theorem](crj-theory.md). A global oracle allowed to reuse
different-root proofs or scan whole components has different powers.
There is no claimed 2-competitive bound against that oracle.

**Order-independent linear envelope.** Suppose the graph consists of
disjoint directed paths, cycles and isolates, and every vertex is demanded.
On a path an exhausted sweep's surviving discoveries are in strictly
increasing chain order. They are all new negatives and all gaps. If it
visits $k$ vertices it costs at most $2k$, including any boundary edge to
a deleted vertex. Its mate has the same paid length, so charge at most
$4k$ to those new negatives. Charged sets are disjoint. A cycle of $k$
vertices needs at most $k$ paired rounds to meet or return. Its two
chains then cover the whole cycle. Summing gives at most $4|V|$ events
for any demand order. Missing demands, branches and arbitrary DAGs are
outside this bound. Space and time for querying the disk index, hashing,
checking cancellation and enumerating input rows are separate costs.

The Rust checks compare all 512 three-vertex directed graphs, six key
orders and all five variants to Boolean transitive closure. They include
duplicates and a key outside the graph. A second check tries all 5,040
orders on a seven-vertex path. Targeted tests cover a nonempty return to
the seed, a partially explored frontier, misleading interval coverage and
failure during allocation.

## Relationship to existing methods

Forward and reverse searches have long been used to identify strongly
connected components, including the algorithms surveyed in
[Sandia's parallel SCC report](https://www.sandia.gov/app/uploads/sites/210/2022/05/CSRI2013.pdf#page=140).
Interval labels and pruning also have extensive precedents, including
[GRAIL](https://vldb.org/pvldb/vol3/R24.pdf) and
[PReaCH](https://arxiv.org/abs/1404.4465). The narrower object under
test is the pair of local transfer rules on temporary, already paid
BFS prefixes, with one right endpoint per visited key and a dominance
argument under deletion. We have no priority claim for interval filtering,
BFS, component detection, or the underlying covering argument. A direct
component-decomposition control on these same inputs remains important.

## Frozen comparison

The [protocol at the measured revision](https://github.com/odysa/triplelight/blob/f30cb0c84c79a76849c5363f67652616b8f6b31c/docs/crj-integrated-protocol.md)
predates the held run. The reference revision was
`2f8e0620a5963af32b6bc75398c79f109cb85b83`, the candidate
`f30cb0c84c79a76849c5363f67652616b8f6b31c`. These were frozen for
this campaign. Both used a common store and a single boot of an
n2-highmem-4 VM. Candidate execution files are identical in the
integration. Unset candidate controls give the disabled arm.
The registered 54-case held split, 30 return tests and 28 product tests
had **40,800 of 40,800 successful attempts**, including diagnostics and
warm-ups. Every complete typed bag matched the independently generated
fixture. The 108 strip-oracle checks below are additional.

Each held arm ran once in each direction per mirrored block, two blocks,
with one warm-up and three timed calls per query and start. Each timed
percentile pools 648 observations per arm. The table uses milliseconds,
serial client-drained queries per second and maximum worker high-water
MiB. The final column divides baseline by treatment using per-query block
medians, then takes a geometric mean within each block. These are warm
synthetic tests. Two blocks cannot support a confidence interval.

| Interface | Policy | p50 | p95 | p99 | QPS | MiB | Paired speedup by block |
|---|---|---:|---:|---:|---:|---:|---:|
| Rust | main | 0.373 | 30.372 | 327.780 | 83.4 | 27.0 | 1.00× / 1.00× |
| Rust | disabled | 0.351 | 30.253 | 346.863 | 80.3 | 26.8 | 1.03× / 1.07× |
| Rust | forward | 0.216 | 17.716 | 1225.477 | 35.9 | 35.4 | 1.56× / 1.64× |
| Rust | reverse | 0.213 | 12.585 | 175.287 | 205.5 | 32.2 | 1.78× / 1.89× |
| Rust | heuristic | 0.218 | 12.708 | 172.243 | 200.8 | 35.3 | 1.73× / 1.85× |
| Rust | independent | 0.226 | 28.230 | 173.608 | 180.3 | 28.4 | 1.59× / 1.64× |
| Rust | paired | 0.220 | 23.439 | 173.009 | 208.1 | 33.3 | 1.97× / 2.05× |
| Rust | meeting | 0.213 | 3.854 | 171.658 | 241.8 | 31.3 | 2.12× / 2.19× |
| Rust | meeting_filter | 0.214 | 3.873 | 172.266 | 241.6 | 31.2 | 2.20× / 2.34× |
| Rust | diagonal-prune | 0.204 | 3.174 | 12.936 | 1146.6 | 31.2 | 2.66× / 2.61× |
| Rust | auto | 0.197 | 3.211 | 12.736 | 1149.6 | 31.4 | 2.67× / 2.73× |
| HTTP | main | 0.922 | 30.930 | 364.718 | 74.3 | 81.2 | 1.00× / 1.00× |
| HTTP | disabled | 0.934 | 31.129 | 353.464 | 76.0 | 80.8 | 1.00× / 0.94× |
| HTTP | forward | 0.736 | 19.195 | 1260.146 | 34.8 | 84.8 | 1.26× / 1.22× |
| HTTP | reverse | 0.713 | 13.812 | 175.175 | 188.4 | 101.0 | 1.45× / 1.38× |
| HTTP | heuristic | 0.723 | 14.553 | 175.933 | 179.3 | 92.8 | 1.40× / 1.36× |
| HTTP | independent | 0.708 | 30.324 | 177.147 | 157.8 | 84.7 | 1.33× / 1.29× |
| HTTP | paired | 0.706 | 25.175 | 175.079 | 186.2 | 89.6 | 1.52× / 1.47× |
| HTTP | meeting | 0.709 | 5.358 | 174.660 | 214.5 | 78.9 | 1.67× / 1.61× |
| HTTP | meeting_filter | 0.688 | 5.920 | 175.403 | 212.5 | 89.1 | 1.69× / 1.60× |
| HTTP | diagonal-prune | 0.659 | 4.968 | 14.519 | 738.3 | 91.1 | 1.90× / 1.87× |
| HTTP | auto | 0.658 | 4.996 | 14.480 | 737.0 | 91.0 | 1.93× / 1.87× |

Against the frozen reference the adaptive policy won on 52 of 54 embedded
and 44 of 54 HTTP query medians. The embedded losses were `disjoint-64`
and `anchor-64`. The largest HTTP loss was `duplicates-16`, from 0.858
to 1.016 ms. The [effect ledger](../bench/results/crj-returns/effects.json)
lists every regression, including those below 10%. Compared with the
reference, peak worker memory increased for the adaptive held runs on both
interfaces. Forward-only search improved the geometric means while reducing
throughput and worsening p99. Most of the adaptive tail gain is explained
by the repeated-slot treatment. Neither the geometric mean nor throughput
alone describes these tradeoffs.

## Mechanism checks

The following are paid event counts on the separately generated return
tests. Embedded and HTTP diagnostics agree on the events, edges, peak
reservation and proof hits. The standalone verifier checks the dominance
inequality on every case.

| 511 keys | Base | Walk | Gap | Both | Both with pruning |
|---|---:|---:|---:|---:|---:|
| Ring | 522,242 | 1,022 | 522,242 | 1,022 | 1,022 |
| Middle of path first | 261,122 | 261,122 | 1,022 | 1,022 | 1,022 |
| Endpoint first | 261,122 | 261,122 | 131,072 | 131,072 | 2,040 |
| Tail into cycle | 271,704 | 130,732 | 271,704 | 130,732 | 1,530 |
| Self-loops | 1,022 | 1,022 | 1,022 | 1,022 | 1,022 |

The memory-limited products tell a different story. On the 28 product
cases, the unrestricted two-label arm reached 3,152 embedded queries/s
at 19.1 MiB worker high-water. Two labels with five cursors and cross-strip
retirement reached 1,598 queries/s at 13.2 MiB. On HTTP the corresponding
throughputs were 1,290 and 995 queries/s at 50.3 and 26.4 MiB. The latter
comparisons change more than one factor. All individual controls are in
the [summary](../bench/results/crj-returns/summary.json).

In an additional two-thread diagnostic, the independent oracle checked
nine size-13 families, three strategies, two interfaces and both
retirement settings with four cursor slots. The worst ratio to the
unrestricted cut was 8 without retirement and 73/13 with it. In
`replay/two`, 104 events against optimum 13 fell to 26. Restarted
searches are subject to the [strip bounds](crj-strips.md).
No experiment here establishes the best choice of cursor cap, default
admission, performance on real datasets or a system-wide speed record.

## Reproduction

Run the [standalone campaign replay](../bench/vldb/crj/replay_campaign.py)
before the derived effects. It rebuilds each input and reads every
compressed attempt, including recorded diagnostic streams.

```sh
r=bench/results/crj-returns
python3 -B bench/vldb/crj/replay_campaign.py "$r" > replay.json
cmp "$r/summary.json" replay.json
python3 -B bench/vldb/crj/return_effects.py "$r" > effects.json
cmp "$r/effects.json" effects.json
```

To repeat the measurement, build `triplelight` with `server` and
the standalone `wdbench-ids` worker with `spool` at each pinned revision. Include
`crj-graph` in the candidate directory. Put the release executables in
two separate directories and invoke the [Linux driver](../bench/vldb/crj/returns.sh)
from the integrated checkout. The last argument must name a new private
directory. Its invocation list corresponds to the frozen campaign.

```sh
bash bench/vldb/crj/returns.sh "$BASE_BIN" "$CANDIDATE_BIN" "$SCRATCH"
```

See [workload and trial instructions](crj-workloads.md). The [manifest](../bench/results/crj-returns/campaign.json)
gives the exact arm order and sizes. The small independent strip replays
use `replay_products.py --strip 4` with the nine families from
[the checker](../bench/vldb/crj/return_effects.py), size 13, and policies
`retire hub two`. Repeat with `--strip-retire`. Diagnostic receipts
include hashes of the private input, answer body and trace. CI checks
published arithmetic, hash agreement across stages and synthetic answers.
Regenerating the independent traversal traces requires fresh workers.
