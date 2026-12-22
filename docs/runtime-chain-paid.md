# V38. What can a traversal selector learn from the first postings?

Consider the [four source-mask schedules](runtime-chain-layers.md).
F is asynchronous FIFO, B is layered BFS, A and C are their variants
after closing the induced source graph. Each transmits the same reachable
source bits and all use the same vertex order on first discovery. The
comparison counts vertex posting passes, with the same nonnegative
weights, full scans, fixed source and neighbor order and no early
termination. All four schedules include the first q source scans.
The bounds below price the **entire** chosen schedule against the
least expensive of the four, including those initial scans.

## A reversible decision

Run the first q FIFO pops, exactly once each. At their end, a seed
might be back in the queue. Write P_i for the bits sent by seed i
on its first pop, R_i for the bits waiting to reactivate it, and

```text
H = union of the R_i
h = cardinality of H.
```

This is a union of source bits, independent of the number of pending
seed vertices. Compare `2(1+h)` to q. Continue F on the small side
including equality. Otherwise close the seed graph and continue A.
No nonseed posting is consulted when choosing.

The initial scan gives enough information for either continuation.
The relation represented by columns `P_i ∪ R_i` contains each
one-step seed edge and is contained in the reflexive transitive
seed closure K. Indeed each seed sends its own bit on the first scan
and everything already sent or pending at a seed followed a path
internal to the seed graph. Closing these columns therefore gives
exactly K. Replace the seed masks by their K columns and delete the
pending seed entries. Each nonsource in the queue has the union of
P_i over direct seed predecessors i. Expanding those bits by K
reproduces the union of the corresponding K columns. Each predecessor
already contributes its own bit and transitivity prevents adding
anything else. The relative order of nonsources is unchanged. The
result is exactly the state of A after its initial seed scans. Delaying
seed reductions until this decision preserves source weights. The
different queue orders affect neither the hidden multiplicities nor
the terminal bag.

**Pointwise guarantee.** For every vertex v at which A costs one pass,

```text
F(v) ≤ 1 + h.
```

Every bit reaching v must belong to the first A mask. That bit was
initially available by a seed alias followed by a path increasing in
first-discovery order. Any bit outside H reached all its aliases on
their first pops. To see this, start with the initial seed bit and
follow a witnessing seed path. If any first scan sends it to a seed
whose first pop missed it, that bit must still be pending there.
Such a bit lies in H. Consequently the bit follows the same increasing
suffix to the first F pop at v. Each further F pop requires at least
one distinct bit from H, as claimed.

If the comparator pays once at v, A also pays once by V37. If it
pays more, q total pops bound any schedule there. Thus the rule is
`max(1,q/2)`-competitive pointwise. This matches the deterministic
lower bound below. The conditional inequality is tight for
`0 ≤ h ≤ q−2`. Use Earliest with h+2 active sources, delete D's edge
to T and add q−h−2 isolated seeds with self loops. The h private
sources all send back to T. Removing D's return does not affect its
direct contribution to v. F pays h+1 there, while A pays once. For
h=0 the same construction has only T and D as active sources.
The gate is therefore sharp among rules that continue F based only
on h whenever `1+h > q/2` in this range. At h=q−1 the original
Earliest has F=q−1, A=1 for q≥3.

## Information available for schedule choice

Even a selector that can retain and choose any of the four
post-prefix states does not improve the worst-case V37 value before
seeing the graph. This statement includes knowledge of the entire
ordered seed postings, the complete labeled in- and out-degree
vectors and any fixed number of first and last entries of every
ordered adjacency list, in both directions. More strongly, let N
be the number of vertices and fix q. Allow `o(N)` extra adaptive
queries before the decision. Each query may read any complete
outgoing list, a single rank or successor from an incoming list, or
a count on a contiguous range of either list. The extra information
can be free. The lower bound still holds if the learner is credited
all repeated work on any `o(N)` chosen vertices.

The graph is fixed before the learner's randomness. The learner
chooses one of F, B, A and C for the whole traversal. This model does
not include an unrestricted aggregate of unseen IDs, unlimited complete
reverse scans, changing schedules during execution, or a different
reachability algorithm that bypasses postings.

For any q≥3 the deterministic competitive ratio is q/2. The randomized
ratio against an oblivious graph equals

```text
(q²−2)/(3q−4)                                  when q = 3 or 4
(2q³−7q²+4q+2)/(5q²−19q+16)                   when q ≥ 5.
```

At q=1,2 choosing A suffices for ratio one. The V37 upper bounds
apply unchanged, since the selector may ignore the additional
information. It remains to exhibit the indistinguishable lower bounds.

## Four completions of one observed graph

Here is a [generator](../bench/vldb/chain/shadow.py). Take q sources in
order `U_1=T, U_2,…,U_m, A, D` where `m=q−2` and the letter A in
this list denotes a vertex. Every other source points to T, D points
to A and D points to the common target v. All direct source edges
from the four descriptions below occur simultaneously. Each world
uses a private set of intermediate vertices. Only its continuation
edges are active. Inactive edges lead to a dead sink. Erasing inert
entries from a queue does not affect the remaining arrival sequence.

| World | F(v) | B(v) | A(v) | C(v) |
|---|---:|---:|---:|---:|
| Fan | q | 2 | q | 2 |
| Chain | 1 | q | 1 | q |
| Split | 2 | q | q−1 | q |
| Earliest | q−1 | q | 1 | q |

* **Fan.** Use the V37 q−1 private paths of length q+1 and D's
  ordered shortcuts. Assign shortcut ranks 2 through q to sources
  U_2,…,U_m,A,T in this order. D puts v before these shortcuts.
  All private starting vertices have entered the queue before
  D. T has the latest arrival, so sending additional bits on its
  path cannot merge any earlier arrivals. The extra D-to-A bit has
  already reached v directly. The private distances stay equal.
* **Chain.** Place the q−1 non-D sources on successive entrances to
  a chain ending at v. First entrances are queued in descending
  distance order. T has the longest suffix. Its extra aliases cannot
  reduce another source's distance, and each FIFO sends all bits on
  the first pop of v.
* **Earliest.** Use the corrected V37 construction, with T first and
  A as the final private source. D puts the shortcuts along T's path
  before v. D's additional edge to A cannot change its direct earlier
  arrival. The extra pulse from reactivating A is inert at v.
* **Split.** Use a chain `x_1 → … → x_m → v`. A points to all x in
  increasing order. Each U_j enters `p_j → b_j → y_j → x_j`. D points
  to the b vertices in *descending* j before its arc to A. Each p
  vertex fires before its b vertex, so the b vertices carry the private
  bits in reverse order. The x vertices also precede the b vertices,
  sending A to v. In F the backward arc reactivates A, queuing a
  second pass through x in increasing order behind the y vertices.
  These y vertices supply every private bit before that pass. The
  extra reactivation of T can only supply additional copies of bits
  already sent by the private sources. It follows the p_1 route
  behind that first p_1 pop. In the closed FIFO the y vertices
  themselves queue x in descending order. T's aliases travel on the
  latest private path, so they cannot collapse the separated arrivals.
  The true and effective distances are 1, 2 and `5+m−j` for j=1,…,m.
  In both FIFOs the initial direct and chain arrivals merge into
  one pop of v.

## Hiding the active continuation

Build L copies of the private vertices and their direct source arcs.
The copies share the q sources and v. Order all the b vertices before
the seeds, the Earliest shortcuts before v and the Fan shortcuts
after v. Within each copy preserve the indicated orders. For a
possible continuation edge `u → w` give u a consecutive, unreachable
twin u+1. If the edge is active, send u to w and its twin to a local
dead sink. If inactive, exchange the destinations. No vertex has
two such outgoing switches. All affected rows have equal lengths in
both directions. To expose any fixed number of equal extrema, add
that many inert low and high neighbors to every switched source and
that many inaccessible low and high predecessors to every possible
destination. The two padding sets are separate. Exactly one copy is
active with one of the four continuations.

Compare this graph to the all-dormant transcript. Reading an outgoing
row inspects at most one copy. In a reverse posting a switched pair
occupies one fixed rank. An incoming rank query therefore sees at most
one copy. A successor request can straddle a pair and then inspect the
next one. A range count can only see the pairs at its two boundaries.
Thus b adaptive requests along the dormant transcript inspect at most
2b copies. This holds for each fixed coin sequence. With a uniformly
hidden active copy the probability of leaving the dormant transcript
is at most `2b/L`.

Attach a directed unary tail of M new vertices to v. Every vertex on
it has the same number of passes as v. A fresh pulse is sent to the
sole successor, which is queued before any later reactivation of the
sender. Induct along the tail. The statement also follows by shifting
all finite distances for layered schedules. For fixed q and padding,
the remaining graph costs `O(L)` under unit passes, edge visits or
seeks with terminal misses. Take L proportional to a small positive
fraction of N, then let N grow. For `b=o(N)` the exposure probability
vanishes. Crediting `o(N)` vertices cannot remove more than `o(N)`
tail work, since q is fixed. Finally shrink that positive fraction to
zero. The tail dominates and the ratios approach the table's values.

For a deterministic chooser, take an untouched copy and whichever
completion is worst for the choice on the dormant transcript. Fan
gives q/2 for either FIFO and Chain gives q for either barrier. For
randomized choice, independently choose the continuation with the
V37 dual probabilities over Fan and Chain for q≤4, or Fan, Split and
Earliest otherwise. The dormant decision is independent of this draw.
Changing the behavior on the exceptional exposure event alters the
expected target ratio by at most `2qb/L`. The V37 dual lower bound
therefore applies in the limit. At least one fixed graph attains a
ratio arbitrarily close to it. ∎

## Fixed validation plan

The generator was developed interactively using small graphs,
including a pilot with up to 12 sources. The following public roster
is fixed before implementing the adaptive Rust arm. It is a mechanism
comparison with designed failures and synthetic held-out random
controls. It estimates neither workload prevalence nor latency.

* Reuse all 15,872 tiny V37 source orders. Check every h from 0
  through q−2 for widths 3 through 32 on the exact-delay family.
  For selected widths verify all four continuations in both positions
  of a two-copy graph, both degree vectors, sentinels, switched
  rank locality and all unary-tail pulse counts.
* Compare the four earlier schedules and the paid choice on each of
  895 graphs. Include the 301 former witnesses, 240 common-prefix
  variants, 234 delay cases around the decision boundary, 30
  forward-only chains and 90 deterministic cyclic controls. Retain
  all 4,475 trials. Verify each support mask, activation count, work
  counter and charged byte. Account for the cost of observing the
  prefix even when closure is declined. Use the same isolated
  synthetic cut as V37. No WDBench arm is added or changed.

## Native implementation

Paid observations have long guided graph traversal. For example,
[Beamer, Asanović and Patterson](https://scottbeamer.net/pubs/beamer-sc2012.pdf)
switch between top-down and bottom-up BFS. Our rule keeps the
direction fixed, compares two initial source relations and needs a
reversible representation of one shared FIFO prefix. Its bound
concerns complete posting passes within this restricted comparator.


Before

```text
supplied mode ─┬→ ordinary FIFO
               └→ capture one-hot contacts → close → propagate
```

After

```text
explicit PaidFifo
      ↓
q source scans and direct arrivals
      ↓
record P, pending R, bitwise union H
      ├→ restore P and leave the queue untouched
      └→ close P ∪ R and remove only seed reactivations
                               ↓
                         ordinary FIFO
```

The first scans use the same low-plane source tags as V37. A source
that has not yet popped receives its earlier neighbors' bits in the
local source columns. An already popped source queues any fresh return
bits in its own existing pending word. The H accumulator is updated
by a word OR, so repeated receipts of one bit count once. A group uses
the same 32-byte cells, one intrusive queue and at most 272 bytes of
explicit local contact state. The synchronous and asynchronous
controls and the WDBench roster keep their earlier policies. A single
source bypasses the decision in native execution because its
continuations are identical.

Both outcomes pay the q source setups, one test per source adjacency,
one decision operation and q installed source masks. With closure,
also count q checks of pending source entries, q² matrix cells,
one inspection per queued vertex including removed entries, and
one expansion per applicable direct bit in the retained frontier.
All incidence and queue bookkeeping within a word operation are
included in that operation. The distinct-returned-bit count is an
observation, excluded from the work sum. Speculative memory refusal,
overflow, cancellation and incomplete work still publish no partial
answer. The complete source-order tests cover each individual work
cap on a strongly connected example, including refusals partway
through the matrix.

## Results and limits

The [finite certificate checks](../bench/results/runtime-accounting/chain/paid/checks.json)
validated all 15,872 tiny instances and 495 exact-delay cases. They
also checked 48 two-copy completions across six widths and all 9,348
changed inverse ranks, including the two public extrema at each end
of each list. The one-source entries in the tiny proof use the formal
threshold, even though the implementation can bypass that choice.

The [audit](../bench/results/runtime-accounting/chain/paid/native.json)
covered 4,475 complete native runs. Rust and Python agreed on all
masks, visits, counters and charged capacities. The original four
policies reproduced all 1,204 earlier receipt lines byte for byte.
The candidate resumed F in 339 cases and used A in 556.

| Roster | Cases | Closed | F seeks | A seeks | Paid seeks | F work | A work | Paid work |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| V37 | 301 | 127 | 285,062 | 268,546 | 243,664 | 1,033,716 | 1,234,161 | 1,066,651 |
| Common prefix | 240 | 240 | 512,420 | 504,760 | 504,760 | 1,910,643 | 2,140,350 | 2,145,270 |
| Delayed returns | 234 | 116 | 75,472 | 53,704 | 59,002 | 303,466 | 350,133 | 339,806 |
| Increasing chain | 30 | 0 | 1,080 | 1,080 | 1,080 | 11,560 | 24,630 | 13,165 |
| Cyclic controls | 90 | 73 | 31,248 | 15,651 | 15,890 | 127,556 | 134,250 | 137,442 |
| Total | 895 | 556 | 905,282 | 843,741 | 824,396 | 3,386,941 | 3,883,524 | 3,702,334 |

For completeness, B incurred 1,255,608 seeks and 4,239,053 work units.
C incurred 1,116,188 seeks and 4,534,355 units. The adaptive rule
saved 80,886 seeks against F, with 504 improvements, 340 ties and
51 regressions. Its 144,503 source tests, 345,436 alias units and
895 decisions still left it with 315,393 more total work units than
F. Work improved on 188 cases and increased on 707. Against A,
the rule saved 19,345 seeks overall yet improved on just 57 cases,
tied on 653 and lost on 185. Its work improved in 259 cases and
increased in 636.

The selection effect is particularly visible in the Split cases.
On the original 60 cases the gate avoided 58 closures and nearly
matched F's seek total. On the 60 versions with common prefix
information it chose closure every time. These cost 142,950 seeks
and 558,798 total units against 106,330 and 404,809 for F. Both
dimensions regressed. Conversely the 60 earlier reverse chains
fell from 33,370 seeks to 2,640 and 89,474 work units to 57,244.

As an explicitly post hoc sensitivity, set every nonseek unit to one
and price a seek at p. On this roster the adaptive rule beats F in
aggregate only if `p > 1 + 315393/80886`, about 4.90. No such price
helps on the common-prefix Split group. None of these units measures
disk reads, CPU time or response latency. The paired losses give no
basis to enable the option by default.

## Reproduction

The public panel and formulas were frozen at
`387936ff1667f19c749e535c08e9249f849e43c9`. The native worker is
`86ede8132f7a2e7c188ad79a65aa2ed4cfe33869`. The [raw lines](../bench/results/runtime-accounting/chain/paid/native.tsv.gz)
use the same format and power-of-two input weights as V37. Only
the PaidFifo line adds the raw and closed decision counts and h before
the final digest. Run with Python 3.11 or newer and Rust 1.100.0.

```sh
out=$(mktemp -d)
p=bench/results/runtime-accounting/chain/paid
python3 -B -m bench.vldb.chain.paid_plan | cmp - "$p/protocol.json"
python3 -B -m bench.vldb.chain.paid | cmp - "$p/checks.json"
python3 -B -m bench.vldb.chain.paid_native input >"$out/requests"
CHAIN_LAYER_INPUT="$out/requests" CHAIN_LAYER_OUTPUT="$out/answers" \
  cargo +1.100.0 test --offline --locked -p triplelight-exec --lib \
  anchored_chain_paid -- --ignored --nocapture
gzip -cd "$p/native.tsv.gz" | cmp - "$out/answers"
python3 -B -m bench.vldb.chain.paid_native replay | cmp - "$p/native.json"
python3 -B -m unittest bench.vldb.chain.test_paid
```
