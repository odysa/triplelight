# Exact randomized schedules with rank-dependent costs

The [hub experiment](HINTS.md) left the optimal mixture unresolved when
its sufficient condition failed. The [original pooling argument](PROBES.md)
extends to **every positive nondecreasing charge sequence**, including
ties, concave, convex and mixed curvature. The charges price whole ranks.
They need not describe the cost of an individual storage operation.

## Information and available actions

Take n alternatives, integer 0 ≤ b ≤ n, t=n−b and a separate ordinary
input. For 0 ≤ r ≤ t let Aᵣ be a strictly increasing sequence of ordinary
excesses starting at zero. Take g>0 and 0<w₁≤…≤wₜ. Put w₀=W₀=0 and
Wⱼ=∑ᵢ₌₁…ⱼ wᵢ. Ratios are one plus excess. Costs are normalized on each
input, and the adversary fixes its input independently of the coins.

A reduced pure action takes r reverse probes, exempts b labels outside
the first r alternatives, then orders the remaining x=t−r labels. Its
ordinary excess is Aᵣ. The alternative at position i pays excess g wᵢ.
Other alternatives pay zero excess. The following two conditions suffice
to transfer the result to an observation game.

1. **Lower bound.** Fix any policy seed on the ordinary run. Some r
   gives ordinary excess at least Aᵣ. Outside the first r labels, all
   but at most b alternatives remain indistinguishable until their
   own paid gates. Take the first t−r such gates on the ordinary run.
   Their i-th label incurs at least g wᵢ excess, even if the policy
   changes direction.
2. **Attainment.** The scheduler can realize each reduced action with
   no larger cost on any input. For each revealed defect it must be
   able to complete the cheaper remaining proof with paid progress.
   This condition also requires the stated observation order and
   inspection budget.

For private prefixes Aᵣ=Dᵣ/V, wᵢ=i and g=G/L. With a paid reusable
negative hub proof, Aᵣ is unchanged, wᵢ=C+6i and g=1/L. The shared
postings must be paid at least once before the first gate. Subsequent
gates require at least six new private cells each. In either game
a proof is mandatory even with a public all-negative family. Full
component metadata, free multi-label disclosures or a shortcut for
the private postings can invalidate the reduction.

When t=0 every alternative can be inspected and the value is one.
Otherwise the exact deterministic ratio is

    1 + minᵣ max(Aᵣ, g wₜ₋ᵣ).

## Matching bound and lottery

For a randomized policy let qᵢ=Pr[x≥i]. If the maximum expected excess
is at most g y, consider the suffix of the last j+b alternatives.
On each seed at least min(j,x) of them have paid ranks. Their total
charge is at least W_min(j,x) because the charges never decrease.
With cᵢ=Aₜ₋ᵢ₊₁−Aₜ₋ᵢ the necessary inequalities are

    1 ≥ q₁ ≥ … ≥ qₜ ≥ 0
    Sⱼ = ∑ᵢ₌₁…ⱼ wᵢqᵢ ≤ min(Wⱼ, y(j+b))
    Aₜ − ∑ cᵢqᵢ ≤ g y.

For w=(2,1), b=0 and both alternatives tested, the last alternative
can have rank two and pay one. Its suffix need not pay W₁=2. The
solver rejects this decreasing input.

**Pooling.** Merge adjacent increasing or equal cᵢ/wᵢ rates, using
the ratio of block sums. Each merge shifts reward to earlier indices,
so it upper-bounds ∑ cᵢqᵢ for nonincreasing q. Equality holds with q
constant on each resulting block. At each block endpoint j let δⱼ be
its rate minus the following rate, with final following rate zero.
Summation by parts gives the maximal saving

    B(y) = ∑ⱼ δⱼ min(Wⱼ, y(j+b)).

To see attainability assign each endpoint its displayed Sⱼ upper
bound, set S₀=0 and use chord slopes in W coordinates for q. The
piecewise linear inverse of j↦Wⱼ is concave, since w is positive
and nondecreasing. Its scaled translate capped by the identity is
concave and nondecreasing. The chord slopes therefore obey the
intermediate bounds, are nonincreasing and lie in [0,1].

**Value and prior.** The equation Aₜ−B(y)=g y has a unique root
in (0,Wₜ/(t+b)). At the right endpoint all ranks can be taken, making
the left side zero. Scan the nondecreasing breakpoints Wⱼ/(j+b)
including ties. Give the ordinary input weight g. At every endpoint
where y(j+b)≤Wⱼ, add weight δⱼ to each of its last j+b alternatives.
Normalize all weights. The active suffix charges cover g δⱼ Sⱼ
in the weighted loss. Every remaining saving is bounded by δⱼ Wⱼ.
Substituting the root equation gives a weighted excess of at least
g y against every pure action.

**Realization.** Draw x from qₓ−qₓ₊₁ with q₀=1 and qₜ₊₁=0. Number
labels in descending order. The first x+b get b inspections of charge
zero and ranks 1…x. The others get zero excess by reverse probing.
Let m be the last index of the initial q=1 plateau, e the end of
the next plateau and v=qₑ. The interior root gives 0<v<1.

For each later plateau (i,j] present when x≥j, rotate its ranks
uniformly over positions i+b+1…j+b. Its unconditional mean charge
is qⱼ(Wⱼ−Wᵢ)/(j−i)=y since both endpoints bind. For x=m rotate
the first m+b slots together. For x≥e mix whole rotations of the
first e+b slots with separate rotations split after m+b. For the
last e−m labels the required conditional charge lies between the
two means

    Wₑ/(e+b) ≤ y/v ≤ (Wₑ−Wₘ)/(e−m).

Indeed v=[y(e+b)−Wₘ]/(Wₑ−Wₘ), Wₘ≤y(m+b) and y(e+b)<Wₑ.
If the means coincide a whole rotation suffices. The earlier labels
also have unconditional mean y by symmetry and Sₑ=y(e+b). Thus the
lottery equalizes every input at **1+g y**. The same argument handles
flat rank charges. It assumes no particular curvature of A.

## Implementation and checks

[pool.py](pool.py) solves the two graph variants and arbitrary rational
rank games. Value and pooled slopes cost O(t) rational operations and
space. The explicit prior costs O(n). [rotations.py](rotations.py)
samples a schedule with O(n) arithmetic work and space. It stops at
a support point x with conditional probability 1−qₓ₊₁/qₓ. Given a
partition it draws one uniform integer below the least common multiple
of the group lengths, giving every group a uniform cyclic shift.
Integer sizes, random bits and exact fraction arithmetic have their own
costs. The common denominator can be large. Explicit enumeration uses
O(n²) actions and O(n³) arithmetic work in the worst case. A single
sample avoids this expansion.

```python
from random import Random
from bench.vldb.crj.hidden_gates.family import Family
from bench.vldb.crj.hidden_gates.pool import shared
from bench.vldb.crj.hidden_gates.rotations import draw

policy = shared(Family(8, 1, 31), 2)
print(policy.randomized, draw(policy, Random(17).randrange))
```

| n, h, L, b | Two-action ratio | Exact ratio |
| --- | ---: | ---: |
| 2, 1, 7, 0 | 323/263 | 1241/1016 |
| 3, 2, 11, 1 | 1117/977 | 145/128 |
| 5, 7, 85, 2 | 2827/2422 | 2827/2422 |
| 8, 1, 31, 2 | 745/619 | 18177883/15556264 |

```sh
python3 -B -W error -m unittest bench.vldb.crj.hidden_gates.test_ranks
```

The tests replay the paid hub controller for every b in these four
families. Separately they check 3,480 reduced pure actions over 207
small parameter cases and 873 actions for a rational mixed-curvature
case. Three tiny lotteries enumerate every integer sampler branch.

An independent check drops delivery costs in the original full-word
[game tree](exact.py). Any legal hub skip can be simulated there by
replaying the already paid closed set in BFS order for zero additional
distinct cells. This gives a lower bound on simultaneous hub cost.
The emitted hub schedules pay one new cell per delivery. Their two
coordinates coincide, attaining the lower bound. Four tiny checks
cover 79,845 states in total, including adaptive list inspections.
This count reuses the original observation trees under a changed
objective. Larger cases rely on the proof and reduced-action checks.
These conclusions apply to the specified work model only.
