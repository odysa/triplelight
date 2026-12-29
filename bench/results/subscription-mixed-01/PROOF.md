# Proof and replay details

## Capacity prices

Use the [original tariff model](../repeated-subscriptions-01/MODEL.md).
All ordinals are zero-based. A legal stay starts at a request for a
word, ends at its next request, and spans the gaps from its start batch
through the gap just before its end batch. A changed word cannot cross
the update. The final gap always has load zero and is included in all counts.
The variable `x_j` selects the stay with source ordinal j.
Write L_t for the selected load after batch t, K = 64, and C for the
integer bill including service, writes and validation.

The ordinary priced numerator is the minimum of
`8 C + sum_t z_t (L_t − K)` over histories with capacity relaxed.
For nonnegative z, dividing by eight gives a lower bound on every feasible
bill. Conversely any distribution of relaxed histories with expected
loads at most K bounds every such priced minimum from above by its mean
bill. [Replay](replay.py) matches these bounds at each released z using
the earlier [outgoing-state solver](../subscription-prices-01/direct.py)
with no signed rewards or parity constraints.

## Exactly which pairs matter on roster 29

Let H(P) be the convex hull of the vectors of complete column-history
marginals attained by histories respecting capacity at every gap in P,
with all other capacities relaxed. Equivalently a vector belongs to
H(P) if some coupling of its marginals satisfies those capacities almost
surely. There are no undominated full-row offers on this roster. Hence
the expected bill is a linear function of the marginal vector.

For any set S of unordered pairs of distinct gaps, minimize that bill
over the intersection of all H({t}) and all H(P) for P in S. Put
A = (56,57), B = (216,217). The exact minimum is

~~~text
1,949 + ½ · |S ∩ {A, B}|.
~~~

This statement allows the entire local convex hull. It covers arbitrary
valid linear inequalities on those marginals for a single gap or for
one of the selected pairs. It does not constrain formulations that keep
additional cross-column correlations or impose larger joint checks.

### Upper witnesses

[The witness](witnesses.json) gives two sets of source IDs to toggle in
the corresponding released histories. Call the results X and Y. They
have equal probability and bills 1,939 and 1,959. Only columns 12, 66,
70, 119, 152 and 165 differ. Set Y′ = Y − {474} + {460}. This swaps
a stay spanning [54,59) for one spanning [53,58) and preserves the bill.
Each history in the table has probability ½, except the last row which
uses the original feasible schedule with probability one.

| Pairs from {A, B} in S | Histories | Mean bill | Pairs whose hulls reject these marginals |
| --- | --- | ---: | --- |
| Neither | X and Y′ | 1,949 | A, B |
| A | X − {474} and Y′ | 1,949.5 | B |
| B | X − {1848} and Y′ | 1,949.5 | A |
| Both | Feasible schedule | 1,950 | None |

All rows satisfy every individual-gap hull. To check a row,
[the verifier](roster29.py) swaps entire column histories between the
two trajectories. This preserves every column marginal. With k differing
columns there are 2^(k−1) choices up to exchanging outputs, at most 64
here. Each choice gives one joint distribution. Record the positions
at which both trajectories meet capacity, and mark every pair within
that set. The verifier checks that all positions and all pairs outside
the last column of the table are marked. It also replays the two bills
after every swap. Different pairs may use different swaps. This is why
four rows prove upper bounds for all subsets S.

For each unmarked pair the verifier checks a separate impossibility
condition. Both expected loads are 64. Every column has just one or
two possible histories under its given marginal, each with the same
combined-load parity for that column. The total is odd. Feasibility
would require both loads to be exactly 64 almost surely. This excludes
arbitrary couplings, including distributions with more than two global
histories. The same test on the earlier X,Y point finds 15 conflicts.
For example the differences between X and Y on columns 12, 66, 119 and
165 are (1,2,1,2) at gap 56 and (1,0,1,2) at gap 57. The remaining
columns have zero difference there.

### Matching lower prices

Group eligible stays arriving at the same (destination batch, word column)
event. Each group g has at most two stays, ending together. Write L_gt
for its contribution to load at t. For a set P of one or two gaps and a
set J of marked groups, the following inequality is valid.

~~~text
F = sum_g floor((sum_{t in P} L_gt + 1[g in J]) / 2)
F ≤ R = floor((K |P| + |J|) / 2)
~~~

Sum before rounding down to prove validity. Use P = {56,57} and mark
only the group containing source 504. Let D be the 162 eligible stays
spanning both gaps. The inequality simplifies to

~~~text
sum_{j in D} x_j + x_504
 + x_480 x_494 + x_481 x_482 + x_488 x_489
 + x_495 x_496 + x_499 x_500 ≤ 64.
~~~

The verifier tests this identity on every local subset, including unseen
states. Twice the left side is bounded by L_56 + L_57 + 1. For B = (216,217),
recompute D on the second pair, obtaining 150 stays. Add 1,374 to every displayed
source ordinal outside D, including 504, to get the second expression.
The verifier checks both expressions independently. On X,Y they evaluate
to (67,62) and (66,63), respectively. Each expected excess is ½.

For each special pair in S remove the original prices of ½ at its two
gaps and add a unit charge on its inequality's excess. Every expected
charge is nonpositive on the required hulls. Each product in these
expressions is local to one column, so its expectation is determined by
the given marginals. The minimum priced bill over unconstrained histories
therefore bounds the relaxed optimum from below. The four exact state
calculations give 1,949, 1,949.5, 1,949.5 and 1,950, matching the four
upper witnesses. This also proves that the two displayed inequalities
alone, together with ordinary expected capacities, attain the respective
full-hull bounds when the corresponding pairs are selected.

## Verifying a direction

In each direction, `prices` lists additive changes to z, and each entry
of `rows` is [weight, P, tags]. The tag of a group is its least eligible
source ordinal. A trial of size s changes the objective numerator to

~~~text
8 C + sum_t (z_t + s delta_t) (L_t − K) + s sum_j weight_j (F_j − R_j).
~~~

Trial sizes are 1, 2, 4 and 8. The verifier rejects negative capacity
prices and also limits the net added binary product coefficient at each
event to eight. The latter condition preserves a submodular objective.
An uncovered two-word request costs `3 − x − y − xy` in ordinary units.
The product price can consume the existing discount. Write terms already
have nonpositive products and are unchanged.

[Pricing](pricing.py) uses the original model for all eight nontrivial
mixtures, which have height two and no undominated full-row offers.
In a column, the two state bits record whether each previous request
hit. Choose a subset of currently eligible hits. Charge the price over
the entire incoming stay and any validation fee. Charge a write exactly
when its source was a miss. Pay service for uncovered misses and the
additional table entry for the chosen hits. Untouched bits carry through.
The best cost per state suffices because every future cost depends only
on those bits. This evaluates all relaxed histories.

[An independent computation](polynomial.py) expands each floor on raw
endpoints. If a stay spans n of the selected gaps, its coefficient is
floor((n + b)/2), where b is one if the group is marked and zero
otherwise. Interaction vanishes unless both n values are odd. Then it
is +1 without a mark and −1 with a mark. This
solver decides outgoing stays. It pays linear charges and writes at the
source, and binary products when both hits arrive. For every admitted
trial the two approaches agree on the minimum and largest positive
product charge. The roster 29 controls also use the explicit expressions.

The [report](report.json) retains the step grid, including weaker
admissible steps and rejected steps. For example step 4 on roster 21
decreases the bound to 2,024. On the X,Y point, six of the eight detected
pairs include gap 58, which has price zero. Among the 36 choices of one
or two detected pairs, 33 therefore cannot remove a half-unit price from
each selected gap. This rejection concerns only that particular price
change. The `first_stress_eighths` array additionally removes both A
prices and varies the row charge through i/8 for indices 0 through 16.
Above one the direct dynamic program remains valid but submodularity
is lost. These stress values do not enter the certificate.

[Additional checks](negatives.py) enumerate all 64 relaxed schedules
of a small instance with two clean crossings and one dirty word.
Both solvers agree with direct billing under marked and unmarked
one-gap and two-gap rows. Corrupt toggles, duplicate tags, a repeated
capacity and a doubly charged product must all be rejected.

## The exhaustive point scan

For a pair u < v use quarter numerators a,b and local weights
`W_g = a L_gu + b L_gv`. Permit arbitrary offsets r_g from 0 through 3.
Use local tables `floor((W_g+r_g)/4)` and right side
`floor((K(a+b)+sum r_g)/4)`. The five numerator pairs are
(2,0), (0,2), (2,2), (2,1) and (2,3).

These vertices suffice for two nonnegative capacity multipliers and
arbitrary integer local tables with tight offsets. Integral multiplier
parts can be peeled off with the corresponding integer load terms,
weakly improving violation by expected slack. For fixed tables f the
pre-floor bound is

~~~text
K(x+y) + sum_g max_S [f_g(S) − x L_gu(S) − y L_gv(S)].
~~~

On the unit square this piecewise affine expression has a minimum at
an arrangement vertex. The possible nonzero differences of two subset
load vectors, up to sign, are (1,0), (0,1), (2,0), (0,2), (1,1), (2,2)
and (1,2). This uses the common end. The lines have x, y or x+y
half-integral, or x+2y integral. Intersecting them with each other
and the square edges, then removing integral parts, gives the five
nonzero vertices above. At a vertex the offsets are in quarters.
Subtracting their integer parts and taking each largest allowed local
integer table gives the stated floor form.

[The scan](separate.py) subtracts deterministic load from each capacity.
Translating the corresponding offset by its deterministic weight adds
the same quotient carry on both sides. A zero transferred residue
suffices because any positive remaining residue can only raise the
right side. For remaining groups keep just
the best score per accumulated residue, charging each quotient carry.
Equal live masks and remaining capacities give identical scores. Counting
these label pairs in time order retains multiplicities. The source-side
control reverses intervals [s,t) to [T−t,T−s) before grouping, with T the
gap count. The scan compares violations at given points, independently
of whether adding the corresponding prices improves the bound.

## Optional reconstruction

[Discovery](rediscover.py) uses the sibling archive's
[minimum-history implications](../subscription-prices-01/PROOF.md)
and [exact simplex](../subscription-prices-01/hull.py). It searches
for probabilities of tied hits saturating the paid gaps. At a joint
service event the two eligible hits are comparable on the minimizing
face. Otherwise two incomparable minimizing histories would contradict
the strict submodular discount by taking their intersection and union.
The code checks the implications. With ordered hit probabilities h ≥ l,
a live pair has odd occupancy probability h − l. An unmarked half row
takes the less frequent hit, a marked one the more frequent. Mark
when h − l exceeds ½. If needed, flip the cheapest mark so K plus
the number of marks is odd.

Add violated rows and solve again. A remaining saturation deficit
supplies dual prices for a direction, which is checked independently on
the full domain. Otherwise threshold the probabilities to obtain
histories. For the two remaining histories on roster 29, bucket the
paid positions by the set of groups whose occupancy parity differs
between histories. For two positions in one bucket the parity of each
group's combined load is the same in both histories. Mark exactly the
groups with odd combined load. If their number is odd, rounding loses
half a unit on the right and nothing on the left, proving violation.
This recovers both mixed rows without the earlier signed proof.

Finally, for each recovered pair take the earliest stay common to X
and Y that covers precisely that pair among the paid positions and
can be removed from X without leaving the minimizing face. For the
first pair replace the chosen stay in Y by the earliest stay in X
but absent from Y that covers the same paid positions and keeps Y
on the face. These tie conditions use the verified hit implications.
The two deletions and the exchange are compared to the stored IDs.
Exhaustive swaps and billing establish their validity independently.
The search is specific to these released cases. Its cutting loop
stops after at most twelve rounds.
