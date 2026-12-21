# Reciprocal frame placement without chained references

The [one-way calculation](pos-demand-cut.md) lets POS replace complete
payloads with references into OSP. Here both directions may coexist
in one immutable image. Every donor must stay inline. A reference to a
reference is forbidden, even if that chain would be acyclic.

This is a **physical design model**. The production projection header
supports one direction. The hypothetical reverse representation
pays the same 22 bytes for its rank, offset and integrity fields.
Directory sizes and term dictionaries are fixed. Native widths,
ordered access and eligibility come from the
[three checked graphs](../bench/results/system-yago-v9/README.md).
No paired file format or reverse reader is installed. The
[replay](../bench/vldb/yago_duplex/README.md) charges all donor bytes
and calls in each stated service model.

```mermaid
flowchart LR
  subgraph Before
    O[Always native OSP] --> B[Optional POS projection]
    B --> W[One-way weighted placement]
  end
  subgraph After
    A[Verified POS rows] --> F[Forward alternatives]
    C[Verified OSP rows] --> R[Reverse alternatives]
    F --> X[Opposite-role exclusion]
    R --> X
    X --> G[Native-only directed cut]
    X --> P[Bounded interleaved path solver]
    G --> S[Conditional gap bounds and raw replay]
    P --> M[Primary caps and limits]
    H[Independent small enumeration] --> S
    H --> M
  end
```

## Model

Call the roles A and B. After rotating each row into one coordinate
system, both arrays contain the same distinct triples. Each array
is partitioned into aligned blocks of $b$ rows with at most one short
final block. An offer for rank $i$ exists if its complete row sequence
appears in consecutive positions of the other array. The first row
fixes a unique starting rank. One descriptor names its one or two
complete donor frames. Checking order and contents for every offer
against the native relation, then disallowing chained references,
suffices to verify the logical rows of every legal joint selection.

Take separate sets of full-frame requests on A and B. Deduplicate
ranks within each request. Read the complete primary payload on every
requested rank, including all 22 bytes of a projected descriptor.
A reader using a different logical view to skip that fetch falls
outside this model. Retention is within a single request. Neither role gets credit for bytes read by
a different request. The gain of a selected descriptor before donor
work is $g_i=(1000+\ell_i)(L_i-22)$ for inline width $L_i$ and total
weight $\ell_i$ of requests containing that rank. A request with weight
$w$ pays $w$ times its donor payload plus $wc$ per call. The objective
sums these terms over both roles. As before, primary extent starts
are fixed in logical order. We optimize before charging extra primary
splits, then replay those splits for bounded services.

## Exclusion and a two-color cut

If eligible A frame $i$ needs B frame $j$ and $j$ is itself eligible,
the reverse offer at $j$ must name $i$. Both contain at least one
common triple and each projection is complete. The two row-offset
translations are inverses on the overlap. Thus the conflicts are
exactly the intersections between eligible opposite-role frames.

For independent reads the objective is additive. A feasible subset
is an independent set of a bipartite graph. For donor reads shared
within a request, retain the orientation trick from bipartite selection
but extend it to the [one-way sparse graph](pos-demand-cut.md#3-a-sparse-cut-for-unrestricted-reads).
All A selection and read vertices are active on the source side.
All B selection and read vertices are active on the sink side. Swap
the terminals and reverse every B arc. Arc costs within each role
remain unchanged. A hard arc from the A choice to the B choice now
forbids exactly the conflicting assignment in which both are selected.

A finite hard capacity suffices. Take one plus every reward and every
separately priced requested donor fetch summed over all offers. This
dominates the cost of any legal assignment even with some descriptors
forced in. A rewards-only bound can fail when a branch forces a loss.

### Native-only contiguous donor reads

Sort the possible donors of each request in physical order. A single
donor read may cover unneeded native frames but must stop before a
descriptor. Introduce an auxiliary read vertex for each listed donor
and for every mutable opposite rank inside a gap whose native length
is less than $c$. A larger gap can always be skipped by paying one
call. Any opposite role that changes a frame into a descriptor can
only forbid bridging that gap. Fixed native gaps remain contracted.

Every active read vertex excludes projection of its own opposite
frame, using the same two-color hard arc. Charge each activated donor
and the lesser of the contracted gap or one call as in the one-way
graph. Optional vertices price the intervening native frames needed
to merge two calls. A feasible service gives a finite cut by marking
its read vertices. Conversely a finite cut identifies disjoint legal
choices and pays for a realizable collection of native-only intervals.
Thus this cut finds the exact optimizer for this permission.

### Mutable raw overreads

Now permit a raw read to cross a descriptor as uninterpreted padding.
A needed donor is still fully native. A gap rank $j$ can cost $L_j$
or 22 depending on the **other** choice vector. Treating its original
length as immutable can miss a better placement.

Even a three-frame identity permutation breaks direct cut
representability in the preceding variables. Give A native lengths
120, 132, 120 and B lengths 30, 99, 30. One A request reads ranks 0
and 2, with $w=1000$ and $c=64$. B has no requests. Fix A rank 0 to
project and A rank 1 to stay inline. Let $x$ select A rank 2 and let
$z$ be 1 when B rank 1 stays native. When $x=1$ the intervening gap
contributes 64 if $z=1$ and 22 otherwise. When $x=0$ it contributes
nothing. After all modular terms cancel, the sum of costs at $(0,0)$
and $(1,1)$ exceeds the sum at $(1,0)$ and $(0,1)$ by 42
byte-equivalents. This violates [submodularity](https://www.cs.cornell.edu/~rdz/Papers/KZ-PAMI04.pdf).
It precludes a single
ordinary cut in these choice bits, including auxiliary bits minimized
away. It establishes no general hardness result.

### Conditional cut bound

For each unforced opposite offer, price an incidental crossing at
its minimum width 22. Keep a mandatory donor at its full native cost.
Implement the difference with a required vertex implying an active
read and paying the missing native bytes once. All choices naming
that donor force the same required vertex in that request. Mandatory
rank conflicts remain hard. A forced inline choice raises its gap
price to the full width. For fixed choices the optimistic read can
only cost less than or equal to a true read. Its cut thus gives an
**upper bound on achievable gain**.

Replay the selected placement using its true physical gaps. This
gives a feasible lower bound on gain. A strict discrepancy requires
a gap with positive weight, optimistic length below $c$, and at least
one currently inline, unforced, shrinkable rank. Split on such a
rank, forcing it native in one branch and projected in the other.
These branches partition every remaining assignment. Skip an
infeasible forced pair and prune any bound no greater than the best
verified gain. Best-bound search returns the primary-relaxed optimum
when the open bound closes. If stopped early, retain both bounds
and the incumbent. With $m$ possible branch ranks at most
$2^{m+1}-1$ conditional cuts are needed. No polynomial general
search bound follows. For $c\le22$ no optional mutable gap can
benefit from shrinking, so the first cut suffices.

On the three-frame example, native-only service chooses all A
descriptors for 314. The optimistic root returns 356. Three cuts
prove 323 with A ranks 0 and 2 and B rank 1 projected. A one-cut
budget leaves a certified gap of 42. Tests keep both outcomes.

### A complementary rebate bound

Follow up the original search by choosing a set $T$ of uncertain
opposite ranks. In the optimistic network, price even their incidental
crossings at the full native width. For each such $j$ add a unary reward
to selecting the opposite descriptor. The reward upper-bounds how much
that choice can save by shortening gaps in the other role.

In request $r$ take the list of all donors named by any offer that
$r$ could use. Around $j$ find the nearest possible donor strictly
on either side. With a missing side the credit is zero. Otherwise
let $d_{rj}$ sum minimum frame widths strictly between these bracketing
donors, counting $j$ itself. Charge the following credit for reducing
a gap in $r$.

$$
w_r \min(L_j-22,\ \max(0,c-d_{rj})).
$$

To prove the upper bound, fix a legal assignment. Every mandatory
donor retains its native width. For one projected $j$ in $T$ shrink
its incidental width from $L_j$ to 22. It can affect at most one gap
in that request. The gap shrinks by at most $L_j-22$ and its new price
is at least $\min(c,d_{rj})$ since its actual bracketing donors are
at least as far apart. Therefore the formula bounds the benefit.
Sum over requests and telescope the changes of all projected members
of $T$. The other uncertain ranks already have their optimistic
widths. Adding the credits to the unary rewards gives a second upper
bound on achievable gain, still obtainable with one directed cut.
Reprice the resulting placement with actual widths for another
feasible lower bound.

The [second audit](../bench/vldb/yago_duplex/duplex_certify.py)
takes $T$ to be all disputed ranks in the original root placement.
This choice is adaptive and the bound can worsen. Retain the better
bound and better feasible gain of the two procedures. The first
search, including its budget failures, remains a separate artifact.

## Interleaved bounded service

The bounded solver uses the same byte and rank limits as the
[one-way experiment](pos-demand-cut.md). One service permits only
verified uniform POS continuations. A second, hypothetical service
can authenticate and rotate whole payloads of any exact consecutive
full-pair run, even with different keys. It requires matching nonzero
skip, the exact shared donor and two complete frames for each offer.
All other descriptors are still executable in the model through
independent whole-donor reads. A chain can reuse only immediately
adjacent demanded and selected ranks. It cannot cross a request
boundary.

### Dependency path lemma

Keep each eligible vertex, every opposite-role conflict and, for each
admitted same-role junction, the shared donor vertex and both incident
edges. A donor with no offer acts as a permanently inline spacer.
Other ineligible donors create no interaction.

1. An eligible vertex has at most two neighbors, its consecutive
   donors. An ineligible spacer connects only two consecutive ranks
   by construction. To see why there is no second pair through the
   spacer, the projected row intervals on that side are disjoint.
   Each full interval intersecting a common donor extends toward at
   most one neighbor. A third full interval could not fit between the
   two outer intersections. A possibly short final interval cannot be
   part of a junction.
2. At a degree-two eligible vertex, traversing from the lower donor
   to the higher one consumes a suffix of the first and a prefix of
   the second. When the next vertex is eligible and has degree two,
   its common rows form its prefix. It must next consume rows of the
   next higher rank in the first role. The reverse traversal similarly
   preserves decreasing orientation. At a spacer, an admitted junction
   already requires two consecutive logical ranks and an exact forward
   shift by one donor, so this orientation is preserved there too.
3. Consequently the two-step rank changes along a nontrivial walk
   without backtracking are all $+1$ or all $-1$. They cannot close a
   cycle. Equivalently, even without using the common sign, a longer
   cycle would give a simple cycle of unit steps in one role. A
   four-cycle requires two full neighboring offers to cross the same
   boundary. They would share its two adjacent rows. At least one role
   has both such eligible offers in any four-cycle since no edge
   connects two spacers. This contradicts row disjointness.

Every component is therefore a path. The implementation explicitly
checks degree, complete coverage, absence of cycles and increasing
two-step ranks after orienting each path. The conditions matter.
Arbitrary cross-index pointers or chained references need a different
argument.

### Exact selection on a dependency path

Number positions starting at zero. Let $D(t)$ be the best gain using
positions strictly below $t$ with $D(t)=0$ for $t\le0$. A selected
same-role run ending at $p$ and beginning at $a$ occupies every other
position $a,a+2,\ldots,p$. Its intervening opposite ranks must stay
inline. Its independent margins plus demand-clipped batch discounts
give a gain $V(a,p)$. The [weighted column recurrence](pos-demand-cut.md#4-exact-bounded-placement)
computes all such scores incrementally for each role.

$$
D(p+1)=\max\left(D(p),\ \max_{a}\{D(a-1)+V(a,p)\}\right).
$$

Only valid linked suffixes are offered. An inactive spacer permits
only the skip. The predecessor excludes position $a-1$, ensuring
a legal placement. If position $a-2$ is also selected, the two runs
can be executed separately or coalesced. The separate charge remains
feasible, and a maximal merged run is also among the alternatives.
Conversely the final maximal selected run of an optimal assignment
is exactly one alternative. Induction proves equality.

For common nonsingleton demand across a chain, enumerate just the
last legal donor batch of at most $K$ selected ranks. In addition
to $D$, retain the best prefix ending at a selected position. If
the first donor of the batch is supplied by a carried lane, use this
second state at $a-2$. The earlier position must be selected and
linked. No other predecessor can supply the lane. Arbitrary singleton
demand is already in the independent margins. This specialization
takes $O(Kn)$ time for $n$ path positions after demand preparation.
Partial overlapping demand uses the general column recurrence, costing
$O(n^2+m)$ time for $m$ aggregated subspans. Streaming both roles keeps
$O(n+m)$ state. Graph construction sorts the rank keys separately.

After placement the two primary streams may be split independently,
preserving donor groups. Adding the [two aligned bounds](pos-demand-cut.md#5-coordinating-primary-reads)
gives their maximum multiplicative factor relative to the joint
bounded optimum with primary caps. The objective must include both
streams, and mandatory donors must remain inline. This argument
does not automatically extend to the unrestricted cut or a reader
that retains terms or donors across requests.

## Cold read consequences

Apply the [compulsory donor certificate](pos-demand-cut.md#2-a-universal-cold-read-certificate)
independently to each direction of a legal mixed placement. A request
with selected active set $X$ incurs a compulsory excess payload

$$
F(X)=\sum_{j\in\cup_{i\in X}\mathrm{donors}(i)} b_j
-\sum_{i\in X}s_i.
$$

The union is a lower bound even with arbitrary within-request reuse.
All needed donors remain native. The reader cannot save their payload
by shrinking the widths of incidental opposite ranks. The restricted
version sums this expression separately across continuation components
where reuse is forbidden between components.

For strict service on these three images both directional restricted
ratios exceed one. The bounded call proof applies with a maximum of
16 descriptors per batch, at least one new donor per batch and batches
contained in one primary read. Hence each active request strictly
increases total read cost at any nonnegative call price under those
assumptions. Both arguments below relax the donor scheduling limits.

### Equal primary caps

The previous one-way proof required donor components contiguous in
logical POS order. Some reverse components fail this check. Instead
split each active donor subpath into fragments wherever its next rank
is not the immediate logical successor. Because the primary order
here is logical, each such fragment is inside a single extent of the
request. The [checker](../bench/vldb/yago_duplex/duplex_calls.py)
verifies that even the whole component of $m$ descriptors satisfies

$$
22m<C-M+1,\qquad \sum s_i\le C-3(M-1),
$$

with $C=249802$ and $M=6171$. Thus any of its fragments can be restored
to inline at the price of at most one extra primary call. Indeed, an
unrestored fragment touches at most two longest-prefix primary groups.
Otherwise the full middle group would contain at least $C-M+1$ bytes
in a shorter fragment. Repacking the one or two touched groups after
restoring it adds at most one group by the second inequality. Recompute
a minimum packing after each restoration.

Write $r(X)$ for the fragment count. At least one cold donor call
is necessary if $X$ is nonempty. The total extra read cost is at least

$$
F(X)-c(r(X)-1).
$$

For fixed $c$ this lower bound can be minimized over **all nonempty
subsets** in linear time after sorting offers by donor position.
The checked donor incidence graph is a path forest. Keep three prefix
states for no selection yet, a nonempty selection ending inline and
a selection ending in a projection. When taking a rank, pay its donor
sizes less displaced bytes. If the predecessor is active and shares
a donor subtract that donor once. Also subtract $c$ for a new fragment,
except at a selected shared edge with logical continuation. Skipping
the rank leaves cost unchanged and closes any fragment. Add $c$ at
the end. The recurrence is exact for the stated bound, which can
be conservative for the true read cost.

Where $\min F>0$, the threshold of this certificate is

$$
c^*=\min_{X:r(X)>1}\frac{F(X)}{r(X)-1}.
$$

Use the classical [fractional programming update](https://doi.org/10.1287/mnsc.13.7.492).
Start with any feasible ratio and minimize the preceding difference.
If the result is zero, the ratio is exact. Otherwise it is negative,
its witness has at least two fragments and its ratio is strictly
smaller. There are only finitely many subsets. A graph without any
two-fragment choice needs no threshold. Every trial and final witness
is retained. All four directional YAGO thresholds are at least 370.
Thus with either or both directions enabled and **equal** primary
caps, every positive-weight request using a projection incurs greater
read cost for $0\le c<370$ on those inputs, even for unrestricted raw
overreads. SP²Bench fails the payload test in the POS direction.

### Equal total read workspace

A separate comparison reserves the same total 256 KiB for block reads.
The all-inline primary capacity is $B=262144$. Grouped service spends
$H=12342$ bytes on donor staging, leaving $C=B-H$ primary bytes.
The lower bound on donor traffic deliberately permits any batching
and retention, including schedules with less traffic than a real
reader can achieve in this workspace. It requires the primary cap
regardless of that extra freedom.

Consider a projected primary read. Replacing its selected descriptors
by inline payloads expands it by $s$ bytes. If this needs one extra
inline call, $s\ge H+1$. If it needs $k\ge2$ extra calls,
$C+s\ge k(B-M+1)+1$ by the longest-prefix occupancy bound. This
implies $s\ge k(H+1)$ since $(k-1)C\ge kM$ for $C\ge2M$.
Adding across projected primary groups gives a feasible inline
packing with at most $\sum_{i\in X}s_i/(H+1)$ extra calls.
Rounding this allowance down could tighten the result. We keep the
affine form to certify a range of call prices in two evaluations.
For a nonempty active set

$$
\text{extra read cost}\ \ge\
F(X)+c\left(1-\frac{\sum_{i\in X}s_i}{H+1}\right).
$$

The same three states minimize this expression by replacing the
fragment debit with $cs_i/(H+1)$ per selected rank. Exact integer
arithmetic multiplies the objective by 12,343. On all six directional
inputs the minima at $c=32$ and $c=256$ are positive. Since the
expression for each fixed subset is affine, every intervening call
price is certified too. The [SP²Bench example](../bench/results/system-yago-v9/README.md)
shows why equal primary and equal total budgets can reach different
conclusions.

These results require full-donor retrieval from a cold request.
A combined operation that already paid for a donor, independently
authenticated slices, a reader using a different primary budget
or cross-request reuse needs a separate analysis.
