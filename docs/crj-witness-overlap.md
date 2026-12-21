# Reusing witnesses over a reachability rectangle

The [weighted rectangle proof](crj-rectangle-proof.md) gives the cost
model, event pairing and ledger for disjoint endpoint factors. Let
$m\ge n$ be the numbers of distinct oriented rows and columns. Use
unrestricted meeting and keep all private prefixes. A vertex is in a
cursor's reached set only after a positive-length walk. Each edge and
each list end is one event. The experiments below change which known
cells are visited. They preserve the ordered private event sequence,
including list ends and reservation redemptions, and therefore its
$2$-competitive bound. The denominator throughout is the least cost of
a retained prefix witness with the same traversal order. It measures
no CPU, memory or posting sharing across roots.

The earlier first-label tests reduce explicit visits to at most $E+D$
for $E$ events and $D$ cached deep meetings. Each such meeting is a
positive pair whose reached sets intersect before the visit, with no
direct endpoint or first-label proof. A shared interior vertex can give
a quadratic $D$ even with linear $E$. The earlier construction uses one
successor layer for every subset of $k$ promoted witnesses. We consider
a different tradeoff with no fixed limit on promotions.

## One permanent choice per column

```mermaid
flowchart LR
  subgraph Before
    S[Set of promoted vertices reached by row] --> M[Successor per subset]
    M --> B[Skip columns reached by any member]
  end
  subgraph After
    C[Promoted witness] --> R[Assign each eligible column once]
    R --> O[Ordinal segment counts by rank]
    F[Row reaches promoted ranks] --> I[Disjoint intervals]
    I --> O
    L[Reverse first-label hits] --> X[Local counts by rank]
    X --> O
    O --> G[Optional high-support witness]
    G --> V[First remaining candidate]
  end
```

**Learning the choices.** Number promoted vertices from one in order
of promotion. After a positive explicit call, if neither direct nor
first-label tests explain it and the column is unassigned, nominate
the minimum ID in the intersection. Promote it and assign its rank
to all still-unassigned columns whose reverse searches have reached
it. Later, an unassigned reverse search gets the first promoted rank
it encounters. Keep rank zero for unassigned columns. A retired column
leaves the index entirely.

Each nomination scans one reverse reached set and assigns that
column immediately. No column nominates twice. Waiting lists by
vertex receive only actual reverse arrivals. Each is scanned at
most once on promotion. Reaching the same term along multiple walks
does not add another entry.

A row hides ranks of promoted vertices it has reached. Maintain
these ranks as disjoint consecutive intervals by linking the two
endpoints of each run. Each new rank joins at most two adjacent
intervals. A new promotion during a row is also inserted into that
row. The **prefix** control uses only the interval starting at one.
The **runs** control uses every interval. A rank can hide a cell
only if both cursors already have that vertex. The active column mass
and every skip therefore obey the same weighted retirement invariant.

**Visit bound.** Let $K$ be the number of promotions, at most $n$.
At most $E$ explicit visits consume any new events. A cached deep
visit on an unassigned column promotes a new vertex, at most $K$
times. For each assigned column $t$, let $a_t$ be its witness. Among
remaining cached deep visits let $C$ count those where $F_s$ has
not reached $a_t$. Let $J$ count those where it has, but an earlier
unreached rank breaks the prefix. The bounds are

$$
 V_{\rm runs}\le E+K+C,\qquad
 V_{\rm prefix}\le E+K+C+J.
$$

The quantities are measured at the original candidate position,
using the assignments of the corresponding run. They need not agree
across policies. In particular $C=0$ if each column ever intersects
the promoted set in at most one vertex and every deep intersection
there uses that vertex. More generally one may upper-bound
$C$ before the run. For a column, take the largest number of cached
deep rows missing any **one** possible owner among the reverse
arrivals. Sum this maximum over columns. This bound can be loose when
a late arrival is ineligible for most of the rows. A fixed owner can work poorly when the useful witness
changes between row groups.

## Subtracting local first-label hits

The [order index](../bench/vldb/crj/rectangle_proof/rank_order.py)
uses a segment tree over the immutable first-label order. Every
ordinal segment stores an order-statistic tree of the live ranks,
counting multiplicities. For each tracked first row label $f$ it
also stores the corresponding ranks of live columns whose reverse
cursor has reached $f$. The latter histograms are sparse. In this
experiment all first labels of opened rows are tracked.

Let $A$ be a row's hidden rank intervals. For a segment write $N$
for its full histogram and $N_f$ for its local histogram. The count
surviving both tests is

$$
 N(\text{all})-N_f(\text{all})-
 \sum_{[a,b]\in A}\bigl(N([a,b])-N_f([a,b])\bigr).
$$

This subtracts the union exactly even if local and rank hits alternate
at every ordinal. Decompose a suffix into ordered canonical segments.
Skip segments whose count is zero, then descend the first nonempty
one. A lookup with $r$ intervals takes $O((1+r)\log^2(n+1))$ work.
One logarithm is the height of the ordinal tree and the other the
worst-case height of its AVL histograms. The enclosing dictionaries
use expected constant-time lookups. A returned column still undergoes
the ordinary group and direct tests before any explicit call.

Let $P$ count distinct reverse arrivals at tracked first labels.
There are at most $P\le E$ local facts. Each column and each fact
enters the index once, can change rank once and can be retired once.
Thus at most $3(n+P)$ point updates each cost $O(\log^2(n+1))$.
At any instant each live incidence contributes one rank to each of
$O(\log(n+1))$ histograms. Empty rank entries are removed, also
allowing later experiments with reassignment. The space bound for
the [ranked scheduler](../bench/vldb/crj/rectangle_proof/ranked.py)
is $O(m+E+(n+P)\log(n+1))$ including the ordinary reached sets.
With $Q$ lookups and maximum interval count $r$, expected bookkeeping
work excluding traversal and ordinary proof tests is

$$
 O\bigl(m+E+(n+P+(1+r)Q)\log^2(n+1)\bigr).
$$

Without a further guard, $Q=O(m+E+V)$ by charging direct hits and
whole-group skips to arrivals or role identities. A row may have
many intervals. This index is useful for separating limitations of
the proof rule from limitations of finding the next unproved pair.
A large number of small histograms can be expensive in practice.

## A second witness with high support

A fixed owner can become unhelpful when the next row group reaches a
different hub. Let $l$ count the original nonempty reverse columns.
Maintain $c(v)$, the number of distinct such columns that have reached
$v$. Retired columns stay in this denominator and in the counters.
If an active row reaches $v$ and $c(v)=l$, all remaining live pairs
in the row are true. They were already tentatively credited. Ending
the row early preserves any negative subtractions and any credits from
previously retired columns. This is the **universal** control.

The [dense control](../bench/vldb/crj/rectangle_proof/quorum.py)
also builds a global deletion successor for a vertex once
$c(v)\ge\lceil l/2\rceil$. Mark the ordinal of every column already
reaching it and apply later arrivals as permanent deletions. At most
$2E/l$ vertices can qualify when $l>0$, so the total number of
allocated column slots is at most $2E$. At $l=0$ this structure is
unnecessary. The small-to-large span rule in the earlier activation
proof costs $O(E\log(n+1))$ to maintain all these successors.

Lock to the first qualifying vertex the current row also reaches, at
row entry or after an explicit visit. After a visit, first process new
reverse arrivals against the updated forward membership. Then process
the new forward arrivals. Keep the lock through the end of the row.
A universal proof can still end it earlier. After local and rank
filtering, jump to the first ordinal whose column has not reached the
locked vertex, restarting the index if this moves forward.

If the lock is acquired with support $c_s$, the tail of the row can
have at most $l-c_s$ inspected misses and $1+l-c_s$ jumps. Every
nonterminal jump lands on a distinct ordinal outside the support at
lock time, since future support can only grow. These extra jumps
add at most $\sum_s(1+l-c_s)$ lookups over locked rows. They cannot
make an arbitrary submajority witness cheap. The same proof works
for any fixed support threshold $\delta l$ with $0<\delta\le1$ and at
most $E/\delta$ allocated column slots.

## Controlled graphs and exact prices

The [generator](../bench/vldb/crj/rectangle_proof/rank_shapes.py)
uses $n$ distinct sources, $n$ distinct targets and $k$ hubs with all
hub IDs before the private labels. The graphs are acyclic. The path
is directed plus and every pair is true. In **Split**, put

$$
 s_i\to x_i\to H_g\to y_j\to t_j.
$$

Every $x_i$ points to all hubs. Each $y_j$ has exactly one hub
predecessor, $g=\lfloor kj/n\rfloor$, or $g=j\bmod k$ for
**Interleaved**. In **Dilute**, replace all hub edges of each
$x_i$ for $0\le i<q$ by edges from it directly to every $y_j$.
The private $x_i$ are distinct and precede all $y_j$ in ID order.
All remaining edges are as in Split.

**Exact price.** Assume $n-q\ge3$ and at least $k+2$ targets use
the last hub. Then

$$
 \mathrm{OPT}=(k+5)n+q(n-k-1).
$$

Buy $k+2$ events on each ordinary forward role, one on each
exceptional forward role and $q+3$ on every reverse role. Ordinary
pairs meet at the hub and the exceptional pairs at their $x_i$.

For a lower bound, each exceptional pair requires a separate
discovery of $x_i$ in the reverse direction or of $y_j$ in the
forward direction, since even a direct proof must pass one of them.
These $qn$ discoveries are beyond the first three reverse events
or the first forward event. Charge each exceptional row another
event for that first event or for a distinct reverse discovery of
$s_i$ if its forward tape is empty.

If all ordinary rows have depth at least $k+2$, a reverse role
stopping short of depth three requires every ordinary row to reach
its $y_j$ beyond that depth, repaying at least three events.
Otherwise let $b>0$ ordinary rows stop before depth $k+2$.
None has reached any $y_j$, so all reverse roles have depth at least
three. The last hub is absent from each short row. Each last-hub
reverse must therefore discover the $b$ corresponding $x_i$ after
finishing the list at $y_j$. It has at least $1+b$ additional
events beyond depth $q+3$. Across those columns this pays the
$(k+2)b$ possibly missing forward events. All these charges are
disjoint.

**Trap.** For $k\ge3$ make $H_0$ the only hub of $y_0$. Every
$x_i$ except $x_0$ replaces its edge to $H_0$ by an edge to $y_0$.
Distribute $y_j$ for $j>0$ among the remaining hubs in consecutive
groups. The first pair promotes $H_0$, yet later rows cannot reach
it. An initial prefix of promoted ranks can remain empty while
those rows reach the whole interval $[2,k]$.

**Alternating.** Omit $H_1$ instead, replacing its prior role by
$y_1$ in all but the first forward row. Give $y_0,y_1$ hubs
$H_0,H_1$ respectively. Cycle all remaining columns through
$H_2,\ldots,H_{k-1},H_0$. A row can cover two separated intervals.
A search skipping one contiguous interval at a time can switch back
and forth on interleaved columns, unlike the subtraction query.

Both trap variants have price $(k+5)n$ if at least $k+2$ targets
use the last hub. Buy $k+2$ per forward and three per reverse.
For necessity, require $k+2$ forward events on $s_0$ and $k+1$
on every other source for the last hub. The preceding last-hub
argument pays any deficits against these lengths and depth three
on all ordinary targets. In addition every other source needs one
distinct discovery of the exceptional $y_j$ beyond its first $k+1$
events or a discovery of its $x_i$ beyond the exceptional reverse's
first three. Finally, if that reverse stops before three, the first
forward role must reach its $y_j$ beyond depth $k+2$ and at least
one extra list end. If it stops at zero, direct arrival at $t_j$
adds at least one more event. These payments are disjoint.
Transposing the axes and the traversal direction leaves all these
offline optima unchanged.

## Reproduction and failures

Run the [independent checks](../bench/vldb/crj/rectangle_proof/rank_checks.py)
from the repository root. The [small ledger](../bench/results/crj-rectangle-proof/ranks.json)
covers all 9,018 meeting cases in the previous families. It also
uses 28 synthetic graphs across two sizes and both orientations.
Each graph receives an explicit staircase minimum cut even when
a closed form is available.

```sh
proof=bench.vldb.crj.rectangle_proof
out=bench/results/crj-rectangle-proof
python3 -B -m unittest discover -s bench/vldb/crj/rectangle_proof -t .
python3 -B -m "$proof.rank_checks" | cmp - "$out/ranks.json"
python3 -B -m "$proof.rank_checks" --large 32768 | cmp - "$out/ranks-large.json"
```

The finite meeting cases had 71,870 identical ordered events across
all arms. Full denotes all intervals plus dense support. Universal
and dense alone use the prefix rule. Sparse is the earlier
all-label control with zero promoted vertices. All residual
decisions are ordered subsequences of that control, checked against
relational closure. In these cases the listed changes from prefix
to runs, from prefix to universal to dense, and from either dense
or runs to full had no visit regressions. The checker preserves
any such regressions by family and case. Fewer calls need not
compensate for maintaining the extra index.

| Policy | Explicit | Paid | New cached | Conflict | Rank gap | Histograms |
|---|---:|---:|---:|---:|---:|---:|
| Sparse | 7,860 | 7,578 | — | — | — | 0 |
| Prefix | 7,740 | 7,578 | 33 | 76 | 53 | 43,875 |
| Runs | 7,687 | 7,578 | 33 | 76 | 0 | 43,875 |
| Universal | 7,729 | 7,578 | 28 | 70 | 53 | 43,875 |
| Dense | 7,675 | 7,578 | 20 | 46 | 31 | 43,875 |
| Full | 7,644 | 7,578 | 20 | 46 | 0 | 43,875 |

Histogram counts are totals over trials of distinct ordinal segment
and label keys used. Full saved visits in just 117 of 9,018 cases,
and still encountered 46 conflicts.

At size 127, each entry after the events column counts explicit
calls. The first five examples have seven hubs. The two traps
have four. One exceptional column defeats universal support, and
three well-populated groups can defeat prefix plus dense even
when a single noninitial interval is enough.

| Shape and sweep | OPT | Events | Sparse | Prefix | Runs | Universal | Dense | Full |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Split row | 1,524 | 2,766 | 16,129 | 1,245 | 1,245 | 1,245 | 1,245 | 1,245 |
| Split column | 1,524 | 2,766 | 16,129 | 13,995 | 13,995 | 1,245 | 1,245 | 1,245 |
| Interleaved row | 1,524 | 2,778 | 16,030 | 1,126 | 1,126 | 1,126 | 1,126 | 1,126 |
| Dilute one, column | 1,643 | 2,766 | 16,129 | 14,003 | 14,003 | 14,003 | 1,253 | 1,253 |
| Dilute seven, column | 2,357 | 3,966 | 16,129 | 14,089 | 14,089 | 14,089 | 1,849 | 1,849 |
| Trap row | 1,143 | 1,766 | 16,129 | 16,129 | 749 | 16,129 | 16,129 | 749 |
| Alternating row | 1,143 | 1,770 | 16,037 | 10,969 | 661 | 10,969 | 10,969 | 661 |

The [large ledger](../bench/results/crj-rectangle-proof/ranks-large.json)
uses 32,768 distinct roles per side and the **full** variant only.
All six counts are $1{,}073{,}741{,}824$ true pairs. Dilute uses the
column sweep and the other shapes use rows. All six prices are
analytic, with no full grid constructed and no timing claim. These
are billion-cell synthetic demand products on much smaller graphs,
separate from the billion-triple server workload.

| Shape | OPT | Events | Explicit | Max intervals | Histogram keys |
|---|---:|---:|---:|---:|---:|
| Split | 393,216 | 720,868 | 327,655 | 1 | 3,309,317 |
| Interleaved | 393,216 | 720,880 | 298,821 | 1 | 1,048,511 |
| Trap | 294,912 | 458,740 | 196,595 | 1 | 1,572,773 |
| Alternating | 294,912 | 458,744 | 174,747 | 2 | 720,886 |
| Dilute one | 425,976 | 720,868 | 327,663 | 1 | 622,577 |
| Dilute seven | 622,536 | 1,048,478 | 491,464 | 1 | 917,503 |
