# Choosing a reachability demand before choosing a direction

Should a join answer the first input pair immediately, or first resolve
another pair that could help it? This experiment allows reordering of
**proofs** within one already materialized SPARQL bag. It retains every
row, payload and duplicate until the last answer is known. A retrospective
verifier chooses arbitrary proof orders with perfect information. The
online algorithm sees only its own cursor prefixes and the demands.

[Formal model and bounds](crj-posting-oracle.md#blind-scheduling-across-demand-orders) ·
[Arbitrary-order oracle](crj-posting-oracle.md#an-exact-arbitrary-order-oracle) ·
[Executed witnesses](crj-posting-oracle.md#executing-the-optimal-witnesses) ·
[Counter ledger](../bench/results/crj-posting-oracle/sink/)

```mermaid
flowchart LR
  subgraph Before
    A[Bag of bindings] --> B[Next pair in input order]
    B --> C[Check earlier verdicts and advance cursors]
    C --> D[Mark matching input rows]
  end
  subgraph After
    P[Bag of bindings] --> Q[First occurrence per distinct demand]
    Q --> G[Explore live contacts]
    G -->|Proof found| V[Commit one sign]
    V -->|Unresolved pairs| G
    G -->|First SCC to finish| R[One step per oriented root]
    R --> G
    V -->|All proved| H[Replay original bag in order]
    Q -->|Capacity refusal| F[Discard speculation and retry original plan]
  end
```

## Execution contract

Use `TL_CRJ=sink1` or `sink4` in a fresh process. Each number is the
maximum number of non-self neighbors inspected on each seed list.
The rules for positives, complete negative cuts, inverse paths, empty
lists and nonempty returns are those of the [fixed-order proof system](crj-chronological.md).
A pending demand may affect scheduling. Only a finalized verdict can be
a premise. A missing demand supplies neither a link nor a negative fact.
This distinction prevents circular reasoning on directed cycles.

The [scheduler](../crates/triplelight-exec/src/path/crj/search/sink.rs)
uses an iterative depth-first traversal. Numeric ordinals survive table
growth. Each frame sees a stable graph. New work or a committed proof
invalidates the traversal. Per-pair arrival markers retain the proof
that two earlier discovery prefixes were disjoint. At the next visit,
an intersection must involve a new discovery on at least one side.
This avoids rescanning both old prefixes. The independent model always
rechecks the whole intersection.

When no proof is available along the current traversal, the first
strongly connected component to finish has no unprocessed outgoing
dependency. For this component only, deduplicate cursors by root **and**
orientation. Advance every selected cursor by one event, even after a
decisive first step. The `solo1` and `solo4` variants continue a singleton
through successive rounds while its live contact list stays empty.
They restart on a new live dependency. Continuation can change the
order of later proofs.

The query budget covers the live input, cursor and visited state, pair
table, result bits, DFS frames, current links and per-role deduplication.
The first-occurrence table has one key per distinct pair already in the
bag. This does not remove an upstream Cartesian expansion. Streaming
producers cannot use this future-demand policy. Allocation failures
precede mutation of the bag. A retry's additional work is outside the
bound below. All modes are opt-in.

## What is competitive

For width `w` let OPT be the minimum number of directional prefix
deliveries over **all chronological proof orders** in this language.
A delivery is one neighbor or one end-of-list token for a particular
oriented root. Let `R` be the number of rounds and `D` the maximum
number of distinct oriented roots advanced in a round. The online work
`E` satisfies

\[
 R \le \mathrm{OPT} \le E \le D R.
\]

Take the first member of the current sink in an arbitrary feasible
offline order. If its chosen prefixes were already available, each
earlier contact used by its proof would be either finalized online or
a live outgoing dependency of the sink. In the latter case it would
itself belong to the sink, contradicting first membership. In the
former case the scheduler would already have a proof. Thus the
offline plan needs a next token from this round. The round consumes
every offered token, so later charges are disjoint. The online order
itself gives the upper witness.

Singleton rounds have `D = 2`. The [hidden exit family](crj-posting-oracle.md#hidden-exit-lower-bound)
shows why a general two-competitive claim for this algorithm would be
incorrect. The bound concerns prefix work, with additional CPU time for
dependency exploration and no bound on disk latency. A more expressive
proof language can also invalidate this lower bound.

## Exact comparator and observations

[The offline search](../bench/vldb/crj/postings/ground.py) starts with a
relaxation granting every demand its correct sign. A cut proposes a
prefix allocation. Propagating only grounded proofs either constructs
an order or identifies an unresolved dependency cycle on which to
branch. For every winning plan a [second interpreter](../bench/vldb/crj/postings/ground_replay.py)
reopens cursors and executes the specified lengths and proof order.
The 20 verified optimum costs include no charge for finding that advice.

| Width | Fixed-order optimum | All-order optimum | Paired on the optimum's order | Online sink | Online / optimum | Continued singleton |
|---|---:|---:|---:|---:|---:|---:|
| 1 | 361,926 | 346,080 | 566,334 | 561,578 | 1.6227 | 561,918 |
| 4 | 352,586 | 331,394 | 542,252 | 541,232 | 1.6332 | 541,288 |

The table pools ten WDBench batches on 1,253,567,798 triples. Each
ratio divides two sums. Every individual ratio in this sample was at
most two. The online schedule used fewer events than paired traversal
on these particular optimal directional permutations. Fixing a
permutation still leaves a choice of prefix lengths. The two objectives
can therefore disagree.

The [sink worker](crj-posting-oracle.md#independent-sink-replay) and
[continuation worker](crj-posting-oracle.md#continuing-through-a-singleton)
matched independent HDT answers on all 50 and 70 local embedded attempts
respectively. None fell back. Width-four sink saved 30,532 events over
the fixed order, of which 26,686 came from `c2rpqs/143`. All 112
multi-member rounds occurred on that query. Increasing width from one
to four added work on `129` and `133`. Continuing singletons cut
width-four contact probes from 3,531,283 to 271,941, but added 56
deliveries overall. These results measure work on a selected subset.
They do not establish faster end-to-end execution.

## Relation to prior work

[Tarjan's SCC algorithm](https://doi.org/10.1137/0201010) supplies the
traversal. Completing dependent subgoals together has precedent in
[Sagonas and Swift's SLG-WAM](https://www3.dcc.fc.up.pt/~ricroc/aulas/0708/atdmlp/material/paper_slg_wam.pdf).
[Na and colleagues](https://arxiv.org/abs/2111.06918) also share
reachability work through graph reduction. Here vertices of the
dependency graph are demand pairs. Its edges are exposed by partial
prefixes. The experiment addresses adaptive selection of these tokens
and comparison to a feasible proof order. It makes no priority claim
for SCC discovery, tabling or graph reduction.

See the linked proof sections for the finite enumeration, hardness
conditions, private-input regeneration and public report commands.
