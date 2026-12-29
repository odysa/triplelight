# What the offline checks establish

Run from this directory with the Python standard library. Either command checks the same [manifest](SHA256SUMS) and compares every generated output byte for byte. The runner gives the five checks a combined 50-second timeout. They need no solver, engine, network, benchmark data or other result directory.

~~~sh
PYTHON=python3.12 bash verify.sh
PYTHON=python3.14 bash verify.sh
~~~

| Check | Evidence |
|---|---|
| [bounds.py](bounds.py) | [4,096 insertions](bounds.json) for every cap subset through $d=9$, plus 4,214 projected minors on simplex vertices for $d=2,\ldots,6$, including rank zero. |
| [path.py](path.py) | [29 path cases](path.json) through $d=10$ with exact thresholds and 185,744 trimmed main-block masks through $d=7$. For $d=2$, $t=25,77$, $J=0,1$, constructs the four paths, traverses individual cells with list ends and checks all 256 trimmed matchings per graph. |
| [path_review.py](path_review.py) | [Independent reconstruction](path_review.json) from alternating sums of path lengths, nested owner counts and rational elimination. Compares all 29 cases and the four traversed examples. Checks the nine interpolation choices, 55 guard settings, 77 switch cancellations, the $d=12$ integral exception and four excluded windows. In 14 examples through $d=5$ it rules out every smaller affine span of corners by integer row operations. |
| [power.py](power.py) | [Two tree families](power.tsv) in dimensions two through eight. Inverts the histograms, checks all whole-side corners, the nested table, separate coordinate periods and 12,080 proper mixed matching masks across 28 games. It uses owner counts throughout. The reported support is that of the threshold witness. |
| [fixed.py](fixed.py) | [Two fixed-tree families](fixed.json) in dimensions three through ten. Constructs both private allocations, checks oriented cells and degree, prices 14,280 retained masks for the reduced demand variants, and verifies 501 rational targets. At three caps it counts feasible original prefix vectors by block and scans all marginal count pairs through 128 slots. |

A trimmed cover contains one exhausted endpoint for each matched pair. The proofs explain why a cap optimum can be sought among these covers. On five short four-component path blocks through $d=6$, the independent path checker traverses the actual lists, tests all 2,728 trimmed choices, verifies exactly two representatives per target and rejects a reversed connector in each block. These small blocks test the matching construction separately from its asymptotic lengths. For the full products, the prefix counts factor over the disjoint blocks. Neither the tables nor all global prefix vectors are allocated. Larger path examples can exceed practical vertex identifiers. Their reconstruction uses integer lengths and multiplicities. Finite checks test formulas and realizations. Asymptotic claims rely on the proofs.

## Corrections and negative controls

* **Joint probabilities.** The early tree derivation conflated the period of fixed marginals with the denominator of a prescribed joint law. [The product example](POWER.md#mean-and-periods) requires 353 times as many slots as the shortest coupling. The mean and marginal formulas are unchanged.
* **Path subdivisions.** The [selection conditions](PATH.md) matter even inside the proposed range of extensions. [The excluded sequence](GUARDS.md#why-interpolation-needs-the-exclusions) has $q$ of square-root order but $D$ only linear in $B$. Support remains maximal for sufficiently large parameters.
* **Normalization.** A preliminary test asked for $g_i\ge t$ at a fixed exceptional subdivision. The [dimension-nine example](GUARDS.md#fixed-extensions) violates that inequality. The actual divisibility is $t+r_i\mid h g_i$.
* **Physical constraints.** The [tree controls](POWER.md) reject a negative terminal histogram and demonstrate an unbalanced private allocation beating both sides. The [fixed examples](FIXED.md) check that dropping the two extra requests from the original allocations can reduce the delivery floor. The matching claims use reallocated lengths.
* **Zero coefficients.** The fixed-tree charge increases at every delivery while the coefficients on the intermediate caps vanish. Positive coefficients on every effective cap would instead force a single optimum mean.

## Provenance

The [price-game certificate](../crj-price-game-01/GAME.md), [common-threshold construction](../crj-price-uncertainty-01/MARGINALS.md) and [earlier lattice examples](../crj-price-lattice-01/README.md) supply the problem conventions. The earlier quadratic example also has primitive switches. The path construction here makes no such claim. The symbol $D$ follows the minimum-slot convention of the [sampling note](../crj-price-lattice-01/fair/README.md). Optimizing the mean number of fair bits is a separate question.

The [reference notes](../crj-price-uncertainty-01/PRECEDENTS.md) discuss Goel and Estrin on randomized objectives, Stanley on order polytopes, Hazan and Kale on the Lovász extension and Veldt, Benson and Kleinberg on concave cardinality cuts. Linear programming duality, Cramer's rule, determinant bounds, elementary congruences and common thresholds are standard tools. These notes analyze their consequences for the stipulated posting streams and make no priority claim.

The path generator, its witness file and the fixed-tree check retain the reviewed versions byte for byte. The independent path check recomputes the numerical claims without importing the generator. The tree table preserves the original numerical rows. Its checker adds explicit tests of the corrected interpretation. All inputs to these tests are included here.
