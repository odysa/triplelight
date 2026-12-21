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
