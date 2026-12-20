# Deferred events in competitive reachability joins

An eager paired search may read a list entry after the other side has
already settled the current demand. Can that entry remain unread without
losing the work guarantee on future demands? We analyze the resulting
scheduling problem and distinguish three offline comparisons.

* A single unpaid event per root and role preserves the eager logical
  prefixes exactly. The physical work is twice the number of eager rounds
  minus the number of remaining debts.
* A maximum matching tells us exactly how many debts can survive with
  hindsight and mandatory catch-up. Choosing the opening direction by
  **one fair bit for the whole sequence** achieves at most $3/2$ of this
  constrained optimum in expectation. Fresh independent bits can approach
  a factor of two.
* If hindsight can lag by $h\ge1$ events per role, the same bit gives the
  tight bound $2-1/(2h)$ under the eager ceilings and observation model below.
* Sorted lists can certify that a missing interval contains no decision.
  This permits larger debts and can almost halve even the best one-event
  cost. The guarantee against the unrestricted prefix oracle remains two.

These are traversal-event results. The [independent Python models](../bench/vldb/crj/deferral/)
use synthetic integer IDs and no store, query engine, network or timers.
Degree lookups, memory traffic and elapsed time require separate measurements.

```mermaid
flowchart LR
  subgraph Before
    A[Next demand] --> B{Already decided?}
    B -->|no| C[Read both events]
    C --> B
    B -->|yes| D[Return verdict]
  end
  subgraph After
    E[Next demand] --> F{Physical proof?}
    F -->|yes| G[Return verdict]
    F -->|no| H{Unpaid incident event?}
    H -->|yes| I[Pay one old event]
    I --> F
    H -->|no| J[Charge a round and read first event]
    J --> K{Physical proof?}
    K -->|yes| L[Record second event as owed]
    L --> G
    K -->|no| M[Read second event]
    M --> F
  end
```

## Fixed experiment and comparator

Use the [CRJ certificate model](crj-theory.md#what-a-certificate-buys).
Fix the snapshot, predicate, orientation, deterministic resumable streams,
certificate family and ordered sequence of requests. A source and a target
are different roles, even at the same term ID. A unit event is a returned
neighbor or one list end, including an empty posting. Retain all progress
and share it with every later request using that root in that role.
All surfaces must resolve the same demands in the same order for the
coupling and coin comparison. A producer that changes order or skips keys
in response to work counters needs a separate argument.

For key $(s,t)$, $C_{st}(i,j)$ means that observed prefixes of lengths
$i,j$ establish its Boolean answer, including a certified negative.
It is upward closed and either complete stream suffices. Direct and
meeting policies have different $C$. A star identity with the requisite
domain check or an absent predicate can be free. A seed by itself never
proves a nonempty path. A repeated binding keeps its payload and
multiplicity even though its decision can be reused.

At deadline $k$, immediately after servicing request $k$, let $z_v^k$ be
the eager length at role-root $v$. Eager starts at zero and repeatedly
increments both coordinates of the current unresolved key until decided.
Write $R$ for its total rounds and $z_v$ for the final lengths. The
unrestricted comparator $P$ buys any nonnegative integer prefixes of these
same streams certifying every request, minimizing their sum. The standard
covering argument gives $R\le P$. For any fixed feasible vector, at least
one endpoint of an unresolved key is below its purchased length, so one
round decreases the sum of positive deficits by at least one.
The argument applies to every request prefix using its own optimum.

## Theorem 1. Exact coupling with one unpaid event

Maintain physical lengths $p_v$, logical lengths $q_v$, and the bit
$q_v-p_v$ at each opened role-root. Use only physical evidence to return
verdicts. Check all old discoveries, including intersections in meeting
mode. If unresolved, pay owed incident events one at a time, testing after
each and returning immediately on a proof. If still unresolved, start a
round by incrementing both logical lengths. Pay either side first. If it
suffices, leave the other event owed. Otherwise pay the other event too
and repeat. The first side and the repayment priority may be adaptive.

**Claim.** At each deadline $q_v=z_v^k$ and $p_v\in\{q_v-1,q_v\}$ with
$p_v\ge0$. If $D$ debts remain, total physical work satisfies

$$
P \le W = \sum_v p_v = 2R-D \le 2P-D.
$$

**Proof.** Induct from zero. If a physical proof already exists or appears
during repayment, monotonicity puts it within the logical prefixes, so
eager would have opened no round on this key. Otherwise both incident
coordinates are caught up and the key is unresolved in both schedules.
They open the same round. A proof after the first event implies a proof
after both. If the first fails, both schedules test the same pair of
advanced prefixes. This proves equality of logical progress and bounds
lag by one. Every verdict has physical evidence and remains certified by
the final vector, yielding the lower bound. Summing lengths and applying
the covering argument proves the rest. At $P=0$ all work is zero.

This compares coordinates at the same demand deadline. It gives no
wall-clock ordering. It assumes no eviction, reset, speculative read
published as evidence or stale concurrent pivot. Failed attempts followed
by fallback must be charged separately.

**Structural ceiling.** In the undirected bipartite graph of requests
that opened at least one round, use $V$ for incident role-roots and $c$
for its component count. Direct an edge from each still-owed role-root
to the opener of the round creating its debt. If the opener also owes an
event, its debt was created strictly later, since it was caught up when
it opened that round. There is no directed cycle. Outdegree at most one
then precludes an undirected cycle too. The debt edges form a forest, so
$D\le\min(R,|V|-c)$. The bound holds at every demand prefix. A directed
out-star queried in sorted target order attains it with forward first.
Each new target costs one direct event and keeps its reverse event unpaid.

**Why catch up?** With empty source postings and one empty common reverse
posting, always trying a new forward source while ignoring the debt spends
$n$ against $P=1$. The prescribed rule spends at most two. In an opaque
model that reveals only certificate tests at bought prefixes, an unresolved
fresh key at a physical cell and an unpaid incident event permit two
monotone completions. One certifies at the logical cell, the other only
later. Both can agree at every observed cell and have sufficiently long
streams. Starting a fresh round would break eager coupling on the former.
This reasoning needs opacity. The sorted-list rule below exploits more
information.

## Theorem 2. Exact terminal omissions by bipartite matching

Let $T$ minimize work with the same eager rounds, arbitrary hindsight
openings, mandatory catch-up before new incident rounds and immediate
stopping on physical proof. Every event except the last of each used
role-root must be bought by its next touching round. Define

$$
b_v=\max(z_v-1,0),\qquad B=\sum_v b_v.
$$

Only the event at rank $z_v>0$ is optional. At each deadline $k$ on
$(s,t)$, first try the base lengths $i=\min(z_s^k,b_s)$ and
$j=\min(z_t^k,b_t)$. If they suffice, impose nothing. Otherwise evaluate
$A=C_{st}(z_s^k,j)$ and $B'=C_{st}(i,z_t^k)$. Both full deadline
lengths always suffice. This gives the complete truth table below.

| $A$ | $B'$ | Obligation |
|---|---|---|
| false | false | Buy both terminal events |
| true | false | Buy the forward terminal |
| false | true | Buy the reverse terminal |
| true | true | Buy at least one, adding an edge between the two roles |

Unavailable terminal events cannot be forced. A terminal outside this
deadline changes no coordinate and cannot satisfy the failed base test.
Keep all forced vertices $H$, drop their incident edges and retain every
remaining terminal vertex, **including isolates**, in $U_F,U_R$. Let
$U=U_F\cup U_R$ and $\nu$ be the residual maximum matching size. Then

$$
T=B+|H|+\nu=2R-|U|+\nu.
$$

Every omission plan must pass these historical tests. On the residual
bipartite graph the minimum additional purchase is a vertex cover of size
$\nu$ by [Kőnig's theorem](https://math.mit.edu/~goemans/18433S07/matching-notes.pdf#page=2).
The reference program finds both witnesses by alternating paths. It checks
that their sizes agree and every edge is covered.

**Realizability under fixed forward-first repayment.** Take a minimum
cover and mark all nonterminal events, forced terminals and selected
cover vertices for purchase. Open reverse first whenever that round's
reverse event is marked. Otherwise open forward first. For a demand with
several rounds, only its last round can stop early, so a single opening
bit for the demand suffices. Every reverse debt is thereby an intended
omission. A forward omission can be created only when reverse opens
first. If the other event is marked for omission, the deadline test
guarantees the opener alone suffices. Two intended omissions in the same
round would leave the just-failed starting cell unchanged.

At a later demand involving an intended omitted terminal, eager cannot
open another touching round. Already the current deadline must pass with
all intended omissions removed. A marked forward debt may be paid first.
If the forward debt is an intended omission too, the physical test must
already pass since any reverse debt is also an intended omission. In
either case no intended omission is repaid. All other pivots catch up as
needed, by Theorem 1. This realizes a cost at most the cover expression,
which was also necessary. The same construction with roles swapped works
for reverse-first repayment.

**Deadline trap.** Use edges $(0,4),(1,4)$ and demands to target 4 from
sources 1, 2, 3 in that order. At the first deadline only predecessor 0
is available in reverse, so the forward event for source 1 is required.
The second reverse event later reaches 1. Checking only final lengths
would save a fictitious event and report four instead of five.

The forest bound gives $T\ge\max(R,2R-|V|+c)$. A realized one-event
schedule loses at most $\min(R,|V|-c)-D$ events against $T$.

## Theorem 3. A single shared opening bit

Let $W_F,W_R$ be the respective costs of always opening forward and
always opening reverse, both under the one-event rule. For every fixed
instance,

$$
W_F=2R-|U_R|,\qquad W_R=2R-|U_F|,\qquad
W_F+W_R=2R+T-\nu.
$$

**Proof.** With forward first, all forward events are paid and every
nonterminal reverse event is eventually paid. A reverse terminal paid
in its own round was needed after the forward step. The round must be
the last on that key because the reverse event is terminal. If the
terminal is paid later, it is needed with the full forward prefix at
that later deadline, which cannot open another touching round. Either
case forces the reverse terminal in Theorem 2. Conversely, every forced
terminal must be paid. Thus exactly $U_R$ remains unpaid. Interchange the
roles and add the two identities.

Choose the static direction by a fair bit independent of the instance
and keep it for **all** requests. The expected regret is exactly half
the number of unmatched vertices in the residual graph.

$$
\mathbb E[W]-T=\frac{|U|-2\nu}{2},\qquad
\mathbb E[W]=R+\frac{T-\nu}{2}\le\frac32 T.
$$

Here $R\le P\le T$. The identity holds at each fixed deadline after
recomputing the oracle on that request prefix. Independent bits per
known disconnected component also work by additivity. A fixed seed
gives reproducibility. The expectation requires uniform independent
selection across possible seeds or exact averaging of the two static
controls. Observing one run does not bound that run by $3T/2$.

**Tight even for one known request.** Suppose opening advice includes
the root IDs and their two degrees, with no unseen adjacency values.
For $(1,2)$ compare graphs with edges $(1,2),(1,3),(0,2)$ and
$(1,2),(1,0),(3,2)$. Both root degrees are two. Only forward suffices in
one event in the first graph, and only reverse in the second. Both have
$P=T=1$. Every deterministic opener pays two on one graph. Every random
opener has expected cost at least $3/2$ on one of them. This lower bound
assumes the first event must be chosen with just the stated information.

**Fresh bits can lose almost a factor of two.** Fix forward-first debt
repayment. Give all demand roots empty postings under a present predicate.
First issue $n$ diagonal requests $(s_i,t_i)$, then all off-diagonal
requests, then $(u_i,t_i)$ with a fresh source $u_i$ for each target.
Only the diagonal opens rounds. $P=T=n$ by buying the reverse ends.
If any diagonal left a reverse debt, each still-owed forward endpoint
meets that same reverse debt on a cross request. The forward end is paid
first and proves the key, leaving the reverse debt untouched. The fresh
sources then force all remaining reverse ends. Thus the cost is $2n$
unless every opening was reverse. With independent fair choices,

$$
\mathbb E[W]/T=2-2^{-n}.
$$

Even a single wrong opening prediction can cost $n$ extra events.
A [second example](../bench/results/crj-deferral-theory/graphs.json)
uses three real edges and four demands. Fresh bits average $76/16$ with
$T=3$, both with and without meetings. This analysis fixes the repayment
priority. Different tie-breaking rules need separate analysis.

## Theorem 4. Exact offline comparison under arbitrary lag

Let $L_h$ be the hindsight optimum that can lag by at most $h$ events
per role while respecting eager ceilings at every deadline. It may use
the entire eager schedule as advice. Write $L=L_\infty$. The feasible
final lengths $x_v$ are characterized by

$$
\max(0,z_v-h)\le x_v\le z_v,\qquad
C_{st}(\min(x_s,z_s^k),\min(x_t,z_t^k))\quad
\text{for each request }k\text{ on }(s,t).
$$

Necessity follows from the final lengths and the historical ceilings.
For sufficiency, buy every retained event when it first accrues. The
physical prefix at each deadline is exactly the displayed minimum and
its lag is at most $h$. This is a hindsight construction. An online
implementation must justify every new logical round from available facts.

For each staircase clause $x_s\ge a$ or $x_t\ge b$, replace a literal
whose threshold exceeds its deadline ceiling by false. At least one
literal survives, since eager certifies the demand. Use the existing
[compressed prefix cut](crj-theory.md#offline-cut-with-compressed-lengths).
A single surviving literal becomes a forced purchase. In the forward
chain force the threshold to the sink, and in the reverse chain force it
to the source. Force positive lag floors the same way. No useful cut
can exceed the final ceiling since every retained threshold fits it.

For one-event work $W$, the resulting chain is

$$
R\le P\le L\le L_1=T\le W\le L_0=2R\le2P.
$$

The equality $L_1=T$ uses the realization proof in Theorem 2. Theorem 3
improves the comparison with $T$ only. Two graph families show why.

```mermaid
flowchart LR
  A[All certificate staircases] --> B[Unrestricted prefix cut]
  B --> P[Oracle P]
  A --> C[Clip at each eager deadline]
  C --> D[Add floors for lag h]
  D --> E[Constrained prefix cut]
  E --> L[Oracle Lh]
  C --> F[Remove all final events]
  F --> G[Force required purchases]
  G --> H[Match residual choices]
  H --> T[Oracle T]
  L -. equal when h is one .-> T
```

* **Deadline loss.** Place a common hub at rank $n$ in the source's
  outgoing posting and the target's incoming posting. Put a direct edge
  at rank $n+1$ on both sides. Use disjoint private distractions in the
  first $n-1$ positions. The first meeting is $(n,n)$. Eager and every
  plan under its ceilings cost $2n$, while $P=n+1$. Even the global
  coin approaches a factor of two against $P$.
* **Lag loss.** Give $n$ isolated low-ID sources one common target with
  $n$ distinct high-ID predecessors. The only decisions within the
  eager ceilings are the forward empty ends. $R=P=L=n$, $T=2n-1$
  and $L_h=n+\max(0,n-h)$. Catch-up forces the first $n-1$ reverse
  events. This gap is a property of the scheduling restriction.

## Theorem 5. A tight bound for every finite lag allowance

For integer $h\ge1$ the single shared bit satisfies

$$
\mathbb E[W]\le\left(2-\frac{1}{2h}\right)L_h.
$$

**Proof.** Every role at which an $L_h$ solution omits any suffix belongs
to $U$. Indeed, restoring all other events and all but its last event
can only help at every deadline, so that terminal is individually
omittable. At most $h$ events are saved at each such role. Consequently
$2R-L_h\le h|U|$. By Theorem 3,

$$
\mathbb E[W]=2R-\frac{|U|}{2}
\le 2R-\frac{2R-L_h}{2h}
\le \left(2-\frac{1}{2h}\right)L_h,
$$

where $R\le L_h$ gives the final step.

**Matching lower bound under eager ceilings.** Require an online policy
to keep each paid prefix within its eager ceiling on every input. Give
it one known request, the two root IDs, their degrees and each sorted
neighbor only upon paying for that event. No other graph information
is available. In two graphs the direct edge has respective forward and
reverse ranks $(h,h+1)$ and $(h+1,h)$. Both postings have degree $h+1$
and share the same first $h-1$ observations across instances. Make all
distractors private to their side and use enough unused high IDs to fill
either list. No earlier meeting or exhaustion is possible. $R=L_h=h$.

Before buying rank $h$ on one side, any such policy must have bought at
least $h-1$ on the other. Otherwise, after $r<h-1$ events on that other
side the very next neighbor could be the endpoint. Move the remaining
neighbors above it, preserving both degrees, the direct edge and all
observed data. On that indistinguishable input eager stops at $r+1<h$
and the proposed purchase exceeds its ceiling. Thus both prefixes of
length $h-1$ must be bought before choosing which rank-$h$ event to read
first. Their observations are identical across the two graphs. One
choice costs $2h-1$ and the other costs at least $2h$ on each graph,
with the better side reversed. At least one graph has expected cost at
least $2h-1/2$ against any randomized policy. The graph check constructs
both instances and all the earlier stopping alternatives for
$h\in\{1,2,4,8,16\}$.

The ceiling and information restrictions matter. An unrestricted
algorithm could read the first $h+1$ forward neighbors on these two
instances, or exploit extra index information if provided.

## Theorem 6. Larger debts with a sorted posting

Always open forward, so the forward side stays caught up. At each target
retain physical reverse length $y$ and logical reverse length $Y$. When
a physical key is unresolved, a sound **exclusion test** may prove that
it would still be unresolved at $(x,Y)$, where $x$ is the current paid
forward length. Use the following loop.

```text
while there is no physical proof at (x, y)
    if y < Y and the exclusion test fails
        read one reverse event and increment y
    else
        increment Y and read one forward event, incrementing x
return the physical verdict
```

For the first reverse posting, let $d$ be its exact degree. If
$0<y<Y\le d$, every missing event is a neighbor larger than the last
paid ID $a$. Require that the source ID is at most $a$ and, in meeting
mode, every positive-length forward discovery is at most $a$. None of
the missing events can be a direct hit, a meeting or an end. This
proves exclusion. The maximum forward discovery suffices for the test.
Strictly increasing order and a valid degree or lower bound on posting
length are essential. An estimate that can overstate length is unsafe.

**Coupling.** Every virtual increment occurs at a proven unresolved
logical cell. Every return needs a physical certificate, which also
certifies the logical cell. Induction gives the same eager progress at
every deadline. Physical work again equals $2R$ minus total unpaid
events and is at most $2P$. Multiple unpaid events per role invalidate
the earlier forest bound on their *number*.

**Dominance.** At each deadline this policy pays no more on any root
than static forward with one bit. Both pay the eager forward prefix.
Induct on reverse lengths. If the one-bit policy ends at $Y$, the claim
is immediate. Otherwise it ends at $Y-1$, which suffices with the final
forward length. If the demand opened no round, forward progress was
constant and the larger-lag policy started at most at $Y-1$. If it
opened rounds, its reverse ceiling before the last one was at most
$Y-1$. After the final forward event it will stop no later than reaching
$Y-1$. This proves the induction. Swapping roles gives the reverse
version, so a global bit between the two variants retains the $3T/2$
expected upper bound. The exact unmatched-vertex identity pertains to
the one-event variants.

On the lag-loss family the second request pays just the first high-ID
predecessor. Its ID excludes every later source, and the remaining
reverse events can stay unpaid. The result is $n+1$ paid events and
$n-1$ outstanding. The extra degree lookup and any counter or maximum-ID
maintenance are outside the event objective. This rule trades the one-bit
state for a bounded integer per role and possibly more metadata.

**Failure tests.** Ignoring the forward discoveries in meeting mode
would miss an intersection on edges $(0,2),(1,3),(2,3)$ for key $(0,3)$
at forward length one and reverse length two. Extending the interval
past a degree-one self-loop can miss an exhausting list end. Both
cases have dedicated regression tests.

## What the verification exercised

Run from the repository root with Python 3.10 or newer. No third-party
packages or cloud resources are needed.

```sh
python3 -B -m unittest discover -s bench/vldb/crj/deferral -t .
python3 -B -m bench.vldb.crj.deferral.exhaustive > /tmp/crj-deferred-tables.json
python3 -B -m bench.vldb.crj.deferral.graphs > /tmp/crj-deferred-graphs.json
cmp bench/results/crj-deferral-theory/tables.json /tmp/crj-deferred-tables.json
cmp bench/results/crj-deferral-theory/graphs.json /tmp/crj-deferred-graphs.json
```

**Finite tables.** Each monotone test on lengths 0 through 3 with either
full axis sufficient is a nonincreasing row of four minimum reverse
lengths ending at zero. There are 20 possibilities per key. The ten-test
subset contains the free test and the nine single threshold disjunctions.
For four labeled keys, the checker runs all $20^4$ tuples. Renaming
sources and targets puts the first request at $(0,0)$ without changing
directions. Six remaining orders then represent all 24 permutations
with orbit size four. No transpose symmetry is assumed.

The [table checker](../bench/vldb/crj/deferral/exhaustive.py) replays
the original arbitrary eager pivot census. Separately it branches on
both openings and both repayment orders at every demand and deduplicates
equal physical states. Only the final fresh round of a demand can be
sensitive to opening order. It also enumerates all 16 per-demand bit
strings by multiplicity under forward-first repayment. Literal table
tests on all 256 final vectors, packed as bit sets, independently check
the unrestricted cut, the deadline-clipped cut and the one-event cut.
The matching oracle must agree with the last, with an advised replay
and with the cheapest reachable strategy under each repayment priority.

| [Verified totals](../bench/results/crj-deferral-theory/tables.json) | Threshold subset | All monotone |
|---|---:|---:|
| Distinct table tuples | 10,000 | 160,000 |
| Eager pivot states across tuples | 178,058 | 3,530,026 |
| Ordered classes | 60,000 | 960,000 |
| Unique paid states summed over deadlines and classes | 682,338 | 10,006,926 |
| Classes with $P<L$ | 16,380 | 446,956 |
| Classes with $L<T$ | 37,784 | 385,842 |
| Classes with $P<L<T<\max W<2R$ | 1,722 | 46,770 |
| Shared bit exactly at $3T/2$ for positive $T$ | 2,380 | 4,516 |
| Fresh bits above $3T/2$ | 118 | 214 |

All checked identities held. The two columns overlap. These frequencies
describe a finite space of tables. Arbitrary tables need not arise from
an actual graph. The work sums in the JSON use one representative per
ordered class. The field `fresh_sum_16` sums all 16 bit strings per
class and `worst_online` takes the largest reachable physical work.

**Graph replay.** The [sorted-list checker](../bench/vldb/crj/deferral/sorted_lists.py)
constructs complete positive-length BFS tapes and obtains Boolean answers
separately by transitive closure. It checks the physical proof, logical
deadline progress and domination at every request. Whenever it takes an
exclusion, an independent assertion checks the hidden logical cell.
All 512 directed graphs on three vertices, including loops, are tested.
For each graph there are 216 ordered two-by-two request lists and 18
ordered three-source stars. Repeating the first key exercises reuse.

| [Graph results](../bench/results/crj-deferral-theory/graphs.json) | Direct | Meeting |
|---|---:|---:|
| Schedules | 119,808 | 119,808 |
| Deadlines | 589,824 | 589,824 |
| Eager events | 992,052 | 694,164 |
| One-bit forward events | 868,820 | 595,211 |
| Forward with sorted exclusion | 865,369 | 593,939 |
| Strict reductions from one bit | 3,414 | 1,272 |
| Exclusions checked | 10,832 | 2,106 |

The larger $n=16$ empty-source case drops from 31 to 17 events against
$P=16$. On the early-meeting case both variants cost 32 against $P=17$.
The fresh-bit family enumerates all effective bit strings up to $n=10$.
These examples preserve the negative outcomes and make no claims about
cache behavior, memory limits, throughput or the frequency of useful
exclusions on a production workload.

## Relation to prior work and scope of the claim

* [Koufogiannakis and Young](https://www.cs.ucr.edu/~neal/publication/Koufogiannakis13Greedy.pdf)
  give general greedy covering with upward constraints and submodular
  cost. The paired factor of two is an existing two-coordinate bound.
  Threshold disjunctions also occur in [directed power vertex cover](https://dmtcs.episciences.org/articles/4256/download).
  The cut uses established [maximum closure machinery](https://hochbaum.ieor.berkeley.edu/html/pub/MS-50-anniversary-selection.pdf#page=6).
* [Chen et al., NBS](https://webdocs.cs.ualberta.ca/~holte/Publications/Jingwei-IJCAI2017.pdf#page=4)
  use vertex covers of must-expand pairs in bidirectional search.
  [Shperberg et al., DVCBS](https://cdn.aaai.org/ojs/4078/4078-13-7135-1-10-20190704.pdf#page=5)
  dynamically choose expansions via covers of a frontier graph.
  [Dong et al., Orionet, §4](https://www.cs.ucr.edu/~xdong038/files/papers/2025/ppsp.pdf#page=8)
  share batch searches and select roots by a query-graph cover.
  The matching here prices the final events of already scheduled streams
  subject to every historical request deadline.
* [Demaine, López-Ortiz and Munro](https://erikdemaine.org/papers/SODA2000/)
  analyze adaptive sorted-set operations through comparison certificates.
  [Leapfrog Triejoin](https://openproceedings.org/2014/conf/icdt/Veldhuizen14.pdf#page=3)
  uses sorted iterator advancement. The device here uses ordering to
  *disprove a decision at a logical prefix*, preserving a particular
  paired schedule while leaving actual entries unread.
* In an edge-arrival stream, the special case $C(i,j)=[i\ge1\lor j\ge1]$
  is online bipartite vertex cover if future demands are unknown and
  the only purchases are stream events. [Tang and Zhang, Theorem 1,
  2026 preprint](https://arxiv.org/pdf/2608.04994) show a factor-two
  lower bound even with randomization against oblivious edge arrivals.
  The $3/2$ result uses a more constrained comparator. An optimizer given
  all future keys is outside that online lower bound.

The contribution explored here is the combination of exact deadline
coupling, a realizable terminal-event oracle, the shared-bit regret
identity and a certificate for larger debts. The literature comparison
does not establish priority. Evidence for practical adoption still needs
matched query plans, separate degree costs, memory accounting, independent
answers and timed experiments with failures retained.
