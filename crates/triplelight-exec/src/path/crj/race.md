# Ordered common-goal reachability with one rolling frontier

These are opt-in diagnostics on one fully bound batch, one immutable
predicate and graph, one direction, two distinct endpoint columns and one
common goal. The paired modes use a single persistent opposite search.
All three discard each selected search's visited records after its last
use. The root directory retains the census. The verdict table handles
duplicates and the certificate table retains its own vertex and owner IDs.
No search can export a partial arrival set to another operator.

```mermaid
flowchart LR
  B[Bound bag] --> D[First occurrences]
  D --> A[Selected FIFO]
  C[Published negatives] -->|skip complete postings| A
  A -->|exhausted distinct endpoints| C
  D --> R[Shared opposite FIFO]
  A --> V[Verdict on current pair]
  R --> V
  V -->|reuse after decision| A
  V --> O[Original bag order]
```

## Controls

Use a fresh process for every setting of `TL_CRJ`. Replace the
`-forward` suffix by `-reverse` for batches sharing a source. Inverse
steps also transpose the underlying graph.

| Requested mode | Selected-side retention | Opposite side | Extra proof |
| --- | --- | --- | --- |
| union-forward | All roots | Idle | Full negative closure |
| union-rolling-forward | Current root | Idle | Same |
| union-paired-forward | Current root | Persistent | Opposite terminal |
| union-meeting-forward | Current root | Persistent | First common discovery |

The existing `union-paired` mode has a different contract for sharing
posting cells. Here the common goal is mandatory. Use the plain forward,
reverse, heuristic, independent, paired and meeting controls on the same
batches. Comparing just the two forward searches misses a potentially
much cheaper traversal from the goal.

An eligible negative publishes its origin and all discovered vertices
only at **selected-side exhaustion**. Every skipped posting already has
an owner that completed an eligible negative. Closure follows by induction
on publications. A self-pair never publishes, even on a failed positive
length return. A zero-length answer uses active graph membership. A missing
predicate cannot publish. A completed opposite search may determine the
answer at once, including on later pairs. Its verdict gives no permission
to insert an unfinished selected search into the table.

Each paid round delivers one event per participating side in global
forward then reverse order. A selected search may first skip any sequence
of already certified postings. A final skip needs no paired round. Once
started, a paired round completes both deliveries. Check direct positive
answers first, then exhaustion, then optional meeting. Each new selected
search starts with an empty positive-length discovery set. Only an
arrival in this round can create the first intersection, even with a
previously advanced opposite cursor. Joining two nonempty paths is valid
also on a self-pair. The two endpoint arrival tests handle paths that need
just one side.

## Price of directional uncertainty

Charge each returned edge and each list end one unit. Free skips, hashing,
membership tests, allocation, duplicate replay and scheduling remain real
costs outside this objective. The statements below concern completed
batches with sufficient memory, deterministic FIFO orders, unbounded
retention of the **negative table** during the batch and no eviction.
They imply no bound for elapsed time, decoded bytes or resident memory.

Orient the batch so the selected side visits distinct origins in first
occurrence order. Remove trivial verdicts first. Let R be the shared
opposite traversal up to exhaustion. Let Fᵢ be the single-direction
selected search at origin i with the closure of all earlier publishable
negative origins available at no per-lookup charge. Its sequence includes
free boundary skips at their earliest possible point. Never share a
positive's frontier.

For each integer prefix r of R define fᵢ(r) as the fewest paid events of
Fᵢ that prove i, given the whole prefix r. Exhaustion on either side,
including selected exhaustion by free skips, suffices. A direct positive
on either side suffices. In the meeting variant an intersection of
positive-length discoveries also suffices. Thus fᵢ(r) is nonincreasing.
An early successful prefix costs zero selected events when R itself
already proves the pair. The selected side can take its own full search
if necessary.

**Ordered optimum.** Require publishable negatives to be completed in
input order, with no anticipatory publication to earlier origins. Count
each selected delivery separately and each opposite delivery once. The
minimum event price equals

    min over r of [ r + sum over i of fᵢ(r) ].

To see this, fix r below exhaustion. A negative cannot be discovered
positive or settled by a meeting. R has no negative proof until it
exhausts. Therefore every publishable negative still exhausts on its
selected side. Skipping or terminating a positive early changes no
subsequent closure. The selected streams defining fᵢ are exactly the ones
available in the specified order. At r equal to exhaustion every pair is
already settled. Every solution pays at least the displayed sum at its
chosen r. Taking R first, then the indicated selected prefixes in order,
attains it. This is a prefix comparator. It cannot look ahead in the graph
to refute a demand for free.

**Paired bound.** For any r, at most r rounds occur while R is advancing
through that prefix. If the operator stops sooner, this alone suffices.
Otherwise each remaining origin i, including the active one, can use at
most fᵢ(r) further paid rounds. The shared cursor only advances. Its
proofs persist. The selected stream and preceding negative closures agree
with the reference until R exhausts. Free trailing skips can resolve an
origin before the next round. Therefore the algorithm spends at most

    2 × [ r + sum over i of fᵢ(r) ]

events. Taking the minimum gives factor two for each matching comparator,
including meetings when enabled on both sides. One nontrivial demand
with an immediate successful first edge gives optimum one and requires
both deliveries in the first paired round. The factor is tight for this
scheduler. It does not establish a lower bound on every online algorithm.

**Why the order matters.** Give many positive roots two children, a
shared dead vertex and a private length-three suffix to the goal. Give
the dead vertex h sink children. A last negative origin is that very
vertex. Ordinary BFS pays its h outgoing edges for each early positive.
Add enough unrelated predecessors of the goal, ordered before the useful
predecessors, to keep the opposite search unhelpful throughout the online
run, even for meeting. Publishing the negative first pays its closure once
and leaves constant selected work per positive. With h and the number of
roots growing together, the ratio to this reordered comparator is
unbounded. Replaying the output bag in input order does not itself prevent
the offline schedule from reordering search work.

## Memory and verification

The rolling role retains scratch capacity for the largest selected
discovery set seen so far, including hash capacity. It also retains
per-origin cursor descriptors. The opposite discovery set, origin and
verdict directories, full certificate union, row selection and optional
trace are charged separately. A growth transition can temporarily require
both allocations. Reusing storage can increase clearing cost. A refusal
or cancellation abandons the whole speculative batch before rewriting
input rows. The memory claim does not bound the full certificate table.

Run `cargo test -p triplelight-exec --lib path::crj::tests::race`.
The three-node test compares the replayed bag against transitive closure
and checks the ordered direct price against independent opposite
singletons. It does not by itself check the smaller meeting price.
Private v7 traces use the v4 skip tuple. Use the explicit strategy field
to distinguish the three schedules. The event list records both sides
of paid paired rounds. A zero-event verdict may still have a skip record.
Keep instrumentation and timing in different workers.

## Attribution

- [Koufogiannakis and Young, Corollary 1](https://www.cs.ucr.edu/~neal/publication/Koufogiannakis13Greedy.pdf)
  supplies the general online covering result. The two-role factor is
  established theory. The argument here identifies when pruning by
  endogenous negative proofs preserves fixed streams for that comparison.
- [Cheng, Yu and Ding](https://www.microsoft.com/en-us/research/wp-content/uploads/2016/02/dasfaa07multijoins.pdf)
  study multi-reachability query planning.
- [Then et al.](https://db.in.tum.de/~kaufmann/papers/msbfs.pdf)
  share traversal work across concurrent breadth-first searches.
- [Hanauer, Henzinger and Schulz](https://eprints.cs.univie.ac.at/6935/1/Even_faster_reachability_in_large_graphs.pdf)
  use reachability tests to prune a bidirectional search. Pruning by a
  negative subquery is an established technique.
