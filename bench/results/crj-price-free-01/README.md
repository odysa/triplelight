# Which choices in a reachability lottery need integer counts?

A scheduler wants a uniform table of $D$ plans, allowing repetitions. It must match the best expected cost guarantee of an unrestricted lottery against every cap on repeated reads. Which decisions must be counted exactly?

A minimum cut for one optimal price exposes the plans that can participate. After projection, let $f$ count free purchase components. Two smaller numbers describe different difficulties.

* $t$ counts components that change a **positively priced** cap. An optimal lottery must hit the target on each such cap in expectation.
* $u$ counts distinct **unpriced cap constraints**, after combining duplicate functions. Each still imposes an upper bound. A component invisible to the price can affect these constraints.

The numbers depend on the supplied optimal price. In particular a price with $t=0$ can leave many genuine decisions.

| Conditions | Result for exact uniform tables |
| --- | --- |
| $u\le1$ | Only the $t$ component counts need be integral. The decision is fixed-parameter tractable in $t$, including binary $D$. |
| $u=2$, $t=1$ and one further free component | Relaxing the remaining count can underestimate the minimum table size by a factor linear in total complete deliveries. |
| $u=2$, $t=0$ | For every fixed $D\ge1$, distinguishing minimum size $D$ from $2D$ is NP-hard, even with affine costs on the minimizing face. Every optimal price in this family has $t\le1$. |
| $u=0$, unbounded $t$ | The same hardness gap holds with two paid caps, rank one on the face and arithmetic period one. |

Thus a bound on the paid changes alone fails with two unpaid inequalities. A bound on the unpaid rows alone already fails with zero. All hardness examples here use orientations of degree-three trees with unreachable demands. The two sparse constructions also restrict the bipartite demand graph to disjoint paths of at most three edges.

## Proof roadmap

1. [The price face](FACE.md) defines the logical model. Thresholding converts fractional component counts into nested cuts. Fixing the paid counts leaves integer-length intervals. A common minimizing plan for the unpaid caps fills each interval. This also covers any game with at most three distinct cap functions.
2. [Two small trees](SMALL.md) show the failure on 45 and 83 vertices. [The four-cap family](BAND.md) amplifies the gap, passes a joint lattice test and separates support two from support three when probabilities are arbitrary.
3. [Matched demands](MATCHED.md) give the sparse four-cap construction. [Two paid caps](TWO.md) place the hardness on the priced coordinates instead. Both use the same integer choice test.
4. [Conditional choices and groups](GROUPS.md) give additional algorithms, including a case where signed changes of equal magnitude allow arbitrary outside dependencies. A four-switch counterexample explains why grouping equal numbers alone can fail.

The [earlier lattice supplement](../crj-price-lattice-01/README.md) derives a necessary divisibility test and an algorithm parameterized by all $f$ components. This supplement studies when one may relax some of those counts. The examples are synthetic and the proofs apply to fixed, known search transcripts. They make no inference about query times, online execution or unarchived optimal faces.

## Offline replay

Run either command from this directory. The [check inventory](CHECKS.md) distinguishes graph enumeration, independent residual checks and arithmetic tests.

~~~sh
PYTHON=python3.12 bash verify.sh
PYTHON=python3.14 bash verify.sh
~~~
