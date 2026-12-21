# Funding a matched suffix without a forecast

Buying extra reachability probes from the **opposite** end of
the unserved diagonal has a useful property. Their roles remain
disjoint from ordinary work until the two fronts meet. This
permits interleaving without replay or a prediction of how
expensive a matched pair will be.

On the 51 fixed weighted products the schedule costs 85,436
events, against 88,272 for the [growing-cut forecast](crj-paired-guard.md#growing-the-compulsory-prefix)
and 100,684 for Probe. The quarter allowance still admits a
$6/5$ loss. Twelve of the 1,024 three-term weighted products
regress under that allowance. Both exact price endpoints occur
on explicit inputs.

A second result concerns the work **between** paid events.
Track how often each vertex appears in observed forward and
reverse arrivals. With at most two vertices repeated on both
shores, a sparse join and four ordered lists per axis give
linear expected work in the axes and events. This condition
is checked online. Three of the 51 fixed cases exceed it.

The [reference](../bench/vldb/crj/rectangle_proof/two_ends.py)
is a controlled Python experiment. It makes no latency claim.
The inputs are two ordered factors with distinct keys, positive
unsigned 64-bit multiplicities, a fixed known predicate and
positive-length reachability. Repeated routes do not multiply
the result. A reachable cell contributes the product of the
two endpoint weights. The experiment uses exact intermediates,
checks the final count range and returns no count after an
event refusal.

```mermaid
flowchart LR
  subgraph Before
    A[Settle first cell] --> B[Predict remaining matching cost]
    B --> C[Wait for an affordable prefix]
    C --> D[Probe matching]
  end
  subgraph After
    U[Opening + first cell] --> V[Spend available credit from last diagonal]
    V --> W{Opposite fronts met?}
    W -->|No| X[Advance next row and column]
    X --> V
    W -->|Yes| Y[Stop prepayment]
    Y --> Z[Finish only undecided cells]
  end
```

## 1. Two moving fronts

Let $m,n$ be the axis lengths and $r=\min(m,n)$. Each source
and target has a separate retained BFS tape in ascending neighbor
order. A paid step buys both next events of one unresolved
cell, one per tape, then checks for a proof. A neighbor and a
list end each count one. Direct arrival, a shared arrival or
exhaustion is sufficient. Roots alone never prove a positive.
The caller may reverse both axes and the graph orientation.

Buy one round per diagonal cell and finish the first cell. An
empty product is free. In ascending order the ordinary front
$k$ has finished the leading $k$ by $k$ square, including both
strips and each corner. The descending front $j$ begins at
$r-1$. Write $A$ for the opening and ordinary events so far,
$B$ for the extra events. Use the following rules, with
$\lambda=1/4$ in the main tests.

1. While $j\ge k$ and $B+2\le\lambda A$, visit diagonal $j$.
   At zero cost for an existing verdict, or after a sequence
   of funded rounds, decrement $j$ if settled. Otherwise pause
   the unresolved diagonal. Save a completed sign until its
   ordinary visit.
2. If $j\le k$, stop speculating for good. Finish in ordinary
   order. Otherwise serve the two strips and corner at $k$,
   add their event cost to $A$, and advance $k$.
3. A paid partial probe at $j=k$ stays in the tapes. The two
   strips can change both depths before the corner. Check
   again there. Earlier resumptions of a paused tail have
   unchanged depths because their intervening strips were
   disjoint.

At an ordinary step, serve the new row against earlier columns
in ascending order, then the new column against earlier rows,
then the corner. Clip to the rectangle.

**Theorem 1.** Compare with Probe, which has the same opening
and settles the full product in ordinary row order. If Probe
pays $W$ and the two-ended rule pays $W'$, then

$$
  \frac{1+\lambda}{1+2\lambda} W \le W' \le
  \frac{1+2\lambda}{1+\lambda} W .
$$

Both costs are also at most twice the offline retained meeting
optimum. For every rational $0<\lambda<1$ the same rule attains
both endpoints.

*Proof.* The strip order respects both axis orders. Its prefix
can be brought to the front of row order by commuting disjoint
operations, exactly as in the growing-cut proof. Until stopping,
all interleaved tail probes have ranks at least the final front
$k$. The completed ordinary square uses only ranks less than $k$.
Thus all those probes commute past all the square's settlements.
The proof moves the **realized** advances, with their roles and
counts fixed. It does not rerun the controller or assume that it
would make the same choices later. Omission and early payments
below remove only zero-event obligations. The observed $A$ is
therefore a true common prefix cost, and the actual $B$ satisfies
$B\le\lambda A$. Apply the [paired event window](crj-paired-guard.md#nonexpansion-and-a-relative-bound).

In the two [finite endpoint families](crj-paired-guard.md#exact-witnesses-for-both-endpoints)
the descending probes pass through settled isolated openings
before spending exactly the same allowance on the active ranks.
The upper example probes one negative diagonal. In the lower
example the active pairs are disjoint and their order is
irrelevant. No ordinary strip advances between the active
probes. For $\lambda=1/4$ the event comparisons are again
$80\to96$ and $96\to80$. ∎

### An exact saving despite a partly funded last cell

On the [private chains](crj-rectangle-proof.md#a-sharp-width-threshold-on-private-chains)
let $d\ge1$ be the number of private internal vertices on
each side of the common hub. Let $n\ge\max(3,2d-7)$ be the
square width. Both hub orders follow increasing endpoint
rank. Put $C=4d+2\min(d-1,2)$. The ordinary cost is
$W=2n+8dn-C$. For the quarter allowance define

$$
\begin{aligned}
 k &= \left\lceil ((16d-2)n-16d+C)/(24d)\right\rceil,\\
 A &= 2n+8dk-C,\qquad z=A-16d(n-k-1),\\
 b &= \min(4d,\,2\lfloor z/8\rfloor),\\
 B &= 4d(n-k-1)+b.
\end{aligned}
$$

Then **$W'=W-B$** and $0\le6W'-5W\le 8d+6$.
In particular the descending rule never spends more on these
chains than the earlier forecast. This statement is specific
to the chain family.

*Proof.* Every full speculative diagonal after opening needs
$4d$ events. To reach front $k$, all ranks strictly above it
must be affordable. For $k=1$ the opening plus first cell
costs $2n+4d$, insufficient for all $n-2$ such matches. For
$k\ge2$ the ordinary square costs $2n+8dk-C$, including all
openings. This follows from the private-chain width result,
which locates the only positive diagonal costs at ranks zero
and one. The graph's hub lists keep width $n$. The first
$k$ satisfying $A\ge16d(n-k-1)$ is the displayed ceiling,
so $0\le z<24d$. The remaining allowance spends $b$ on rank
$k$, rounded down to a whole pair.

Write $h=2d+1$ for the event depth of the hub. Both fresh
roles at rank $k$ start their strips at depth $1+b/2$.
All earlier roles reached at least $h$. An ordinary strip
starting at one ends at $h$ for either fresh role since
diagonals at rank at least two need no further work. Raising
the incoming depth of only the fresh role cannot decrease its
outgoing depth. Indeed a lead of $l$ can save at most $l$
rounds on that cell by monotonicity, and each older partner
is used just once on the strip. Also the fresh role can never
pass $h$ because the other role already has the hub.
Thus these two strips cost exactly $4(2d-b/2)$ events.
Every subsequent role already has the hub from its tail probe.
Substitution gives $W'=W-B$.

Now $6W'-5W=z+8d-6b$. If $z\ge16d$ this is $z-16d$.
Otherwise write $z=8a+r$ for $r\in\{0,2,4,6\}$. The
gap is $8d-4a+r$ with $a<2d$. This proves the bound.
The [forecast cut](crj-paired-guard.md#an-asymptotically-sharp-saving)
is $k$ if $z\ge16d$ and $k+1$ otherwise. Its saving is
$B$ in the first case and $B-b$ in the second. ∎

## 2. Deciding strips without a Cartesian scan

At step $k$ a role of rank below $k$ is active until it has
settled **all** of its future partners. Keep one ordered
roster and one total weight per axis. The new role at rank
$k$ visits only opposite roles active on entry to its strip,
omitting individual cells with a positive certificate. Credit
the entering roster's total weight provisionally, subtract
each explicit negative weight and finally multiply by the
new role's own weight.

* If the new role exhausts, stop. Replace the entire strip
  subtotal by projecting its distinct arrivals to opposite
  keys of rank below $k$ that were active on entry. Include
  those closed during this very strip. This also handles an
  empty list, including one exhausted in a tail probe.
* When an old role closes, unlink it after deciding its
  current cell. On exhaustion immediately project distinct
  arrivals to all opposite keys of rank **above** $k$ and
  add their weighted contribution. No such future key could
  already have paid for that role. The same rule applies to
  a newly appended role, after its possible corner.
* Each corner contributes its weight product once if true.
  A saved verdict from a descending probe substitutes for
  its ordinary verdict. A paid interruption contributes no
  verdict. The ledger checks that the number of completed
  explicit calls plus all categories of omitted cells equals
  $mn$.

A role exhausts at most once. Its tape can pay for both a
replacement and a future projection, at most two scans of
its distinct arrivals. Provisional masses can exceed the
final count. A native version would need a wide enough
representation or an explicit decline before overflow.

### Mixed suffixes on both axes

This is an adaptation of the linked sweep's direct retirement
in `f2f824bd` and the mixed suffix policy at `697161c9` in
`path/crj/search/contact/saturation.rs`. Freeze the first arrival of each
partner immediately after the opening. Remove the roles whose
first event was an empty list end from this auxiliary order
and from the suffix mass. Such a role has only negative cells.
Unopened roles on the longer side have no first label. Test
them using direct evidence only.

Group remaining partner ranks by first label, in decreasing
order of the group's largest rank and then in decreasing
rank within each group. Give each role one irreversible
cursor into that opposite order. On a test after partner
rank $j$, the objective is to prove all remaining nonempty
partners of rank greater than $j$ positive.

1. An expired group head ends the search. All later groups
   have expired too. An expired interior slot skips only
   the rest of its group.
2. Skip a group if its first label equals the testing
   role's root or is among its arrivals. These are a direct
   proof and a meeting respectively.
3. Otherwise advance over each partner whose root already
   occurs in the testing role's arrivals. Stop at the first
   failure, retaining that position.

Every advance remains justified on later tests because
the observed sets grow and the partner threshold increases.
Inside a strip a successful test on the new role can end
that strip with no more subtractions. The remaining active
partners all have nonempty opening lists. On old role
closure or new role insertion a successful test credits
the precomputed suffix mass after $k$ and removes the
role, exactly as if its remaining true pairs had been
enumerated. Until then the tape remains available. The
result preserves the same paid sequence as the full
strip scan.

Let $E$ denote paid events, $V$ explicit calls including
pauses, and $N=m+n$. Across both directions, successes by
direct arrival cost at most $E$, one per distinct demanded
partner of a given tape. Successes by group meeting cost
at most $E$, one per distinct first label reached by that
tape. A root match occurs in at most one group per tape.
Each expired interior jump follows at least one successful
individual advance in that group. At most a constant number
of failure or termination tests occur per call or inserted
role. Total suffix overhead is $O(N+E+V)$ with expected
constant-time lookups.

### Keeping several common witnesses

Each active role has a mask of the selected labels it has
reached. An intersecting pair of masks certifies a true
cell. A strip needs the next active partner of rank at least
its current position and disjoint from its incoming mask.
The [two indexes](../bench/vldb/crj/rectangle_proof/strip_index.py)
provide this operation in ascending partner order.

* **Links.** For $K\le2$, maintain a doubly linked list
  for each possible incoming mask $c$. Append an active
  partner to exactly the lists with $c$ disjoint from its
  mask. Gains remove it from some lists. A strip starts
  at all list heads. When returning rank $j$, advance all
  heads equal to $j$. The incoming mask only grows, so all
  future usable lists are subsets of the one just queried.
  None of their heads can lag. A newly selected label can
  change earlier masks on both axes. In that case rebuild
  heads for the unprocessed suffix. At most $K$ such scans
  occur over the whole execution.
* **Packed.** For $K\le6$, an active leaf has one bit per
  disjoint incoming mask in one 64-bit word. All other bits
  are zero. Aggregate with OR in a binary interval tree.
  A successor query tests a single bit, skipping intervals
  missing that bit, then descending left first. A point
  change or successor search costs $O(\log(2+N))$ word
  operations. An axis of size $n>0$ uses
  $2\cdot 2^{\lceil\log_2 n\rceil}+2^K$ words, including the
  mask translation table.

These two indexes alone remove only selected meeting proofs.
One simple policy picks the least observed common label at
a positive diagonal verdict that shares no earlier selection.
This needs no extra traversal. A failed selection on a direct
verdict may still scan a retained set. The next policy also
accounts for such work and monitors its own limit.

## 3. An observable bound on all scheduling work

Write $f_v,r_v$ for the number of forward and reverse tapes
that have **reached** vertex $v$ at least once. The root alone
does not qualify. These numbers come from the paid events,
including the opening, and increase monotonically. Define

$$
 D = \{v:\min(f_v,r_v)\ge2\}.
$$

The [incremental join](../bench/vldb/crj/rectangle_proof/strip_meet.py)
keeps an incidence list per direction for every observed
vertex. On a first incidence of a role at $v$, do the following.

* While $\min(f_v,r_v)\le1$, emit each newly supported
  forward and reverse rank pair at $v$ to a hash set.
  Keep earlier entries permanently.
* As soon as both counts are at least two, select $v$ and
  stop emitting pairs for it. Install all new selections
  before the next decision. Each selection scans the
  existing active roles once. Future incoming roles and
  changes use the retained arrivals to compute their masks.
* If the next selection cannot fit, record a slot overflow.
  Freeze the selected labels and use the ordinary smaller-set
  intersection on each subsequent explicit initial proof
  check. This preserves correctness, with a weaker cost
  guarantee. Slot overflow is independent of numeric count
  overflow and of a hard limit on paid events.

For a fresh verdict test, check direct evidence, emitted
rank pairs and common selected labels, then exhaustion.
If no evidence has been seen, after each round only the new
arrivals against the opposite retained sets need testing.
A simultaneous arrival at the same vertex is included.
By induction every meeting is detected at its earliest
ordinary check. Thus selection never changes tape depths
or the funding rule.

**Theorem 2.** Let $H$ be the labels selected by this rule
at completion. Use the observed counts at completion. Then

$$
 V\le r+\tfrac{5}{2}E+\sum_{v\in D\setminus H} f_v r_v .
$$

If the run reports no overflow, then $H=D$. With a fixed
linked capacity, expected work and space, including retained
BFS state, are $O(N+E)$ under constant expected dictionary
operations and unit-cost events on indexed adjacency lists.
Packed masks use $O(N+E)$ space and at most
$O((N+E)\log(2+N))$ expected work. The linked bound counts
only a constant number of labels. The model excludes graph
construction and reading unvisited adjacency pages.

*Proof.* For each vertex, the distinct rank pairs supported
while either count is at most one form a single star, possibly
empty. Once a second incidence appears on one side, the
other side must remain a singleton if any new pair is to
qualify. The star's size is at most the number of incidences
at that vertex. Across all vertices the emissions therefore
cost at most $E$, including duplicates across labels.
This argument counts even the potential emissions after a
slot overflow.

All interrupted calls paid at least one round. There are
at most $E/2$ calls that buy any round and at most $r$
completed diagonal calls that buy none. Interior zero-event
calls must be positive because both roles are active and
unexhausted. A direct positive charges one distinct arrival
of the opposite root. Distinct interior cells cannot share
such a charge, giving at most $E$ calls. A meeting present
while either support has size at most one charges one
potential star pair, at most $E$ more calls. Otherwise a
selected label would have omitted the call by the disjoint
mask test. Each remaining cell charges one distinct pair in
a still unselected $f_v$ by $r_v$ product. This proves the
displayed bound.

If all repeated labels fit, the full verdict routine uses
constant expected work per initial proof and per round.
Each tape change, strip opening, role insertion, promotion
scan and successor call then has the costs in Section 2.
The sparse pairs, incidence lists and retained tapes all
fit linear space. Taking the sum proves the claim. If a
slot overflows the bound on $V$ still holds. It does **not**
bound the length of the individual smaller-set scans. ∎

The heavy and light partition has established antecedents in
[Ngo et al., PODS 2012](https://cs.stanford.edu/people/chrismre/papers/paper49.Ngo.pdf#page=2)
and in dynamic partial materialization for hierarchical
queries by [Kara et al., LMCS 2023](https://arxiv.org/abs/1907.01988).
Here the incidence streams depend on the reachability
decisions. The goal is to skip only settled obligations,
including across an interrupted diagonal, while preserving
the original paid order and a weighted aggregate. The proof
does not imply an optimal general join algorithm.

## 4. Verification and failures

The [independent replay](../bench/vldb/crj/rectangle_proof/two_ends_checks.py)
precomputes each demand's exact prefix staircase from complete
routes, then explicitly settles **every** obligation. Scalar
answers come from relational closure. A separate minimum cut
supplies the retained meeting price. Compare counts, the
common cut, funding, every event on the chronological log,
and all per-role subsequences on transposition. Transposition
exchanges the two disjoint strips within a step, so its full
interleaving need not agree. The compressed arms independently
reconstruct final support counts from the logs and verify the
call bound and width test.

| Product inputs | Allowances | Orders | Runs across arms and directions | Lower than Probe | Higher |
|---|---|---:|---:|---:|---:|
| 512 three-term directed graphs, two bags each | $0,1/4,1$ | 3,072 | 67,584 | 4 | 52 |
| 512 reproducible random products | $1/4,2/3$ | 1,024 | 22,528 | 245 | 23 |

At $1/4$ the three-term cases give zero wins and 12 losses.
The random cases give 113 wins and eight losses. Every loss
has its own reconstruction key and prices in the
[check receipt](../bench/results/crj-rectangle-proof/two-ends-checks.json).
All 90 endpoint tests across reduced positive fractions below
one through denominator 12 attain equality. Every cap up to
and including completion on three controls gave the exact
paid prefix and either a count (33) or an explicit refusal
(2,904). Two empty factors, four invalid factor inputs and an
overflowing count are checked separately.

### Factorized synthetic products

The [panel](../bench/results/crj-rectangle-proof/two-ends-panel.jsonl)
includes one record per shape from the existing 51 fixed
products, 480 checks of the private chain formula, eight
mixed controls and four split controls. The chain checks use
$d=1,\ldots,24$ and twenty widths per depth. They include 12
exact lower endpoints. At a quarter allowance the two-ended
rule buys fewer events on 42 of 51 products than Probe and
on 39 than the growing-cut forecast. The other cases tie.
All arms below make the same 85,436 purchases in the exact
same order. Every figure is a sum over the 51 products.

| Arm | Labels and selection | Mixed | Calls incl. pauses | Ordinary membership tests | Mask tests | Suffix tests | Overflows |
|---|---|:---:|---:|---:|---:|---:|---:|
| bare | 0 | | 587,896 | 3,409,487 | 0 | 0 | — |
| one | 1 corner | | 202,265 | 821,950 | 408,202 | 0 | — |
| two | 2 corner | | 35,718 | 182,977 | 105,089 | 0 | — |
| word | 2 corner, packed | | 35,718 | 182,977 | 105,089 | 0 | — |
| suffix | 0 | yes | 453,227 | 2,969,986 | 0 | 1,740,703 | — |
| both | 2 corner | yes | 22,488 | 143,287 | 76,553 | 78,348 | — |
| six | 6 corner, packed | yes | 15,918 | 117,007 | 62,258 | 52,236 | — |
| light | 0 repeated | | 587,896 | 3,408,787 | 0 | 0 | 48 |
| cross | 2 repeated | | 22,685 | 89,117 | 103,314 | 0 | 3 |
| all | 2 repeated | yes | 16,067 | 69,269 | 74,834 | 52,826 | 3 |
| packed | 6 repeated, packed | yes | 16,067 | 68,628 | 79,088 | 52,826 | 0 |

Only selection by repeated labels has a width certificate.
The three overflows for two repeated labels are the Shared
family at all tested widths. Nor does a smaller call count
always indicate less work. Suffix-only uses more memberships
in aggregate than the bare sweep. Repeated labels plus mixed
suffixes perform another 14,161 sparse lookups and 19,554
emissions at width two. Width six costs 14,658 lookups and
19,554 emissions. The `all` arm tests list positions 138,611
times. The `packed` arm reads 145,511 tree words. Separate
counters cover tree changes, construction size, projection
and nomination probes in the receipt.

With two repeated labels and mixed suffixes the split
products of width 127 with 2, 3, 6 and 7 hubs use 582,
5,821, 11,152 and 11,920 calls. Six packed labels bring
these to 582, 697, 1,077 and 3,331. The seventh hub breaks
the linear certificate again. In the mixed sparse and
clustered controls of width 127, without speculation the
suffix arm uses 253 calls including 127 corners on each.
With a quarter allowance it makes 283 and 333 calls. The
event costs stay at 1,016 and 32,258. These strip calls
include interrupted diagonals and have a different
denominator from a native row sweep's residual visits.

The [wide log](../bench/results/crj-rectangle-proof/two-ends-wide.jsonl)
compares two linked repeated labels without mixed suffixes to
six packed repeated labels with them. Both gave the identical
ordered event stream and exact count. Each rectangle has
32,768 ranks per axis and 1,073,741,824 **demand cells**.

| Shape | Weighted count | Exact OPT | Events | Explicit calls | Interrupted |
|---|---:|---:|---:|---:|---:|
| Two private vertices on each side | 6,442,156,035 | 327,680 | 491,514 | 165,879 | 10,241 |
| Two hubs | 1,073,741,824 | 229,376 | 346,948 | 152,907 | 14,136 |

The wide controls use structural scalar and optimum formulas
for [chains](crj-rectangle-proof.md#a-sharp-width-threshold-on-private-chains)
and [split](crj-rectangle-proof.md#how-many-witnesses-are-needed).
The first ordinary price is 589,814 by the chain formula.
No billion-cell dense baseline ran here. There is no
billion-triple storage, native memory or latency claim.
Full retention, two independent axes, one positive-length
predicate and a single exact count are material assumptions.

### Reproduction

From the repository root, using Python 3.10 or later, compare
the complete deterministic outputs.

```bash
set -euo pipefail
proof=bench.vldb.crj.rectangle_proof
out=bench/results/crj-rectangle-proof
nice -n19 python3 -B -m "$proof.two_ends_checks" | cmp - "$out/two-ends-checks.json"
nice -n19 python3 -B -m "$proof.two_ends_panel" | cmp - "$out/two-ends-panel.jsonl"
nice -n19 python3 -B -m "$proof.two_ends_panel" --wide | cmp - "$out/two-ends-wide.jsonl"
```

The [changing-slot extension](crj-changing-witnesses.md)
replaces a selected label only when the new observed
product justifies the transfer cost. It measures exact
fallback and a quadratic obstruction to frozen labels.
