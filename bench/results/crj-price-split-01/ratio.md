# Measuring the worst hidden price on one fixed execution

The online rule's guarantee is a bound for every graph. An individual trace can have much smaller regret. We study the worst ratio for an observed feasible schedule on a fixed set of demands. The comparator uses the same FIFO order and proof rule, but can buy different prefixes. Each position has its own unknown normalized concave price, flat from m. A position with at most m possible occurrences needs no plateau. Positions include graph, predicate, orientation, expanded vertex and predecessor. A different trace, witness rule or order requires a fresh calculation.

## Eliminate the price adversary before cutting

Let k_v denote the online occurrence count and let b_v denote a feasible comparator count at key v. Put K_v=min(k_v,m), u_v=[K_v>0] and F=∑ K_v. Assume positive optimum. For R=p/q≥1, the question is whether the following quantity is positive.

    max_{b,g} ∑_v [q g_v(k_v) − p g_v(b_v)].

The comparator is chosen to maximize this expression. For any fixed b, the choices at different keys separate. Every normalized discrete concave price is a convex combination of t ↦ min(t,j), j=1..m, by differencing successive marginal prices. As a function of j the signed charge q min(k,j) − p min(b,j) is nonincreasing through b and nondecreasing thereafter. One endpoint always maximizes it. Thus even though a common price can have an interior worst cutoff, **each individual key needs only the two extreme choices** in a worst independent assignment.

The maximum at a key is

    max(q u − p·[b>0], q K − p min(b,m))
    = q K − min(p b, p + q(K−u)).

For b=0 this gives qK. For b>0 the second cap is at most pm, so replacing min(b,m) by b in the inner minimum changes nothing. When K=0 the subtracted cost is p·[b>0], so positions bought only by the comparator still matter.

## A single cut tests a proposed ratio

Keep the hard implication arcs of the ordinary prefix network. Each maximal false cell (i,j) gives one arc from forward threshold i+1 to reverse threshold j+1. Forward purchases are sink-side and reverse purchases are source-side. Forward chains link lower to higher thresholds and reverse chains link higher to lower ones.

For a forward key, add one hub. Connect source to hub at cost p+q(K−u) and hub to each occurrence at cost p. For a reverse key swap terminals and reverse both arc types. The cheapest placement of each hub charges precisely min(p b,p+q(K−u)). The all-forward purchase is feasible, so any hard capacity above the cost of buying every occurrence at p is enough. For a query with only free pairs, explicitly report a zero denominator. Never divide by zero or add the case to a mean.

If the cut has value C, the exact maximum signed gap is qF−C. Positive means a worse case exists. Recover its comparator by reading the thresholds. Charge min(t,m) when p min(b,m)≤p·[b>0]+q(K−u), otherwise charge [t>0]. Both choices are optimal on a tie. Reprice both sets of prefixes to check the signed gap. At a zero gap, the two witnesses give an optimal hidden assignment and a cheapest comparator under that assignment. A flow of the same capacity as the cut proves that no assignment did worse.

## Exact ratios

Start at R=1. When the signed gap is positive, take the ratio of the two witness bills as the next R. It strictly increases and never exceeds the maximum. The denominator is a positive integer. At the next positive gap the winning denominator must strictly decrease. Indeed the previous witness line A−RB, of slope −B, was highest at the previous R and equals zero here. Any line strictly above it here must have less negative slope. There can be at most F positive steps since B≤A≤F whenever R≥1 and the gap is positive.

A tighter bound uses the same update. At a trial ratio R let Δ=A−RB be the maximum gap and let B be the winning denominator. At the next ratio R+Δ/B, any winning line with positive gap Δ′ and denominator B′ was at most Δ at R. Consequently

    Δ′ ≤ Δ(1−B′/B)
    Δ′B′ ≤ ΔB/4.

The second inequality uses x(1−x)≤1/4 at x=B′/B. At R=1 the potential is B(A−B)≤F²/4. If the next gap Δ′ is positive then BΔ′=BA′−AB′ is an integer at least one. Since Δ>Δ′ this gives ΔB>1 at the preceding step. After i positive solves the potential is at most F²/4ⁱ. A further positive solve requires i<log₂ F. There are at most ⌈log₂ F⌉ positive steps plus one zero-gap cut, including the case F=1. It also applies to finite groups sharing a price when the exact gap oracle returns bounded integer witness bills with A≤F. It specializes the familiar discrete Newton method to bounded integer bills. We claim no new general fractional optimizer. See [Dadush, Koh, Natura and Végh](https://doi.org/10.1287/moor.2022.1326) for accelerated variants and earlier complexity results.

Bisection also uses O(log(F+1)) cuts. Check 1 first, then bisect [1,F], retaining a witness whenever the lower endpoint moves and stopping at equality. The endpoint witnesses suffice at every trial ratio. Their bills are integers, so every such witness ratio above 1 has denominator at most F in lowest terms. Distinct endpoint ratios are at least 1/F² apart. This spacing argument applies only to the reduced witness set. A concave price with second marginal 1/101 can give observed and optimum bills 5+1/101 and 5 even when F=6. For instance, two sources each have one edge to a shared dead end. Both demand the same unreachable target with a reverse chain of five replies. Take both forward completions as the observation. All keys except the shared final end have one possible visitor. Once the interval is narrower, the retained ratio must be the optimum. Test that ratio once more for a zero-gap cut. All these operations use integer capacities.

For a collection of **independent** batches and a total-cost ratio, evaluate the sum of gaps at the same candidate R. This allows a different tariff even on coincident keys across batches. A single shared physical key across queries or a price common to a whole orientation creates a coupling the independent calculation does not enforce.

## Other menus and limits

For any independent finite menu of nondecreasing concave costs with g(0)=0, choose P_v=max_g q g(k_v) and use

    c_v(b)=min_g [P_v−qg(k_v)+p g(b)].

This cost is nondecreasing, vanishes at zero and is concave in b. Each function lies above its own midpoint chord, and using the pointwise minimum at the chord's endpoints only lowers that chord. Decompose c_v into capped lines and use one hub per nonzero term. General menus may need many hubs. Requiring one tariff per group breaks pointwise separability. First-touch and repeated-copy costs are logical prices. They cannot account for eviction, physical page order, encoding-dependent decoder effects or shared inference.

Relative regret for interval data and ratio optimization by signed differences have prior work. The specific observation here is the collapse of the per-key price choices to one cap derived from the measured online multiplicity. See [Averbakh (2005)](https://doi.org/10.1016/j.disopt.2005.07.001), [Dinkelbach (1967)](https://doi.org/10.1287/mnsc.13.7.492) and [Goel and Post (2012)](https://www.theoryofcomputing.org/articles/v008a015/v008a015.pdf).

## A common-price audit at lower cost

A price shared by all keys has a different worst ratio. At fixed trial ratio the signed gap is linear in that one price for every fixed comparator. Maximizing over the two choices (price, comparator) therefore needs only common capped lines j=1,…,m. The two-endpoint argument for one individual key need not survive this coupling.

For each j define N(j) as the observed sum of capped counts and C(j) as the minimum comparator sum. A hub of cost j and occurrence arcs of cost one compute C(j). C is a nondecreasing concave function of the cap because every plan cost is concave and the pointwise minimum preserves concavity. The fixed N is piecewise linear. Between adjacent kinks of N, the larger endpoint ratio N/C bounds the ratio everywhere, by comparing N against the chord of C. Once the largest observed multiplicity is reached N is constant. Thus test only 1 and the distinct positive observed counts clipped to m.

It is often safe to omit more solves. Given C at two candidate caps, a chord across their span lower bounds C at all intermediate kinks, so dividing N by that chord upper bounds every untested ratio there. When none exceeds a witnessed ratio, skip the interval. Otherwise split at a kink maximizing the bound. Every subproblem uses strictly fewer kinks. This chord rule can still visit all distinct candidates. Different schedules reuse a computed common optimum for each queried j on the same menu. When working with an optimistic and a certified prefix menu, apply this reasoning separately to each fixed feasible set. The [implemented control](cut.mjs) uses the independent-price reduction.
