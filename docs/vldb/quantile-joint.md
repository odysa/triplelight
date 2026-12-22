# Can the two latency bounds hold together?

Reproducing the Meeting run's median, p95 and p99 on the ID
interface requires changing **at least 89 outside times**, even
when the ten observer-eligible times among all 2,658 attempts may
change freely. At exactly 89 outside changes the absolute shifts
must sum to at least 55.493 seconds. Achieving the smallest sum,
about 13.960 seconds, takes **at least 94 outside changes**.
These are sharp conditional minima
over hypothetical reconstructions. Neither number counts observed
improvements or attributes an effect to the operator.

The [separate bounds](attribution.md#which-clocks-must-have-changed)
coincide on the other three Meeting comparisons in the sense
that one reconstruction achieves both. With six policies, two
interfaces and two clock definitions, seven of the 24 comparisons
require a tradeoff. These are descriptive checks on fixed runs.

```mermaid
flowchart LR
  subgraph before["Separate questions"]
    A[Matched clocks] --> B[Interval matching]
    A --> C[Sorted displacement]
  end
  subgraph after["Simultaneous attainment"]
    D[Same rank intervals] --> E[Two priority orders]
    E --> F[Assignment and price certificate]
    F --> G[Compare the two optimal pairs]
  end
```

## Population and replay

The [full-corpus archive](../../bench/results/crj-corpus/) supplies
control and treatment times. The diagnostic observer defines ten
eligible texts on this snapshot. Its clock never enters the fit.
Typed uses the 1,211 matched requests, including nine eligible
texts, and the exact successful query times. All uses 2,658 wall
times including failures and all ten eligible texts. The two
populations have 1,202 and 2,648 outside clocks respectively.
An eligible clock can take any nonnegative integer value on the
same population. The arrival order, failure status and measured
identity of a slow request do not constrain the fit. This is a
deliberately favorable test of a proposed explanation involving
only the eligible cases.

Run from the repository root. The default needs the five primary
full archives. The extended command requires all 15 WD2 full
archives, including the observer. It rejects missing arms.
The [audit](quantile_joint.py) rechecks the shared 1,211-bag
fingerprint and 8,880,047 rows, the exact populations, and both
[earlier minima](quantile_bounds.py) on every line. It excludes
WD1, individual retries, training subsets and comparisons of
nonmatching completions.

```sh
python3 -B -m unittest docs.vldb.test_quantile_joint
python3 -B -m docs.vldb.quantile_joint
python3 -B -m docs.vldb.quantile_joint --extended
python3 -B -m docs.vldb.quantile_joint --extended --frontier
```

The first pair of columns gives the fewest changed outside clocks
and the least total absolute shift among such assignments. The
second pair gives the fewest changes among assignments attaining
the least absolute shift. Both shifts use nanoseconds.

| API | Population | Policy | Changes first | Shift, ns | Changes at minimum shift | Least shift, ns |
|---|---|---|---:|---:|---:|---:|
| IDs | Typed | meeting | 39 | 252,240,823 | 39 | 252,240,823 |
| IDs | All | meeting | 89 | 55,493,470,998 | 94 | 13,959,586,108 |
| IDs | Typed | paired | 19 | 202,878,908 | 19 | 202,878,908 |
| IDs | All | paired | 85 | 11,986,988,847 | 85 | 11,986,988,847 |
| IDs | Typed | forward | 34 | 528,895,574 | 34 | 528,895,574 |
| IDs | All | forward | 110 | 115,882,177,735 | 123 | 14,556,876,151 |
| IDs | Typed | reverse | 36 | 34,135,466 | 36 | 34,135,466 |
| IDs | All | reverse | 127 | 40,842,149,089 | 130 | 14,268,266,043 |
| IDs | Typed | heuristic | 49 | 98,058,857 | 49 | 98,058,857 |
| IDs | All | heuristic | 125 | 55,276,447,540 | 130 | 13,371,124,169 |
| IDs | Typed | independent | 38 | 162,583,038 | 38 | 162,583,038 |
| IDs | All | independent | 127 | 100,903,677,587 | 138 | 14,061,183,391 |
| HTTP | Typed | meeting | 3 | 49,273,784 | 3 | 49,273,784 |
| HTTP | All | meeting | 20 | 7,336,150,161 | 20 | 7,336,150,161 |
| HTTP | Typed | paired | 16 | 14,202,407 | 16 | 14,202,407 |
| HTTP | All | paired | 31 | 3,600,309,745 | 31 | 3,600,309,745 |
| HTTP | Typed | forward | 1 | 165,822 | 1 | 165,822 |
| HTTP | All | forward | 25 | 3,646,374,540 | 25 | 3,646,374,540 |
| HTTP | Typed | reverse | 15 | 1,596,509,333 | 17 | 31,079,515 |
| HTTP | All | reverse | 31 | 4,419,396,275 | 31 | 4,419,396,275 |
| HTTP | Typed | heuristic | 4 | 770,463 | 4 | 770,463 |
| HTTP | All | heuristic | 21 | 2,699,322,916 | 21 | 2,699,322,916 |
| HTTP | Typed | independent | 7 | 787,393,881 | 8 | 8,438,524 |
| HTTP | All | independent | 27 | 4,443,328,929 | 27 | 4,443,328,929 |

## Exact reduction

For a population of size $N$, let rank $r_p=\lceil Np/100\rceil$
be fixed to its recorded treatment time for each $p$ in
$\{50,95,99\}$. Merge repeated ranks. Each anchor is one required
singleton. The ranks strictly between consecutive anchors form a
group of that many slots, each admitting the closed interval
between their prescribed times. The outer groups extend down to
zero and up to infinity. Remove empty groups and retain distinct
anchors with equal times. There are at most seven groups.

Assign each outside control time $x_i$ to one group, respecting
its slot count $b_j$. For group interval $I_j$ define

$$
d_{ij}=\min_{y\in I_j}|x_i-y|,\qquad h_{ij}=[d_{ij}>0].
$$

Clamping to the nearest admissible value attains both per-slot
prices. Fill the remaining slots arbitrarily within their intervals
using the free eligible clocks, then sort each group internally.
This gives one feasible population with exactly the assigned
costs. Conversely every reconstruction assigns each outside clock
to one group, breaking ties for occupancy, and pays at least both
per-slot costs. The reduction therefore preserves both priorities.

Write $n$ for the number of outside clocks and $T$ for the maximum
time in control or treatment. Total movement after clamping is at
most $nT$ and total changes at most $n$. Minimize one of

$$
c_{ij}=(1+nT)h_{ij}+d_{ij},\qquad
c'_{ij}=(1+n)d_{ij}+h_{ij}
$$

using integer arithmetic. One unit of improvement in the primary
objective outweighs the whole possible secondary range. Comparing
the two resulting pairs tests simultaneous attainment.

## Every intermediate change budget

Between the two extrema the checker also derives *every* Pareto
point on these data. For ID Meeting with all attempts, a budget
of 92 changes can achieve 20.793 seconds of total outside movement.
Each further change up to 94 saves about 3.4 seconds. This is a
minimum consistent with the three displayed order statistics,
independent of the measurements at other ranks.

| Changed outside times | 89 | 90 | 91 | 92 | 93 | 94 |
|---|---:|---:|---:|---:|---:|---:|
| Minimum movement, ns | 55,493,470,998 | 43,918,704,728 | 32,353,569,890 | 20,792,872,815 | 17,376,046,376 | 13,959,586,108 |

Given Pareto points $(k,D)$ and $(l,E)$ with $k+1<l$ and $D>E$,
minimize $(D-E)h+(l-k)d$ on aggregate changes $h$ and movement
$d$. Both endpoints have equal price. Both coefficients are
positive, so a certified minimizing assignment at any intermediate
change count also minimizes movement for that change budget.
Recurse between certified points until every adjacent pair differs
by one change. Before the first count no assignment exists.
After the last count no further movement reduction is possible.
The replay verifies this coverage at all 64 points across the 24
comparisons. The primary Meeting subset has nine points across
four comparisons.

This certificate need not succeed on other data. For example with
outside times $(3,3,5,6,8,8)$ and ranks three and six prescribed as
2 and 4, the optima $(4,17),(5,16),(6,15)$ tie at unit price.
The solver chooses an endpoint and refuses to fill the gap. It
neither interpolates nor assumes that every Pareto point minimizes
a weighted sum. The two lexicographic optima remain valid.

## Solver and check

This is a capacitated [assignment problem](https://onlinelibrary.wiley.com/doi/pdf/10.1002/nav.3800020109).
We use [successive shortest paths](https://web.eecs.umich.edu/~pettie/matching/Edmonds-Karp-network-flow.pdf)
on the at most seven groups. Suppose the current assignment is
optimal for the first $i-1$ clocks. An arc from group $a$ to
group $j$ can move a clock $\ell$ assigned to $a$, at cost
$c_{\ell j}-c_{\ell a}$. Keep a heap of those prices per ordered
pair and lazily discard entries whose clock now belongs elsewhere.
A repeated entry for a returning clock has the same price.

Start the new clock at direct cost $c_{ij}$ to every group, even
a full one. Relax the cheapest arcs for at most $g-1$ passes
for $g$ groups and follow a shortest path ending in any group with
spare space. Reverse the moves along that path. Current optimality
rules out a negative cycle and a simple path uses a distinct source
group for each displaced clock. An optimal extension differs from
the old assignment by one such augmenting path and possibly cycles
or moves between old groups ending in spare space. The latter
changes cannot improve the old optimum. Induction proves optimality.

For an independent lower bound, let $p_j\ge0$ be a price on
group $j$. Any feasible assignment costs at least

$$
\sum_i\min_j(c_{ij}+p_j)-\sum_j b_jp_j.
$$

The verifier takes only the costs, capacities and final choices.
For each choice $a$ of clock $i$, relax
$p_j\ge p_a+c_{ia}-c_{ij}$ from zero over $g-1$ passes. An optimal
assignment has no positive cycle in these constraints. A positive
path ending at an underfilled group would give a cheaper sequence
of moves. Thus longest simple paths from zero supply feasible
prices, with every slack group priced at zero. Each chosen group
attains its clock's minimum and the lower bound equals the total.
The implementation directly checks capacity, indices and exact
equality to that bound for both priority orders, without trusting
the solver's paths.

The [tests](test_quantile_joint.py) also enumerate the output vectors
for populations of sizes one through five over times 0, 1, 2,
with every number of free clocks. They check large integer costs,
coincident bounds, tied and repeated ranks, and rejection of
corrupted or suboptimal assignments.
