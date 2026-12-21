# When can adapting the next sign probe help?

This note studies the sign-choice phase of
[weighted occurrence replay](crj-sign-prefix.md). Assume all `D` distinct
pair weights are known at no cost. Reading a label reveals whether
its weight contributes to the positive or negative mass. Each distinct
read costs one unit. An algorithm can stop as soon as its choice of
marked sign is safe for every unseen completion. We minimize the worst
number of sign reads, allowing deterministic adaptive probe orders.

This is an information model. The first-occurrence implementation avoids
sorting, materializing an order, or building a decision tree. The
mandatory full validation pass and linked occurrence visits are outside
the probe objective. A bound on probes alone implies no latency bound.

## Why arbitrary signs are possible

For each demand `(sᵢ,tᵢ)` use a second source `bᵢ` and a second target
`dᵢ`. Give every label disjoint vertices and one common predicate.
A positive label has the edges `sᵢ→tᵢ` and `bᵢ→dᵢ`. A negative label has
`sᵢ→dᵢ` and `bᵢ→tᵢ`. Targets have no outgoing edges. This realizes every
combination under positive closure and keeps every vertex degree,
endpoint domain and triple count fixed. A `VALUES` bag fixes the label
weights independently. This argument applies to observers of weights,
degrees and revealed signs. Graph access, correlated certificates and
other prior knowledge can reveal extra information.

## Fixed thresholds

**Theorem.** Suppose continuing is necessary exactly when both revealed
masses lie within fixed integer capacities `b₊` and `b₋`. The optimal
worst-case probe count equals the smallest `k` such that the `k` largest
weights cannot be assigned to these two capacities. A descending
weight order is optimal even among adaptive deterministic algorithms.

For the exact positive-tie rule, the capacities are `floor(N/2)` and
`ceil(N/2)−1`, where `N` is the total weight. For the factor-two rule
both capacities equal `ceil(N/3)−1`. Take zero probes on empty input.

**Proof.** If the largest `k` weights cannot fit, every sign assignment
to a descending prefix forces a decision by that point. Conversely,
suppose the largest `k` fit and fix a feasible two-bin assignment of
those weights as placeholders. Whenever an adaptive algorithm requests
a new label, match it to the smallest unused placeholder of at least
its weight. Reveal the sign of that placeholder's bin.

This matching succeeds for any sequence of at most `k` requests. Their
sorted weights are componentwise bounded by the sorted placeholders.
A feasible assignment can always use the greedy first choice. If a
larger placeholder had been assigned to that request, exchange it with
the chosen placeholder. Any displaced request still fits the larger one.
Induction gives the claim without knowledge of future requests.
Every revealed mass therefore stays within its capacity through `k`.
The answers are consistent with one fixed signing along that decision
path. This proves the lower bound. The strategy of reading in descending
order needs no bin-packing computation.

## A moving threshold reverses the conclusion

Under the guarded factor-two rule, after `k` reads one can stop exactly
when either revealed mass reaches

\[
 t_k=\max\left\{\left\lceil N/3\right\rceil,
                 \left\lceil (N-D+k)/2\right\rceil\right\}.
\]

The threshold moves because the budget of saved reads shrinks.
For weights `(3,2,2,2,2)` a descending order can leave masses `3:4`
after three reads, below `t₃=5`. Starting with `2,2,3` guarantees a stop
within three. Equal signs on the first two reach `t₂=4`. Opposite
signs give `2:2` and the three then forces `t₃`.

**Theorem.** For each integer `a≥5` take weights `a`, `a−2`, five copies
of `2` and `u` copies of `1` for any `0≤u≤a−5`. The guarded rule needs
exactly four probes in the adaptive worst case. Every fixed order needs
at least six in the worst case, and descending order achieves six.

**Proof.** Here `N=2a+8+u` and `D=7+u`. The first six threshold values
are `a+1, a+2, a+2, a+3, a+3, a+4`.

*Adaptive upper bound.* Probe two weights of two. If their signs differ,
probe `a`. One mass reaches `a+2`. If they agree, probe `a−2`. An agreeing
sign also reaches `a+2`. Otherwise the split is `4 : a−2`. Probe `a`
and one mass reaches at least `a+3` because `a−2≥3`.

*Adaptive lower bound.* For the first three probes, replace each requested
unit by an unused two in the adversary's account. Five copies suffice,
and the actual revealed masses can only be smaller. Give the first probe
an arbitrary sign. Split the first two probes across signs when one of
them is `a` and align them otherwise. In the split case, put the third
probe on the side opposite `a`. The other two distinct labels together
weigh at most `a`. In the aligned case the first two already weigh at
most `a`, so place the third on the empty side. Neither mass exceeds
`a` after three reads. This reply strategy knows only the requests made
so far.

*Fixed-order lower bound.* Consider its first five requests. Increase
some weights, if needed, to get a permutation of `a,a−2,2,2,2`. This
can only help those five probes reach the original thresholds. Assign
opposite signs to `a` and `a−2`. Pair one two with `a` and the other two
twos with `a−2`, so each side totals `a+2`. Always place the last two
requests on opposite sides. When both are twos, distribute them one per
side. When one is larger, put the last two-valued request on the other
side. When both are larger, their signs already differ. Thus each side
still lacks at least two units through the third read, and neither can
reach `a+3` on reads four and five. The same signs work for the smaller
original weights.

*Fixed-order upper bound.* Start in descending order. If `a` and `a−2`
agree, the second read suffices. Otherwise, after six reads the masses
sum to `2a+6` and each has the parity of `a`. Their common average
`a+3` is therefore impossible on either side, forcing at least `a+4`
on one side. This completes the proof.

## Independent checks

The [finite audit](../bench/results/crj-posting-oracle/sign-prefix/minimax.json)
covers all 2,713 integer partitions of totals from one to twenty.
Both fixed-threshold rules agreed with the subset-sum feasibility
calculation in all 5,426 cases. For the guard, a fixed order improved
on descending in 128 cases. Adaptive ordering improved on the best
fixed order in ten. The first strict adaptive gap was
`(4,3,2,2,2,2,2)` with costs five versus six. An independent direct
enumeration covers all 42 distinct orders and 128 assignments there.
A supplemental check covers all 136 members of the infinite family
through `a=20`.

The [adaptive recursion](../bench/vldb/crj/postings/sign_minimax.py)
minimizes over the next weight and maximizes over its two signs at
each revealed pair of masses. The fixed-order recursion instead
carries a set of still-live positive masses and requires one next
weight for all of them. A transition shifts that set by the chosen
weight, unions it with the old set and removes assignments reaching
either threshold. The two recursions use the completion oracle and a
bitset threshold calculation respectively. These checks address the
specified probe game. They do not establish priority over prior work
on threshold evaluation or online decision trees.

```sh
python3 -B -m unittest bench.vldb.crj.postings.test_sign_minimax
python3 -B -m bench.vldb.crj.postings.sign_minimax \
    | cmp - bench/results/crj-posting-oracle/sign-prefix/minimax.json
```
