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
