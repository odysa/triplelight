# What one price per gap can certify

Use [the repeated-subscription tariff](../repeated-subscriptions-01/MODEL.md).
One cut follows each batch. A cut is a position in time, unrelated to a
graph separator in the data. Prices and reported objective numerators in
this directory use eighths of a service unit. The family example labels
its own units separately.

## Matching lower and upper bounds

Let P be the set of integral histories that obey the request, update
and service rules, with capacity temporarily removed. Let C(h) be the
bill and L(h) the vector of occupancies. The priced bound is

    D(z) = min over h in P of 8 C(h) + z · (L(h) − K).

Every z ≥ 0 gives a lower bound on eight times the feasible optimum.
Conversely, take any distribution of such histories with E[L] ≤ K
coordinatewise. For **every** nonnegative real vector u,

    D(u) ≤ 8 E[C] + u · (E[L] − K) ≤ 8 E[C].

If the right hand side equals D(z), even an unbounded search over real
prices cannot improve on z. This uses no assumption on the denominator
of optimal prices. The distribution need not be a usable policy. A
history matching the optimum while violating capacity at one position
cannot run on a 64-slot store. No expected-capacity schedule is credited
as a physical execution.

[verify.py](verify.py) obtains D(z) by minimizing independently, recomputes
every history from its chosen start ordinals, and uses exact rational
expectations at **every** cut. A single feasible optimum suffices as
a one-point distribution when its bill is D(z)/8. Otherwise the packet
supplies the complete mixture. The same checker bills the released
feasible schedules with hard capacity at every cut. Cost rounding is
always per roster.

## Reprice every position in one scan

Assume at most two words per column and no beneficial full-row offers.
Local requests for one column need only four states. An outgoing mask
records which words will hit at their next request. At a request charge
for service, admissions and any validation. Retaining the mask through
the following segment pays its population times the sum of intervening
prices, obtained by prefix differences. If a word is unrequested its
state must carry through. The final mask must be zero.

For every segment between consecutive local events, combine optimal
prefix and suffix costs at the same state. Let a, b, e denote the best
conditional costs at populations 0, 1, 2. Infinite values denote missing
states. Changing just one cut in the segment by x changes its column
minimum to

    min(a, b+x, e+2x).

Write U = max(2(a−b), a−e) and V = 2(a−e)−U. The minimum equals

    a − [max(U−2x,0)+max(V−2x,0)]/2.

If 2b ≤ a+e, the two breakpoints are a−b and b−e. Otherwise the line
of slope one never undercuts the other two, and both breakpoints are
(a−e)/2. The zero state is always available. Missing slopes contribute
no breakpoint on the finite grid. The implementation uses a sentinel
much larger than any sum in these inputs.

For a grid 0 through R and a current price on that grid, changes satisfy
−R ≤ x ≤ R. Drop breakpoints below this window and clip those above
it. Clipping changes the constant by the same amount at x and at zero.
Add the two doubled breakpoints to histograms across the entire segment
using two range endpoints per entry. Sweep in time and take a descending
prefix sum of counts and excesses at each position. Subtract the value
at zero and include the linear term −Kx. This computes the value of **all
single-coordinate changes from one vector**, including half-grid
intersections, with O(N + TR) work and space for N distinct batch requests
and T cuts on the active columns. This bound excludes raw input expansion,
the initial column directory, and any subsequent search. No result here
makes simultaneous multi-position changes free. The exhaustive check
recomputes every alternate price on small instances without this identity.

The implementation skips price changes on the ten small rosters with
beneficial row offers, enumerating those offers in the independent direct
calculation. It tries one boundary move, the best single move, up to
eight greedy moves and up to four improvements that can first lower a
single price by 1, 2, 4 or 8 eighths. It records only strict gains.
It can get stuck, even on these inputs.

## Finding a matching mixture

This part explains discovery. No discovery step is needed to verify a
bound. For fixed paid rows the priced objective is a sum of unary and
nonpositive binary terms over eligible stays. Continuing a hit avoids
a write, contributing a negative product. Two uncovered misses in one
column are cheaper to serve together, giving service
3−x−y−xy for the incoming hit bits. With at most one uncovered request
service is affine. For any two minimizing sets, submodularity bounds
the sum at their union and intersection by the sum of their costs.
Minimality forces equality. Both are minimizing sets.

[columns.py](columns.py) chooses hits at destinations. Its states record
whether the last request for each word was a hit. Tied predecessor arcs
form a layered graph of minimizing histories. Through any optimal arc
the required hits are its own labels plus those present on every
optimal prefix and on every optimal suffix. Intersect over the arcs
labelled by hit j to get the implications of j. Remove forced and
impossible decisions, and group mutually implying hits.

The remaining assignments are exactly the closed subsets of this
implication relation. To see sufficiency, for each selected hit intersect
all minimizing sets containing it. The result is a minimizing set with
exactly its implied hits. Take their union with the intersection of
all minimizing sets. Closure ensures this is exactly the desired set.
This argument concerns a fixed choice of paid rows. A successful
certificate from any one globally minimizing choice suffices. Failure
on that choice need not rule out others.

Let A count optional group occurrences on each cut, and b be capacity
less the always-present load. The LP in [hull.py](hull.py) seeks
probabilities x with

    A x ≤ b,    0 ≤ x ≤ 1,    x_i ≤ x_j whenever i implies j.

Maximize the total optional load on positive-price cuts. If all of them
are saturated, choose the same uniform threshold for all variables, taking
a group when its probability meets the threshold. Every realization is
closed. Sorting distinct levels gives an explicit finite mixture, with
expected loads A x plus the forced loads. By saturation its expected
bill is exactly D(z)/8.

When b has a negative entry, raising that cut price improves the cost
of every minimizer of this row choice. Otherwise write B x ≤ d for
boxes and implications and t for the indicator of positive prices.
If the maximum of t·A x is below t·b, let μ,ν ≥ 0 be optimal dual
multipliers for A,B. Every closed assignment with x ≥ 0 satisfies

    (μ−t)·(A x−b) ≥ t·b − μ·b − ν·d > 0.

This follows from Aᵀμ+Bᵀν ≥ Aᵀt. Thus μ−t identifies a joint price
direction even when every single move stalls. It is nonnegative at
zero prices. The finite grid, extra paid-row choices and fixed iteration
limit can still defeat the search. Recompute the true price for every
proposed step. On this archive the final evidence succeeds. There is
no general completeness or running-time guarantee for discovery.

## Certifying the integer optimum

Each distinct batch request for a 64-bit word can retain that word to its next request, except across a dirty update. Such a stay covers precisely the cuts after its source batch through the cut immediately before its destination batch. A retained word that would be dropped without a hit can instead be dropped at once. At a batch all reads precede writes. This normal form suffices because eviction is free and prefetch is excluded.

Write C for the total integer service, write and validation charges, L for the vector of cut loads, K for the common slot count, and z for nonnegative integer prices in eighths. Compute

    D = min 8 C + z · (L − K)

over all normal-form schedules after dropping capacity. Every feasible plan costs at least D/8. A feasible plan attaining D/8 would simultaneously minimize this expression and have zero slack wherever z is positive.

For a word grid with height h and width w, buying a full row costs w+1. A row with at most (w+1)/2 requests is weakly dominated by buying those words individually, regardless of which other offers serve misses. Enumerate the remaining row-offer subsets. For any fixed subset a column with m unserved misses costs min(2m, h+1). Columns are then independent in the priced problem. Exactly 30 rosters have no undominated row offers. The other ten have two such batch-row opportunities each, counting both editions. The checker rejects more than twelve. No claim of a polynomial algorithm in that parameter is made.

## Why two parity bits can rule out equality

Select an integer weight vector g and up to two sets of cuts. The checked witnesses use at most three nonzero weights, each +1 or −1. Positive weights must be on priced cuts. Each cut set has at most two elements.

For a purported attaining plan, let s = K − L. Then s is nonnegative, vanishes on priced cuts, and

    g · (L + s) = K Σ g.

For each set of cuts, the sum of L+s over the set has the parity of K times the size of the set. Replace every slack s_t by its residue 0 or 1. This preserves both parity constraints. Since every cut that can have slack has nonpositive weight, this change can only increase the weighted sum. Slack on a cut outside the sets can be omitted entirely.

At cost D, maximize the signed sum over all minimizing schedules and these independent residual slack choices, subject only to the two parity conditions. This allows loads above capacity and slack choices unrelated to the loads. Every attaining schedule still supplies a candidate. **If no candidate exists, or its best value is below K Σ g, equality is impossible.** Thus 8 C ≥ D+1, and the lower bound becomes ceil((D+1)/8). This is a one-sided test. Relaxed feasibility does not imply an original cache schedule.

## Independent evaluation

[direct.py](direct.py) processes one column at a time. Two bits track which words are already kept to their next request. On each column event, read both words before changing either slot, pay miss service, and choose an outgoing subset of eligible requested words. Keeping a miss incurs a write. Continuing a hit does not. Words outside the event are unchanged. Charge each selected stay its entire cut price and update validation at the source. All selected stays must terminate, so the mask is empty at the end of the column.

At the same time, add each stay's signed weight and flip each alarm bit according to the number of marked cuts on its interval. All three interval summaries are obtained by differences or XOR of prefixes. For each pair of retained-word mask and alarm mask retain the least priced charge, breaking ties by greatest reward. Two paths to one such state have identical possible suffixes. Any worse record can therefore be discarded. When the word mask returns to zero at column end, carry the alarm table into the next column. At the end retain only outcomes with global minimum D across all row choices. Fold in the allowed slack bits. Compare the maximum for the required parity vector with K Σ g.

With at most two word rows and two alarms this step has at most sixteen mask states and four outgoing subsets per event. After demand expansion the check is linear in cuts and distinct batch requests for a fixed row-offer subset, under unit-cost arithmetic. The full check also enumerates row subsets. It uses no interval branch tree, history oracle, price optimization, flow, residual graph, or implication table. Verifier cost is separate from discovering prices, reading inputs, computing the original answers or generating an upper schedule.

## The four witnesses

Cut indices are zero-based and name the cut after that batch. Values in the two right columns are signed load summaries in slots. For the first two rows a larger value is better for a hypothetical equality.

| Roster | D in eighths | Signed load expression | Parity sets | Required | Best |
|---|---:|---|---|---:|---:|
| 21 | 16,200 | L56 − L20 − L112 | {20}, {72} | −64 | −65 |
| 26 | 18,392 | L275 − L265 − L366 | {366} | −64 | −65 |
| 27 | 17,384 | 0 | {28,77} | 0 | infeasible |
| 29 | 15,592 | 0 | {56,57} | 0 | infeasible |

In the first two expressions, add residual slack to each unpriced term as described above. K is even, hence each listed alarm requires even parity. For 21, dropping either parity test increases the maximum to −64. Merging the two into one combined parity raises it to −63. For 26, dropping the sole test yields −64. For 27 and 29, parity alone suffices. These are ablations at the chosen prices and weights. Alternative proofs may be shorter.
