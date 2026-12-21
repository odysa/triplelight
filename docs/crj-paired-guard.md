# Tight limits on changing the paired demand order

A reachability join can probe a matching before sweeping its
weighted product. It can also stop the probes early without losing
the work. We compare the two executions directly in **paid tape
events**, counting every neighbor and list end on each role.
With a common compulsory opening costing $A$ and at most $A/4$
extra speculative events, the new total is between $5/6$ and
$6/5$ of the old total. Both endpoints occur on fixed, finite,
ordered BFS graphs with exactly the same scheduling rule. The
proof also retains the usual factor two against the offline
meeting oracle.

The claim is about retained logical prefixes. It does not bound
wall time, explicit demands, index work, memory or the costs of a
refused execution. The [implementation](../bench/vldb/crj/rectangle_proof/center.py)
is an offline experiment with an online scheduling rule. No query
plan is enabled by this experiment.

```mermaid
flowchart LR
  A[Matched opening and first ordinary cell] --> B[Retained cut]
  B --> C[Original ordered sweep]
  B --> D[Probe later matched cells]
  D --> E[Stop at mismatch or allowance]
  E --> F[Resume original order]
  F --> G[Skip only certified cells]
  C --> H[Weighted count]
  G --> H
```

## What is compared

Each oriented source and target has a distinct, deterministic
BFS tape. A state is a vector of purchased prefix lengths. Each
cell depends only on its two coordinates. Its proof set is upward
closed. A positive-length hit on the opposite endpoint, a shared
positive-length arrival, or exhaustion without a positive proof
settles the cell. This includes a negative cell and an empty
posting, whose end still costs one. A genuinely free verdict is
already settled at zero. Other monotone local proof sets obey
the same argument when every unsettled cell can advance both
roles. No search ever buys a nonexistent event.

A paired round advances **both** endpoints of one unresolved
cell before testing for a proof again. Both executions start
from identical retained prefixes costing $A$. They have the same
remaining obligations. The ordinary schedule settles the cells
in a fixed order. The variant may insert extra paired advances
of unresolved cells before or between those settlements. It pays
$B$ inserted events, two per round, possibly chosen adaptively.
It must still execute the ordinary order. A proven early demand
can disappear from that order only because its later settlement
would be a no-op. An unfinished probe must resume if it is still
unresolved at its ordinary position. The comparison requires the
same orientation and tape orders in both executions.

## Nonexpansion and a relative bound

**Lemma.** Settling a particular cell is nonexpansive in the
$\ell_1$ distance between prefix vectors.

**Proof.** Suppose the cell costs $r+k$ rounds in state $x$ and
$r$ in state $y$, with $k>0$. After $r+k-1$ rounds from $x$ it
is still unresolved. If neither of its initial coordinates lagged
$y$ by at least $k$, both would by then dominate the two depths
that settled it from $y$. Monotonicity rules this out. The extra
$k$ steps thus reduce the absolute difference of one coordinate
by $k$, while increasing that of the other by at most $k$.
Interchange the states for the opposite inequality. Equal work
leaves the difference unchanged. ∎

Let $S$ and $T$ denote all suffix events in the ordinary and
modified schedules, respectively. $T$ includes the $B$ extra
events. Each insertion increases vector distance by at most its
cost. Each synchronized ordinary settlement cannot increase it,
including a settlement costing zero on one side. The difference
of total prefix lengths is bounded by their vector distance, so

$$
  |T-S|\le B.
$$

A second inequality is essential. Let $c$ denote the common cut
and let $y\ge c$ be any feasible completion, costing
$C=\sum_i(y_i-c_i)$ more events. At an unresolved pivot with
current depths $z_i,z_j$, either $y_i>z_i$ or $y_j>z_j$.
Otherwise the pivot would already be settled, whatever its sign.
Assign the round to one of these next tokens present in $y-c$.
The round buys both tokens. Neither can be assigned to a later
round, even if both were in $y-c$. This injection is per schedule
and remains valid for repeated endpoints and repeated demands.
It gives $S\le2T$ by taking $y$ from the modified schedule, and
$T\le2S$ by taking it from the ordinary one. Hence

$$
  |T-S|\le\min(S,T).
$$

Thus even the **smaller** suffix pays at least the difference.
Charging from the empty state to an optimal completion also
gives the usual global factor two when the common opening itself
uses only paired rounds on unresolved cells.

**Theorem.** Write $W=A+S$ and $W'=A+T$. If $B\le\lambda A$
for $\lambda\ge0$, then

$$
  \frac{1+\lambda}{1+2\lambda}\,W
  \ \le\ W'\ \le\
  \frac{1+2\lambda}{1+\lambda}\,W .
$$

**Proof.** Put $\delta=|T-S|$. Then the larger total divided by
the smaller is at most $1+\delta/(A+\delta)$ whenever positive,
since $\min(S,T)\ge\delta$. Use $\delta\le B\le\lambda A$
and take the reciprocal for the other direction. If $A=0$ the
allowance is zero and the two schedules agree. This also covers
the zero-price query, without a ratio of zeros. ∎

A fixed comparison schedule and random speculation with
$\mathbb E[B]\le\lambda A$ give the same bounds on expected
totals. Indeed $|\mathbb E[T]-S|\le\mathbb E[B]$ and
$\mathbb E[T]\le2S,\ S\le2\mathbb E[T]$. The result is an
envelope for allowed choices. It does not claim every policy
must sometimes lose this much.

The proof uses simultaneous unit advances. A step with one paid
side and an uneven redemption on the other, cached posting prices,
cursor eviction, or a certificate involving a third changing tape
requires a separate argument.

## Concrete policy and ablations

For the executable controls both factors are ordered distinct keys
with positive unsigned 64-bit multiplicities. The predicate is
known and the path is plus. Other semantics need distinct free
verdicts. The matching is the paired prefix of the two axes in
factor order, with length their minimum. It requires no Cartesian
materialization.

* **Row** is a plain paired row sweep, outside the relative
  comparison.
* **Probe** buys one paired round on every matching edge and
  then sweeps the product in row order.
* **Match** completes those matching edges before the sweep.
  All nonmatching cells follow in ordinary order.
* **Center** uses Match and picks the vertex maximizing the product
  of the numbers of forward and reverse roles reaching it.
  The least ID breaks ties. It omits cells whose roles have both
  reached that vertex.
* **Pilot** completes the first ordinary cell after Probe's
  matched opening. If the final two arrivals have the same
  nonempty label, keep it as the witness and continue the
  matching. Stop at the first matched cell whose prefixes fail
  to contain that label on both shores.
* **Capped** adds a per-cell limit on further matched probes equal
  to the first cell's paired work after opening. An unresolved
  cell at the limit ends speculation.
* **Guarded** also caps total further probes at
  $\lfloor\lambda A\rfloor$ events, without splitting a round.
  Here $A$ is the opening plus settling the first ordinary cell
  from that opening. Both steps are compulsory for Probe.

The last three controls use the same bulk rule as Center with
the chosen witness, if any. A single ordered list links the
columns that have yet to see it. Unlink a column at its first
witness discovery. A row which sees the witness can skip directly
to the next linked column. Before that, it visits every column in
order. Tentatively count all column weight in the row and subtract
each negative cell once. Store each completed early sign on the
matching, consult it in place when needed, and charge no decision
twice. The residual logic therefore skips only known positives or
already decided cells. All positive proof paths contribute just
once per endpoint pair.

The controller needs linear axis space beyond retained tapes and
the chosen membership structure. Its list traversal costs one
step per visited column plus one final check per row. A full
failure to find a common witness can require the entire product.
The reference scans the smaller retained set at entry to a cell
and tests each subsequent new arrival against the other set.
The event bound does not price these operations. For a common
witness found on all first matching edges, the omitted product
needs no such residual scan.

## Exact witnesses for both endpoints

Fix a rational $0<\lambda=a/b<1$. In both constructions let
$k=4a$, $B=4k$, $A=4kb/a$. Use equal width, unit weights and
active domains containing the isolated endpoints. All unmentioned
edges are absent. Empty roles can occur in RDF from other
predicates. The [generator](../bench/vldb/crj/rectangle_proof/center_cases.py)
uses ascending IDs on each shore. Its outgoing and incoming lists
also use ascending IDs. The examples only use the chosen predicate.

### Upper endpoint

Use $n=2k(b-a)/a$ keys on either shore, indexed from zero, and
$d=k-2$. Among $s_0,s_1,s_2$ and $t_0,t_1,t_2$ construct the
following graph. Other roles are isolated.

1. Give $s_0$ a directed path of $2d+2$ edges to $t_0$ through
   fresh internal vertices. Give $s_0$ two extra private leaf
   successors. Add the predecessors $s_1$ and a fresh leaf to
   $t_0$. The two extra leaves at $s_0$ and both extra predecessors
   at $t_0$ precede the private path neighbors in their respective
   lists.
2. Add $s_1\to t_2$, a path of $d$ edges from $t_2$, and a path
   of $d+1$ edges into $t_2$. All other path vertices are fresh.
   The edge to $t_0$ precedes $t_2$ at $s_1$, and $s_1$ precedes
   the other predecessor at $t_2$.
3. Give $t_1$ a separate incoming path of $d+2$ edges.

The first ordinary pair meets at the middle of its path at depth
$p=2d+5$ on both tapes. The two extra leaf branches cost four
events per side. Therefore the shared opening is
$2n+2(p-1)=A$. Let $l=p-1=2k$. At this point each of $F_0,F_1,
R_1,R_2$ has exactly $l$ events left to exhaustion. For $F_0$
the full tree has $2d+4$ edges and therefore $4d+9$ events.
Each of the other three trees has $d+2$ edges. Direct openings
already answer $(s_1,t_0)$ and $(s_1,t_2)$.

The remaining expensive cells are negative. Probe pays $l$
rounds on $(s_0,t_1)$, exhausting both roles and settling
$(s_0,t_2)$ and $(s_1,t_1)$ for free. Guarded instead pays
$l$ rounds on $(s_1,t_1)$, using exactly the per-cell and total
allowances. It still needs $l$ rounds on $(s_0,t_2)$. All other
cells are known. Thus $W=A+B,\ W'=A+2B$.

### Lower endpoint

Use $r=k+1$ active pairs in a private depth-one chain product,
$s_i\to x_i\to h\to y_j\to t_j$, and append isolated roles to
width $n=2kb/a-2$. Private vertices are distinct and both hub
orders follow the subscripts. The opening plus the first active
cell costs $A=2n+4$. All remaining active diagonal pairs meet
at $h$ after two more rounds each. These cost $4(r-1)=B$ in
total and settle the full product. The isolated pairs cost no
further events.

Probe costs $10r-4$ on the active block by the
[private-chain identity](crj-rectangle-proof.md), plus $2(n-r)$
on the isolated openings. Thus $W=A+2B,\ W'=A+B$. The same
policy attains both endpoints, with no hidden change of source
order or weights between its two runs on each graph.

At $\lambda=1/4$ both have $A=64,B=16$. The upper witness has
width 24 and $d=2$, giving 80 versus 96 events. The lower witness
has width 30 and five active pairs, giving 96 versus 80.

## Verification and adverse results

[Guard checks](../bench/results/crj-rectangle-proof/center-checks.json)
cover 45 reduced rationals through denominator 12 and both
endpoint graphs for each ratio. They also check every directed
graph on three IDs, including loops, with two weighted rectangles
per graph and each corresponding transpose. Every policy is
checked against independent transitive closure and the exact
meeting cut. Event counts, bulk skips and the selected witness
agree under transposition. The ordinary sweep is a topological
order of cells constrained by each row's column order and each
column's row order. Reversing the graph and transposing the axes
preserves these constraints. Matched openings, paired proof tests
and the single-witness omission rule commute with this reversal.

On the 1,024 forward products, Probe used 8,448 events. Center
improved four products and worsened 40, for 8,520 events. Its
bulk step omitted 1,386 otherwise explicit calls. Guarded matched
Probe's events on every product and omitted 1,092 calls. Counting
120 interrupted probes, it issued 6,708 calls against Probe's
7,680. An additional event-cap sweep preserved 348 refusals.
A partial execution returns no count.

The receipt retains two negative families at four lengths. In
the first, $s_0$ and $t_1$ have disjoint outgoing and incoming
chains of length $L$. Add $s_1\to t_2$ with a fresh chain of
length $L-1$ into $s_1$ and another out of $t_2$. The remaining
$s_2,t_0$ are isolated. All four costly roles exhaust at
$e=2L+1$. The three disjoint negatives $(s_0,t_2),(s_1,t_1),
(s_2,t_0)$ force $2e+1$ events, attained by exhausting all three
rows. Probe pays $2e+4$ and Match pays $4e+2$, double optimum.
Their difference is exactly the speculative work $2(e-1)$.

In the second family shorten the outgoing chain of $s_0$ by one
and point its first neighbor also at $t_0$. Now the first
diagonal has a simultaneous witness, but it predicts no other
positive. The optimum and Match costs are unchanged. Probe takes
eight more events than before to exhaust $R_0$ with its paired
partner. Pilot pays the full Match price. Capped and Guarded
make no further speculative purchases since the seed settled
at opening. Both take Probe's price.

```sh
proof=bench.vldb.crj.rectangle_proof
out=bench/results/crj-rectangle-proof
python3 -B -m "$proof.center_checks" | cmp - "$out/center-checks.json"
python3 -B -m "$proof.layer_checks" | cmp - "$out/layer-checks.json"
```

The [prefix calculator](crj-layer-prices.md) gives a separate
lower bound, the same orders on larger synthetic inputs, and a
wide product verified without enumerating its billion cells.

[Recover a probe allowance from retained prefixes](crj-prefix-debt.md) gives a conditional extension and a separate exhaustive finite check.

## Growing the compulsory prefix

The original Guarded experiment uses very little of the possible
saving on deep private chains. At width 192 and depth 21 it
spends 32,440 events against Probe's 32,552. A different way to
choose the cut spends 27,176 with the **same** $6/5$ worst-case
factor. Its [reference implementation](../bench/vldb/crj/rectangle_proof/expanding.py)
makes one irreversible switch. Everything up to that switch is
ordinary paired work.

```mermaid
flowchart LR
  subgraph Before
    A[First ordinary cell] --> B[Cap extra work immediately]
    B --> C[Row sweep]
  end
  subgraph After
    D[First ordinary cell] --> E[Price remaining matches]
    E -->|Too expensive| F[Complete one row and one column]
    F --> E
    E -->|Affordable| G[Probe matched suffix once]
    G --> H[Finish expanding in ordinary order]
    F -->|Last strip| I[Count]
    H --> I
  end
```

### Why this is a common cut

After the same matching opening as Probe, fix the order along each
row and along each column. Operations on incomparable cells have
disjoint tapes and commute. Two topological orders differ by
swaps of adjacent incomparable cells, so they produce identical
prefixes per role and total prices, even when a cell needs no
events. The chronological interleaving can differ. Row order is
one such order. A second order serves $(0,0)$ first, then at step
$k$ serves row $k$ against earlier columns, column $k$ against
earlier rows and finally the diagonal. Clip to the rectangle.

The top-left $k$ by $k$ square is therefore an ordinary prefix.
Here $A(k)$ includes the **entire** matching opening, including
keys outside the square. The switch depends only on this common
state. No baseline continuation or unbought adjacency is needed
to determine it.

As in Capped, let $h$ be the common nonempty last arrival of
the first cell and let $c$ be that cell's total cost after
opening. Without such a witness or with $c=0$, continue ordinary
work. Otherwise each future matched pair still has just its
opening. Forecast $c$ for each unresolved diagonal, zero for
a diagonal where both have reached $h$, and stop the forecast
at the first already settled diagonal lacking that joint witness.
A single backward scan gives the forecast for every suffix.

Switch at the first $k$ where this positive forecast is at most
$\lambda A(k)$. Try those diagonals in order with limit $c$
per cell, stopping on failure to establish the joint witness.
The forecast bounds the actual inserted spend even on a failed
prediction. A partial last probe stays resumable. Continue the
ordinary order. If no switch occurs the event count equals
Probe's. Otherwise the nonexpansion theorem applies at this
data-dependent common cut. Both finite endpoint families above
still attain equality. In each, isolated openings stop the
forecast after the active block. The first affordable cut has
$k=1$ and the allowance is spent exactly.

### Counting without an explicit product

Each axis keeps two ordered lists of introduced roles. The first
holds all active roles. The second holds those still missing $h$.
Append only after the corner. When adding a row, test earlier
active columns until the row sees $h$, then visit only remaining
columns missing $h$. The symmetric rule adds a column. Keep the
next pointer in each list during the first part. A role seeing
$h$ for the first time leaves the second list permanently.
The experimental policy also closes a role when it exhausts.

* At a closure in step $k$, later partners of rank above $k$
  have not entered their strips. Credit exactly the positive
  later partners from the closing tape's distinct arrivals.
  Remove the role, recording its closure step. A corner uses
  the retained proof even when a new role has just exhausted.
* At strip entry provisionally count the whole opposite active
  weight. Subtract each explicit negative. Omitted cells share
  $h$. If the **new** role exhausts inside the strip, replace
  this strip's amount by its complete positive arrivals among
  partners active at entry. A partner removed during this strip
  still qualifies, since its closure step is $k$. This also
  handles simultaneous closures.
* Each pair has exactly one nominal visit, determined by its
  larger rank and, on equality, the corner. A credit from earlier
  closure is possible only from the smaller rank. Its partner
  has yet to enter. Thus no pair can receive two credits or lose
  a pending payment. An opened diagonal verdict is recorded for
  its corner, never added at probe time.

The two lists and rank maps take linear axis space. The reference
retains every tape for verification and pricing even after it
leaves a list. Each exhausted tape's arrivals are scanned at most
twice for replacement and prepayment. The implementation uses
exact integer intermediates, positive unsigned 64-bit input
weights and a final unsigned 64-bit range check. A failed event
reservation returns no partial count.

Write $E$ for total paid events, $q$ for the shorter axis, and
$f_v,r_v$ for the numbers of distinct roles reaching vertex $v$
on each shore. The number of explicit cell calls is at most

$$
 q+1+\tfrac32 E+\sum_{v\ne h} f_vr_v .
$$

There is one call per corner and at most one interrupted trial.
An interior strip visit requiring events charges one paired round.
A zero-event strip visit always starts with two nonexhausted
roles. A direct proof charges a distinct arrival of the opposite
endpoint. A remaining meeting uses a vertex other than $h$, since
a joint hit at $h$ would have skipped this call. Charge the two
roles' incidences there. Each pair occurs only once. If no $h$
was selected use the whole sum. The bound counts decisions.
The reference also tests set intersections on entry to a decision,
so a call does not have a universal constant CPU cost.

On a private-chain product one of $f_v,r_v$ is at most one
at every nonhub vertex. Charge zero-event direct and nonhub
proofs together to at most $E$ arrivals. A private vertex or
endpoint on the row side belongs to just one source, so charge
the identifying arrival on the target's tape, and conversely
on the column side. There is no interrupted trial here.
Thus calls are at most $q+3E/2$. On two hubs, however, all
$n$ sources can reach both and half the columns can use only
the second. When the pilot selects the first, the second half
never receives that witness and all its pairs are visited.
The split control at width 192 has 19,093 calls, exceeding the
18,432 lower bound, despite using just 2,292 events. One selected
witness can still require quadratic decision work.

### An asymptotically sharp saving

Take the private-chain product in the
[width proof](crj-rectangle-proof.md#a-sharp-width-threshold-on-private-chains),
with $n\ge\max(3,2d-7)$, and set $\lambda=1/4$. Put
$C=4d+2\min(d-1,2)$. That proof counts the residual diagonal
rounds of the first two cells and shows that **all later
diagonals cost zero**. Every completed diagonal leaves both
roles at the hub. For every leading square of width $k\ge2$,
the same proof on the original graph gives

$$
 A(k)=2n+8dk-C .
$$

Only the first $k$ rows and columns advance beyond the matched
opening. Their hub lists still have width $n$. Truncating those
lists to $k$ would be incorrect. The first cell costs $4d$ more
than opening, so $k=1$ cannot fund the remaining matches.
Each untried match needs exactly $4d$ more events, with all trials
successful. The first affordable cut is therefore

$$
 k=\left\lceil\frac{(16d-2)n+C}{24d}\right\rceil .
$$

Read $k=n$ as no speculative work. At the switch let
$B=4d(n-k)$. All pairs are then paid by the common witness,
so $W'=A(k)+B$, whereas $W=A(k)+2B$. In particular

$$
 0\le 6W'-5W <24d .
$$

This attains the lower endpoint for $d=3$ and every
$n=20+36j$, $j\ge0$. At every fixed positive depth the relative
saving tends to $1/6$. This is sharp **within the symmetric
price envelope**. It is no general limitation on a controller
that accepts a larger loss, or requires only a one-sided bound.

### Independent replay and limits

An [explicit dense replay](../bench/vldb/crj/rectangle_proof/expanding_checks.py)
uses full BFS prefix tables and actually requests every cell.
It checks the chronological sequence of roles, roots, arrivals
and end flags, as well as the switch and speculative prices.
Independent closure and exact meeting cuts check successful
answers and prices. The [ledger](../bench/results/crj-rectangle-proof/expanding-checks.json)
includes 3,072 forward controls over all three-vertex graphs,
1,024 forward controls on 512 seeded graphs, all transposes,
90 sharp finite examples and 100 event-budget refusals. The
seeded inputs include 21 interrupted forecasts. The tiny
products showed **no event savings**.

The [panel](../bench/results/crj-rectangle-proof/expanding-panel.json)
uses the [same 51 products](crj-layer-prices.md#schedule-ablation)
with separate verification under transposition. The ordinary
strip control uses zero allowance. A lower call count there comes
from closure and bulk omission, independent of the later switch.

| Schedule | Events | Calls | Lower than Probe | Higher |
|---|---:|---:|---:|---:|
| Probe | 100,684 | 668,556 | 0 | 0 |
| Guarded | 99,462 | 389,722 | 30 | 0 |
| Ordinary strips | 100,684 | 320,000 | 0 | 0 |
| Growing cut | 88,272 | 291,049 | 33 | 0 |
| Capped, no relative guard | 64,104 | 353,250 | 30 | 0 |

Against Guarded the growing cut wins 24 cases and loses eight.
At width 192, split loses 92 events and shift loses 92. Neither
strip policy attains the optimum on any of these 51 cases.
Their summed events include matched openings. Calls count
individual decisions, including retries and excluding the raw
opening, layer calculator and roster bookkeeping.

On the [wide synthetic check](../bench/results/crj-rectangle-proof/expanding-wide.json),
$n=32{,}768,d=2$. The switch occurs at $k=20{,}481$. The run
spends 393,222 common events and 98,296 speculative ones, a total
of 491,518 against the 589,814 **formula** for Probe. The observed
layer price independently certifies the 327,680 optimum achieved
by Capped. There are 155,638 explicit calls over 1,073,741,824
distinct cells. The answer is 6,442,156,035 with the published
bag weights. This is a synthetic product over 196,608 graph
edges, with no billion-triple, memory or elapsed-time claim.

```sh
proof=bench.vldb.crj.rectangle_proof
out=bench/results/crj-rectangle-proof
python3 -B -m "$proof.expanding_checks" | cmp - "$out/expanding-checks.json"
python3 -B -m "$proof.expanding_panel" | cmp - "$out/expanding-panel.json"
python3 -B -m "$proof.expanding_panel" --wide | cmp - "$out/expanding-wide.json"
```
