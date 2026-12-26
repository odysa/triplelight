# One fully exhausted negative as a shared certificate

This offline oracle computes posting work for a directional reachability
filter with a common goal. It answers three questions.

1. How much work does a fixed first-negative policy pay in the given bag?
2. How much could the same one-certificate rule save if it chose the order
   of distinct demands with complete foreknowledge?
3. How much repetition would remain even after picking the best first root?

The optional multiple-certificate comparator permits **additional evidence**
and is separate from the first two comparisons. Nothing here changes
execution, enables a policy or requires an experimental engine build.

## Use

Run from the repository root with Python 3.10 or later.

```sh
python3 -B -W error -m unittest discover -s bench/vldb/crj/publisher -t .
```

```python
from bench.vldb.crj.publisher import evaluate

edges = [(1, 3), (3, 4), (4, 3), (2, 3), (2, 5), (5, 9), (6, 3), (6, 7)]
rows = [(x, 9) for x in (1, 2, 6, 3, 2, 7)]
result = evaluate(edges, rows)
assert result.accepted == (False, True, False, False, True, False)
assert result.plain.events == 25
assert result.fixed.publisher_rows == (0,)
assert result.fixed.work.events == 15
assert result.best_one.publisher_rows == (2,)
assert result.best_one.work.events == result.distinct.events == 14
```

The first root pays for the cycle at 3 and 4. The next root can skip 3
and still win through 5. Root 6 would also cover the sink 7, saving a
later list end. The two occurrences of root 2 keep both row positions.

### Inputs and outputs

- `edges` holds the stored ordered pairs for one predicate in one immutable
  graph. Repeated edges collapse. Nonnegative integer labels stand for
  ordered IDs. Their order determines the successor order and can change
  event counts. For a physical comparison use the actual dictionary order.
- `pairs` is a nonempty materialized bag of two fully bound variable columns
  in actual input order. Use `reverse=True` to exchange root and goal,
  and `inverse=True` for an inverse path. The stored arcs are transposed
  if exactly one flag is true. All oriented goals must agree. A syntactic
  constant, same-column filter or streaming producer is outside this model.
- `plus=True` requires a nonempty path, including for equal endpoints.
  With `plus=False`, identity requires membership in the active graph
  domain. `domain` adds nodes incident to other predicates. For an absent
  predicate pass `predicate_known=False` and no edges. This resolves any
  remaining queries without charging a posting. A known empty relation
  can instead pay empty-list ends.
- `accepted` is the mask in original row order. Each distinct oriented
  root is resolved once. Each plan's `publisher_rows` uses zero-based
  **first occurrence** positions in the original bag. For an optimized
  plan, process these distinct roots first and the other roots in their
  original relative order, then replay the original bag.
- `plain`, `distinct` and each plan's `work` give edges, list ends and
  their sum in events. Minimize **total events**, then maximize the
  number of publishers within the limit, then choose the lexicographically
  first tuple of publisher positions. Two plans can pay the same total
  with different edge counts. For example, one test ties 8 edges and
  8 ends with 7 edges and 9 ends.

## Evidence and event accounting

Each search uses FIFO breadth-first traversal. Expand a vertex at most
once per root. Charge one event for every delivered neighbor, including
revisits, and one per delivered list end, including empty lists. Stop
immediately on the first direct arrival at the goal. A nonempty return
to the origin can win before deduplication. Otherwise pay to exhaustion.

In the fixed policy only the first exhausted negative search between
**distinct** endpoints publishes a certificate. Its origin and every
discovered vertex form a closed set C excluding the goal. Publication
requires the entire search, even if an earlier subgraph is already closed.
A negative nonempty self-query cannot publish because its own vertex is
the goal. Neither an identity check nor a missing predicate publishes.

Every later search skips any pending member of C at its posting boundary,
at zero posting cost. It continues all other branches. An edge entering C
from outside is paid. There is no opposite traversal, interleaving between
roots, positive relay, partial-prefix publication or reuse of pruned roots
as complete closures in the single-publisher model.

```mermaid
flowchart LR
  subgraph Policy
    D[Distinct demands] --> F[First eligible exhausted negative]
    F --> C[One immutable closed set]
    C --> S[Skip covered postings and continue other branches]
  end
  subgraph Oracle
    P[Ordinary directional prefixes] --> A[Completed postings and winning ranks]
    A --> B[Fixed order savings]
    A --> G[Gain of each possible publisher]
    G --> O[Best first root]
    A --> U[Distinct paid cells]
  end
```

## Why a one-publisher optimum is computable without searching orders

Let Pᵢ be the ordinary, unpruned word of charged events for distinct
demand i. A posting cell is keyed by vertex and previous neighbor, with
a common list-start marker. The graph, predicate and orientation are fixed.

**Projection.** Delete from Pᵢ all events at vertices in a previously
published C. This is exactly the charged word of the pruned search.
Project the two visited sets and FIFO queues onto vertices outside C.
Expanding an inside vertex can never add an outside vertex or reach the
goal. Each next outside expansion therefore encounters the same list
and enqueues the same fresh outside vertices in order. This induction
also preserves a positive hit partway through a list. A single skip
may erase many future expansions.

**Distinct cells.** The publisher paid every posting in C in full.
Consequently the erased cells are still present elsewhere in the batch.
The union U of paid cells is invariant under the skips and the order.
With a common goal a posting either always completes when expanded, or
always ends on its winning neighbor at the same rank. This lets the
oracle count U without retaining individual cells.

**Selection.** Let E₀ be the sum of the unpruned word lengths. For
vertex v, let f(v) count the unpruned words delivering its list end and
let L(v) be its oriented degree plus one. Any vertex in a candidate
negative closure can only contribute complete expansions, since no
neighbor of that vertex can be the goal. For eligible root s define

    gain(s) = Σ over v in C(s) of (f(v) − 1) L(v).

The fixed policy subtracts only the covered expansions strictly after
the first publisher. Earlier positive searches can already have paid
the same cells. For a free choice of order, publishing C(s) still costs
one expansion of every member. No order using s can save more than
gain(s), and placing s first attains it. Hence

    E₁* = E₀ − max_s gain(s),     with empty maximum zero.

The root with the largest closure can have zero gain if none of its
postings recur. Choosing a root first also differs from publishing it
in the fixed order. An earlier positive prefix can pay for a posting
that would be skipped had the same negative root run first.

The difference between fixed work and E₁* measures loss due to ordering.
The difference between E₁* and |U| measures repetition left by the
evidence restriction. For example, if every root hits the same hub
leaf, no negative publisher exists and shared prefix costs can remain.

After reading the domain and building sorted adjacency, the basic oracle uses expected
O(number of input rows + E₀) hash and arithmetic operations. Every
candidate closure is bounded in size by the corresponding plain word.
The total retained closure incidence can reach O(E₀). Selection uses
offline answers and counts from ordinary prefixes. This oracle does
not provide a cheap causal selection policy.

### Positive-gate control

Each of n distinct roots has two outgoing edges. One leads to the common
hub with h terminal children. The other begins a private three-edge
chain. Exactly k chains end at the goal and the rest end at distinct
private sinks. No other vertices or edges are shared.
When the hub sorts first, write C=2h+1 for its full cost and
P=8n−2k for total private cost. A positive private branch stops two events
earlier than a negative. Suppose the first negative follows a positive
prefix of length a (possibly zero). Then

    E₀      = P + nC
    Efixed  = P + (a+1)C
    E₁*     = |U| = P + C.

With all positive roots Efixed=E₁*=E₀. If the private neighbor sorts
first, an unpruned winning branch hits before the h hub sink ends.
Its shared cost falls to h+1. The tests cover both orders on all
sixteen positive subsets for four roots. An unrelated first negative
costing one end can also prevent useful publication entirely. With n
all-negative gates this yields 1+n(C+8) versus 1+C+8n in the best order.

## A different comparator with composable certificates

Set `composable=k` to enumerate an exact small-instance comparator.
The default omits it. This comparator allows an exhausted pruned negative
between distinct endpoints to add its reached vertices to previously
published evidence. The union is closed because every skipped exit
already belongs to a closed proof. It retains that evidence without
eviction. The single-publisher rule does not permit this update.

For selected roots S, apply the previous gain formula once over the
**union** of their unpruned closures. Placing all selected roots first
pays each covered posting exactly once. Inductively the retained set
after each selected root equals the union of their ordinary closures.
Indeed any omitted suffix of a path starts in the previously covered
set and stays there. A newly covered vertex must therefore be reached
and paid by the first selected root whose ordinary closure contains it.
No order can avoid that first payment. The outcome depends on the
selected set alone once it has been moved ahead of other demands.

This is weighted maximum coverage with nonnegative weights. With m
eligible roots, every selection of at most k can be extended to exactly
min(k,m) without increasing its event cost. Even a fully covered distinct
negative may publish a redundant certificate with zero marginal cost.
The oracle therefore enumerates only the subsets of that size.
For k=0 the result equals plain work with no publishers. For k≥m the
only candidate is the full eligible set. Intermediate sizes can have
exponentially many candidates. Use small inputs.

### When can every repeated delivery be removed?

Let H be the union of selected closures, possibly empty. For each
winning posting v, let h(v) count the unpruned words stopping there
and let r(v) be the one-based rank of the goal in its list. For a
plan that processes selected roots first, the exact residual is

    E(H) − |U| = Σ over winning v of (h(v)−1) r(v)
              + Σ over completed v outside H of (f(v)−1) L(v).

Each winning prefix remains payable because no negative certificate
can contain its vertex. Each uncovered completed posting also keeps
all of its original payments. All covered postings are paid once.
Thus |U| is attainable exactly when no winning posting repeats and
the selected closures cover every repeated full posting. Even unlimited
slots cannot cover a repeated hub visited only on positive paths if
no eligible negative reaches it.

### Selection can encode vertex cover

For a loopless undirected graph on N vertices and M edges, create one
negative root per vertex and one terminal sink per edge. Each root
points to all its incident sinks. Give every root the same unreachable
target with a self-loop, keeping the predicate present even for M=0.
Then E₀=N+4M and |U|=N+3M. Every covered sink saves one end. A choice of
up to k publishers attains |U| exactly when a vertex cover of size at
most k exists. The construction also works with parallel edges by
using a distinct sink for each edge.

The strict greedy control has two edges each between (1,2) and (1,3)
and one each between (2,4) and (3,5). Root 1 uniquely maximizes first
gain. Taking it first prevents two slots from covering every edge.
Roots 2 and 3 together cover all six. Plain, best single, greedy two
and exact two cost 29, 25, 24 and 23 events respectively.

## Verification boundary

The tests use an independent live FIFO with actual skips, a ledger keyed
by previous neighbor, and a separate strict transitive closure. They
enumerate all 512 directed graphs on three active vertices including
self-loops, three goals, both closure types and six orders, for 18,432
orders under each of the one- and two-publication rules. They check the
projected events in order, including list ends, plus the residual identity.
With only three vertices, at most two roots are eligible. To exercise
competition between pairs the tests also enumerate all 4,096 relations
from four roots to three sinks. They replay all 65,536 subset choices,
including smaller cardinalities, and compare optimal costs and tie
decisions at every limit from zero through four. Other fixtures cover
reverse and inverse orientation, repeated arcs, duplicate bindings,
absent predicates, inactive terms and private hits.

The identities concern the stated evidence rule. They use ordinary BFS
and weighted maximum coverage. They make no claim about worker dispatch,
memory, I/O, elapsed time or priority for the underlying algorithms.
