# Revealing the graph has value even for randomized rules

Fix a positive integer m. One orientation charges min(k,m) for k occurrences of a key. The other charges [k>0]. The scheduler knows neither the graph nor which role is expensive. Under these rules, a randomized scheduler against an oblivious adversary has worst ratio at least

    (m+2+√(m²+4m))/4.

This is strictly larger than the [known-graph optimum uniform guarantee](lottery.md) (m+1)/2. The separation tends to one half as m grows. The deterministic upper bound 1+m still applies. The [FIFO construction](traps.md) subsumes this lower bound on general graphs. We retain the argument because it uses two simple chains and only 2m−1 requests.

Consider any randomized algorithm with a finite uniform factor R for the [reply model](bound.md). It succeeds almost surely and R bounds the expected bill divided by the optimal bill on every fixed instance. Take N=2m−1 disjoint pairs, two private entrance events each way, and two disconnected common chains of odd length X, as in the deterministic lower bound. The algorithm may work on all requests at once. Let Y_X be the smaller of the two maximum chain ranks disclosed before completion divided by X, using zero for a chain not reached. It lies in [0,1]. Count all committed deliveries.

On this equal graph swap the two role prices g_m and g_1 uniformly, independently of all algorithm coins. At least m roots exhaust in one role. Select such a role by a deterministic tie rule on the transcript. Its expected charge on the shared chain alone is at least (m+1)X/2 because the prices are hidden. The other role costs at least X Y_X. The all-low comparator pays X+2N. Therefore

    R ≥ (m+1)/2 + liminf E Y_X,

with all limits over growing odd X.

Now fix s strictly between zero and one. Independently of the algorithm, choose one role uniformly to be cheap and shorten its chain to the smallest odd length at least sX. Give the other role g_m and leave it long. Couple this run to the equal graph with identical random coins. When Y_X<s, with probability 1/2 the selected short role is the one with the smaller maximum on the equal graph. All its disclosed ranks are then strictly before the new terminal reply. Both transcripts agree, including next keys, since a path's terminating vertex is only revealed to have an empty row on that final reply. There is no graph-size side channel. On this event all N requests exhausted on the expensive role.

The event forces cost at least mX against a comparator paying at most sX+2+2N. All remaining draws have competitive ratio at least one, since their plans are feasible. Averaging the two fixed instances and taking limits yields

    limsup Pr[Y_X<s] ≤ 2s(R−1)/(m−s).

Put a=m/(2R−1)≤1, using R≥(m+1)/2. For 0<s<a the last bound is at most (2R−1)s/m by multiplication. The integral of Pr[Y_X≥s] over [0,1] is E Y_X. Fatou's lemma on the interval (0,a) gives

    liminf E Y_X ≥ ∫₀ᵃ [1−(2R−1)s/m] ds = m/[2(2R−1)].

Thus (2R−1)(2R−m−1)≥m. Taking the larger root gives the stated bound. The equal graph and the two shortened graphs at each s are fixed before sampling. The proof does not let the adversary inspect a run's coins and then change its input.
