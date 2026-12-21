# Switching to a sparse complement of path witnesses

On the striped example from [consecutive ranks](crj-interval-witnesses.md),
one long list of isolated positive hits defeats the interval index.
A different observation repairs this case. Once **every** old partner
owns one retained witness seen by the current role, we can finish
the strip immediately. If only a few partners lack that proof, we
can afford to sort and process just those ranks.

The [reference](../bench/vldb/crj/rectangle_proof/partition_join.py)
operates on a known directed predicate with positive-length paths,
sorted disjoint-variable factors and positive bag weights. It uses
the [two-ended order](crj-two-ends.md) with resumable paired
searches and checked COUNT. The results below measure logical
work. They leave deployment and the storage representation unchanged.

```mermaid
flowchart LR
  subgraph Before
    A[Ordered strip] --> B[Mask and interval jumps]
    B --> C[Paired residual]
  end
  subgraph After
    D[Completed ordinary corner] --> E[Append two canonical labels per role]
    E --> F[Price two complements from fresh arrivals]
    F --> G[Continue interval scan]
    G --> F
    F --> H[Sort one complement once]
    H --> I[Ordered residual with live filters]
  end
```

## Frozen owners and changing prices

At the end of ordinary corner $i$, each role newly moving below
the front chooses its permanent owner from its distinct positive
arrivals. A label is eligible if any opposite role already saw it,
including a higher rank with a paid prefix. The **first** rule
chooses the earliest eligible arrival. The **support** rule chooses
the largest current number of opposite roles, breaking ties by
arrival order. No eligible label means a sentinel which can never
be reached. Each rule appends the rank to one bucket keyed by
the chosen label. The role can acquire other witnesses later.
Its frozen owner remains valid.

A strip takes a fresh role against previously activated opposite
ranks in increasing order. For each rule $a$ begin with the full
number of those ranks. For every distinct label already on the
fresh tape, and then for each new distinct arrival, subtract the
size of its bucket once. The resulting $H^{(a)}$ counts exactly
the partners lacking that particular common-label proof. This
includes earlier and closed ranks if their owner is absent.
A rank witnessed by a different label may still be counted.

The ordinary scan first applies its live masks and interval
jumps. Immediately before its next explicit call, after $t$
such calls, let $H_t=\min_a H^{(a)}$. Either continue ordinarily
or select a minimizing rule and gather all ranks in its uncovered
buckets. At zero return immediately. Otherwise sort the resulting
$H_t$ ranks once. Discard everything below the current candidate,
then visit survivors in original order, applying live closure,
mask, owner and consumed-interval tests before each call.

Every omitted open partner has a positive proof. The subtotal
already includes its weight. Any negative correction, exhaustion
replacement or transfer therefore occurs at the same paid pivot
as before. A skipped positive requires no advance. Other free
calls can change because the strip-local interval queue may now
consume different runs. For the next strip that queue is gone,
and all paid arrivals, mask prices and corner choices agree.
Here we disable optional mixed suffix retirement, whose timing can
depend on free calls. A zero budget can still reject an incomplete
pair. A refusal emits no partial count.

## What the switching bound prices

Fix an unmodified scan with $B$ explicit calls **in one strip**.
At each call its full-complement prices are nonnegative,
nonincreasing integers. The one-switch optimum is

$$
 T=\min\left(B,\min_{0\le t<B}(t+H_t)\right).
$$

A switch pays for the entire complement before filtering.
This includes stale ranks and overestimates the residual calls.
The charge excludes traversal, filtering, membership tests and
sort comparisons. A clairvoyant choice between partitions before
the strip gives the same $T$, since the minima over rules and
times commute. The actual prefix up to a switch agrees with
the fixed scan. Thus all such comparators use one price history.

**Guard.** Switch once at the first $s$ with $H_s\le s+1$.
The charge $W$ is $s+H_s$ then, or $B$ if no offer qualifies.
For a switch, every earlier offer has $H_t\ge s+1$ by the failed
test at $s-1$ and monotonicity. At zero price the optimum and
charge are both $s$. At a positive price every alternative costs
at least $s+1$. If no switch occurs, the last price is greater
than $B$ whenever $B>0$. Consequently

$$
 \text{explicit strip calls}\le W\le\max(0,2T-1).
$$

Each activated role scans its own arrivals at most once when
assigning owners. Each fresh incidence discounts at most two
buckets. A gather examines at most $H_s$ nonempty uncovered
buckets and at most one covered bucket per fresh label. Across
all strips we sort at most the total pre-switch calls plus the
number of switches. There is $O(N)$ additional working space
for $N$ roles. With $I$ positive incidences and $V$ pre-switch
calls including unswitched strips, the extra expected work
is $O(I+(N+V)\log(2+N))$. The existing [interval bound](crj-interval-witnesses.md)
therefore still holds for run pricing and the guard. The
unconditional immediate-switch control can sort a much larger
volume.

### Finite stopping game

The abstraction is ski rental with a varying buy price.
[Chawla et al., Lemma 3.1](https://arxiv.org/pdf/1911.01632#page=8)
give the generic $e/(e-1)$ result. The constant-price discrete
case is classical, as in these [lecture notes](https://www.cs.cmu.edu/afs/cs.cmu.edu/academic/class/15850-f20/www/notes/lec25.pdf#page=6).
We include a finite derivation to specify the price, rounding and
oblivious-input assumptions.

Suppose the first price is $M\ge1$. The deterministic ratio is
$2-1/M$ because $T\le M$. For the converse use constant price
$M$ and an opaque horizon. A purchase before day $M$ can end
the input that day, yielding at least this ratio. Otherwise
use $2M-1$ days.

The sharp randomized ratio for the same opaque game with a fixed
input is

$$
 \rho_M=\frac{M^M}{M^M-(M-1)^M}.
$$

Draw a single uniform quantile per strip. Starting with cumulative
purchase probability $x=0$, on each offered price $b\ge2$ set

$$
 x'=\min\left(1,x+\frac{\rho_M-1+x}{b-1}\right).
$$

For $b\le1$ set $x'=1$. Purchase when the quantile falls at or
below $x'$. The expected incremental charge is
$b(x'-x)+1-x'\le\rho_M$. From an offer $b\ge2$, the following
prices remain at most $b$. If there are $b$ steps including that
one, purchase is certain by their end. Iterating the unclipped
recurrence from zero gives at least
$(\rho_M-1)((b/(b-1))^b-1)\ge1$ since $b\le M$.
Each cut at $t$ thus needs at most $t+b$ charged steps, with
immediate free purchase at zero. The horizon itself is another
upper bound. This proves $\mathbb E W\le\rho_M T$.

For a lower bound set $q=1-1/M$ and all prices to $M$. Assign
horizon $d$ mass $q^{d-1}/M$ for $1\le d<M$, then put the
remaining $q^{M-1}$ at $2M-1$. The first-day purchase costs
$M$. Delaying one day through day $M$ preserves its expectation
since $qM=M-1$. Later purchases cannot improve it, and never
buying ties. The expected offline cost is
$\sum_{j=0}^{M-1}q^j=M(1-q^M)$. Averaging also over random
policies proves the ratio. At $M=0$ immediate purchase is free.

These lower bounds apply to the black-box stopping game.
A graph algorithm can have much more information. A horizon
distribution realizable by actual traversal strips is not assumed.
The [exact arithmetic control](../bench/vldb/crj/rectangle_proof/partition_cost.py)
is for small checks. The benchmark uses the deterministic guard.

## A striped failure repaired, then broken again

The [padded construction](crj-interval-witnesses.md) gives
$n$ sources, $n$ targets, $3\le k\le7$ hubs and $K=k-1$
mask slots. Here $n\ge3k$, all weights are one, and there
is no extra speculative budget beyond paired opening. Write
$A=3n-2$ for corner and advancing calls, and $a=\lfloor n/k\rfloor$.
In increasing row order, the fresh forward role after meeting
target zero has reached every hub. All old reverse owners are
hubs, giving $H=0$. The first rule on both grouped and striped
orders uses exactly

$$
 V=A+a.
$$

Indeed each fresh target on the unselected hub zero advances
against row zero, then must still test row one whose first
owner is a different hub. Even in the grouped order there were
at least two rows activated before hub zero first appeared.
The forward support of hub zero is one interval, so that one
test finishes the strip. All other targets use their mask.

**One stale owner.** Use striped order. In
[the decoy](../bench/vldb/crj/rectangle_proof/partition_shapes.py),
insert a hub $D$ below all others, with $X_0\to D\to Y_{2k-1}$.
Move the outgoing dummy padding of hub zero to $D$. This
delays row zero by one paired round at its first corner. At
target $j_*=2k-1$, the fresh reverse role meets row zero
via $D$, then takes one more paired round against row one
to see hub zero. All other paid advances retain their previous
lengths. This gives $2(k+4)n$ events.

The prefix optimum is $(k+5)n+2$. The usual sufficient depths
$k+2$ forward and three reverse gain one at row zero and one
at $j_*$. If any reverse depth is deficient, it misses its main
hub, so every row other than zero must reach that target or its
private predecessor beyond full depth. The $n-1$ distinct extra
arrivals cover each reverse deficit of at most four. This charge
leaves row zero out of the count.

For a deficient row of deficit $d$, the row misses
$\min(k,d)$ main hubs. Each missed hub forces every assigned
reverse role to reach this row or its private successor beyond
full depth, except possibly the single pair $(0,j_*)$. There
are at least $3\min(k,d)-1\ge d$ such charges, also when
$d=k+3$. The two sets of charges use opposite directions,
with distinct private
arrivals within each direction. This proves optimality.

Keep the original $k-1$ slots. $D$ receives just one
run-price increment from the exceptional reverse strip and
cannot evict a hub. The hub-zero comparison still applies.
Let $P=A+a+an-ka(a+1)/2$ be the original striped interval
count. The decoy interval scan costs $P+1$. The exceptional
reverse strip needs row two to consume its hub-zero run
after rows zero and one both advanced. In the forward strips
the isolated hub-zero positions are unchanged.

Under the first partition, buying **only** when $H=0$ now
costs $P+1-k$. Exactly rows $k$ through $2k-1$ avoid one
isolated position each. In every later row, $j_*$ has owner
$D$ and keeps the price positive. The guard instead uses

$$
 V=A+a+(n-2k)+[k>3].
$$

Each such later row gathers only $j_*$. On its own reverse
strip, after the two advancing calls, the price is $k-1$.
At $k=3$ the complement contains just rows zero and one,
both already processed. At $k=4$ it also contains row two.
Above four the guard waits and row two consumes the interval.
This distinction corrected an earlier count of 41 instead of
42 at $n=12,k=4$. The [negative controls](../bench/results/crj-rectangle-proof/partition-checks.json)
also preserve an initial placement of the output dummies
which tied at 126 events while differing at 16 ordered events.

## Why keep both partitions

Two [rival instances](../bench/vldb/crj/rectangle_proof/partition_shapes.py)
give opposite separations even with the same ordered traversal.
For $n\ge\max(12,3k)$ use no selected masks, retain the striped
order and put both the designated hub and $D$ before every
$Y_j$ in the graph, so each has two predecessors. Of the
sources, $p$ hub rows have $X_i$ reaching all $k$ main hubs.
Every other $X_i$ reaches only $D$.

* **Favor first.** Put $D$ after all main hubs, but below the
  dummy IDs. Hub rows are row one and every row at or beyond
  $\lceil2n/3\rceil$.
* **Favor support.** Put $D$ first and make every row except
  one a hub row. Here “one” denotes index one.

Put $(k+1)n$ incoming dummies before all $X_i$ at the smaller
of $D$ and the last hub. Give $3n$ outgoing dummies before
all $Y_j$ to the first child of $X_0$. For both instances
the first corner meets via the second reverse parent.
Each later fresh row advances against target zero to its last
main hub or to $D$. Every fresh column after zero reaches its
second parent against row zero. The two padded cursors
remain delayed. Thus the paired event counts are
$12n+2p(k-1)-4$ and $12n+2p(k-1)-6$, respectively.

The optimum is $7n+p(k-1)$ in both cases. Take forward depth
$k+2$ on a hub row and three on a $D$ row, and reverse depth
four throughout. A short reverse role misses the second
parent, the only available parent for at least four rows.
Their distinct private forward arrivals beyond full depth
pay for its deficit. A short hub row forces at least
$3\min(k,d)$ distinct reverse charges for deficit $d$.
A short $D$ row forces one on every target. As previously,
these are distinct charges in the two directions.

At activation of target one the two parents tie. On all
later targets the support rule chooses $D$ in the first
family and the main hub in the second. The first rule does
the opposite. For a late fresh hub row of rank $i$, after
advancing against column zero, the favorable partition
leaves one rank uncovered. The other leaves $i-1$. Buying
the latter requires at least $i-2$ preceding calls. Without
buying, the main hubs on these targets occur as isolated
singletons. Each contact after zero consumes at most three
runs, because the opposite tape has only its private arrival
and two parents. Thus either way the unfavorable choice
requires $\Omega(i)$ calls. On the favorable plan the
guard uses at most two calls on that row.

The $D$ rows have a single consecutive support on all
old columns. On the reverse strips each parent occurs
in at most two runs on old rows. With either partition,
those strips cost only constant calls each before any
switch, and a guard switch can add at most that many plus
one. Hence the combined plan uses linear total calls in
both families while either individual rule can require
quadratically many.

## Measurements and limitations

At $n=1{,}200$ and $k=3$, the [fixture ledger](../bench/results/crj-rectangle-proof/partition-families.jsonl)
gives explicit calls. The second column enables interval jumps
but no partition switch. Each remaining column uses the guard.

| Family | Interval | First | Support | Cheaper offer |
|---|---:|---:|---:|---:|
| Grouped | 4,397 | 3,998 | 3,998 | 3,998 |
| Striped | 243,398 | 3,998 | 3,998 | 3,998 |
| Stale owner | 243,399 | 5,192 | 3,999 | 3,998 |
| Favor first | 184,835 | 5,857 | 183,765 | 5,855 |
| Favor support | 293,592 | 292,792 | 7,189 | 6,391 |

The [wide ledger](../bench/results/crj-rectangle-proof/partition-wide.jsonl)
runs only the combined guard. Each row has $32{,}768^2$
true cells, unit weights, $k=3$, and a separate arithmetic
generator validating every paid event. These are billion-cell
products over synthetic graphs. The striped baseline at this
scale is **analytic**, 179,049,811 interval calls.

| Family | Event OPT | Paid | Calls | Ranks sorted | Owner tests | Discount tests |
|---|---:|---:|---:|---:|---:|---:|
| Grouped | 262,144 | 458,748 | 109,224 | 2 | 196,609 | 393,204 |
| Striped | 262,144 | 458,748 | 109,224 | 21,846 | 196,609 | 393,204 |
| Stale owner | 262,146 | 458,752 | 109,224 | 21,846 | 196,612 | 393,206 |
| Favor first | 251,222 | 436,904 | 160,189 | 50,979 | 185,686 | 371,362 |
| Favor support | 294,910 | 524,278 | 174,755 | 43,697 | 229,374 | 458,734 |

The [51-product replay](../bench/results/crj-rectangle-proof/partition-panel.jsonl)
is a much weaker case for the added work. Every plan retains
the previous 85,436 events with matching ordered digests and
weighted answers. The table distinguishes the charge on strips
alone from actual calls including corners. “Prior” and “runs”
select the older and run-based mask admission prices.

| Price | Plan | Calls | Strip charge | Ranks sorted | Owner tests | Discount tests |
|---|---|---:|---:|---:|---:|---:|
| Prior | Interval with offers logged | 16,163 | 10,439 | 0 | 32,377 | 63,882 |
| Prior | First | 16,100 | 10,519 | 583 | 22,194 | 31,941 |
| Prior | Support | 16,013 | 10,430 | 541 | 32,377 | 31,941 |
| Prior | Cheaper offer | 16,013 | 10,440 | 605 | 32,377 | 63,882 |
| Prior | Zero price only | 16,013 | 10,289 | 0 | 32,377 | 63,882 |
| Prior | Immediate | 16,011 | 232,398 | 232,398 | 32,377 | 63,882 |
| Runs | Interval with offers logged | 16,907 | 11,183 | 0 | 32,377 | 63,882 |
| Runs | First | 16,898 | 11,344 | 622 | 22,194 | 31,941 |
| Runs | Support | 16,323 | 11,045 | 843 | 32,377 | 31,941 |
| Runs | Cheaper offer | 16,323 | 11,055 | 907 | 32,377 | 63,882 |
| Runs | Zero price only | 16,477 | 10,753 | 0 | 32,377 | 63,882 |
| Runs | Immediate | 16,631 | 240,223 | 240,223 | 32,377 | 63,882 |

The original interval method incurs none of the new owner
or discount tests. The guard improves eight of 51 prior-price
inputs and six of 51 run-price inputs, with no call increases
in this panel. Support alone matches both combined totals.
Its offline strip optimum ties the combined optimum, 10,289
and 10,753 respectively. Buying only at zero also attains
both optima while using **more** calls on the run-price arm.
The optimum prices full enumeration and can favor more actual
calls. There is no evidence here that the reduction on this
panel pays for maintaining the partitions in a native engine.

### Independent checks

The [audit](../bench/vldb/crj/rectangle_proof/partition_checks.py)
recounts all opposite supports from raw tapes, reconstructs
owners and prices, checks skipped open cells for intersection,
replays the no-switch offer prefix and compares ordered paid
events, exact closure counts and minimum cuts. The
[receipt](../bench/results/crj-rectangle-proof/partition-checks.json)
records 43,008 executions on all 512 three-term graphs, 8,064
on seeded random inputs and 91,080 guarded strips across them.
It includes 60 further exact cuts with 360 adversarial replays,
580 event-limit controls with 576 refusals, 24,309 monotone
price histories and 18 rational lower-bound distributions.
One fixed quantile exercises the graph path. The expectation
checks enumerate costs on the separate finite price game.

```bash
set -euo pipefail
out=bench/results/crj-rectangle-proof
proof=bench.vldb.crj.rectangle_proof
nice -n19 python3 -B -m "$proof.partition_checks" | cmp - "$out/partition-checks.json"
nice -n19 python3 -B -m "$proof.partition_panel" | cmp - "$out/partition-panel.jsonl"
nice -n19 python3 -B -m "$proof.partition_panel" --families | cmp - "$out/partition-families.jsonl"
nice -n19 python3 -B -m "$proof.partition_panel" --wide | cmp - "$out/partition-wide.jsonl"
```

The [union of both owners](crj-owner-union.md) can leave
a strictly smaller complement than the cheaper separate
partition. It also introduces a second maintenance cost.
