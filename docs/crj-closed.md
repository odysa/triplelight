# Closed fixed prefixes with a returning reachability test

On WDBench `paths/201`, the ordinary BGP exceeded the memory budget
before its path filter could see a single row. The query compiler makes
fresh slots for intermediate edges of a sequence. The final closure can
test the resulting pair, but materializing all unfiltered prefixes first
can dominate both memory and time.

## Scope and controls

A worker with `TL_CRJ=meeting` accepts the following separate settings.
Leave `TL_CRJ_CLOSED` unset for ordinary execution. Use fresh workers
because these settings are read once per process.

| `TL_CRJ_CLOSED` | Source of candidate edges | Return test |
|---|---|---|
| `domain` | Both endpoints belong to the intersection of subject and object keys | CRJ on the active graph |
| `vertices` | Both endpoints lie on cycles, potentially in different components | CRJ on the active graph |
| `components` | Both endpoints lie in the same cyclic component | Positive by construction |
| `count` | Same components, with an exact global count when eligible | Positive by construction |

The component arm is an opt-in join plan. It bypasses the paired scheduler.
Only the first two arms issue CRJ demands, and a competitive ratio for
their traversals excludes prefix production and index construction.
The component algorithm has a separate output-sensitive enumeration
argument below. There is no competitive claim for its preprocessing.

```mermaid
flowchart TB
  subgraph Before
    P[Predicate edges] --> B[Materialize all fixed-length prefixes]
    B --> C[Test returning closure on every prefix]
    C --> A[Project matching witnesses]
  end
  subgraph After
    D[Intersect sorted subject and object keys] --> S[Label cyclic strongly connected components]
    S --> I[Seek edges within each component]
    I --> W[Enumerate only witnessed prefixes in original order]
    W --> R[Project with multiplicity]
    I --> G[Global COUNT of all solutions]
    G --> H[Sum walk multiplicities in two lanes]
  end
```

The compiled left side is one BGP with a chain of 1 to 32 edges in
predicate order. Each edge adds one new slot. The right side returns from
the last slot to the first using a positive or reflexive-transitive closure
of the same directed predicate. An inverse return written with its two
endpoints swapped is equivalent. The input is a single empty binding.
Active datasets and overlays supply both indexes. Unrecognized shapes,
statistics-driven join order, forced or automatic wide tables, explicit
strip limits and triple-term patterns keep their earlier plans. In
particular, the slot names can be hidden blank nodes introduced by the
parser. A public projection never exposes them.

## Correctness

Let $G=(V,E)$ be the active directed graph for predicate $p$. A positive
prefix of length $k$ binds $x_0,\ldots,x_k$. Distinct slots can hold equal
RDF terms. A match requires a suffix from $x_k$ back to $x_0$.
Each prefix contributes one solution whenever the suffix exists, independent
of how many suffix walks there are. This is the distinction between fixed
sequences and arbitrary-length paths in [SPARQL 1.1](https://www.w3.org/TR/sparql11-query/#PropertyPathPatterns).

**Lemma.** A prefix matches exactly when every prefix edge lies within one
strongly connected component of $G$.

* If it matches, the prefix and return form a nonempty closed walk. When
  the suffix has length zero, the prefix alone is a nonempty closed walk.
  Every visited pair of vertices is mutually reachable by following that walk.
* If all its edges are internal, transitivity of component equality puts
  both endpoints in one component. Distinct endpoints have a nonempty
  return path. For equal endpoints the prefix already witnesses a positive
  return. This also certifies the reflexive case on active graph nodes.

Every vertex on a closed walk occurs as both a subject and an object.
Restricting the graph to the intersection of these sorted keys therefore
preserves every cycle and every matching prefix. It cannot create a cycle.
The iterative [Tarjan traversal](https://epubs.siam.org/doi/abs/10.1137/0201010)
used for the ordinary diagonal now retains the representative rank of each
cyclic component. A singleton qualifies exactly when it has a self-loop.
Different cyclic components can have a one-way edge between them. Merely
discarding acyclic vertices therefore still requires a return test.

Greedy order reads the first triple by increasing subject and object IDs.
All unbound scans are over the same predicate. At each later step only
the next link touches an already bound slot, so its bound interval cannot
be larger than any remaining full scan. Keeping source IDs sorted and
probing each component's target IDs in increasing order reproduces the
stable subsequence of accepted bindings. The iterative enumerator retains
every intermediate slot until projection. Two prefixes projecting to the
same visible terms still contribute two rows.

## Aggregation

For a single ungrouped `COUNT(*)` with no DISTINCT modifier, the ordinary
count pushdown gate also permits computing the aggregate directly. This
requires one unbound input row, a supported chain and a count request
whose entire inner algebra is that chain and its return test. The
`count` arm uses component enumeration for other row-producing requests.
No internal slot becomes an output variable. Let $I$ denote the internal
edge relation, and let $w_j(v)$ count length-$j$ prefix walks beginning
at $v$. Then

$$
w_1(v) = |\{u : (v,u) \in I\}|,\qquad
w_{j+1}(v) = \sum_{(v,u)\in I} w_j(u).
$$

Partitioning walks by their first edge proves the recurrence by induction.
The lemma certifies a return for every such walk. The aggregate is
$\sum_v w_k(v)$, with zero for empty support. It costs $O(k|I|+C)$
operations for $C$ cyclic vertices, using two unsigned 64-bit counters per
vertex after support construction. Overflow or reservation failure discards
the speculative aggregate. Ordinary evaluation can still hit its limits.
An eight-vertex complete graph produces $2^{63}$ at length 20 and rejects
overflow at length 21. The public count result is a single integer literal.

Strong connectivity and walk counting are established techniques.
The counting recurrence also fits the [FAQ framework](https://arxiv.org/abs/1504.04044).
The experimental question is whether verifying support before producing a
bag of fixed-prefix demands is useful in this executor. This is a
restricted case with homogeneous predicates and a returning path.
The paired scheduler addresses the more general case.

## Work and limits

Let $D$ denote the shared key count, $C$ the cyclic vertex count, $I$ the
number of internal edges, $k$ the fixed length, and $N$ the number of
matching prefix assignments before any later projection. The early join
uses $O(D+I+k)$ words of working memory plus its staged answer. Key
intersection uses forward and reverse seeks. Component search and support
extraction issue their own probes. Probe cost depends on the backing store,
including its cache state. The component sort adds $O(C\log C)$ work.

Once support is built, each internal edge has a continuation to every
larger length because every cyclic vertex has an internal successor.
Consequently every prefix of depth at most $k$ extends to an answer.
Each level of the enumeration tree has at most $N$ nodes. A depth-first
walk enumerates the bag in $O(kN)$ steps plus row construction and
projection. This bound concerns unprojected witnesses. It gives no
subquadratic guarantee for dense output and no bound on preprocessing
relative to a single indexed reachability test.

Stage growth charges the query budget for the old and new buffers before
allocation. Component search reserves both stacks and all marks before
traversal. An unsuccessful speculation releases staged state before
ordinary evaluation. Query cancellation unwinds the entire attempt.
`TL_CRJ_CLOSED_LOG` emits private per-dispatch JSON lines when set. They
contain link count, domain and SCC seeks, candidate and surviving vertices,
support seeks, internal or admitted edges, prefixes, answer rows and
fallback. `support_bytes` accounts for allocated ID, offset and destination
buffers after building the support. It omits temporary SCC and sorting
state, CRJ memory, output, process caches and allocator overhead.

## Independent check

The [HDT verifier](../bench/vldb/crj/reference/HdtClosed.java) checks the
pinned query shape with Jena, intersects dictionary domains by two scans,
enumerates two-link prefixes and tests each by complete reverse BFS. It
uses the separately mapped HDT and no TripleLight search labels or graph
IDs. The [receipt](../bench/results/crj-closed/independent.json) records the
92-row typed bag, query and source hashes, HDT hash, index hash and toolchain.
The reference and candidate both exploit the necessary endpoint condition.
Their graph access, cyclic certification and bag generation are independent.

```bash
python3 -B bench/vldb/crj/reference/closed_check.py "$hdt" result.json \
  --source "$wdbench" --tool "$java_tool" --index "$reverse_index" --heap-mb 768
cargo test --locked -p triplelight-exec --lib --features rdf-12 path::cycles
for mode in domain vertices components count; do
  TL_CRJ=meeting TL_CRJ_CLOSED="$mode" cargo test --locked --test query paths::closed
done
```

The finite test enumerates every directed three-vertex graph and all
slot assignments at lengths one through four, including sources and sinks
interspersed in key order. A separate transitive closure checks the ordered
bag. Further tests cover one-way edges between cycles, cancellation and
reservation release, inverse returns, projection, fresh intermediate terms,
named graphs, duplicate edges across merged graphs and overlay updates.
The SCC test checks mutual reachability for each retained pair in all
65,536 directed graphs on four vertices.

## Local feasibility

The [single-worker receipts](../bench/results/crj-closed/feasibility.json)
cover WDBench `paths/201` on `derived-55-v1`, 1,253,567,798 triples. The
original SELECT and a separate global count projection each ran twice per
worker. The query budget was 1 GiB and the disk cache cap was 512 MiB.
Two Rayon threads were available. Each arm used a fresh worker and a
60-second query deadline. No OS cache eviction was attempted. Other
local projects were active. The timings in these receipts are diagnostic
and do not support a speedup claim, a cold-cache comparison or a latency
distribution estimate.

| Arm | Embedded successes | HTTP successes | Observed outcome |
|---|---:|---:|---|
| Baseline `f30cb0c8` | 0/4 | Unmeasured | Query memory limit |
| Candidate, disabled | 0/4 | 0/4 | Query memory limit |
| Meeting scheduler alone | 0/4 | 0/4 | Query memory limit |
| Domain | 4/4 | 4/4 | Typed results agree |
| Cyclic vertices | 4/4 | 4/4 | Typed results agree |
| Internal edges | 4/4 | 4/4 | Typed results agree |
| Internal edges with direct count | 4/4 | 4/4 | Typed results agree |

The early [prototype receipt](../bench/results/crj-closed/prototype.json)
retains all five exploratory requests before the JSONL counters. It is
identified by binary hashes only. The candidate in the main table was
`ef755670424cbf2ed0b406cd70e9561fe4ed34d8`.

All active plans issued 228,445 calls to the sorted key seek interface
and found 34,743 common IDs. These logical calls do not count physical
edge reads or decompressed blocks.

| Plan | SCC seeks | Retained vertices | Support seeks | Retained edges | Enumerated prefixes | CRJ events |
|---|---:|---:|---:|---:|---:|---:|
| Domain | 0 | 34,743 | 75,997 | 17,604 | 18,587 | 5,398 |
| Cyclic vertices | 53,599 | 92 | 204 | 92 | 92 | 204 |
| Internal edges | 53,599 | 92 | 10 | 92 | 92 | 0 |
| Direct aggregate only | 53,599 | 92 | 10 | 92 | 0 | 0 |

The component plan and vertex plan had the same edge count on this
predicate. This case cannot measure removal of cross-component edges.
The [bridge and order controls](crj-closed-counts.md) isolate that effect.
The component plan can reuse a certified singleton loop without another
adjacency lookup. The retained support consumed 526,056 bytes versus
1,064,384 for the domain plan. The ID buffer retained its earlier
capacity. Those totals exclude the temporary SCC stacks and marks.

A second HTTP sweep used a single SELECT and count on each active arm.
At 2 MiB every request exceeded the query limit. At 3 MiB the domain
plan hit a capacity refusal at 16,384 distinct demands. The other six
requests succeeded. At 4 MiB all eight requests succeeded. An abandoned
speculation can spend substantial time before the ordinary fallback
returns a limit error. Tight-budget robustness and benefit on additional
predicates remain open questions. No arm is enabled by default.

## Local replay

Prepare the same graph and reference used above. Build `triplelight` in
release mode with the `server` feature, plus the embedded `wdbench-ids`
driver in `bench/vldb/wdbench` in release mode with `spool`. Set
`candidate` and `base` to their respective release directories. The
[probe](../bench/vldb/crj/reference/closed_probe.py) checks the original
typed bag, or an integer literal derived from the reference cardinality
for the controlled count query. It is separate from the full corpus
campaign.

```sh
probe=bench/vldb/crj/reference/closed_probe.py
ref=bench/results/crj-closed/independent.json
python3 -B "$probe" "$store" "$wdbench" "$candidate/wdbench-ids" "$ref" run-ids \
  --mode ids --include-count --baseline "$base/wdbench-ids"
python3 -B "$probe" "$store" "$wdbench" "$candidate/triplelight" "$ref" run-http \
  --mode http --include-count
for cap in 2 3 4; do
  python3 -B "$probe" "$store" "$wdbench" "$candidate/triplelight" "$ref" "run-http-$cap" \
    --mode http --include-count --repeat 1 --memory-mb "$cap" \
    --arms domain vertices components count
done
```
