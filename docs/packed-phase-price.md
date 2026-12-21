# A submodular upper bound for grouped reads with a finite cap

The existing [grouped read planner](packed-fetch-frontier.md) optimizes
one concrete batch exactly. A related question arises earlier, when
costing sets of compressed candidate ranks before settling a query plan.
Does a rank become cheaper to add as more ranks are requested? A hard
read cap breaks that property even in tiny orders. Here we quantify the
failure and construct a tractable upper bound with diminishing returns.
This is an offline result. No query flag, selector, storage format or
allocation in the engine changes. The formulas make no priority claim
for random grid shifts, interval grouping or submodular optimization.

## Related models

The fixed setup cost plus span objective has a point-demand antecedent
in [Csirik, Epstein, Imreh and Levin, *Online clustering with variable
sized clusters*](https://cris.haifa.ac.il/en/publications/online-clustering-with-variable-sized-clusters-2/).
[Fotakis and Koutris](https://arxiv.org/abs/1109.5325) study a related
online problem with a fixed opening cost and cluster radius in metric
spaces. Fixed grids appear explicitly in [Chan and Zarrabi-Zadeh,
Algorithm 2](https://tmc.web.engr.illinois.edu/online_waoa.pdf#page=3).
These precedents concern point assignments. The closest request-planning
analogue we examined, [Wan, Zeng, Qiao and Zhang, *WaRP*, §§3–4](https://arxiv.org/pdf/2610.29689#page=4),
models a query as ordered byte intervals and optimizes groupings under
a request count limit and serial or parallel objectives. Here we fix
one physical span limit for all calls and study how the scalar optimum
changes with the demanded subset. The narrow results below concern the
additive violation, feasibility of a start-bucket construction for
nonzero frame widths and the sharp discrete average-cost bound.

## Model

Each frame $i$ occupies an integer half-open interval $[s_i,e_i)$ of
positive width $w_i\le M\le C$, ordered and disjoint. For a required set
$S$ a plan covers each member by some interval of length at most $C$.
One read of length $\ell$ costs $\ell+c$, where $c\ge0$ is a fixed call
price in equivalent bytes. Intervening unrequested payload is allowed.
The optimal value $F(S)$ is zero on an empty set. We minimize scalar cost
only. The engine's secondary tie break for fewer calls has no bearing on
this value.

One can use disjoint intervals, each extending from the start of a
required frame to the end of another required frame. To see this, assign
each required frame to the first call by start offset that fully covers
it. For any two assigned frames in order, the earlier starting call
cannot own the later frame while a later starting call owns the first.
It would also cover the first. Delete unused calls and trim the others
to the first and last assigned frames. The resulting calls partition
the requested frames in order.

The cost is monotone. A plan for a superset can serve every subset.
A set function has diminishing returns, or submodularity, if adding
a rank outside two nested sets costs at least as much for the smaller
set as for the larger one.

## Why a finite cap matters

With no effective cap the optimum is the sum of the requested widths,
one call price for the first selected rank and $\min(c,g)$ per successive
gap $g$. Each gap either pays for another call or for the intervening
bytes. For a new rank of width $w$ with gaps $a,b$ to the nearest
selected left and right ranks, a missing neighbor giving an infinite gap,
the increment is

$$
\max(0,w+\min(c,a)+\min(c,b)-c).
$$

With both neighbors present, subtract the old gap price
$\min(c,a+w+b)$. The result reduces to the formula above. One or zero
neighbors gives the same expression. The two gaps only shrink when
additional ranks are selected, so the uncapped optimum is submodular.
For contrast within this model, forbidding every unrequested gap changes
the objective. With no call cap the no-gap charge is the sum of singleton
prices less $c$ for each selected contiguous pair. This expression is
submodular but can decrease when a frame of width $w<c$ bridges two runs.

With cap $C$, the marginal value $\Delta$ of adding a width-$w$ rank
always satisfies

$$
\max(0,w-c)\le\Delta\le w+c.
$$

A singleton gives the upper bound. Removing the rank from an optimal plan
and splitting its call at the removed bytes saves at least $w$ bytes and
adds at most one call, proving the lower bound using monotonicity.
Consequently the increase in the marginal between nested sets is at most
$c+\min(w,c)$. This bound is sharp.

Take five consecutive frame widths $(w+1,1,w,1,w+1)$ and $C=w+2$.
Start with just frames two and four, then also require one and five. Add
the middle frame to either set. For the smaller set, the original two
requests can be separate or joined across the middle, and the new three
fit exactly. Its marginal is $\max(0,w-c)$. The larger set fills two
outer calls to capacity. Adding the middle frame requires a third call
plus its width. This attains the claimed violation for every $w,c$.
A three-unit-frame example with $C=2$ is enough to disprove diminishing
returns for $c>0$. Adding frame one to frame two costs one, while adding
it to frames two and three costs $1+c$.

## A feasible family and its exact average

Let $L=C-M+1$. For an integer phase $u\in[0,L)$, group frame starts by

$$
b_u(i)=\left\lfloor (s_i+u)/L\right\rfloor.
$$

The distance between starts within one bucket is at most $L-1$. The
last frame has width at most $M$, so even the whole bucket fits one
read. Independently optimize the uncapped objective in each bucket.
The union is feasible. Its cost $H_u$ is the sum of monotone submodular
costs on fixed disjoint subsets, hence monotone and submodular. So is
the uniform average $H$. The average is an upper bound on $F$. For a
fixed demand at least one realizable phase achieves that average or
better. A single arbitrary phase need not do so for every demand.

For consecutive requested frames $i,j$ define $d=s_j-s_i$ and
$g=s_j-e_i$. The saving relative to two singleton calls is
$\max(0,c-g)$ exactly when the pair lies in a common bucket. That event
has probability $\max(0,1-d/L)$. Linearity gives a one-pass evaluation

$$
LH(S)=L\sum_{i\in S}(w_i+c)
 -\sum_{(i,j)\text{ consecutive in }S}\max(0,c-g)\max(0,L-d).
$$

The [implementation](../bench/vldb/packed_study/phase_price.py) uses
integers. For integer weights, an event sweep selects an actual common
phase minimizing the sum over the weighted requests. A neighboring pair
with $d<L$ can change its saving only at $-s_i$ and $-s_j$ modulo $L$.
Accumulate the changes and process the distinct phases in order. With
$T$ selected occurrences across the workload, this takes $O(T\log T)$
time and $O(T)$ space in the worst case. The mean alone needs constant
working storage per request when offsets arrive in order.

### Sharp multiplicative guarantee

Take a fixed optimal capped plan. Split each of its calls by start bucket,
trimming each resulting piece to its assigned ranks. Covered bytes cannot
increase. A length-$\ell$ call has its first and last requested starts
at distance at most $\ell-1$. Under a uniform phase the expected number
of grid boundaries in that distance is at most $(\ell-1)/L$. Each
boundary yields at most one additional call. The bucket optima are no
more expensive than this construction. For nonempty $S$,

$$
1\le\frac{H(S)}{F(S)}
 \le 1+\max_{1\le\ell\le C}\frac{c(\ell-1)}{L(\ell+c)}
 = 1+\frac{c(C-1)}{(C-M+1)(C+c)}.
$$

Request $C$ consecutive unit frames. A separate unrequested frame can
have width $M$ to make the maximum exact. The optimum uses one call and
the phase plan pays exactly the expected number of extra calls in the
proof. Thus this worst-case bound on the average cannot be reduced for
the given family. The same upper bound holds on a common phase optimized
for a fixed nonnegatively weighted collection, by averaging its summed
cost. It does not imply the minimum over phases is submodular.

As another bound, partition the entire frame order into maximal greedy
buckets of span at most $C$, always taking the longest feasible prefix.
A legal call cannot cross two boundaries. It would contain a full interior
bucket and the next frame, contradicting maximality. Splitting an optimal
plan therefore costs at most $c$ per crossing, no more than
$c\min(\text{calls},\text{boundaries})$ in total. This single fixed
partition also yields a submodular upper bound. Its worst ratio is at most
$1+c/(2+c)$ since a crossing covers at least two bytes. Widths
$(C-1,1,1)$ and the last two required ranks attain the bound for $C\ge2$.

## Application limits

For illustration with $C=262144$ and $M=6171$, at a fixed price of
64 equivalent bytes the average ratio is at most 1.000250. At 4,096 it
is at most 1.015756. These are analytical ratios for a scalar price.
They imply no elapsed speedup, adaptive-pricing guarantee, cache hit rate
or peak memory result. In particular, if an engine policy changes $c$ as
a function of the selected set, the fixed-price submodularity argument
no longer follows. The current batch optimizer is already exact and
linear. The envelope addresses an earlier planning question.

Mapping each input candidate to a fixed set of required ranks and taking
their union preserves the monotone submodular upper bound. The new
candidate can be expanded rank by rank, using diminishing returns at
each addition. A rank already present in the larger set contributes zero
there. This argument assumes fixed mappings. Changing target order,
checking prospective cache occupancy, read budgets, shared donors,
candidate-dependent grouping caps or post-filter survivor feedback needs
a separate model.

## Verification

```sh
python3 -B -m unittest discover -s bench/vldb/packed_study -p test_phase_price.py
```

The independent oracle enumerates every split of every requested subset
for one to four frames, each width 1, 2 or 4, every cap from the maximum
width through the total width and prices 0, 1, 3 and 7. All 39,352 cases
check feasibility, every phase, the closed-form mean and approximation
ratio, weighted phase minimization, marginal bounds and diminishing
returns of the mean. Other tests check tight constructions, invalid
ranges and malformed weights. The checks support the proofs within the
specified model. They are independent of the instrumented worker runs.
