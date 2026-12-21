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

## Packing local proofs into a rank tree

This section isolates a problem that remains even with one promoted
witness, a linear number of graph events and linear explicit calls.
The reverse first-label test may exclude every other column and the
promoted vertex may pay for all remaining columns. Repeatedly taking
the next surviving ordinal of one set, then the other, can still scan
a quadratic number of ordinals. We give a joint successor, bounds
sensitive to the positions of the local proofs, and two graph families
separating the controls. These are search-work bounds within a
prescribed sweep. They do not minimize work across SPARQL plans.

```mermaid
flowchart LR
  subgraph Before
    L[Local successor] --> R[Rank successor]
    R -->|jump| L
    R -->|visible| T[Other guards]
  end
  subgraph After
    A[Column owner classes] --> G[Global OR tree]
    M[Reverse reaches first label] --> H[Local rule on full failure]
    H -->|lift child bits| H
    G --> J[Joint suffix successor]
    H --> J
    J --> K[Exact high rank and other guards]
  end
```

Tree signatures already support filtering, as in
[Deppisch's S-tree](https://doi.org/10.1145/253168.253189).
[Demaine, López-Ortiz and Munro](https://cs.uwaterloo.ca/~alopez-o/files/ASIUaD_2000.pdf)
analyze adaptive set operations by comparison proofs.
[Ngo et al.](https://arxiv.org/abs/1302.0914) develop certificate bounds
for indexed joins and remember regions ruled out during execution.
Here the set of active leaves changes, and local evidence of a
positive reachability result can exclude a column from the search
for unresolved cells. The claims below concern lifting the local
bits through these changes. They do not establish priority for tree
signatures, memoization, or certificate-guided joins.

### Query and representation

Use a fixed roster of $n$ initially nonempty columns, numbered from
zero in the original first-label group order. Let $w=2^h$ be the
smallest power of two at least $\max(1,n)$. The global dyadic tree
has $w$ leaves. Store a one-hot class per active column and an empty
word at a deleted or padding leaf. Exact ranks 1 through 31 have
separate bits. The remaining sentinel bit represents every unassigned
column and every higher rank. Each ordinal can go from the sentinel
to one exact class at most once, then disappear. A direct move from
the sentinel to deletion is allowed. A change costs $O(1+h)$ via
child ORs.

The row supplies a starting ordinal, its first label $f$ and a mask
$S$ of low ranks reached by its forward cursor. The sentinel is
always outside $S$. For this row, the local fact at $j$ says that
the reverse cursor at $j$ has reached $f$. These facts persist. The
joint query returns the first live ordinal in the suffix with class
outside $S$ and no local fact, or $n$ on failure. Exact high-rank
membership is still checked individually after the query. A high
rank alone cannot justify suppressing the sentinel.

At an interval $u$ let $G_u$ be its global OR. A sparse entry
$H_{f,u}$ certifies the following statement separately for every
stored bit $r$. Every active leaf of class $r$ below $u$ already has
the local fact for $f$. During a left-to-right descent let $I$ be
the OR of ancestor entries for $f$. Compute

$$
K = G_u \setminus (S\cup I\cup H_{f,u}).
$$

An empty $K$ prunes even a partial suffix. Otherwise inspect the
overlapping children in order or test the fact at a leaf. Only an
internal node entered past the tests, examined **in full**, and
returning no candidate may learn $K$. A failed proper suffix cannot
justify a new rule about its missing prefix. No rule is needed at
a leaf.

**Persistence.** At a full failure every exposed leaf has a local
fact, by the search result or by existing rules. Every unassigned
leaf in the entire interval also has such a fact because the sentinel
cannot be in $S$. Therefore a later assignment cannot introduce
an unmarked leaf into a stored class. In particular the proof
remains valid with new reverse arrivals and deletions. Arbitrary
owner replacement would break this step. An unmarked leaf hidden
by $S$ could move into a previously learned class.

We compare three rules for retaining information.

* `cache` installs $K$ at every eligible node.
* `branch` installs $K$ only if both children also required examination
  beyond their initial global and local rule tests. A leaf tested
  directly against a reverse fact qualifies.
* `fold` installs exactly as `cache` does, then clears the same bits
  at the two immediate child roots. Empty rules can be reclaimed.
  No grandchildren are visited for this operation.

The effective OR on each root-to-node path never loses a bit, since
cleared bits have moved to the parent. Induction on completions of
full intervals gives identical effective ORs, probes, node visits
and successful installations for `cache` and `fold` under identical
unlimited admissions. The latter may spend extra work on writes and
compaction. The other variant forgets more and remains correct by
the local-fact test at leaves.

### A bound sensitive to certificate overlap

Let $P$ be the total number of distinct local facts $(f,j)$ over
the execution. For each bit $r$ let $J_{fr}$ contain the ordinals
that were ever locally marked for $f$ while active in class $r$.
A fact contributes to at most two such sets, including a possible
sentinel epoch. Write $p_{fr}=|J_{fr}|$. Let $b_d(J)$ count dyadic
intervals at depth $d$ containing a member of $J$. Define

$$
B=\sum_{f,r}\sum_{d=0}^{h-1} b_d(J_{fr})
 \ \le\ \sum_{f,r:p_{fr}>0}p_{fr}(2+\log_2(w/p_{fr})),
\qquad B\le 2Ph.
$$

For the first inequality, at depth $d$ there are at most
$\min(2^d,p_{fr})$ occupied intervals. Split the geometric sum at
$\lceil\log_2 p_{fr}\rceil$. A newly installed bit $r$ has an actual
active witness $j$ because $r$ is present in $G_u$. It is absent
from $S$ and from the effective prior rules at $u$. Full failure
implies $j\in J_{fr}$. That effective bit cannot be installed again
there. Thus the number of lifetime bit installations is at most
$B$ for **all three controls**.

For $Q$ queries, `cache` and `fold` visit at most
$Q(1+4h)+2B$ nodes. In each search every internal descent that does
not learn a fresh bit is on the path cut by the suffix boundary or
on the path to the returned leaf. At most $2h$ internal nodes lie
on these paths. Each other internal descent is a nontrivial full
failure, and each descent enters at most two children. This charges
the direct leaf tests too.

**Why immediate lifting suffices.** At all times `fold` has at most
$2P$ live rule bits, even if stale entries survive deletion. Give
each installed bit an active witness triple $(f,j,r)$ as above.
Maintain two invariants. The historical triples backing live bits
are distinct. If a backing leaf is still in its charged class,
no **strict ancestor** of its charged node carries this bit for
the same label. Class changes preserve the invariants because a
leaf cannot return to a class it has left.

Consider installing $r$ for $f$ at $u$. No ancestor carries that
bit, by freshness. Any internal child containing a leaf currently
of class $r$ must now carry the bit at the child root. This class
is globally present there, outside $S$, and cannot be inherited
from $u$ or above. The child either had the bit already or just
completed its full failure and learned it. By the second invariant,
no **deeper** bit within that child can be backed by a leaf still
in class $r$. Clearing at the child roots therefore removes every
descendant charge to a currently active triple for this label and
bit. The new parent bit can take any of its current witnesses,
restoring both invariants. Any remaining stale charges for that
class refer to leaves that already left it. This proves the claim,
bounding entries as well as bits.

Both constants can be necessary. On four leaves initially unowned,
give leaves 1, 2, 3 ranks 1, 3, 3 respectively. For each of $P$
labels mark only leaf 0. With $S=\{1\}$ the first two leaves learn
a sentinel rule and leaf 2 is returned. Then assign rank 2 to leaf
0. Queries with $S=\{1,3\}$ lift rank 2 to the root and leave the
stale sentinel bit at its left child. There are exactly $2P$ live
entries. Conversely a root can represent many facts. Put one local
sentinel in each of $p$ equal dyadic blocks, all other leaves of
rank 1, one label, $S=\{1\}$. The full failure leaves
$\sum_{d<h}\min(2^d,p)$ entries in `cache`, $p-1$ in `branch` and
one in `fold` for $n=w\ge2$.

**Branch-only tradeoff.** An installation needs a marked witness
in each child. The node is a branching ancestor of the marked
leaves for this label. A binary tree with $p$ marked leaves has at
most $p-1$ such ancestors. Thus there are at most $P$ live entries
and at most $32P$ successful installations. For each query remove
the boundary and answer paths. The remaining nontrivial full
failures form a forest with at most $2h+1$ roots. Its branching
vertices are charged to installations. After contracting unary
chains the number of leaves is roots plus branches. Restoring the
chains costs at most $h+1$ steps per leaf by charging each vertex
to a descendant leaf. Including pruned children gives
$O((1+h)P+Q(1+h)^2)$ node visits for this fixed word size.

**Accounting.** The bounds count tree visits and word operations
under successful admission. With constant expected time per
dictionary access they give expected search work. A concrete hash
table does not ensure adversarial constant-time probes. The folded
table may keep zero-mask records. Rebuilding when the table has at
least 16 records and at least half are dead costs linear work charged
to tombstones since the prior rebuild. The temporary new table and
the old one together occupy $O(1+P)$ words. The global tree occupies
$O(1+n)$ words, excluding pre-existing cursor state. Successful
growth, label dictionaries, traversal and meeting costs are separate.
Refusing new rules preserves old proofs and correct leaf tests, but
the failed-descent bound no longer applies. If the rank directory
itself must be released, only previous decisions are retained.

### Graph separations

Take $n\ge3$ sources $s_i$ with edges to $A$, then $A\to H$. Add
$2n+1$ private distractors pointing to $H$. Each target $t_j$ has
one incoming $y_j\to t_j$. For a chosen local subset
$L\subseteq \{1,\ldots,n-1\}$ make its predecessor $A\to y_j$ for
$j\in L$, otherwise $H\to y_j$. Fix numeric IDs with $H$ first,
then the distractors, $A$, the $y_j$ in target order, all sources,
then all targets. All demands are positive. Use `+`, unit weights,
source-major orientation and the same opening one paired round
per diagonal. Here and below the paired action always finishes
both ordinary advances, including a list end.

**Exact retained price.** All forward prefixes of length three
reach $A,H$ and reverse prefixes of length three reach their
respective $A$ or $H$, giving $6n$. If any reverse prefix is shorter,
every forward role must reach its private $y_j$ or pass through it
to reach $t_j$. This is beyond event three, and the $n$ distinct
forward arrivals for each such column cover its deficit of at most
three. Otherwise all reverse roles have at least three events. If
any forward role has fewer than three, column zero must get to $A$
after the distractors, at event $2n+6$. This covers two missing
events for every row. Each forward role of length zero needs its
own direct source arrival in column zero beyond that. These cases
prove $\mathrm{OPT}=6n$ for private retained roles with ordinary
meetings, independent of $L$. They grant no global reuse of
postings or path transitivity across roots.

**Alternating columns.** Let $n=2p\ge4$ and $L$ consist of the odd
ordinals. Every row begins with two further paired rounds at
column zero. The forward role then reaches $H$ and column zero
reaches $H$ on the first row but never gets to $A$ in this sweep.
This first meeting promotes $H$. On row zero the next column
advances one round to the reverse list end and forward $y_1$.
All further even columns need two rounds apiece to hit $H$.
Their forward partners first reach the other odd $y_j$ and only
later begin the even list. Thus every remaining odd column is
covered by the time its turn comes. A later even $y_{2i}$ cannot
be reached early. Before its turn the row has spent only
$1+2(i-1)$ events after $H$, and reaching $y_{2i}$ needs $p+2+i$
such events. There are $p+1$ explicit calls and $2p+1$ additional
paired rounds in this row.

Row one needs one call per odd column after column zero. The
first odd reverse reaches $A$, the others reach their list ends,
and the row reaches its odd labels in order. Row two needs calls
only on the remaining $p-1$ odd labels and column zero. These odds
now reach $A$. Every subsequent row needs only column zero. Total
work is $5p-1$ explicit calls and $10n-4$ events including opening.
The packed separate searches (`bits`) jump at each even column
after zero on every row after row zero. This gives
$(n-1)(p-1)$ rank jumps, including $(n-3)(p-2)$ followed by a
nonterminal local jump. Explicit calls, the $p-1$ first-row group
skips and these rank jumps sum to $(n^2+3n-2)/2$ ordinal checks.

**A sharp branch obstruction.** Now take $n=2^h$ for $h\ge2$ and
$L=\{1,2,4,\ldots,n/2\}$. After the opening let
$M=\sum_{j>0}\max(0,3-\mathrm{depth}(R_j))$. After column zero in
each row the forward prefix has again reached $A,H$. Every column
with a positive deficit is either visited or its own $y_j$ has
been reached during this row. There is no other eligible common
vertex before that reverse cursor hits depth three. Every visit
among $j>0$ is to such a column, removes at least one unit of
deficit and spends at most two further forward events. For $v$
visits at most $2v$ deficient columns can be skipped, so
$M\le 6v$ at the start of that suffix. Consequently all but
$O(\log n)$ rows have a suffix after column zero in which all
$H$ columns are assigned and all $A$ columns are locally marked.

Each such suffix starts at one. Its maximal full subtrees
$[2^i,2^{i+1})$ have one marked leaf apiece, and every other
leaf there is hidden by the reached rank $H$. A full node
contained in one of these subtrees can **never** have learned
a branching rule. There has never been more than one local hit
there. Their ancestors either overlap column zero and succeed
there or are examined only partially. Each full subtree takes
$2i+1$ tree visits, with another $h$ on the partial boundary.
Adding the $h+1$ visits to find column zero yields exactly
$(h+1)^2$ node visits per such row in `branch`. This matches the
quadratic-in-height term in its upper bound. The fold bound is
$O(n(1+h))$ over the same rows.

**Delaying the switch.** A hybrid (`switch`) uses separate
successors until a rank jump is followed by a local jump to a
different surviving ordinal. From the next candidate lookup
onward it uses `fold`. Before activation, every low-rank jump
ends the row, triggers activation or lands at a surviving
ordinal outside the reached low ranks. In the last case the next
action is an explicit call, another guard, a direct skip, a group
skip or a high-rank fallback. Hence the pre-activation jump count
is bounded by those actions and row endings plus one. This
argument assumes live packed summaries and the earlier bound on
local successor work. It still charges high ranks and separate
dense-guard jumps. Neither the hybrid nor the folded tree by
itself bounds their number.

### Verification of the folded controls

[`fold.py`](../bench/vldb/crj/rectangle_proof/fold.py) maintains
independent reverse facts and packed classes. The
[checks](../bench/vldb/crj/rectangle_proof/fold_checks.py)
validate every persisted rule by reading the actual leaves.
They explore all reachable one-label states through three
columns with classes unassigned, 1, 31, 32 and deleted. Updates
allow each assignment once, permanent deletion and local
marking. Queries range over every nonempty suffix and all
subsets of low bits 1 and 31. The search quotients away counters
and zero records. Across the three methods it visits 26,577
states and checks 315,976 queries and 88,581 updates. Seeded
multilabel trials add high ranks, no admission, five successful
admissions and unrestricted learning. All states appear in the
counts. We save summary counters rather than individual full
state snapshots.

The full grid experiment uses $n=4,16,32,128$ with powers of
two, alternating columns and one local column per eight. Each
of the twelve cases compares a full offline minimum cut,
a separately indexed histogram sweep, and exhaustive inspection
of every omitted cell under all five controls. All counts,
ordered explicit visits and ordered advances agree. The changes
in lookup costs can go in opposite directions.

| $n=128$, source-major | Ordinal checks | Joint queries | Tree nodes | Live rules at end | Rule bytes at end |
|---|---:|---:|---:|---:|---:|
| Alternating, bits | 8,383 | 0 | — | 0 | 0 |
| Alternating, cache | 382 | 507 | 5,174 | 120 | 3,072 |
| Alternating, branch | 382 | 507 | 5,422 | 57 | 1,536 |
| Alternating, fold | 382 | 507 | 5,174 | 6 | 320 |
| Alternating, switch | 510 | 249 | 2,981 | 6 | 384 |
| Powers, branch | 381 | 507 | 10,110 | 0 | 0 |
| Powers, fold | 381 | 507 | 4,912 | 6 | 320 |

An ordinal check is one surviving position outside the joint
successor. Separate packed jumps, lookups, compaction and the
forward and reverse cursor costs are different operations. Rule
bytes are a model of the ending 64-bit record and hash-slot
capacities. They exclude transient allocations and all other
indexes. In particular, the 13 compactions for alternating
`fold` can cost more than simply retaining the extra entries.
The table alone cannot establish a runtime win.

A separate **successor-only** experiment starts from fully
qualified columns and issues $n$ repetitions of the zero and
suffix queries. It never executes the preceding reachability
work. At $n=32{,}768$, powers of two require 8,388,608 tree
visits in `branch` and 1,507,538 in both `cache` and `fold`.
On alternating columns `cache` and `fold` both take 1,572,832
tree visits. Final rule bytes decrease from 786,432 to 640,
with 1,811 compactions. These synthetic algorithmic counts describe
an isolated index. No billion-triple graph was loaded for them.

```sh
proof=bench.vldb.crj.rectangle_proof
out=bench/results/crj-rectangle-proof
for section in states grid suffix
do
    python3 -B -m "$proof.fold_checks" "$section" \
        | cmp - "$out/fold-$section.json"
done
python3 -B -m unittest "$proof.test_fold" "$proof.test_rank_dispatch"
```

### Native pressure and weighted replay

At native revision `67eead45adb5a4482c6566ae59696064952eee7d`
we checked 80 positive control units, 84 pressure cases and
112 weighted records. The positive controls exercise both
orientations on eight shapes, including odd $n=127$ for the periodic
placements. The controls are `bits`, `cache`, `branch`, `fold`,
and `switch`. Each weighted policy other than the original `bits`
has 28 private records. We verify ordered events, decisions,
closure, scalar, threshold cut and dispatch fields as in the
previous rank replay. The unit diagnostics have aggregate counters
only. For these we reconstruct the reference visits and events
independently, compare them with the histogram reference where the
same indexing rule applies, and compare their counts with native
counters. Native equality of each individual event is checked
only for captured traces.

The 128-by-128 alternating row case uses 1,276 events throughout.
The observed peak query charges in bytes were 140,480 (`bits`),
141,760 (`cache`), 140,224 (`branch`), 139,008 (`fold`) and
140,096 (`switch`). These budget charges depend on overlapping
growth and may peak in another phase than the memo table. For
each new policy, pressure trials reduce its own observed peak by
0, 1, 64, 128, 256, 512, 1,024, 2,048, 4,096, 8,192 and 16,384
bytes. All 44 trials returned the correct count. Thirty-six kept a
partial rank directory after refusing a new label at exposure 383.
The four tightest trials released the index altogether before
the next cursor allocation. In each case 191 calls and 770 events
had completed. The full run then took **8,196 explicit visits**
instead of 319, despite identical event counts.

A second fixture has 80 sources pointing to $A$ and $A$ pointing to
79 targets. A separate $X$ points to the last target. The exact
retained price is 162. The positive rectangle needs all 159 first
events or enough direct arrivals to pay for omitted roles. Missing
roles can only be on one shore and each then needs a separate
direct discovery beyond the opposite cursor's first event. The
remaining negative column needs three reverse events unless all
forward cursors exhaust, which costs more. All positive first
contacts plus the exhausted negative column attain the price.

Of 40 attempts on this fixture, 32 returned 6,320 at 164 events.
Twelve succeeded with only 32 or 64 admitted masks in `cache`
and `branch`. Seven declined the index and scanned 6,400 cells
instead of one. Four stopped at 16 opening events. Four more
refused the initial reservation before any event. These last
records have no policy field and are preserved separately.
No refused attempt counts as a completed query.

[The audit](../bench/vldb/crj/rectangle_proof/mask_units.py)
takes logged admission or release positions as inputs, then
reconstructs the resulting choices. It checks the event count at
release and the query number of denied mask growth. It does not
predict the allocator's decision. For the local link array in
the sparse switch control, the unrestricted run anchors the
fixed footprint at 67,152 bytes before dynamic rank and link
charges. We subtract the separately reconstructed rank charge
from available space and check each link growth with old and
new buffers live. Reported peaks are checked against their
individual caps. This experiment provides no wall-clock,
process-memory or whole-store comparison.

Use the native build and capture procedure from the rank replay
section with this revision. The unit and query test worker
SHA-256 values were respectively
`2fc1c4e6840d1ebe3d0c7fa954d37d904a1c85496d3b728e27557bd8b9f5bff7`
and `61a2d05859b27978eb8267c11652c58109a15ec7a86c8553bd6d5ed59fe2b76f`.

```sh
"$unit" path::crj::rectangle::tests::contact::masks:: \
    --test-threads 1 --nocapture > "$private/masks.log"
python3 -B -m "$proof.mask_units" "$private/masks.log" \
    | cmp - "$out/mask-units.json"
for policy in cache branch fold switch
do
    python3 -B -m "$proof.capture_weighted" "$private/$policy" \
        --factor "contact-$policy" --root "$native" --worker "$worker" \
        --profile "$profile" --library "$library"
    python3 -B -m "$proof.contact_traces" "$private/$policy" \
        --policy "$policy" | cmp - "$out/contact-$policy.json"
done
```

## Changing the cost unit

The [physical sharing analysis](crj-shared-price.md) explains
why counting distinct postings after a logical schedule can
destroy a competitive guarantee. It gives a replacement rule,
an exact finite oracle, a lower bound preserving all vertex
degrees and per-case receipts for multiple eligible anchors.

## Admission of witnesses into a fixed number of bits

Packing the first 31 ranks leaves one sentinel bit for unassigned
columns and all later ranks. An adversary can spend those 31 slots
on singleton owners. A different extreme, splitting all columns
among 33 equally frequent owners, can defeat a threshold rule that
only admits heavy ones.

[The admission model](../bench/vldb/crj/rectangle_proof/slots.py)
preserves the same immutable owner chosen for each column. An exact
bit merely lets the successor tree eliminate a proved hit before a
singleton test. Promoting an owner, deciding a pair and reaching a
label are unchanged. Use $W$ exact bits with $1\le W\le31$.
The remaining bit is the sentinel. Simulations with smaller $W$
leave any spare exact positions unused.

```mermaid
flowchart LR
    subgraph before["Before · fixed codes"]
        A[Promotion order] --> B[First W exact]
        B --> C[Singleton test for all later ranks]
    end
    subgraph after["After · reuse the W positions once"]
        D[First W exact] --> E[Nominate W plus one]
        E --> F[Freeze eligible support and discard old masks]
        F --> G[Update lifetime counts]
        G --> H[Grant a fresh bit when safe]
        H --> I[Rebuild global summaries]
        I --> G
    end
```

### One restart and a sharp deterministic charge

Keep the original encoding up to and including the operation that
nominates owner $W+1$. Restart immediately after its assignments,
before the next lookup. Let $n$ denote the immutable positions in the
roster, $N\le n$ those budgeted in the new epoch and

$$
 b=\left\lfloor\frac{N}{W+1}\right\rfloor .
$$

In `reset`, `fill` and `deficit` set $N=n$. Count each eligible
active owner assignment present at restart and each subsequent one.
A column retiring later stays counted. A position retired without
an owner consumes one of the unassigned positions and adds no
support. A promotion assigns its whole batch before any optional
grants. Grant a vacant bit to every unencoded owner with support
strictly greater than $b$. Such owners fit since $(W+1)(b+1)>N$.
`reset` makes just these grants. The stronger policies below also
reserve enough space for every possible sequence of forced grants.

**Charge.** Let $E_F$ count distinct positive forward arrival facts
$(s,v)$ in the retained execution. From the restart on, at most
$bE_F$ singleton jumps occur for reached but unencoded owners.
Indeed, a jump needs a reached owner $v$ in row $s$ and an active
position assigned to $v$. For that row and owner there are at most
$b$ positions ever assigned while $v$ is eligible for such a jump.
The step crossing $b$ grants its bit before another lookup. Already
visited positions in a row cannot be revisited. Before restart all
owners have exact bits. This bound excludes dense jumps, conflict
visits, other reasons for singleton tests and all graph traversal
work. If the restart allocation is refused the old policy survives
without this bound.

The factor $b$ is sharp for this **abstract** coding problem.
Place $b$ positions at each of $W+1$ permanent owners, with no other
positive tests. In each new row expose only some owner without a bit.
At most $W$ rows can escape by granting a fresh bit during the row.
Remaining rows cost $b$ singleton jumps per exposed fact. For a fixed
deterministic policy one can compute such a stream in advance. This
is a lower bound for irreversible bit grants and per-position fallback,
not for arbitrary successor structures or graph executions.

A restart must invalidate every old folded rule. For example let
$W=2,n=6$ with owners $(1,2,2,2,0,0)$, zero meaning unassigned.
Local evidence covers positions 1, 5 and 6. A row reaching owner 2
permits a full failure and a proof suppressing the bit of owner 1.
Assign owner 3 at position 5. The new mandatory encoding gives the
first bit to owner 2. Keeping that stale rule can now hide position
2 from a row with the same first label and no reached owner.
[This case is tested](../bench/vldb/crj/rectangle_proof/test_slots.py).

After restart, changes are only from sentinel to an unused exact
bit and permanent deletion. Rebuilding the global tree after each
grant keeps the folded proofs valid because a new exact bit has
never been suppressed. Every affected sentinel position that was
locally blocked remains so. With $P$ distinct reverse facts in total,
the previous argument gives the same $2P$ peak live bound per epoch
and at most $4P\lceil\log_2 n\rceil$ learned bits over both. Each
restart needs one global rebuild plus at most $W$ further rebuilds,
each taking $O(n)$ work by a bottom-up scan. Clearing the old folded
table costs its size. This count does not include finding owners,
membership tests or cursor advances.

### Exactly when a vacant bit is safe

Frequency thresholds of this kind are classical. See
[Misra and Gries, Finding Repeated Elements](https://www.cs.utexas.edu/~misra/scannedPdf.dir/FindRepeatedElements.pdf#page=2).
We maintain exact counts per owner from the live roster and all later
assignments. Our question is how early it is safe to **commit a bit
permanently** while guaranteeing immediate encoding of every
subsequent heavy owner.

After granting all mandatory bits, let $R$ bits be vacant and
$U$ eligible positions still unassigned. Sort the positive counts
of waiting owners as $c_1\ge c_2\ge\cdots$ and pad with zeros to
allow new owners. Ties use earlier nomination. Future assignments
can use any owner, including a new one. Retirements can consume
positions without giving support. An admission is safe if all
possible continuations fit. The test runs after the restart and
after each nonempty assignment batch. A retirement by itself can
delay safe admissions until the next batch.

* `fill` grants owner 1 when $U<R$. Every new heavy owner needs
  at least one more position, so at most $U$ bits are necessary.
* `deficit` grants owner 1 exactly when $R>0$, $c_1>0$ and

$$
 U < \sum_{i=2}^{R+1}(b+1-c_i).
$$

In either case repeat until the test fails. After that grant the
remaining $R-1$ bits are insufficient exactly when $R$ more owners
can be made heavy. Their minimum cost is the displayed sum. Each
term is necessary to raise its owner past $b$, and assigning those
positions actually realizes the overflow. This proves necessity
and sufficiency on the abstract continuation model.

More generally, reserving $q\le R$ optional bits is safest on the
$q$ largest waiting counts. The number of additional heavy owners
that would overflow is $R-q+1$. Removing the $q$ largest counts
maximizes the sum of the cheapest $R-q+1$ remaining deficits.
If any set of $q$ grants is safe then that choice is safe, and its
prefixes are safe by undoing grants. The repeated test therefore
makes the **maximum number of safe grants at the current state**.
Only the largest $R+1$ counts are needed for the next test.
An implementation can keep that prefix under monotone increments
in $O(W)$ work per assignment. A grant shortens the required prefix
by one. [The checker](../bench/vldb/crj/rectangle_proof/slot_checks.py)
instead re-sorts and independently enumerates continuation trees.

Early safe grants need not help in hindsight. For $N=6$, $W=1$,
$b=3$, start with supports $(2,1,1)$ and $U=2$. Owner 1 can safely
take the bit. Spend both remaining assignments on owner 2. `fill`
has waited until $U=0$ and can now admit owner 2. Its largest
unencoded support is 2 while `deficit` leaves 3.

### Excluding permanent local proofs

An active column whose reverse arrivals contain the first labels
of **all** opened rows can never require a singleton fallback.
Its weight still contributes normally. Exclude it from the roster
being packed and subtract it and the already retired columns from
$N$. `discount` uses this test only when all opened rows have the
same first label. `labels` uses every distinct first label. These
sets freeze at restart and can be found in one scan of the stored
reverse facts and a table of distinct first labels, using a count
per position. This costs $O(n+P+m)$ expected work with constant
expected dictionary operations and $m$ opened rows. The same bit
proof and singleton bound hold for the smaller $N$.

### Adversarial complete rectangles

All cells below are positive under a nonempty path. All weights
are one. The [graph generator](../bench/vldb/crj/rectangle_proof/rank_shapes.py)
specifies the actual total ID orders. Write $k=33,n=128$.

For `skew` use the split construction
$s_i\to x_i\to H_\ell\to y_j\to t_j$ with every $x_i$ pointing
to all hubs, but just one incoming hub per $y_j$. Give each of
the first $k-2$ hubs one column in order, then alternate the last
two hubs. Indices start at zero. As before, the exact meeting price
is $(k+5)n$. The first $k+2$ forward steps and three reverse steps
attain it. If any reverse cursor stops short of three, each forward
cursor must reach that column's private intermediate or its target
beyond step $k+2$. This covers every reverse deficit and rules out
forward deficits. Otherwise a forward deficit $d>0$ misses at least
$\min(k,d)$ hubs including the last, so at least $\min(k,d)+2$
reverse cursor events beyond depth three are needed to reach that
private $x_i$ or its source. They cannot cover a second row's
deficit. For `split` and `striped` every hub has at least two
columns, giving $2\min(k,d)\ge d$ instead.

In the row orientation on `skew`, the first row nominates owners
in order through the first 31 singleton hubs. At column $j<31$,
its forward cursor has enough steps to see $H_j$ by the end
of two additional paired steps. Its private reverse cursor takes
exactly those two extra steps to get to $H_j$. No direct or
first-label shortcut intervenes. In particular, reaching $y_j$
from the forward root requires $k+4+2j$ steps, later than $3+2j$.
The common promotion is the hub. The other two hubs each support
fewer than half the columns, so no dense lock on either can
rescue the remaining positions. A reverse cursor meets the
private $x_i$ in source order and must stop by the first such
arrival during a paid visit in row $i$. It cannot have reached a
later row's private label already. Only $x_i$ is reachable among
the private source labels in row $i$. With singleton groups by
$y_j$ and just the first 31 exact bits, every trailing column
therefore costs an ordinal check in every row. The same argument
gives at least $n(n-31)$ checks as $n$ increases with $k=33$.

For `surplus` and `front`, $e=32$ extra columns at the end or
start respectively have just the edges $A\to t_j$. Every source
points to $A$. The remaining $n-e$ columns use the hubs cyclically
through $A\to H_\ell\to y_j\to t_j$. Put $2n$ dummy predecessors
before $A$ at every hub. For `mixed` split the sources evenly
between $A,B$, beginning with $B$, and put the extras first.
Both bases have the same edges to hubs and extra targets. Give $B$
another $3n$ low-priority sinks, preventing its forward list from
ending early. Every extra target sees $A$ then $B$ in reverse.
The first row thus has to discover the second label in those
reverse cursors before the restart.

With $a$ bases the exact retained price here is
$(k+5)n-(3-a)e$. Choose forward depth $k+2$, ordinary reverse depth
three and extra reverse depth $a$. If any ordinary reverse prefix
is shorter, each forward row must instead reach that column's
private intermediate or target. There are enough rows even for
a three-event deficit. Each missing reverse base at an extra
requires a direct forward hit on that target from a source of the
missing base. All these compensating arrivals are distinct, beyond
forward depth $k+2$. If the largest forward deficit is $d>0$, it
misses at least $\min(k,d)$ final hubs. One reverse cursor per
missed hub must reach the relevant base or source behind the $2n$
dummy predecessors. Thus the extra reverse work pays for all
forward deficits since $2n\min(k,d)\ge nd$. The arguments use
disjoint compensating events. Inverting all roles and demands
transposes the optimum.

The [72 untimed replays](../bench/results/crj-rectangle-proof/slot-grid.json)
compare every candidate's ordered events and explicit decisions with
the histogram implementation, and answers with transitive closure.
Here are the forward sweeps. The last six columns are ordinal checks.

| Family | Events | Visits | Fold | Reset | Fill | Deficit | Discount | All labels |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Skew | 9,404 | 4,383 | 16,384 | 4,419 | 4,419 | 4,419 | 4,419 | 4,419 |
| Split | 9,362 | 4,505 | 5,135 | 16,350 | 5,009 | 5,009 | 5,009 | 5,009 |
| Striped | 9,404 | 4,382 | 4,886 | 16,384 | 4,940 | 4,919 | 4,919 | 4,919 |
| Surplus | 9,276 | 4,287 | 4,557 | 12,288 | 12,288 | 8,240 | 4,571 | 4,571 |
| Front | 9,276 | 4,287 | 4,557 | 12,288 | 12,288 | 8,240 | 4,571 | 4,571 |
| Mixed | 9,340 | 4,319 | 4,573 | 12,320 | 12,320 | 8,256 | 8,256 | 4,573 |

No inverse sweep in this panel changes the number of checks across
policies. Restart alone handles skew well but loses almost all
pruning on the balanced shapes. Even the strongest rule increases
checks on three shapes. It also pays for support counts and tree
rebuilds. The table supports no default change.

The [finite results](../bench/results/crj-rectangle-proof/slot-states.json)
check 10,419 admissible states for $2\le N\le12$ and
$1\le W\le\min(5,N-1)$, comparing 172,573 grant subsets against
the full completion oracle. The test includes nonempty pending
supports with all counts at most $b$, each occupied slot having
consumed at least one assignment. A further 556 states have
already committed too many grants for worst-case safety. The
deficit rule initially admits more than the slack rule in 5,578
states. An independent seeded test compares 115,207 suffixes with
literal scans after changes including 1,920 resets and 1,920
simulated denials. All counts here are from the algorithmic
reference. They exclude Rust execution and allocator behavior.

```sh
proof=bench.vldb.crj.rectangle_proof
out=bench/results/crj-rectangle-proof
for section in states grid
do
    python3 -B -m "$proof.slot_checks" "$section" | cmp - "$out/slot-$section.json"
done
python3 -B -m unittest "$proof.test_slots"
```

### Accounting correction for a passive suffix

The [initial grid](../bench/results/crj-rectangle-proof/slot-grid-before-passive-suffix.json)
from `89a9622c` is preserved. A comparison with the native unit
diagnostics exposed a redundant lookup in the Python reference.
After a fallback jump it stopped at a suffix containing only
permanently proven local columns. These leaves have already been
removed from the packed rank tree. The same jump should pass them
without another mask lookup.

For `surplus` at 128 in row order this changes 4,699 mask lookups
to 4,573 and 38,349 node visits to 37,971 for both local discounts.
The corrected grid also reports zero passive positions explicitly
for the other restart policies. All answers, graph events, explicit
visits and ordinal checks stay the same. The unit regression uses
a 16-column instance with four passive positions.

### Randomized admission

The [randomized extension](crj-witness-lottery.md) proves a sharp
finite price for one randomized rule, an asymptotically tight game
bound, a separation for unknown future support and a graph trap
for the deterministic tie order. It includes complete negative
results for the six shapes above. Its cost unit remains singleton
fallback work.

### Native checks for support thresholds

At revision `217da4637fd8da4ed617d82321378566c233f1ff`,
[the independent verifier](../bench/vldb/crj/rectangle_proof/slot_units.py)
replayed [150 unit records](../bench/results/crj-rectangle-proof/slot-units.json)
on Skew, Split, Striped, Front and Surplus. It checks the two
orientations at 127, 128 and 256, with Fold, Reset, Fill, Deficit
and Discount. Each arm totals 374,288 events and 175,576 explicit
visits over 30 runs. For each restart arm all 15 row sweeps
restart and no column sweep does. Front discards one live proof
bit at restart at each size. The reference checks each aggregated
native counter it predicts and the histogram reference's full
ordered events and decisions. These native unit diagnostics
contain counts, so they do not independently establish the exact
order within the native event stream.

The recorded internal peak charge for Skew at 128 in row order
is 499,968 bytes with Fold, 500,992 with Reset or Fill and 501,120
with Deficit or Discount. Reset and Fill use eight bytes per
roster position. Deficit and Discount add a fixed 128-byte
shortlist containing up to 32 rank IDs. Discount reduces the
threshold numerator for retired and permanently local leaves,
without reducing this allocation. On the 128-column Front case,
Discount drops 32 positions and issues 22 tree builds to reach
4,571 checks. On the same shape Fold needs 4,557 checks and no
restart. These budget charges are specific to the tested 64-bit
layout and do not measure resident memory.

We separately checked 28 weighted raw traces each for
[Reset](../bench/results/crj-rectangle-proof/contact-reset.json),
[Fill](../bench/results/crj-rectangle-proof/contact-fill.json),
[Deficit](../bench/results/crj-rectangle-proof/contact-deficit.json)
and [Discount](../bench/results/crj-rectangle-proof/contact-discount.json).
Each plan uses 316 events, 40 explicit visits and 56 ordinal
checks over those 28 records. The audit includes the ordered
events and decisions, positive path closure, weighted scalar
and an independent cut on the small trace inputs. These tiny
cases do **not** trigger overflow. They check ordinary behavior
with the new controls requested. This audit contains no native
implementation of `labels` or randomized selection.

Use the [weighted setup](crj-rectangle-proof.md) at the indicated
revision. The debug unit and query workers had SHA-256
`6ca1f3750aa0556ffa74fc439157e0943e91c786b11f4beeffaf397d07c4fe9f`
and `78c761aa4b52301d19dd542f3072d62f4a1ddb91949cdcb66655f18395996980`.

```sh
proof=bench.vldb.crj.rectangle_proof
out=bench/results/crj-rectangle-proof
"$unit" path::crj::rectangle::tests::contact::slots:: \
    --test-threads 1 --nocapture > "$private/slots.log"
python3 -B -m "$proof.slot_units" "$private/slots.log" \
    | cmp - "$out/slot-units.json"
for policy in reset fill deficit discount
do
    python3 -B -m "$proof.capture_weighted" "$private/$policy" \
        --factor "contact-$policy" --root "$native" --worker "$worker" \
        --profile "$profile" --library "$library"
    python3 -B -m "$proof.contact_traces" "$private/$policy" \
        --policy "$policy" | cmp - "$out/contact-$policy.json"
done
```

### A switch across an unfinished product

At a completed row an implementation can replace linked retirement
with a ranked index. The
[reference guard](../bench/vldb/crj/rectangle_proof/rent.py)
uses $m$ rows, $n$ columns, $E$ cumulative events and $V$ explicit
calls. After initial probes, Forecast selects Switch if the number
of unresolved first-contact exceptions exceeds $m+n+E$. Rent starts
with the links. At the first completed nonempty row with
$V>m+n+E$, it requests Switch only if the number of remaining rows
times the current live width also exceeds $m+n+E$. A refusal keeps
the links. All decisions use information already revealed.

```mermaid
flowchart LR
  subgraph before["Before · choose once"]
    A[First contacts] --> B[Linked retirement]
    A --> C[Ranked index]
  end
  subgraph after["After · retain cursors and obligations"]
    D[First contacts] --> E[Linked rows]
    E --> F{Calls and remaining area exceed threshold}
    F -->|No or refused| G[Linked continuation]
    F -->|Funded| H[Freeze active columns in current order]
    H --> I[Prime from held reverse arrivals]
    I --> J[Ranked suffix]
  end
```

A linked prefix crossing the threshold contains at most
$m+2n+E$ calls because a single row adds at most $n$. When the
remaining area test fails, linked execution therefore uses at most
$2m+3n+2E_{\rm final}$ calls. This second conclusion excludes a
denied allocation. It also gives no bound on a funded ranked
suffix. The promotion order can change after the transition.

The transferred state includes final contributions for settled
rows, future credits from removed columns, all retained tapes,
unredeemed first-contact commitments and the original group order.
A later row replacement must project its positive arrivals against
**all** demanded columns and replace any earlier credit once.
Ordering the survivors by their own first appearance can reorder
the groups if an earlier representative disappeared. Instead
filter the frozen order. A ranked skip then omits a cell already
decided in the linked scan. Induction in that order gives the
same sequence of advances for either choice, provided allocations
for mandatory progress succeed. An exhausted reverse tape left
live after the initial probes may be closed before the first
ranked cell. Its positive arrivals still credit every applicable
open future row. A reversal of the sweep preserves the original
role labels even when the longer shore becomes the row axis again.

#### Independent checks

At `038d5c59df40317ec46ff2033f2771e80a9a4e75`, the
[unit audit](../bench/vldb/crj/rectangle_proof/rent_units.py)
reconstructs the two weighted factors and the sorted tapes,
compares explicit signs with graph closure and checks a packing
of distinct purchase obligations. The
[164 records](../bench/results/crj-rectangle-proof/rent-units.json)
include 40 full trials per arm and four reduced-budget cases.
Full trials span five shapes, both sweeps and sizes 8, 16,
127 and 256. All four independent full replays have identical
event order per instance. Native unit diagnostics expose totals,
so comparisons to native events use aggregates. The small weighted
query traces below additionally check the exact native order.

| Control | Events | Explicit calls | Starts ranked | Upgrades | Linked throughout |
|---|---:|---:|---:|---:|---:|
| Retire | 37,428 | 532,546 | 0 | 0 | 40 |
| Switch | 37,428 | 12,586 | 40 | 0 | 0 |
| Forecast | 37,428 | 12,586 | 40 | 0 | 0 |
| Rent | 37,428 | 35,377 | 0 | 16 | 24 |

Each graph starts with private two-edge arms
$s_i\to x_i\to H\to y_j\to t_j$. The following prices use
unrestricted meetings on those ordered tapes, charging each
neighbor and each list end. All prices are checked by a full
cut at 8 and 16 in both orientations.

* **Bridge** costs $6n$. More generally let $g\ge2$ sources
  reach $H$, with $n\ge3$ targets. Their positive rectangle
  costs $3(g+n)$ by buying each prefix through $H$.
  A forward prefix below three needs every reverse tape to
  reach its private $x_i$ or $s_i$ beyond the third event.
  The distinct surplus covers the deficit. A reverse prefix
  below three symmetrically needs an extra $y_j$ from every
  forward tape. If it is empty, each forward tape needs $t_j$
  as well, so even $g=2$ pays its three units. Deficits on both
  shores cannot coexist in this rectangle.
* **Shift** retains only $g=\lfloor n/4\rfloor$ edges from
  the private $x_i$ into $H$. Each disconnected forward tape
  costs three to exhaust. Omitting any such exhaust forces
  all reverse tapes to exhaust at $4g+5$ apiece. Hence the
  price stays $6n$. With no source connected, **Negative**
  costs $3n$ by the same argument.
* **Credit** splits the last source and first target into
  their own two-edge path. Pay $6(n-1)$ on the remaining
  square plus two isolated exhaustions at five each.
  Omitting either forces all $n-1$ opposite ordinary
  exhaustions, more than the entire $6n+4$. At 127, row
  order, one future credit survives the change of index and
  is then replaced exactly once.
* **Anchor** adds a source entering $y_0$ with weight three
  and $\lfloor n/2\rfloor$ dummy predecessors into $y_0$.
  Hub ID order keeps $H$ first among those predecessors.
  The original square still costs $6n$. Exhaust the new
  source for five or exhaust at least $n-1$ ordinary reverse
  tapes. At 127 one reservation survives the switch after
  nine rows and is redeemed later. Retire takes 16,130 calls,
  Switch 439 and Rent 1,323, all with 1,276 events.

#### Pressure and negative evidence

The 127-square row bridge starts with 1,143 linked calls and
794 events at the request boundary. Charges below are native
internal bytes. Allocation outcomes and the stopping or release
points are observed inputs to the reference, which checks their
consequences. No resident-memory or throughput inference follows.

| Cap | Recorded peak | Calls | Events | Result |
|---:|---:|---:|---:|---|
| 112,107 | 110,060 | 8,509 | 1,027 | Upgrade denied, interrupted on next pair |
| 112,108 | 112,108 | 16,129 | 1,266 | Upgrade denied, completed linked |
| 114,156 | 112,108 | 16,129 | 1,266 | Upgrade denied, completed linked |
| 120,300 | 119,696 | 8,879 | 1,266 | Upgrade, partial directory, release |

The first case returns no scalar. The verifier checks the
reported stopping point against a half-finished paired round
in the unlimited event stream. In the last case directory
growth stops at reverse exposure 251. The initial reference
predicted 14,853 calls and 11 dense locks, disagreeing with
8,879 and 58. The mistake was to build each dense mask from
only the already indexed positions. At its creation the mask
can inspect *all retained tapes*, including columns not yet
primed. The directory's count for the universal test remains
partial. With this distinction the replay agrees, including
release after 1,026 events and 1,259 calls.

For the separate weighted query checks, both
[Forecast](../bench/results/crj-rectangle-proof/contact-forecast.json)
and [Rent](../bench/results/crj-rectangle-proof/contact-rent.json)
complete 28 ordered traces, 316 events and 72 calls. Four traces
per policy finish during opening. All 24 others stay linked.
These tiny tests therefore validate the inexpensive path and
the weighted answers, without exercising an upgrade.

Use the [weighted setup](crj-rectangle-proof.md) at the revision
above. Debug unit and query workers respectively had SHA-256
`57a20ce9782b64de4e829840aefd046feaf62bc39651f13143b7e42b7458db2e`
and `4e43792e43e145c16c4b398a602a20ca40bae0d9467f61d37d7a167439b60914`.

```sh
proof=bench.vldb.crj.rectangle_proof
out=bench/results/crj-rectangle-proof
"$unit" path::crj::rectangle::tests::contact::rent:: \
    --test-threads 1 --nocapture > "$private/rent.log"
python3 -B -m "$proof.rent_units" "$private/rent.log" \
    | cmp - "$out/rent-units.json"
for policy in forecast rent
do
    python3 -B -m "$proof.capture_weighted" "$private/$policy" \
        --factor "contact-$policy" --root "$native" --worker "$worker" \
        --profile "$profile" --library "$library"
    python3 -B -m "$proof.contact_traces" "$private/$policy" \
        --policy "$policy" | cmp - "$out/contact-$policy.json"
done
```

[Owner history](crj-owner-history.md) analyzes the possible
quadratic increase in suffix visits after this switch. It gives
an exact reconstruction for two eligibility rules and a sharp
online comparison with explicit event, visit, history and index
charges.
