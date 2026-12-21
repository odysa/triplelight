# Can random admission reduce singleton checks?

[Deterministic admission](crj-witness-overlap.md#one-restart-and-a-sharp-deterministic-charge)
bounds work after the first overflow of the rank directory. Here
we price the same fallback against an oblivious stream. With $W$
permanent witness bits and $N$ positions, the optimal worst expected
number of fallback jumps per owner fact is asymptotic to $N/(4W)$
as $W\to\infty$ and $N/W\to\infty$ in the abstract model below.
A finite-width bound includes the loss from committing before the
future supports are known. In the six original positive test shapes
at $W=31$, the policy with the better asymptotic guarantee loses to
uniform position sampling in **all six** exact expected prices.

## What is measured

Use the [ordered grouped sweep](crj-witness-overlap.md). After a
single restart, each of the $N$ positions can be assigned to at
most one owner. The owner is a reached term. Support $x$ counts
the positions already assigned to it, including subsequent
retirements. Preserve the ordering of promotions, assignment
batches and later visits. We ask which owners to encode into $W$
fixed bit positions with no replacement. An owner without a bit
uses the sentinel and can still be tested exactly.

A fact is a row $s$ reaching a particular owner $v$. A **jump**
is a singleton fallback at a position owned by a reached but
unencoded $v$ in that row. The model pays one per such jump.
Graph events, explicit residual visits, group skips, dense skips,
mask probes, allocations and CPU time use other units. Never change
the owner of a position or infer a negative from missing bits.

The abstract game allows arbitrary owner supports and facts. At a
fact of support $x$ an unencoded owner can cost up to $x$ jumps.
The input including every later update is fixed independently of
the random choices. The algorithm sees only the prefix to date
and has no advance knowledge of the horizon. A price $T$ per fact
allows expected total cost $T$ times the number of facts and an
additive constant depending on $N,W$ but independent of stream
length. The upper bounds below need **zero** additive cost.

The game upper bound transfers to the actual sweep as follows.

1. Log the opportunities with no owners encoded after restart.
   Every candidate with a local first-label proof is skipped
   regardless of bit assignment. Of the rest, reached-owner tests
   precede dense, group, direct and paired work. Where a sequence
   of reached owners would have been skipped one by one, encoding
   can suppress any subset earlier in the same order. The next
   position requiring another rule is unchanged. Every skip made
   by a later rule still starts at that position. Induction fixes
   the ordered unskipped calls, events, promotions and future
   assignments. Each coded execution pays exactly the subsequence
   of opportunities still unencoded when encountered.
2. At the first opportunity for $(s,v)$, let $x$ be the support of
   $v$. All subsequent opportunities for that fact refer to at
   most these $x$ positions. The only operation assigning an
   existing owner to another position is a reverse arrival in
   the position currently visited. It cannot create a **later**
   opportunity in the same row. A new owner's initial assignment
   batch finishes before its first opportunity. Every position is
   processed at most once in a row.
3. An owner encoded at that first opportunity stays encoded.
   Hence the expected charge for this fact is at most $x$ times
   the probability of absence then. An exact price may be lower
   because later assignments can still grant the bit. Summing over
   the opportunities' facts suffices. Their number is bounded by
   the count of distinct forward arrivals.

This transfer needs a fixed sweep, contiguous assignment batches
and no policy-dependent memory refusal, order change or eviction.
Real memory pressure can break that comparison. The lower bounds
in the game need not be attainable by a graph.

```mermaid
flowchart LR
    subgraph before["Deterministic bit admission"]
        A[Assigned position] --> B[Support above threshold]
        B --> C[Grant vacant bit]
    end
    subgraph after["Fixed assignments and randomized grants"]
        D[Same position stream] --> E[Independent owner threshold]
        E --> F[Admit first W offers]
        D --> G[Uniform sample of W positions]
        G --> H[Admit sampled owners]
    end
    C --> I[Joint lookup and exact fallback]
    F --> I
    H --> I
```

## Two upper bounds

### Uniform positions

Sample $W$ positions uniformly without replacement, wasting
duplicates of the same owner. One can sample in the order positions
are consumed, padding unused positions at the end. At each step
use the ratio of remaining draws to remaining positions. Every
size-$W$ subset then has equal probability by multiplication.
Retirements without an owner consume any sampling opportunity.
At support $x$ this gives the charge bound

$$
 x\frac{\binom{N-x}{W}}{\binom NW}
 \le x(1-x/N)^W
 \le N\frac{W^W}{(W+1)^{W+1}}.
$$

The continuous maximum is at $x=N/(W+1)$. For $W=1$ this gives
$N/4$, matched by the static lower bound for even $N$ below.

### Independent offers

Choose $\tau>0$. Owner $i$ offers once when its increasing support
first crosses its independent random threshold. Its offer
probability by support $x>0$ is

$$
 p(x)=\max(0,1-\tau/x),\qquad p(0)=0 .
$$

Admit the first $W$ distinct offers, breaking simultaneous offers
in rank order. Until an owner offers, an increase from $u$ to
$x>\tau$ gives conditional probability $1-\max(u,\tau)/x$.
This implements the rule without storing a real threshold. For
rational $\tau$, a single uniform integer draw from a finite range
suffices for each such test.

Random thresholds for monotone variables are standard in
[online randomized rounding](https://www.cs.toronto.edu/~bor/2421s21/papers/buchbinder-naor-text.pdf#page=40).
The related [online contention resolution problem of Dinev and
Weinberg](https://arxiv.org/abs/2309.10078) measures acceptance
probabilities for independently active elements under a cardinality
constraint. The price here weights a **miss** by the support at
its use, permits further support updates to the same owner and
does not reveal final activation probabilities in advance.
The calculations below use independent threshold rounding, a
capacity cutoff and elementary averaging. We claim no new general
rounding or heavy-hitter method.

### A sharp finite price for independent offers

Fix a cutoff where the queried owner has support $x>\tau$.
If it has offered but lacks a bit, at least $W$ **other** owners
have offered. Let $L$ be the probability of this last event based
on their supports at the cutoff. Those offers are independent of
the queried owner. Thus

$$
 x\Pr[\text{unencoded at cutoff}]
 \le x(1-p(x)+p(x)L)
 =\tau+(x-\tau)L .
$$

For $x\le\tau$ the charge is at most $x$. Fix $m$ rival owners
with positive offer probabilities. Use all $N-x$ remaining
positions on these rivals to maximize $L$. For any two active
rivals with supports $u,v$, fixing their sum, the probabilities
of at least one offer and of two offers are respectively

$$
 1-\frac{\tau^2}{uv},\qquad
 1-\frac{\tau(u+v-\tau)}{uv}.
$$

Both increase when the pair becomes more equal. Conditioning on
the other rivals shows this also increases or preserves **every**
upper tail. Balancing repeatedly therefore maximizes $L$. For
integers take $m$ supports summing to $N-x$ that differ by at
most one. It suffices to check

$$
 W\le m\le\left\lfloor\frac{N-x}{\lfloor\tau\rfloor+1}\right\rfloor
$$

and the zero-overflow case. This maximum is attained in the game
for a single fact. Present all rival assignments before the
queried owner, then expose that owner alone at the chosen support.
There are no later offers needed for the certificate. For
$N=128,W=31,\tau=1.3N/(4W)$, the maximum is about **1.36387**
jumps, at $x=6$ with 41 active rivals. Forty have size three and
one has size two.

For a uniform bound over all $N$ allow real support, normalize
$N=1$ and write $a=\tau/N$. At fixed $m$ the price for
$a<x<1-ma$ is

$$
 a+(x-a)B_m(p),\quad
 p=1-\frac{ma}{1-x},\qquad
 B_m(p)=\Pr[\mathrm{Binomial}(m,p)\ge W].
$$

The derivative vanishes exactly when

$$
 \frac{B_m(p)}{B'_m(p)}=(x-a)\frac{ma}{(1-x)^2}.
$$

Here $B'_m(p)=W\binom mW p^{W-1}(1-p)^{m-W}$. The ratio on the
left is a positive sum of terms proportional to
$p(p/(1-p))^{i-W}$ for $i=W,\ldots,m$. It decreases with $x$
and goes to zero at the right boundary. The right side increases
from zero. Bisection locates the unique maximum. For a bracket
$[l,h]$, replacing the first factor by $h-a$ and the tail by
its value at $l$ gives a rigorous upper bound. The
[rational evaluator](../bench/vldb/crj/rectangle_proof/volunteer.py)
uses 22 bisections per candidate $m$.

Express prices in units of $N/(4W)$. For $W=31$ and
$\tau=1.3N/(4W)$ the continuous worst case lies in
$[1.35428128,1.35428142]$, near $x=0.05625$ of the roster
with 49 active rivals. The uniform-position upper bound is
about 1.44822 in the same units. This is a comparison of
continuous envelopes for one fact. It gives neither pointwise
dominance nor a claim that the chosen 1.3 multiplier is best.

### The asymptotic upper bound

For any support $u$, $p(u)\le u/(4\tau)$ follows from
$(u-2\tau)^2\ge0$. Let $\tau=(1+\epsilon)N/(4W)$.
The mean number of other offers is at most $W/(1+\epsilon)$.
Independence and $1+y\le e^y$ bound the expectation of
$(1+\epsilon)^{\#\text{other offers}}$ by
$\exp(\epsilon W/(1+\epsilon))$. Thus

$$
 L\le\exp\left(-W\left[\log(1+\epsilon)
               -\frac{\epsilon}{1+\epsilon}\right]\right)
 \le\exp\left(-\frac{W\epsilon^2}{2(1+\epsilon)^2}\right).
$$

The last step integrates $z/(1+z)^2$ from zero to $\epsilon$.
With $\epsilon=4\sqrt{\log W/W}$, for sufficiently large $W$
this is at most $W^{-2}$. Every fact costs at most
$\tau+N/W^2=(1+o(1))N/(4W)$ in expectation. The asymptotic
statement varies bit width. The native controls cap $W$ at 31.

## Why a fixed unknown continuation costs more

A static instance can give $2W$ owners equal support
$\lfloor N/(2W)\rfloor$. Cycle through those owners many times.
At most $W$ ever get bits. This forces at least
$\lfloor N/(2W)\rfloor/2$ jumps per fact in the limit. Together
with the asymptotic upper bound it fixes the leading constant
when $N/W$ diverges. Random choices can cut the leading worst-case
constant by a factor of four compared with deterministic permanent
admission in that regime.

There is a stronger finite obstruction. Take integers $m>W,x,y>0$
with $mx+y\le N$. Start with $m$ owners of support $x$. Cycle
through them $K$ times, one fact per owner per cycle. Each fact
costs its full support if unencoded. Let $J$ be the number of
these owners with bits at the end, a random variable. An algorithm
with price $T$ must satisfy

$$
 Kx(m-\mathbb E J)\le Km T+O(1).
$$

Indeed, owners still missing at the end could never have had a bit.
Now extend one owner chosen uniformly, independently of all coins,
by the remaining $y$ positions. Ask for that owner $M$ times.
The common prefix has the same distribution as on the input that
stops earlier. If $J=W$ and the chosen owner lacks a bit, it can
never get one. The expected added cost is at least

$$
 M(x+y)\frac{m-W}{m}\Pr[J=W],\qquad
 \Pr[J=W]\ge \mathbb E J-(W-1).
$$

First send $M$ to infinity at fixed $K$ and divide by $M$. Next
send $K$ to infinity and use the first inequality. Rearranging
gives

$$
 T\ \ge\
 \frac{(m-W)(m-W+1)}
 {m(1/(x+y)+(m-W)/x)}.
$$

Averaging over a hidden owner establishes a bound for some fixed
continuation. No adversary reads the random choices. With
$m=2W,x=5,y=2,N=10W+2$, in units of $N/(4W)$ the right side is

$$
 \frac{70W(W+1)}{(10W+2)(7W+5)}>1\qquad(W\ge2).
$$

At $W=31$ it is $4340/4329$. Multiplying all supports and $N$
by the same integer preserves the ratio. This proves a strict
finite cost of committing before seeing the future. It leaves
a gap to our upper bound.

For comparison, when supports are known in advance,
[systematic sampling](https://statistique.cuso.ch/fileadmin/statistique/YVES.TILLE.SLIDE.pdf#page=59)
can include each owner at marginal probability $p(x)$ with
$\tau=N/(4W)$. Their sum is at most $W$.
Lay their intervals consecutively on $[0,W)$ and draw
one uniform offset modulo one. Select those intervals containing
a translate of the offset by an integer. Each interval has length
at most one and the sample uses at most $W$ distinct owners.
Thus each fixed owner's expected uncovered support is at most
$N/(4W)$. This construction only describes an already assigned
roster.

## Pricing a complete trace exactly

Let $p_i(t)$ be owner $i$'s offer probability after the first $t$
updates, including tie order. At an update of owner $i$, add

$$
 [p_i(t)-p_i(t-1)]
 \Pr\!\left[\sum_{j\ne i}B_j<W\right],
 \qquad B_j\sim\mathrm{Bernoulli}(p_j(t-1))
$$

to its marginal inclusion probability. The events of first offering
at different updates are disjoint. The other owners' first offers
are independent of that time, and the first $W$ offers use exactly
the available bits. A truncated probability polynomial computes
the displayed probability. Sum one minus the current inclusion
probability at each opportunity for an exact expected charge.
Uniform position sampling instead uses the hypergeometric miss
probability directly. Neither calculation assumes independence
between the charges within a row or across rows.

[The implementation](../bench/vldb/crj/rectangle_proof/elections.py)
has two optional variants marked `+`. Between batches, spend
vacant bits only if they cannot displace **any** future successful
offer on the same draws. For position sampling, if $d$ draws
remain and more than $d$ bits are vacant, use the excess for
the largest waiting owners. For a pending independent offer at
support $c$, the fewest additional assignments that could produce
it are

$$
 \max(1,\lfloor\tau\rfloor+1-c).
$$

Apply the [deficit test](crj-witness-overlap.md#exactly-when-a-vacant-bit-is-safe)
using these costs and pad with new owners of zero support. Each
grant preserves enough room even if every possible future offer
arrives. If the unmodified policy ever filled all bits before
a safe grant, there could be no such grant. Coupled on the same
random outcomes the enhanced set contains the original selected
set at every update. It can only remove jumps, though finding those
grants and rebuilding more often can be expensive.

The runtime rule stores each owner's count, offer status and
admitted bit. Sampling needs one draw count. The base offer rule
needs at most one integer draw per owner update, sampling at
most one per consumed position. Including the bit table, storage
is $O(N+W)$ words before the common folded rules, global tree and
retained search structures. A supplied assignment sequence with
a fixed tie order takes $O(N)$ simple operations and draws for the
plain policies plus up to $(W+1)$ builds of an $O(N)$ tree. The
optional deficit prefix can use $O(W)$ work per update as in
deterministic admission. The Python checker instead sorts batches
and waiting sets. The exact audit additionally retains the
opportunities and update log, and can take $O(WN)$ integer
operations per offer update for the truncated polynomial. Its
rational numerators and denominators grow with the instance.
These audit costs are excluded from the abstract price. No claim
about process memory or runtime follows.

## A graph where the last nominee matters

The following directed positive-path product uses $W=31,k=32$
and $n=kb$ with $b\ge2$. Its [generator](../bench/vldb/crj/rectangle_proof/rank_shapes.py)
is `laggard`. Unique sources $s_i$ and targets $t_j$ are ordered
by subscript starting at zero. All weights are one.

* The first source reaches a private $X$ by one edge. Every
  other source has a single edge to $A$. Let $X$ point to all
  hubs $H_0,\ldots,H_{k-1}$ and then $2n$ private sinks.
* Give each hub the same $8n$ dummy predecessors preceding $X,A$.
  Each $H_g$ points to private intermediates $y_j$ with
  $\lfloor j/b\rfloor=g$. Each $y_j$ points to $t_j$.
* $A$ points first to $H_{k-1}$ and then to all $y_j$ outside
  the last group. At such $y_j$, the hub precedes $A$ in reverse.
  There are no other edges.

**Exact meeting price.** Buy $k+2$ forward events at the first
source, three at each other source, four reverse events per early
column and three per last-group column. They meet at hubs or at
$A$, for $7n-b+k-1$ events. A shorter forward prefix would miss
the last hub, forcing a reverse search there past all $8n$ dummy
predecessors to reach the relevant base or a source. This already
exceeds the displayed price. A reverse prefix shorter than its
designated depth misses $A$ on an early column or the hub on a
last column. Then all $n-1$ other forward cursors must reach
that column's own intermediate or target beyond step three. Those
events are distinct per column and cover its entire deficit.

**Execution.** The prelude takes $2n$ events. On the first row,
two extra paired steps per target reach its hub in reverse, while
the forward cursor has reached that hub but no private intermediate.
Thus promotions and assignments occur in order, completing $b$
assignments for each owner before the next one. On the next row
every early reverse cursor takes one further step to $A$. The
forward cursor reaches the last hub by its third event and always
lags the current early intermediate. Hence every early position
is now locally covered on all later rows. The last $b$ positions
in this second row all have the reached last owner. Each later
row buys two paired steps at the first last-group position, then
has $b-1$ remaining reached-owner opportunities. Those reverse
prefixes do not get past the dummy predecessors. So there are

$$
 12n-2b-8\ \text{events},\quad
 3n-b-2\ \text{explicit visits},\quad
 (n-1)(b-1)+1\ \text{opportunities}.
$$

All deterministic controls studied previously leave the last
owner without a bit. The first 31 bits bind earlier groups, or
`reset` never grants any bit. Any optional grant picks an earlier
group of support $b$ before the final one, even on a tie. Neither
local discount applies at restart. Thus these controls incur
quadratically many jumps at fixed $W$ despite linear event work.
This is a separation for the specified policies. A policy can
choose a different tie order, or restart again.

Here every plain offer has identical probability
$p=1-\tau/b$ by the end of the first row. The last owner wins
exactly when it offers and at least one earlier owner does not.
Multiply opportunities by $1-p(1-p^{31})$ for its exact expected
jump count. Uniform sampling wins narrowly at $n=128$, and loses
at $n=256$. Either policy can still miss the useful owner on a
particular draw.

## Results and reproduction

The [exact checks](../bench/results/crj-rectangle-proof/volunteer-envelopes.json)
include 114 finite prices against 21,513 rival partitions, 21,027
direct subsets-of-outcomes cross-checks and 280 two-stage games.
For the latter, enumerate first-stage selected sets and mixtures
of two possible resulting price vectors, granting the hidden
owner in the second stage whenever capacity remains. With two
possible objectives, the minimum of the maximum is on an edge
or vertex of the convex hull. Check the formula against this
enumeration. In the normalized table, the two `offer_interval`
integers are outward-rounded bounds multiplied by $10^8$.

The [graph ledger](../bench/results/crj-rectangle-proof/volunteer-grid.json)
uses $W=31$, $\tau=1.3N/(4W)$ and the original row orientation.
The first six families are [defined here](crj-witness-overlap.md#adversarial-complete-rectangles).
Values below are **jumps**, in addition to the fixed ordinal
checks in column three. Exact expectations use rational arithmetic
and are displayed to two decimals. The last two columns are
sample means with safe additional grants over seeds 0 through
255. They are estimates, not exact prices.

| Family | $n$ | Fixed checks | Opportunities | Offers exact | Positions exact | Offers+ mean | Positions+ mean |
|---|---:|---:|---:|---:|---:|---:|---:|
| Skew | 128 | 4,419 | 11,965 | 332.13 | 0.45 | 1.75 | 0.00 |
| Split | 128 | 4,505 | 11,845 | 4,086.53 | 3,955.08 | 562.08 | 583.73 |
| Striped | 128 | 4,439 | 11,945 | 4,121.20 | 3,987.68 | 588.51 | 584.73 |
| Front | 128 | 4,303 | 7,985 | 3,660.58 | 3,504.67 | 3,637.92 | 2,259.00 |
| Surplus | 128 | 4,303 | 7,985 | 3,660.58 | 3,504.67 | 3,637.92 | 2,259.00 |
| Mixed | 128 | 4,319 | 8,001 | 3,664.15 | 3,509.32 | 3,641.33 | 2,259.21 |
| Last owner | 128 | 378 | 382 | 128.16 | 124.07 | 126.84 | 140.27 |
| Last owner | 256 | 758 | 1,786 | 599.18 | 626.24 | 627.89 | 634.87 |

For skew, plain offers exceed zero in 36 seeds and reach 5,994
jumps in the worst observed seed. For front and surplus, 32
permanently local positions look unassigned to this rule. They
prevent extra grants in every offers trial. Uniform sampling wins
seven of the eight exact comparisons. The practical choice depends
on the support stream. There is no recommendation to ship a
randomized policy by default.

For every fixture run a full no-bit replay after restart, then
reprice its opportunities under all four seeded policies. Entries
of `samples` are indexed by seed. Each policy stores jumps, global
build count, optional grants and integer draws, in order. For
seed 42 additionally run each actual lookup policy. Compare
ordered event and decision records with the exact histogram
scheduler and each pair with transitive closure. The complete
unit-weight scalar is $n^2$ in every case. The exact price
checker separately enumerates all threshold and position outcomes
on an eleven-position stream. A separate 12-by-12 fixture with
three hubs and two usable bits compares nonuniform positive
weights against closure. All four seeded plans retain the same
ordered events and decisions. Increasing the last source weight
to $2^{63}$ makes the checked 64-bit aggregator decline the
result without a partial scalar. These are model checks, with no
native random policy, HTTP, wall-time or memory benchmark.

```sh
proof=bench.vldb.crj.rectangle_proof
out=bench/results/crj-rectangle-proof
for section in envelopes grid
do
    python3 -B -m "$proof.volunteer_checks" "$section" | cmp - "$out/volunteer-$section.json"
done
python3 -B -m unittest "$proof.test_volunteer"
```

## A deterministic response when the roster shrinks

The preceding game forbids recycling a bit. In an ordered
reachability sweep we can often prove that a column will **never
again need a rank lookup**. There is then a different tradeoff.
Discard a generation of proof masks and rebuild the bit assignment
on a sufficiently small remaining roster. The following controls
are independent reference implementations. None changes the
sweep's order, arithmetic or event budget.

```mermaid
flowchart LR
   subgraph before["Before · one assignment generation"]
       A[First overflow] --> B[Count lifetime positions]
       B --> C[Unencoded singleton fallback]
   end
   subgraph after["After · monotone local proofs"]
       D[New reverse fact or completed row] --> E[Recheck one waiting representative]
       E --> F[Exclude fully proven column]
       F --> G[Track live count and owner supports]
       G --> H{Large missed owner?}
       H -->|yes| I[Discard old masks and pack active positions]
       H -->|no| J[Keep current generation]
   end
```

### One surviving row per column

At sweep entry let $s_i$ be the distinct opened row roots and
$f_i$ their fixed first positive arrivals. A column $t$ with
retained reverse arrivals $R_t$ has a permanent positive proof
at row $i$ if any of the following holds.

$$
 f_i\in R_t,\qquad s_i\in R_t,\qquad f_i=t.
$$

The first is a meeting, the second a direct reverse discovery,
the last a direct forward discovery. A control uses only the
first test. These rules apply to positive length, even when row
and column IDs coincide. Neither seed is a positive arrival.
A column is passive for this index when every remaining opened
row has such a proof. Retiring an exhausted column under the
ordinary credit rule also removes it from this index. This
operation keeps the normal mass of a passive nonretired column.
It creates no credit and does not cancel the later whole-row
replacement on forward exhaustion.

[The representative index](../bench/vldb/crj/rectangle_proof/residual.py)
finds all such positions as the sweep progresses. Group rows
by $f_i$, visit groups by decreasing last row index, and keep
the rows of each group in descending order. One backward scan
of the rows builds that ordering. Each active column holds one
position in this sequence of groups and members.

* Skip a whole group when its first label is covered. Within
  a surviving group skip each individual covered source.
* A group with no remaining member can be skipped. When its
  **original last use** is already past, all later groups in
  the sequence have expired too. Otherwise exhaust just that
  group and advance to the next. A partially skipped group
  can run out of remaining members earlier than a later group.
* Stop at any uncovered representative. Recheck only if its row
  ends, its source arrives, or its first label arrives. Maintain a
  waiting set by representative row. A reverse arrival elsewhere
  remains recorded for later membership tests.

A pointer never needs to move back. Every already skipped position
is in the past or has a permanent proof. Reaching the end therefore
establishes full coverage. Conversely a stopped pointer supplies an
actual counterexample to full coverage. The fixed sweep may use
stronger tests at particular visits. The index is exact for these
three local tests only.

Let $P$ be the number of distinct reverse arrival facts,
$m$ the opened row count and $n$ the initial roster length.
Every individual skip costs one distinct reverse source fact.
Every skipped group with a covered first label costs one reverse
label fact or the unique group with $f_i=t$. Exhausting a group
early requires at least one individual skip in that group. The
same fact therefore pays at most once for such a group exhaustion.
A deadline either ends the search or exhausts such a partial
group. Each fact can also invalidate a stopped representative at
most once. This gives at most $n+P$ deadline rechecks and
$2n+2P$ total searches including initialization. Counting a group
inspection for each search and each of the three kinds of skip
bounds inspections by $3n+5P$. Expected work is $O(m+n+P)$
with constant expected membership and waiting-set operations.
The index needs the row groups, a pointer and a waiting-set
membership per active position, and access to the reverse facts.
The Python version stores a separate copy of the facts for
verification.

### When to pay for a new packing

Let $L$ be the number of positions not yet passive or retired
and let $B$ be its value when the current packing was built.
Use the same first overflow trigger as before. On each rebuild
compact positions in their original order, count only current
members, and apply the exact deficit grants with
$b=\lfloor B/(W+1)\rfloor$. In this generation charge subsequent
assignments to lifetime support as before. Delete a position from
the search tree whenever it becomes passive. For each owner also
maintain its **active** support, decrementing on deletions.
All controls keep this same representative index.

| Control | Additional rebuild condition |
|---|---|
| Once | Never |
| Boundary | At row entry when $B>0$ and $2L\le B$ |
| Immediate | Whenever a deletion or row transition gives $B>0$ and $2L\le B$ |
| Pressure | On a singleton fallback whose owner has active support $>2L/(W+1)$ |

Pressure always pays the triggering lookup. On such a fallback the
owner was unencoded, so its active support was at most $B/(W+1)$.
Consequently $2L<B$ and it receives a mandatory bit in a fresh
packing. This gives a first-principles reason to repack without
predicting future access frequencies.

Rebuilding clears every previous local mask, so no stale bit can
hide a new owner. Omitting a passive position before a group or
dense skip may change which member triggers the skip. Every later
position covered by that same guard remains covered. The first
remaining position still requiring paired work is unchanged.
The [expanded verifier](../bench/vldb/crj/rectangle_proof/rank_dispatch.py)
checks the local evidence, ordinary closure on every omitted pair,
and the full decision and event sequences independently.

**Charge.** Let $L_i$ denote the live count as opened row $i$
begins, and $e_i$ its number of distinct forward arrivals. For
Boundary and Immediate the singleton count after first overflow
is bounded by

$$
 \sum_i e_i \left\lfloor\frac{2L_i}{W+1}\right\rfloor.
$$

At the first miss on an owner in row $i$, the packing size is at
most $2L_i$. This also holds when first overflow occurs partway
through that row. The active support is bounded by the lifetime
cap. Subsequent misses on the same fact must all come from this
initial set of positions. They only disappear as the row advances,
even if the index is rebuilt. A position acquiring the same owner
later can only be the currently visited position. It cannot supply
a later miss.

For Pressure allow one extra fallback for each rebuild after the
first. The first nontriggering miss on a fact has active support
at most $2L/(W+1)$, which suffices for the same proof. Even if the
packing itself has become much too large for that inequality,
no extra rebuild is needed while cheap owners are all that miss.

**Bookkeeping.** Every rebuild at least halves the previous size.
The sum of compacted lengths is at most $2n$ and a zero length
requires no new work on positions. Thus at most $2n(W+1)$
position participations are needed for global tree builds,
including up to $W$ rebuilds for fresh bit grants per generation.
Compact in stable order and map a suffix start with binary search.
Maintain support counters by rank, clearing only touched entries
when compacting. The index replays reverse facts for surviving
positions. In the worst case this adds $O(P\log(n+1))$ replay
work. The earlier folded bound applied per generation gives
$O(P\log^2(n+1)+Q\log(n+1))$ search work for $Q$ lookups,
besides bookkeeping and the cursor costs. Peak auxiliary storage
is $O(m+n+P)$ words, counting a constant number of simultaneous
generations. The expanded reference re-sorts waiting owners for
the optional grants and separately scans candidate positions to
check correctness.

Replacing two in the trigger inequalities by any real
$\gamma>1$ gives the analogous bound with $\gamma L_i$ and
at most $\gamma n/(\gamma-1)$ total compacted positions.
The reported controls use two only.

### A missing root and an adverse change of ownership

**Actual.** In the last-owner graph change the final source.
Its first edge goes to $H_{k-1}$ and its remaining edges to each
early $y_j$. The $10n$ dummy hub predecessors now precede
every genuine predecessor. An early $y_j$ has predecessor order
$H_g,s_{n-1},A$. Also give $A$ $2n$ private sinks immediately
after the last hub, before the private intermediates. The
first row still assigns every position. Reverse prefixes on
the second row now reach the final source and then $A$.
Their first-label evidence alone cannot cover the last source,
since its label is $H_{k-1}$. Direct evidence at $s_{n-1}$ can.
The actual-root test therefore eliminates these columns from
future consideration, whereas the first-label-only control
retains them almost to the end.

With $n=kb$, the exact price is $8n-2b+k-3$. Use $k+2$
events from the first source, three from the middle sources
and one from the last. Reverse prefixes of five on early columns
and three on late columns suffice. Any forward deficit forces
reverse work past all $10n$ dummy predecessors in a late column.
Any reverse deficit forces each middle source beyond step three
to reach that private intermediate or target, with at least five
such sources. These are distinct charges.

**Turnover.** Rebuilding too early can discard the useful bit.
Set $n=2kb$ with $k=32$. Use the ordinary last-owner construction
on just the first $n/2$ targets in $k$ groups of size $b$.
Change the last source to point to a new $B$ with $B\to A$.
Add $H_{k-1}\to A$ and let all $n/2$ new targets have only
predecessor $A$. The predecessor order at $A$ begins $B,H_{k-1}$
then the middle sources. Use $10n$ dummy predecessors per hub
and $5n$ private sinks after the hubs at $X$.

The exact price is $7n+k+1-b$. Forward lengths $k+2$,
three and five on the first, middle and last sources respectively
suffice. Use four reverse events at every target except the $b$
ordinary last-group targets needing three. As above, a forward
deficit forces reverse work beyond the hub dummies and a reverse
deficit on an ordinary column forces distinct extra arrivals in
the middle rows. A shorter reverse prefix on a new target would
need $X$'s cursor to reach $A$, $B$ or that target directly.
This requires passing all $5n$ sinks, enough extra work for
the at most $2n$ total deficits on these new targets.

During the first row the extra reverse cursors see $A$ then
$B$ then the last hub. This makes the last hub heavy, so its
bit is assured. At the next row the extra half becomes fully
passive. Both Boundary and Immediate repack. The remaining
supports are all $b$. The fixed tie order now excludes exactly
the last owner. On the early reverse cursors, reaching $A$ no
longer gives permanent coverage because the last row needs $B$.
Remaining $A$-rows therefore repeatedly pay for the missing bit.
Pressure keeps that bit in this case.

Pressure can lose as well. In an [abstract test](../bench/vldb/crj/rectangle_proof/test_shrinking.py)
use two bits and three owners of support five. The first two
receive bits. Shrink to $(1,1,5)$. A fact on owner three
triggers Pressure after one miss. Owner two loses its bit and
can cost one on every remaining row. Once pays five initial misses
and no more for any number of rows on owner two. This rules out
a history-independent dominance claim for Pressure.

### Checks and limits

The [grid ledger](../bench/results/crj-rectangle-proof/shrink-grid.json)
contains 168 runs. The table reports row-oriented **ordinal checks**
with direct evidence enabled.

| Family | $n$ | Events | Explicit | Once | Boundary | Immediate | Pressure |
|---|---:|---:|---:|---:|---:|---:|---:|
| Last owner | 128 | 1,520 | 378 | 760 | 382 | 378 | 379 |
| Last owner | 256 | 3,048 | 758 | 2,544 | 766 | 758 | 759 |
| Actual | 128 | 1,764 | 377 | 756 | 381 | 377 | 378 |
| Actual | 256 | 3,540 | 757 | 2,536 | 765 | 757 | 758 |
| Turnover | 128 | 1,528 | 378 | 378 | 506 | 506 | 378 |
| Turnover | 256 | 3,060 | 758 | 758 | 1,524 | 1,524 | 758 |

With first labels only, Actual at 256 takes 2,784 checks on
each policy. Across 42 matched settings Pressure saves checks
in six, loses in zero and adds 36 total position participations
in tree builds. Immediate saves checks in six and loses in four,
adding 1,500 build positions. Boundary also wins six and loses
four, adding 420. The original six families at 128 see no
change in ordinal counts across these restart schedules.
The [mixed-sign tests](../bench/results/crj-rectangle-proof/shrink-mixed.json)
use a single exact bit to cause early overflow. Of 2,116
weighted cases, 115 overflow and 85 restart again on Immediate.
Two cases have higher ordinal counts under both Immediate and
Boundary. The reference checks original and transposed ordered
event and decision streams and the checked count against
transitive closure. These studies have no native timing data.

The [coverage checks](../bench/results/crj-rectangle-proof/shrink-states.json)
compare representatives with literal remaining-row scans at
1,152,000 cuts in 160,000 small schedules. They vary three
first labels, two target identities, the use of direct proofs
and four possible arrivals each occurring in one of four slots
or absent. The [price checks](../bench/results/crj-rectangle-proof/shrink-prices.json)
solve 18 small graph optima by a separately constructed min-cut.

```sh
proof=bench.vldb.crj.rectangle_proof
out=bench/results/crj-rectangle-proof
for section in states mixed prices grid
do
    python3 -B -m "$proof.shrink_checks" "$section" | cmp - "$out/shrink-$section.json"
done
python3 -B -m unittest "$proof.test_shrinking"
```
