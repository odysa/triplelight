# Prefix certainty by one clamped objective and one overlap test

Consider a feasible simple bipartite b-matching between ordered labels and
ordered gaps. Label supplies and gap demands are fixed. Each permissible
label-gap pair has capacity one. A row of the resulting matrix is a gap.
Its chosen labels, in increasing key order, form a word. Concatenate the
rows. Let W(x) be the sum of label weights in the first x slots.

This models a PSO block consisting of complete subjects, split into gaps by
exact known slots. Each gap admits labels strictly between its known
neighbors. Consume each fixed slot from the supply and add its deterministic
contribution, or represent it as a separate singleton gap with a one-label
domain. An unconditioned row crossing a coarse boundary can couple blocks.
An ordinal pin that leaves other occurrences of the same label unknown
can carry additional rank restrictions. Neither is covered by this model.

The constructor may know a feasible assignment. A decoder without the
assignment must find one or obtain equivalent information. All arguments
apply to any feasible witness. They use exact additive weights with no
overflow, including vectors. Address queries require nonnegative integers.

## 1. Row extrema from a witness

Orient unoccupied allowed pairs label→gap and occupied pairs gap→label.
A directed simple cycle toggles to another assignment. Differences of
assignments are balanced and decompose into such cycles at the old witness.
The cycles are edge-disjoint, so any subset can be toggled. An incident
edge can change precisely when both endpoints are in one strongly connected
component (SCC). The residual reachability relation is witness-independent.
Reversing a directed cycle preserves reachability because every deleted
direction can follow the other way around the reversed cycle.

Fix row T of size d. Let H denote its sorted set in a completion maximizing
the sum of its key ranks, and L the analogous minimum. Every directed simple
cycle through T at the maximizing witness replaces a selected y by a smaller
unselected x. Decomposing any other completion against this witness shows
every order statistic is at most its counterpart in H. L gives all
simultaneous minima. This is also a direct proof of simultaneous extremality
without invoking a matroid algorithm. The extremal fillings are row-specific.

To construct H from any witness, lock one more member in descending order.
Remove the T→label arcs of locked members. Search from T. The next member
is the greatest reachable eligible unlocked label. Every unlocked current
member is reachable. Every reachable eligible missing member can be inserted
along a simple path closed back to T. Conversely a feasible change keeping
locked members decomposes into cycles that never delete a locked member.
Thus this greedy step preserves the best attainable next label. A globally
rank-sum maximizing row is largest in every sorted coordinate, so the
greedy outcome is H. Reverse the greedy comparison for L.

Write S for the support of T, the union of its selected sets. S consists
of the incumbent row and all eligible labels in T's SCC. For each g∈S
the minimum and maximum possible one-based ranks of g when present are

    p(g) = 1 + count of entries of H strictly below g,
    q(g) = count of entries of L at most g.

If g is absent in H, a single cycle can insert it while removing a larger
label, leaving the smaller count unchanged. The dual argument applies to
L. All intermediate ranks occur because two witnesses containing g are
connected by cycles preserving that incidence and each cycle changes the
rank by at most one. The precise possible terms at slot j are therefore

    S ∩ [Lⱼ,Hⱼ].

For convex eligibility, S is a slice of the sorted SCC labels plus fixed
incumbents. An eligible label outside the SCC may be forbidden in every
completion. Dropping the support intersection would be incorrect.

## 2. Arbitrary eligibility and an interior cut

Consider W at the cut just after k terms of row T, with 0<k<d. Write
z=Hₖ and u=Lₖ₊₁. Define a linear objective assigning these scores to
occupied pairs of label g and row J.

| Location | Score |
|---|---|
| J before T | w(g) |
| J equal to T | w(min(g,z)) |
| J after T | 0 |

Here min refers to key order, never to the magnitude of w. Let Φ be the
sum of scores.

> **Exact test.** W is invariant iff Φ is invariant and all supported
> labels in [u,z] have the same weight. The second condition is vacuous
> for u>z. This holds for arbitrary eligible subsets.

**Necessity of the linear test.** Work at a witness with row H. A directed
simple cycle avoiding T has identical W and Φ increments. One through T
replaces y by x<y. If y≤z both increments at T are w(x)−w(y).
If x<z<y they are w(x)−w(z). If z<x<y they are zero. x=z is impossible.
Invariance of W therefore makes every cycle's Φ increment zero. Linear
decomposition gives invariance of Φ over all assignments.

**The remaining obstruction.** For any row set X, its kth term is at most
z. Therefore

    Φ − W = sum of w(min(g,z)) over the d−k suffix terms of X.

At H this sum is (d−k)w(z), with every summand w(z). Along a sequence of
cycle flips the suffix set loses and gains at most one term per flip.
If W and Φ are both invariant, every incoming suffix term must keep that
common value. This inductive argument rules out cancellation of unequal
weights. Conversely that condition fixes Φ−W. A supported g≤z can occur
in the suffix precisely when q(g)≥k+1, equivalently g≥u. If u≤z then z
itself is in the set. This proves the claim.

At a row boundary only the ordinary linear test is needed. Within a gap,
checking just one extremal witness's cycle increments would miss the
suffix condition. Even both extremal versions and comparison of their
true answers can fail together. See EXAMPLES.md.

## 3. Linear objectives without enumerating directed cycles

Orient a score positively on unused label→gap arcs and negatively on
occupied reverse arcs. A linear total is invariant iff the signed scores
are potentials inside each residual SCC. If all directed cycles have zero
total, integrate path scores from a common origin within the SCC. Two
paths to one vertex have equal scores by appending a common directed path
back. Conversely potentials make every directed cycle have zero total.
Intercomponent edges never change.

Eliminate gap potentials. For every row J, take its **eligible labels in
its own SCC** in strictly increasing order. For each consecutive pair g<h,
impose on label variables a

    a(h)−a(g) = score_J(h)−score_J(g).

A solution is equivalent to the potential test, since a(g)−score_J(g)
then has one common value across the row's internal incidences. If every
eligible set is an interval, each such pair is adjacent in the whole SCC
label order. The graph is a union of paths, with possible parallel edges.
The only consistency requirement is agreement among all rows using the
same consecutive pair. This is the point where convexity matters.

## 4. Convex eligibility gives at most N−1 equality records for all cuts

Let N be the total slot count and Oᵢ the number of slots before row i.
Subscripts on p,q,H,L below refer to the row used to compute them. A
record (a,b,g,h) requires equality of the weights of g,h at every global
cut x in the inclusive interval [a,b].

**First kind.** In each SCC consider consecutive labels g<h. Let f and l
be the earliest and latest rows in the SCC eligible for both. If f<l,
emit

    [O_f + p_f(h), O_l + q_l(g) − 1]    g = h.

**Second kind.** A fixed incumbent v in row T is an occupied label in a
different SCC. If p_T(v)<q_T(v), take the consecutive internal labels
g<v<h straddling it. They exist and are shared by at least two gaps.
Emit

    [O_T + p_T(v), O_T + q_T(v) − 1]    v = g   if T<l,
                                          v = h   if T=l.

To see why the pair exists, score incidences of T alone by the indicator
of being below v. The count varies. By §3 some adjacent pair has differing
score differences across two rows. Only a pair straddling v and incident
to T can witness this.

**Necessity of first-kind records.** For a cut after f and before l, or
inside any strictly intermediate row, the two full-row differences in §3
are w(h)−w(g) and zero. They must agree. If T=f and k≥p_f(h), then z≥h
so the clamped difference is w(h)−w(g), still opposed by zero. If T=l and
k<q_l(g), then u≤g. If z≤g the clamped difference is zero and opposes
w(h)−w(g). If g<z, the overlap in §2 forces w(g)=w(z). It also forces
w(h)=w(z) for h≤z. For h>z the clamped difference is zero, giving the
same conclusion.

**Necessity of second-kind records.** At a qualifying cut u≤v≤z, so
w(v)=w(z). If a later supporting gap exists, the clamped difference
on g,h must vanish. When h≤z, h lies in the overlap too. Otherwise the
upper value is clamped to w(z). Both cases give w(g)=w(v). If T=l,
compare with an earlier supporting gap. For h≤z the overlap already
gives w(h)=w(v). For h>z, g<v≤z and equality of clamped and full
differences gives w(h)=w(z).

**Sufficiency by switches.** Every difference of assignments is a sequence
of valid two-row two-label switches. Start from an alternating simple cycle.
If it has length at least six, take its smallest label a. Its neighbors on
the cycle are two gaps, also incident to two distinct cycle labels b,c.
Assume b<c. The gap touching a,c also admits b, giving a chord. The
residual orientation of the chord closes one directed subcycle. Flip that
subcycle first, then the other using the reversed chord. Induction gives
the switch sequence. Each switch uses two rows and labels in one SCC of
the original witness, since every toggled incidence is variable.

Consider a switch on x<y between T and a later row J. If both exchanged
terms occur in the respective first k positions of T, the weight change
is ±(w(x)−w(y)). All intervening SCC labels are eligible in both rows.
For each consecutive pair its first-kind record covers the cut because
the upper member is ≤y≤z and a later gap supports the pair. Thus w(x)=w(y).
If both terms are in the respective suffixes, there is no change.
Otherwise replacing y by x inserts x into the prefix and ejects a common
term v strictly between x and y. It lies at rank k in one filling and
k+1 in the other. If v is internal then the same first-kind argument
along x through v applies since v≤z. If v is fixed, its second-kind
record joins v to its lower internal neighbor, reachable from x by that
same argument. The switch preserves W.

If J is earlier, use the suffix of T and subtract from the constant total.
When a whole exchanged pair is in the suffix, each lower pair member on
the intervening chain is ≥u and there is an earlier supporting row. When
a displaced term is fixed, its second-kind record ties it to the upper
neighbor if T=l. Otherwise both an earlier and a later supporting row
exist, so first-kind equality joins the lower and upper neighbors.
Switches between two nonpivot gaps on opposite sides use only the
first-kind chain between the exchanged labels. This proves sufficiency
for every cut and includes switch sequences through intermediate witnesses.

**Size and tightness.** If a nontrivial SCC contains s labels, it produces
at most s−1 first-kind records. Each of these s labels has an incoming
occupied incidence inside that SCC, and these incidences are distinct.
Every second-kind record uses one occupied incidence outside its gap's
SCC. The total is thus at most N minus the number of nontrivial SCCs.
With no nontrivial SCC it is zero. The uniform bound max(0,N−1) is sharp.
Take N distinct labels of supply one and N singleton rows admitting all
labels. At the first interior cut every label must have one weight,
requiring at least N−1 pair equalities in this representation.

The connected components of the active equality records at any one cut
are its canonical partition. Indeed binary weightings constant on the
components are exactly the invariant binary weightings. Such colorings
determine an equivalence relation uniquely.

## 5. Fixed output addresses

Let W≥0 denote the cumulative sum of nonnegative integer weights and r≥0
a zero-based output ordinal. W(N) is known from the supplies. If r≥W(N),
all assignments are exhausted. Otherwise obtain the witness slot i with
W(i)≤r<W(i+1), skipping zero-weight slots. A single physical address
(i,inner offset) is valid for every completion iff

1. W(i) is invariant, and
2. r−W(i) is strictly less than the minimum weight of a possible label
   at slot i.

The first condition fixes the offset. The second guarantees the owner.
Both are necessary separately. A fixed address alone need not identify
the same RDF label in every completion. Resolving the actual term still
requires an access to the stored frame unless that identity has its own
certificate.

## 6. Transfer to a larger integral flow model

The first two sections work beyond the plain unit incidence graph under
the following explicit conditions.

* Every legal completion is represented by an integral flow with fixed
  balances and integral lower and upper capacities. Every such flow
  corresponds to a legal completion, allowing multiple representations.
* Each target gap is one vertex of fixed demand. Its only incident
  variable-flow arcs are inward unit arcs with distinct key labels for
  that gap. Their selected labels are sorted to form the row.
* The part of W before the target row is affine in the flows.

Use the usual residual arcs for capacity increases and decreases. Integral
flow differences decompose into unit directed cycles. Each simple cycle
changes the target set by at most one replacement, so the rank, clamp
and overlap arguments are unchanged. A gap's unused incoming unit arc
supports its key iff its endpoints are in the same residual SCC. Check
linear score potentials on the **full** residual network, including
auxiliary vertices. The adjacent-pair reduction and compressed event
schedule require the original incidence structure. They are not claimed
for arbitrary auxiliary networks.

For instance, a per-label chain ordered by gap can carry its remaining
supply downstream and release a unit to each chosen gap. Bounds on the
cumulative count at existing gap boundaries translate directly to bounds
on that chain. This includes consistent exact ordinal pins once their
positions are separate singleton gaps. Pins on boundaries inside a still
unresolved sorted gap require further reasoning. The plain reference
implementation does not implement arbitrary chain bounds.
