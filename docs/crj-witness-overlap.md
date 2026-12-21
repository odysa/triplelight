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

For $k\ge2$, two targets per hub suffice instead of $k+2$ at
the last hub. If an ordinary forward row is short by $d$ events
it misses at least $\min(k,d)$ of the hubs. Each target using any
of those hubs must discover that row's private $x_i$. These are
distinct events beyond depth $q+3$, and
$2\min(k,d)\ge d$ for $1\le d\le k+2$. This includes the
33-hub rank overflow check at size 127.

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

## Pricing arbitrary overlap by the survival of a sampled witness

The permanent choice can be wrong for an entire later block of
rows. A second policy chooses a fresh witness on a cached deep
miss. Its full distribution depends on the intersections of the
witness sets over consecutive rows of one column. This gives an
exact price in the simplest setting and a computable upper bound
when additional shortcuts may suppress some opportunities.

**Separate the models.** After exposing the witness sets, choosing
one member per request and paying to change it is a metrical service
system in a uniform metric. See [Bubeck and Rabani, Section 1](https://doi.org/10.4230/LIPIcs.APPROX-RANDOM.2020.54).
Here visiting a cached positive pair to see that set is itself
work. An algorithm that updates its candidates at every request,
including hits, may need the Cartesian scan we aim to avoid. The
contribution investigated here is extracting an invariant request
stream from a graph execution, using exact prices for that stream
and representing the resulting skips over implicit products.
We claim no priority for chasing sets, uniform sampling, renewal
identities or linear programming duality.

### Policy and invariant stream

First fix the snapshot, axes, order, eligibility and private traversal
schedule. Run the earlier all-label sparse rule conceptually without
any promoted witnesses. For one column retain only its cached deep
opportunities in their original order. At opportunity $i$, let
$W_i$ be the intersection of the two reached sets **at entry**.
A direct proof, first-label proof or negative never occurs in this
stream. A paid visit that itself discovers a meeting is excluded too.

Keep a separate current witness for each column, initially absent.
Do nothing on paid visits. If the current witness belongs to $W_i$,
the rank index can skip the pair. Otherwise visit, and select a
uniformly random member of $W_i$ as the new witness of this column.
There is no automatic assignment to other columns in this experiment.
The choice uses current observations only. Use all rank intervals.
As before the skipped cells would consume no events. A skipped deep
meeting cannot cause a column or row to close. Hence the stream
$(W_i)$ is fixed independently of every choice, even though the
scheduler itself will observe only some of its members.

```mermaid
flowchart LR
  A[Retained search and first-label tests] --> B[Cached deep opportunity]
  B --> C{Current column witness present?}
  C -->|Yes| D[Skip cell without changing witness]
  C -->|No| E[Visit and sample common vertex]
  E --> F[Update one column in rank histograms]
  F --> G[Later rows]
  D --> G
  B -. Offline only .-> H[Consecutive witness survival]
  H --> I[Expected calls and weighted upper bound]
```

The [online prototype](../bench/vldb/crj/rectangle_proof/renewal.py)
uses a seeded pseudorandom choice over sorted IDs. The analysis
assumes fresh independent uniform draws. The expensive collection
of *all* $W_i$ for the [offline audit](../bench/vldb/crj/rectangle_proof/survival_checks.py)
is separate. It can require quadratic space.

### Exact renewal and a guarded upper bound

Write $L$ for the stream length and define

$$
 P_{ij}=\frac{|\bigcap_{a=i}^jW_a|}{|W_i|},\quad
 1\le i\le j\le L.
$$

For fixed $i$ these coefficients are nonincreasing in $j$ and
$P_{ii}=1$. Let $x_i$ be the probability of an explicit cached
miss and a draw at opportunity $i$. A draw at $i$ surviving through
$j$ means the selected member lies in all these sets. Its probability
is $x_i P_{ij}$ because the decision to draw precedes the draw.
For fixed $j$ the survival events for different $i$ are disjoint.
A surviving choice forbids any intervening draw.

Without additional guards exactly one draw survives to each $j$.
The latest draw suffices, since every later unguarded absence
would have forced a refresh. Thus the expected number of explicit
cached visits is $\sum_i x_i$ where

$$
 x_j=1-\sum_{i<j} x_iP_{ij}.
$$

Allow now any other valid shortcuts to suppress individual
opportunities. They may use previous outcomes but cannot depend
on an as yet unmade random draw. They cannot change the traversal
events, evict a witness or replace it on a skipped cell. The most
recent choice need no longer survive across suppressed positions.
Disjointness still holds. For nonnegative fixed charges $w_i$,
expected cached cost is therefore at most the optimum of

$$
 \max \sum_i w_i x_i
 \quad\text{subject to}\quad
 x\ge0,\qquad \sum_{i\le j}x_iP_{ij}\le1\quad(1\le j\le L).
$$

The primal variables in the optimization are a relaxation. An
optimal feasible vector need not arise from any shortcut schedule.

**Exact solution of the relaxation.** Form nonnegative dual prices
backward, then a primal vector forward.

$$
 z_i=\max\left(0,w_i-\sum_{j>i}P_{ij}z_j\right),\qquad
 y_j=\begin{cases}
 1-\sum_{i<j} y_i P_{ij} & z_j>0,\\
 0 & z_j=0.
 \end{cases}
$$

Dual feasibility follows immediately. The forward residual is
nonnegative by monotonicity and feasibility at $j-1$. A positive
$z_j$ saturates primal constraint $j$, and a positive $y_i$ uses
a tight dual inequality. Hence
$\sum_i w_i y_i=\sum_j z_j$ by complementary slackness.

For an interpretable corollary, partition each column stream into
arbitrary consecutive blocks. If a block has a common core of
$c>0$ witnesses and maximum set size $d$, there are at most $d/c$
expected misses in it by the constraint at its last position.
Sum over any such partition, then add the unchanged number of paid
visits. The policy need not know this partition. The unit-cost
bound is asymptotically tight for this sampling rule on abstract
streams. With one persistent witness and $d-1$ fresh distractors
at every position the expectation after $L$ positions is
$d(1-(1-1/d)^L)$.

**Computing prices.** In a backward pass over each stream maintain,
for each occurrence of a vertex, the first later position at which
it is absent. For a draw from $W_i$ the corresponding survival
row is the average of those individual initial intervals. The
backward dual sum is the average of interval sums via suffix
totals. In a forward pass add each new contribution to live mass
and schedule its removal at the first absence. This evaluates both
the renewal and optimal packing recurrences in
$O(\sum_i |W_i|)$ arithmetic operations with the same storage
bound. The [solver](../bench/vldb/crj/rectangle_proof/survival.py)
uses exact rational numbers. Their bit lengths may be large.

The audit prices both unit visits and the actual transfers of
histogram incidences. If the column has $b_i$ tracked local labels
at the draw, use $w_i=1+b_i$. These labels depend only on prior
events. The fixed cost of creating and retiring those incidences
is separate. The AVL implementation deletes obsolete ranks to
bound live state even when ownership changes repeatedly. Each
transfer still takes $O(\log^2(n+1))$ index work per incidence.
The choice also has to intersect reached sets and sort the common
IDs. Sampling can increase both transfer costs and interval counts.

### Exact checks, order sensitivity and negative results

```sh
python3 -B -m "$proof.survival_checks" | cmp - "$out/survival.json"
```

The [audit](../bench/results/crj-rectangle-proof/survival.json)
propagates an explicit distribution over current witnesses,
separately from the interval solver. For all 19,607 nonempty
streams of up to five requests on three possible witnesses it also
computes the worst expected cost among all fixed subsequences.
In 3,414 streams omitting positions can *raise* expected calls.
For example, the three sets $\{a\},\{a,b\},\{a\}$ require one
draw, whereas suppressing the first position leaves an expectation
of $3/2$. In 2,388 streams the LP upper bound is strict for all
fixed subsequences. The stream
$\{a\},\{b\},\{a,b,c\},\{b\}$ has upper bound $8/3$ and worst
subsequence expectation two. The ledger represents the three
witnesses by the bits of integer masks. Additional tests compare
both feasible vectors to an explicit triangular matrix and check
all subsequences of short random weighted streams.

In the earlier 9,018 meeting cases, use seed $1347+i$ with $i$
the zero-based index within each family. Every trial preserves the
71,870 aggregate events and all weighted counts. Check each chosen
vertex against the corresponding opportunity and check that a
previously covered cell triggered no draw. The number of index
updates other than reassignments must agree with and without
the dense guard.

| Rule | Permanent calls | Sampled calls | Cases better | Cases worse |
|---|---:|---:|---:|---:|
| All rank intervals | 7,687 | 7,821 | 4 | 94 |
| All intervals and dense | 7,644 | 7,714 | 4 | 52 |

Every observed loss is recorded. The sampled rule gives up the
ability to learn during paid visits or assign many columns on one
nomination. Waiting for a cached miss often costs more than it saves.

The order experiment uses 48 sources, 48 targets, three regular
hubs and a fourth common hub. Every private $x_i$ points to its
regular hub and the common hub, and each $y_j$ has one regular
predecessor and the common one. Sort the common hub last. Assign
regular classes cyclically by $i\bmod 3$ or in three consecutive
blocks, independently per shore. Rotate the target class by zero,
one or two. All twelve layouts have optimum 384. Each role reaches
the common hub in four events. Match all sources to targets of
different regular classes. Their paths share only the common hub
between private labels. A route to the opposite private label
must also scan a nonempty regular-hub list before reaching that
label. Each matched pair therefore requires at least eight total
events. The explicit minimum cuts agree.

The following unguarded figures include the paid visits. The
expectation is exact. The range is observed over seeds 0 through
31, separate from the LP upper bound for guarded calls. The ledger
retains every seed, both guard states, all layouts and all costs.

| Source and target order | Rotation | Events | Permanent | Sampled expectation | Observed |
|---|---:|---:|---:|---:|---:|
| Cyclic, cyclic | 0 | 664 | 598 | 185.5 | 182–189 |
| Cyclic, cyclic | 1 | 666 | 136 | 189 | 186–193 |
| Cyclic, blocks | 2 | 666 | 363 | 596 | 593–599 |
| Blocks, blocks | 1 | 666 | 889 | 282 | 282 |
| Blocks, blocks | 2 | 666 | 867 | 269 | 269 |

The first two rows show opposite decisions after rotating one
shore. These counts give no evidence for a default change. The
probability model concerns cached calls only. The private event
bound still holds on every individual draw sequence.

## Independent native rank replay

Native source `2191524584c6622c162de1ccf47075c71956e3a9` implements
six plus-only controls. They share preclosing, negative retirement
and weighted direct/group checks. The native rank implementation
uses local successors followed by a rank search and, where enabled,
a dense jump. Any movement restarts the local search. Thus native
ordinal checks can exceed the simultaneous histogram lookups
described above. The direct checker expands every ordinal, tests
the retained evidence for each skip and reconstructs the charged
arrays. Native unit counters, the exhaustive Python sweep and the
implicit solver agree on all checked calls. Cell-level native
traces are available for the smaller weighted tests.

* **Double** reserves four successor layers for two promoted
  vertices, allowing a column to be hidden by either one.
* **Prefix**, **Universal** and **Dense** use the initial interval
  of ranks and a maximum segment tree. Universal adds the complete
  reverse proof. Dense adds the half-support lock.
* **Runs** combines the dense guard with a minimum and maximum
  segment tree. When a rank is hidden, skip to the first ordinal
  outside the current consecutive interval containing it.
* **Bits** uses the same guard with a 32-bit summary. Bits zero
  through 30 represent ranks one through 31. The high bit covers
  both unassigned and higher ranks. It stays exposed in the tree.
  At a leaf a higher rank gets an exact membership check against
  the row. A hit can skip that column and following covered low
  ranks, with a new test needed at the next high bit.

The [64-bit unit ledger](../bench/results/crj-rectangle-proof/rank-units.json)
includes 120 positive profiles and six separate pressure cases.
There are 127 sources and 127 targets on the positive controls,
ten shapes in both orientations for each policy. The cases include
33 promoted ranks. Every policy consumes the same 56,384 private
events over its 20 profiles. The last column is the largest sum
within a profile of the three index, rank and jump charges.

| Policy | Explicit | Ordinal checks | Local hops | Rank jumps | Largest charged sum, bytes |
|---|---:|---:|---:|---:|---:|
| Double | 170,790 | 171,074 | 284 | — | 21,408 |
| Prefix | 161,301 | 173,961 | 284 | 12,376 | 33,212 |
| Universal | 70,612 | 83,049 | 284 | 12,153 | 33,212 |
| Dense | 50,522 | 63,123 | 284 | 12,153 | 79,408 |
| Runs | 24,834 | 42,979 | 284 | 17,697 | 82,464 |
| Bits | 24,834 | 33,343 | 284 | 8,061 | 79,408 |

On Alternating in row order, Runs and Bits both made 661 explicit
visits. Their rank jumps were 10,236 and 225 respectively. On
Split with 33 hubs, both made 4,469 explicit visits, but Bits rose
to 4,512 rank jumps against 4,137 for Runs. None of these fixtures
forced alternating local and rank eliminations. That remains a
separate cost from alternating between two rank intervals.

**Memory reconstruction.** Let $g$ be the number of first-label
groups, $l$ their total number of columns and $p$ the next power
of two at least $l$. For these indexed policies on the tested
64-bit layout, start with $1024+16m+8g+36l$ bytes. Add $36l$
for Double. For Prefix, Universal, Dense or Bits add $8l+8p$,
and for Runs add $24l+16p$. Reverse arrival ordinals price the
local jump vectors as in the earlier proof. The rank directory
charges 24 bytes per label record, four per hash slot at a maximum
three-quarter load, eight per waiting posting, 48 per allocated
dense-layer header and $12l$ per initialized dense layer. Vectors
grow to powers of two, at least four entries on first use, or
eight for hash slots. These are internal charges. Process resident
memory requires a separate measurement.

The pressure graph has 64 sources of mass two and 64 targets
of mass three. The first 63 rows reach one common hub, and the
last reaches a disconnected sink. Dense, Runs and Bits each
returned 24,192 using 132 events and one explicit negative.
The native test repeats each with a cap one byte below the peak
observed in its first run. The rank directory then releases its
reservation before the next mandatory allocation. Its last report
contains one label, 64 postings and 1,600 charged bytes, versus
two labels, 65 postings and 2,112 bytes on the full run. The
checker verifies the lower observed peak, both internal charges
and the retained schedule. These specific thresholds are build
dependent.

**Weighted checks.** The 168 captures comprise 28 controls apiece
for [Double](../bench/results/crj-rectangle-proof/contact-double.json),
[Prefix](../bench/results/crj-rectangle-proof/contact-prefix.json),
[Universal](../bench/results/crj-rectangle-proof/contact-universal.json),
[Dense](../bench/results/crj-rectangle-proof/contact-dense.json),
[Runs](../bench/results/crj-rectangle-proof/contact-runs.json)
and [Bits](../bench/results/crj-rectangle-proof/contact-bits.json).
Each policy consumed 316 events and 40 explicit visits. Universal
and its extensions drop from 64 to 56 ordinal checks but incur
additional index work. No weighted sample showed a rank jump.
The test-only [ordinal replay](../bench/vldb/crj/rectangle_proof/rank_dispatch.py)
also checks 2,116 mixed-sign and unbalanced fixtures in all six
reference policies. Native unit and weighted captures each
reproduced in a second run.

Use the [weighted setup](crj-rectangle-proof.md) for the paths
to the corresponding unit and query workers, matching Rust library and
private output folder. The captures here used debug test workers.

```sh
for policy in double prefix universal dense runs bits
do
    python3 -B -m "$proof.capture_weighted" "$private/$policy" \
        --factor "contact-$policy" --root "$native" --worker "$worker" \
        --profile "$profile" --library "$library"
    python3 -B -m "$proof.contact_traces" "$private/$policy" \
        --policy "$policy" | cmp - "$out/contact-$policy.json"
done
"$unit" path::crj::rectangle::tests::contact::ranks:: \
    exchanging_a_histogram_keeps_room_for_the_next_arrival_page \
    --test-threads 1 --nocapture > "$private/rank.log"
python3 -B -m "$proof.rank_units" "$private/rank.log" \
    | cmp - "$out/rank-units.json"
```
