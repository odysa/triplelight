# Meeting tests in linear space

The [moving front](crj-future-witnesses.md) prunes pairs once
both ranks have passed. We can also avoid **storing the remaining
pairs**. In a strip, only one new role faces old partners. The
other end of every *future* comparison is fixed. At most one
scalar mark per partner is enough to answer all those comparisons.
The marks can be filled incrementally and priced against a second
implementation that probes retained arrivals directly.

The [interval variant](crj-interval-witnesses.md) additionally
compresses consecutive partner ranks. It can skip whole ranges
but loses that advantage on striped assignments.

This is an ordered reference algorithm for weighted COUNT over
one known directed predicate with positive-length closure. A source
and target may denote the same term but use different cursors. Both
weighted axes are strictly ordered and have positive multiplicities.
The graph may be reversed. A true pair contributes the product of
the two endpoint weights once, irrespective of its number of paths.
The reference rejects an out-of-range result. A traversal budget
refusal supplies no partial count. The [implementation](../bench/vldb/crj/rectangle_proof/lane_join.py)
is an isolated Python experiment. No default execution path changes.

```mermaid
flowchart TB
  subgraph Before
    A[First arrivals] --> B[Choose common labels]
    B --> C[Materialize other live pairs]
    C --> D[Look up cell or scan on cap]
  end
  subgraph After
    E[First arrivals] --> F[Same common labels]
    F --> G[Release prefixes at strip contacts]
    G --> H[Advance FIFO marks or test retained arrivals]
    H --> I[Discard queue and change epoch at strip end]
  end
```

## A stamp for one strip

Preserve the [two-ended order](crj-two-ends.md) with matched
openings, guarded speculation and paired BFS. Each role consumes
one event for a neighbor or the end of a sorted adjacency list.
Positive direct arrival, a common positive arrival, or exhaustion
after checking both positive tests decides a cell. There are no
seeks or evictions. Tapes retain distinct arrivals in discovery
order. A first arrival refers to the first occurrence of one
vertex on one role. A positive-length return to the seed counts.

Write $N=m+n$, $r=\min(m,n)$, $E$ for events and $I\le E$ for
first arrivals. At ordinary front $k$ a strip has a fixed fresh
role of rank $k$ and old partners of rank below $k$, visited in
ascending order. The other strip exchanges the two axes. Keep
one list per vertex and side in order of activation. An incidence
becomes active after its ordinary corner or on discovery if its
role has already passed that corner. Later closure of a role does
not remove it from these lists. Active here refers to the stored
incidence, not to eligibility for a new comparison.

1. Skip contacts already covered by common selected labels via
   the packed successor. Test the two direct hits separately.
2. At the first remaining test of a strip, expose the fresh
   role's retained arrivals in order. For each unselected vertex
   $v$ release the **current prefix** of the opposite activation
   list into a FIFO. A descriptor stores a list and an exclusive
   stop. A release may be empty.
3. Further first arrivals and losses of label ownership notify
   the strip. Before each later test, release each newly eligible
   vertex once, ignoring a nomination still selected or already
   released. If a selected vertex is lost again, a prior release
   remains sufficient. No release scans ahead in a tape.
4. An entry consumed from the FIFO stamps its rank with epoch
   $k$ on the corresponding opposite axis. A stamp is a valid
   meeting. If the released queue is exhausted an unstamped
   candidate has no retained meeting. The queue and release set
   expire after each strip. The two orientations use disjoint
   stamp arrays.

**Why the snapshot suffices.** Between release and an unvisited
partner's comparison, a new opposite first arrival in that strip
can affect only the partner currently being settled. Every such
partner is already past when the next test starts. Exposure of a
fresh label by a new event with no opposite support needs no
release yet. If support develops, it also comes from an already
visited partner. A contact resuming within the paired traversal
tests every new arrival against the other cursor immediately.
A slot loss exposes any previously selected label that might
now matter. Hence a common label at the start of an unskipped,
non-direct contact is present in a released prefix. Conversely
each released match remains valid because arrivals only grow.

Diagonal calls, including any interrupted speculative corner,
still use a direct intersection of retained arrivals. For each
corner at most two initial checks are needed, each with two
direct probes and a scan bounded by the final sizes of its
roles. Thus there are at most $2I+4r$ such membership probes.
The traversal and slot policy agree exactly with the unbounded
explicit-pair reference. This also preserves the optional mixed
suffix rule and its weighted credits.

## Accounting with no pair budget

Keep the cumulative price $z'_v$, largest-$K$ tail $P'_K$ and
last unselected expenditure $C$ of the [future-witness analysis](crj-future-witnesses.md).
Here $C$ sums the last score exposed while unselected for each
vertex, including transfers out of a slot. A vertex that never
had such a score contributes zero. The same rule with $K\le6$
gives

$$
 P'_K\le C\le(K+1)P'_K+I.
$$

Let $U$ count individual entries in all FIFO releases, consumed
or not. Every released entry maps to the pair of the fresh and
opposite roles, labeled by the released vertex. At its release
this pair still has maximum rank $k$, both first arrivals have
occurred and the label is unselected. The explicit reference
must already have offered that labeled pair at first coexistence
or on loss of its slot. These pairs are distinct per vertex.
The larger rank uniquely determines the strip and a label is
released at most once there. Thus $U$ cannot exceed the
explicit reference's emission count. Border emissions, involving
the first role on a side to reach a label, contribute at most
$I$ in total. Every other emission contributes to $C$. Hence

$$
 U\le I+C,\qquad V\le r+E/2+I+U
$$

for the total number $V$ of calls including interruptions. One
diagonal verdict per match covers $r$ calls. Each interrupted or
advancing call costs at least one paired round. A direct arrival
accounts for at most one other positive cell. The remaining
zero-round cells use a released entry. A closed negative is
already covered by the appropriate row or column projection.

Each incidence activates once. Initial fresh scans total at most
$I$ and later notifications at most $2I$ from first arrivals
and slot losses. The original $6I+2C$ bound on rank scans for
slot changes still applies. For fixed $K$ and constant positive
unit prices, the eager and racing versions therefore take
expected

$$
 O\big((N+E+(K+1)P'_K)\log(2+N)\big)
$$

operations under constant expected hash access and unit-cost
rank and count arithmetic. This uses the packed successor and
the inner bound below. Input adjacency storage and construction
are outside the statement. The active lists and full incidence
lists together use $O(I)$ words. Each FIFO block belongs to a
distinct retained fresh label. Stamps, packed trees and tapes
bring the online total to **$O(N+E)$ words regardless of
$P'_K$**. Large tails can still make the work quadratic.
The exact auditor below deliberately uses more time.

## Conditional optimum for the inner comparison

Fix the complete traversal order, slot choices, direct tests,
initial comparison calls, order within each list and label
release order. Consider the tests in a single strip *after*
direct and held-label filters. A raw test visits the smaller
set in arrival order, choosing the fresh role on ties, and
probes for membership in the other set to a first hit or
exhaustion. Let $H_j$ be this number of probes at test $j$.
Write $u_j$ for the number of FIFO entries released so far.
If a released entry matches its candidate, $b_j$ is the
first such one-based position. Otherwise $b_j=u_j$, since
processing all current releases proves absence.

The restricted competitor can pay $c>0$ per FIFO entry and
$p>0$ per local membership. A FIFO prefix can serve later
tests. A local scan serves only its current test. Each test
requires one complete certificate, with zero cost permitted
for empty certificates or existing marks. There is no
cross-test reuse of an abandoned local scan. Under these
rules the exact offline optimum is

$$
 \operatorname{OPT}_{\rm strip}=
 \min_{0\le s\le U_{\rm strip}}
 \left(cs+p\sum_{j:b_j>s} H_j\right).
$$

A strategy ending at FIFO depth $s$ must complete those
local scans. Advancing the FIFO to $\min(s,u_j)$ at each
test and completing all remaining tests locally attains the
expression. Only zero and positive threshold values need to
be tested. The [auditor](../bench/vldb/crj/rectangle_proof/lane_oracle.py)
also solves a dynamic program independently by trying every
release-feasible ending depth at each test.

**Online rule.** On an unresolved test run two virtual clocks
at equal speed. Pay one FIFO entry upon each completion of
$c$ units. Pay one membership probe upon each completion of
$p$ units. On a tie process FIFO first, omitting the probe
if the FIFO decides the test. Stop when either certificate
is complete. Carry unfinished FIFO credit to the next test.
Discard unfinished local credit. The reference scales any
positive rational prices to integral units.

Let $X$ sum the virtual elapsed time across all tests of
the strip. Each completed operation is paid in full, so
the charged cost is at most $2X$. Fix any competitor prefix
$s$. For tests with $b_j\le s$ the virtual time intervals
spent before either certificate wins lie inside $[0,cs]$
on the single continuous FIFO clock. Already-decided tests
take no time. The intervals are disjoint because neither
the FIFO prefix nor its partial credit ever resets inside
the strip. Each other test advances by at most $pH_j$.
Consequently

$$
 X\le \operatorname{OPT}_{\rm strip},\qquad
 c\,\#\mathrm{stamps}+p\,\#\mathrm{probes}
 \le 2\operatorname{OPT}_{\rm strip}.
$$

At unit prices the cost is exactly $2X$ minus the number
of FIFO wins that stop before the same-time local probe.
Since the competitor may always consume the full FIFO, the
unit-price inner cost is also at most $2U$ over all strips.

This is a bounded-width covering argument. In particular
the choice between two increasing prefixes is closely
related to the greedy rule of [Koufogiannakis and Young,
Algorithm 2](https://www.cs.ucr.edu/~neal/publication/Koufogiannakis13Greedy.pdf)
and to the [posting oracle](crj-posting-oracle.md).
The generic factor two has established precedents. The
specific design here exploits a single strip's activation
order to avoid storing pair keys and to make the shared
prefix reusable. Its comparator fixes the comparison
protocol, including release order. It excludes membership
work outside these tests, event purchases, tree operations,
mask refreshes, memory traffic and wall time. It gives no
factor two for an unrestricted RAM algorithm that inspects
arbitrary postings or reorganizes the certificates.

## Sharp examples and a failed rule

The [fixtures](../bench/vldb/crj/rectangle_proof/lane_shapes.py)
have $n\ge3$ empty old sources, one final source $s$, and
$n$ targets $t_0,\ldots,t_{n-1}$. The endpoints are all
distinct. The initial opening spends $2n$ events. All old
sources immediately exhaust and close. In the remaining
strip the first pair pays a round to meet at a middle
vertex. Neither direct arrival nor a selected slot is
available on any subsequent initial test. Each middle
vertex has at most one forward occurrence.

**Equality for the race.** Use $s\to h\to t_j$ for all
$j$. After settling $t_0$, the first useful release is
the list $0,1,\ldots,n-1$. At $j>0$ the race stamps
$j-1$, then a single successful raw probe stops it.
It pays $2(n-1)$ against the optimum $n-1$. This is a
sharp example for this rule on an actual BFS chronology.
The separate traversal costs $2n+2$. Its offline event
optimum is $2n+1$. Leaving any old source unexhausted
requires all reverse roles to exhaust at depth five.
Otherwise the $n$ positives need at least $n+1$ events
because every target needs a reverse event or its own
forward occurrence beyond the first, and omitting
$s$'s first event requires all reverse tapes to reach
$s$ directly.

**Failure if partial credit resets.** Replace the middle
by distinct $y_j\to t_j$, and add $s\to y_0$ followed
by $2n$ private dummy neighbors. The only eventual hit
is $t_0$. Every later local scan initially needs a single
miss against a singleton reverse set. There is just one
FIFO entry, stale rank zero. At $(c,p)=(2,1)$ the race
buys one probe then one stamp and pays three against
two. Discarding the unfinished FIFO credit pays $n-1$
probes and never processes the entry. Its ratio is
unbounded. The traversal pays $6n-2$, including two
extra paired rounds per later target. Exhausting every
reverse tape costs $5+3(n-1)=3n+2$. A shorter solution
cannot exhaust $s$, whose root alone has $2n+1$ edges
before any child is processed and whose complete tape
has $4n+5$ events. It must therefore exhaust every
negative column at cost $3(n-1)$. Avoiding an old
source's exhaustion forces the remaining reverse tape
to exhaust as well. Exhausting all old sources adds
$n$ and at least two further events are needed for
the positive, no cheaper for $n\ge3$.

### Limits of randomization under sequential observation

The following lower bound is for opaque sequential
certificates. It requires a witnessed hit or the end
of a scan, with the only feedback being success or
failure of each paid next probe. Both lists have known
length $L>2h$. Give one test a first hit at depth
$i\in\{1,\ldots,h\}$ on one of the two sides, with
the opposite first hit at $L$. For a fixed random seed,
follow the common sequence of failures to depth $2h$.
Each alternative's cost is at least the first time the
schedule reaches its side's $i$th position, or $2h+1$
if it has not. Those reached use distinct times. Summed
over the $2h$ alternatives this is at least $h(2h+1)$,
whereas the sum of the offline optima is $h(h+1)$.

Taking expectations gives an oblivious-input worst
ratio at least $(2h+1)/(h+1)$. It tends to two.
A uniform order-preserving shuffle of the first $h$
probes of each list attains the finite ratio on these
alternatives. The $h+1$ gaps around either list share
$h$ probes of the other symmetrically, giving expected
position $i(2h+1)/(h+1)$. The requirement to witness
the answer is essential. No graph realization of all
these coupled opaque transcripts is claimed.

## Reproduced evidence

All controls preserve the ordered BFS event digest, the exact
weighted count and the number of initial calls relative to
the unlimited explicit-pair reference. The
[retained panel](../bench/results/crj-rectangle-proof/lane-panel.jsonl)
keeps four tariffs and all regressions. The following sums
cover the same 51 products, each using two selected slots
and a quarter guard. The final two columns count products
with a strictly larger inner price than each forced route.

| Suffix | $(c,p)$ | All raw | Full FIFO | Offline | Race | Lost to raw | Lost to FIFO |
|---|---:|---:|---:|---:|---:|---:|---:|
| Off | 1,1 | 43,785 | 10,760 | 10,757 | 13,337 | 0 | 8 |
| Off | 1,3 | 131,355 | 10,760 | 10,757 | 12,365 | 0 | 6 |
| Off | 2,1 | 43,785 | 21,520 | 15,666 | 29,068 | 3 | 21 |
| Off | 7,5 | 218,925 | 75,320 | 63,947 | 122,577 | 3 | 21 |
| Mixed | 1,1 | 37,825 | 10,760 | 4,916 | 7,609 | 0 | 8 |
| Mixed | 1,3 | 113,475 | 10,760 | 5,139 | 7,068 | 0 | 7 |
| Mixed | 2,1 | 37,825 | 21,520 | 9,706 | 17,092 | 0 | 18 |
| Mixed | 7,5 | 189,125 | 75,320 | 34,168 | 62,778 | 0 | 18 |

Every arm spends 85,436 traversal events and activates
53,133 incidences. At unit prices the mixed arm spends
4,916 stamps and 2,693 local probes across 5,123 strips
with tests. Stamps hit 2,336 distinct strip partners.
The restricted optimum selects a strictly interior FIFO
prefix on three strips. Its advantage over the better
forced price *chosen separately per strip* sums to just
three units. Most of its savings over choosing one route
globally come from adapting across strips.

There are 16,067 calls with mixed suffixes versus 22,027
without. Outside the priced competition the mixed arm
records 79,778 ordinary membership probes, including
19,786 on initial diagonal checks, 42,601 mask membership
tests, 52,826 suffix memberships and 145,577 tree reads.
These large costs remain. The preceding explicit reference
used 68,628 ordinary membership probes with mixed suffixes
because it could look up diagonal positives. It emitted
35,086 labeled pairs and its per-product peak key counts
sum to 15,727. The linear-space version uses 8,571 stamp
words summed over the same products. These numbers exclude
other structures and do not equate a pair key with a word.

The [wide controls](../bench/results/crj-rectangle-proof/lane-wide.jsonl)
use $n=32{,}768$ on the [completed square and delayed block](crj-future-witnesses.md).
The zero price concerns only the strip comparison after
filters. The graph work and diagonal tests remain nonzero.

| Shape | Cells | Traversal | Calls | Raw | FIFO | Offline | Race |
|---|---:|---:|---:|---:|---:|---:|---:|
| Square | 1,073,807,361 | 327,682 | 98,305 | 65,536 | 0 | 0 | 0 |
| Late | 2,416,017,409 | 557,058 | 212,993 | 229,376 | 65,538 | 65,538 | 65,540 |

The [test receipt](../bench/results/crj-rectangle-proof/lane-checks.json)
covers 32,768 small-graph executions over all 512 directed
three-term graphs and 12,288 seeded random executions.
The [checker](../bench/vldb/crj/rectangle_proof/lane_checks.py)
compares chronology to a separate event replay, closure
counts, exact traversal cuts, incidence prices and the
explicit pair join under four tariffs and both orientations.
Its independent depth DP checks 91,692 strips. A separate
16,384 abstract price cases include 6,266 with a strictly
interior optimal cutoff in the chosen tie order. Prefix
budgets give 552 explicit refusals in 556 runs. Four invalid
tariffs are rejected. Endpoint controls reach $n=4096$.
All two-list allocation histories through $h=8$ are checked
for the finite randomized bound.

```bash
set -euo pipefail
out=bench/results/crj-rectangle-proof
nice -n19 python3 -B -m bench.vldb.crj.rectangle_proof.lane_checks | cmp - "$out/lane-checks.json"
nice -n19 python3 -B -m bench.vldb.crj.rectangle_proof.lane_panel | cmp - "$out/lane-panel.jsonl"
nice -n19 python3 -B -m bench.vldb.crj.rectangle_proof.lane_panel --wide | cmp - "$out/lane-wide.jsonl"
```
