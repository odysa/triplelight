# Evidence, scope and replay

## Offline verification

Use Bash and the Python standard library. Both interpreters run the same checks. The optional last form verifies only the file inventory and hashes.

~~~sh
PYTHON=python3.12 bash verify.sh
PYTHON=python3.14 bash verify.sh
PYTHON=python3.12 bash verify.sh --hashes-only
~~~

The [driver](verify.sh) checks every declared file against [SHA256SUMS](SHA256SUMS) before running tests. Use the clean checks directory as shipped. Missing, repeated or malformed manifest entries, symlinks in the checked files and extra entries in that directory are rejected. Each program runs separately with isolated imports, bytecode writes disabled, site initialization disabled and warnings promoted to errors. Standard output must match the corresponding report byte for byte. Hashes detect changes relative to a trusted manifest. They do not establish authorship.

## What is checked

| Program and report | Evidence |
| --- | --- |
| [check.py](checks/check.py) · [report](checks/report.json) | Directed posting lists on the 45- and 83-vertex trees. Enumerates 961 and 29,791 feasible whole-root selections respectively, recomputes floors and price minima, and tests slot multisets. |
| [families.py](checks/families.py) · [report](checks/families.json) | Builds the 1,740-vertex case at $m=3$, checks $3\le m\le100$ and enumerates closed assignments for all 63 nonempty labelled four-vertex graphs. Endpoint counts use $D=1,2,3,4$ and interior counts use $D=2,3,4$. |
| [flow.py](checks/flow.py) · [report](checks/flow.txt) | Separate tree generator and augmenting-path solver on 389 and 1,740 vertices. Checks floors, selected prices and projected residual implications. Tests amplification to $m=250$, 6,516 graph, target and budget combinations, including the support condition for $D>1$, and 96 size templates. |
| [closed.py](checks/closed.py) · [report](checks/closed.json) | Fixed-seed abstract oriented cells, repeated and forced owners. Checks 5,024 closures across 280 orders. Compares Pareto frontiers at 840 face and budget pairs with conditional branching and single-row compression. Also checks coarea, monotone elimination, bounds and 256 grouped cases. |
| [hard.py](checks/hard.py) · [report](checks/hard.json) | Four-cap matched trees, whole-side and mixed costs, and component equivalence at three prices. Arithmetic checks cover 8,436 CLIQUE cases with $D=1,2,3,5$ on all nonempty labelled graphs on four and five vertices for each eligible clique size. |
| [two.py](checks/two.py) · [report](checks/two.json) | Two-cap matched trees, including both branches of each middle root, and 104 templates with the added period-one switch. The four-cap program checks the same number of templates. Both check the copy construction. |
| [ordering.py](checks/ordering.py) · [report](checks/ordering.txt) | Independent arithmetic with the high switch in 441 cases, 768 abstract grouped orders with nonlinear unpaid costs, the nonuniform-order failure and 93,312 combinations of orders, signs and feasible pinned states for the signed-unit test. |

The two matched programs generate these trees. Their additional demand makes selecting the first weight require the second.

| Caps | Weights | Target | Vertices | Complete deliveries | Demands | Trimmed covers | Minimum slots |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 4 | 2, 4 | 2 | 58,188 | 290,304 | 17 | 49,152 | 2 |
| 4 | 2, 4 | 4 | 58,188 | 290,304 | 17 | 49,152 | 1 |
| 2 | 12, 24 | 12 | 131,136 | 348,636 | 13 | 3,072 | 2 |
| 2 | 12, 24 | 24 | 131,130 | 348,648 | 13 | 3,072 | 1 |

On each three-edge demand path a cover can retain one endpoint of the middle edge and one endpoint covering the other matching edge. Isolated edges need one endpoint. This justifies enumerating trimmed covers. Component equivalence in the matched cases follows from the membership signatures of price minima. The explicit residual-flow check is separate and uses the full-product cases.

## Origins and limits

The matched-demand and full-product constructions and two separate mathematical reviews were consolidated here. The review programs are flow.py and ordering.py. Neither imports a generator from the construction it tests. The families program imports helpers from check.py and the two-cap program imports the sparse wiring and arithmetic helpers from hard.py. The checks use overlapping instances. They do not represent independent external reviews or disjoint experimental samples.

[SOURCES](SOURCES) pins the earlier [minimum-cut lattice](../crj-price-lattice-01/proof/README.md) and [fixed-slot reduction](../crj-price-lattice-01/proof/DRAW.md) by digest relative to the results directory. Replay does not require those files. The latter proof supplies the half-total idea and the earlier parameterization by all free components. The present tests ask which counts can be relaxed while retaining feasible tables. The [prior-work notes](../crj-price-lattice-01/proof/CHECKS.md) cover Picard and Queyranne's residual description, submodularity and order-polytope thresholds. The fixed-dimensional step uses Lenstra's 1983 integer programming theorem. CLIQUE is Karp's classical decision problem.

The tests instantiate small trees and check the large reductions arithmetically. Abstract orders need not arise from physical posting graphs. There is no general integer-programming implementation, performance measurement, claim of historical priority or inference about private workload records.
