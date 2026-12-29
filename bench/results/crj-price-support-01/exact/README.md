# How many direction plans does exact robustness require?

A planner may prefer different search directions depending on how much credit it gives repeated reads of one posting. Can a small menu of deterministic plans always match the best randomized choice?

**Exactly $r$ plans can be necessary with $r$ roots per role.** The upper bound is an elementary packing argument. Our lower bound constructs an unweighted, weakly connected directed acyclic graph of maximum undirected degree three with $O(r^3)$ vertices. Just $r$ source-target pairs are requested. Each has a unique directed path, all answers are true, and the same graph works with direct proofs or interior meetings. Every adjacency list may have any fixed order shared by its readers.

The precision requirement matters. On this family, limiting the lottery to two plans raises the optimal factor by order $r^{-2}$. Three plans reduce the gap to order $r^{-4}$. Dropping only one of the $r$ plans costs order $r^{-9}$. These rates describe the constructed family. Other workloads can have different approximation costs.

## A three-pair example

Take three disjoint pairs with one common predicate. A split $j$ proves the first $j$ pairs forward and the rest in reverse. Each row gives the actual posting cost of one split, including end markers, under direct proof. A cap $k$ charges a posting visited by $n$ roots only $\min(k,n)$ times.

| Split | Cap 1 | Cap 2 | Cap 3 |
|---|---:|---:|---:|
| Forward, reverse, reverse | 766 | 853 | 853 |
| Forward, forward, reverse | 776 | 851 | 851 |
| Forward, forward, forward | 739 | 814 | 887 |
| Best cost for each cap | 739 | 814 | 851 |

The first split wins no column. It still earns probability $5550/39919$ in the exact lottery. Compared with the second split it saves ten first-cap reads for two extra reads at each other cap. This trade lets the planner rebalance the third split, which is cheap under sharing and expensive when every delivery counts.

The probabilities are $(5550,13686,20683)/39919$. The expected cost divided by the column minimum equals $40807/39919$ in all three columns. To check optimality, weight the three columns by $(73,143,222)$. Each row has the same weighted sum. Dividing this sum by the weighted sum of the three column minima gives the same ratio. All weights are positive, so any optimal lottery must meet all three equalities. The probabilities above are the unique solution on the displayed rows. The [graph proof](PROOF.md) shows why every other plan can be replaced by one of these rows.

The best two-plan ratio is $59423/58091$, about 670 parts per million above optimal. The [loss calculation](LOSS.md) gives the exact two- and three-plan values and the cost of deleting one plan at general width.

## Exactness and numerical scale

The following direct-proof values come from [report.json](report.json). The last two columns measure relative excess over the optimum in parts per million. At width eight the third plan already reduces the loss below one hundredth of a part per million, although all eight are essential for equality.

| Width | Exact optimum, rounded | Two plans | Three plans |
|---|---:|---:|---:|
| 3 | 1.0222450462 | 669.600 | 0 |
| 4 | 1.0172195957 | 711.925 | 0.016141 |
| 8 | 1.0088675692 | 284.301 | 0.004961 |
| 32 | 1.0022330706 | 23.095 | 0.000041 |

## Scope and relation to the existing oracle

This is an offline question. A plan specifies how far to follow each fixed BFS trace. Each pair needs a certificate from its own two prefixes. A common nondecreasing concave price is fixed before the random draw. The objective compares **expected** posting charge with the best feasible charge for that price. It does not bound individual draws, adaptive prices, elapsed time, memory use or the cost of finding the lottery. Cross-pair proof reuse and unrestricted traversal order are outside this model.

The model follows the repository's posting oracle and cap game in `docs/crj-posting-oracle.md` and `bench/results/crj-price-game-01/GAME.md`. The latter's companion `MINIMUM.md` studies a measured three-plan requirement. Here the contribution is a graph construction at **every** width and an exact analysis of the price of shrinking its menu. The cap decomposition, finite linear programming, basic feasible solutions and dual certificates are standard. No literature-priority or runtime claim is made.

## Reproduce

Only the Python standard library is needed. Run from this directory with assertions enabled. The recorded output uses Python 3.12.

~~~sh
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror verify.py | cmp - report.json
python3.12 -IBS -Werror example.py 3
~~~

The last command prints the full 981-vertex graph as JSON. Vertex identifiers run from one through `vertices`. Each ordered pair in `arcs` uses the single predicate. The ordered `demands` and their `paths` identify the splits. The graph digest hashes compact JSON in generator order without the trailing newline.

[verify.py](verify.py) constructs graphs at widths 2 through 7. It checks degree, connectivity, acyclicity, directed path counts, direct and meeting witnesses, actual posting addresses in ascending and descending list orders, and every binary assignment of directions. At widths 2 through 6 it also enumerates all square packing bases independently of the formulas, checking each support limit and deleting each cap in turn. Larger entries through width 64 check exact rational identities without materializing those graphs. [report.json](report.json) retains the results. These finite tests supplement the proofs.

**Erratum on reverse indexing.** An earlier symbolic check for a different fan layout counted target $r$ as an owner of every reverse center. In that layout target $j$ enters center $\min(j,r-1)$ and can move only to larger indices. Its incidence at center $i$ is $\min(j,r-1)\le i$. At width three, the last target reaches center two alone. The dominated case did not enter the optimal rows. The verifier includes a regression for the old convention. In the new graph both roles enter marker $\max(2,j)$ and increase through $r$. The verifier separately checks the actual owner sets of all its posting cells.
