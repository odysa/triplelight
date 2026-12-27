# Trading one orientation guarantee for the other

A planner may have a strong guess about which orientation will be
expensive on cache hits. What price must it pay for relying on this guess?

Let U(k)=[k>0]. Let H be a known, nondecreasing discrete concave price
with H(0)=0, H(1)=1, flat from m. Write B=H(m). Exactly one orientation
has price H and the other has price U. Their assignment is hidden. In
world F the forward side costs U, in world R the reverse side costs U.
As in the [online construction](traps.md), the graph is undisclosed and
no cost feedback is available. All prices and graph facts are fixed
before sampling any scheduling coins. We use exact arithmetic and allow
arbitrarily large finite populations of visitors.

**The achievable guarantees (1+p,1+q) in worlds F and R are precisely**

    p ≥ 1,    q ≥ 1,    p q ≥ B².

This includes strongly biased choices. At B=8 a forward preference can
offer factors 5 and 17, or 2 and 65. Without a preference the optimum
is 9. A factor here bounds logical work against the respective optimum.
It is not a predicted ratio between the directions or their latencies.

## Necessity

The swapped row of [the lower bound](traps.md) uses only that after m
deliveries a shared position costs B in the expensive orientation and
one in the cheap orientation. Set c=e=B in that argument. The same
private bound holds because all marginals are at most one. This gives
pq≥B² for randomized rules. To see p≥1 and q≥1 separately, hold the
price assignment fixed. Give each side one deterministic root always
continuing on the reference, with equal tree sizes. Every position now
has only one visitor. Use the same 2T cuts with K=2T. The good event
is certain and c=e=1. Both inequalities use the same factor, giving a
necessary factor of two even with the assignment disclosed.

## Sufficiency

When p≤q, put z=min(p,B). Then z≤p and B²/z≤q, since q≥B and pq≥B².
When q<p, exchange the roles. It therefore suffices to attain p=z and
q=B²/z for 1≤z≤B. If B=1 both prices coincide and the ordinary race attains two.
Otherwise use the [equal race with atom budgets](bound.md) with the
following virtual charges, fixed throughout execution.

    t = (z−1)/(B−1)
    A_F = (1−t) U + t H,     A_R = H.

At each position write k for the scheduler's count and b for any
feasible comparator's count. Split payments into inside I and outside O
by whether the comparator bought the occurrence, including parked
payments. For its virtual charge A we have

    I+O ≥ A(k),    I ≤ A(b),    Σ(O−I) ≤ 0.

The sum ranges over both orientations. These statements depend only on
virtual charges and compulsory choice. No real price needs to be known.

For a real charge g, a multiplier λ common to both orientations and an
excess target a, we will show

    g(k) ≤ (1+a) g(b) + λ (O−I).

There are two sufficient tests at a position.

1. If λA dominates every marginal of g and λA(b)≤a g(b), use
   g(k)≤g(b)+λO. For k≤b this follows from monotonicity. Otherwise
   subtract charges and apply A(k)−A(b)≤O. Now λI≤a g(b) suffices.
2. If λA(k)≥g(k) and 2λA(b)≤(1+a)g(b), use
   g(k)≤λ(I+O)=λ(O−I)+2λI. No marginal comparison is needed.

In world F take λ=1 and a=z. The first test holds for both orientations.
Forward has first marginal one and A_F≤zU. Reverse has A_R=H.

In world R take λ=B/z and a=B²/z. Reverse passes the first test since
λ≥1 and λH≤aU. For forward observe H≤λA_F pointwise. For positive k
the ratio H(k)/(1−t+t H(k)) is maximized at H(k)=B.
Also A_F≤H and 2B/z≤1+B²/z by z≥1. Thus forward passes the second
test. Summing the inequalities proves the claimed guarantees against
every feasible comparator, hence the optimum in each world.

The argument charges a single schedule twice, with different algebraic
multipliers. Using different execution schedules after discovering the
price would not establish this result. The construction requires no
extra feedback and at most one extra atom per position. It does not
address one common unknown price on both sides, or an arbitrary mixture
of expensive and cheap keys within a side.

## Related work

[Tang and Zhang](https://arxiv.org/abs/2608.04994) prove an oblivious
randomized lower bound of two for vertex cover with arriving edges,
including bipartite inputs. [Lu, Ren and Liu](https://arxiv.org/abs/2606.22831)
study consistency and robustness for weighted vertex cover with local
advice. Their deterministic general-graph trade-off also has reciprocal
excesses. Both are preprints. Here all demands can be announced, the
algorithm itself chooses which constraints to disclose, and each guarantee
compares to the optimum at one of two hidden assignments of a submodular
charge. The bounded-degree FIFO construction and the two separate
multiplier tests use those features. We make no priority claim for the
reciprocal form of the trade-off.
