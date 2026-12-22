# The danger of minimizing the exact price of the next request

In the [ordered endpoint model](crj-lifetime-sparse.md), a request
reveals two nonnegative increments after commitment. The invoice
includes both before either endpoint drops to its permanent residue.
All endpoints serve their partners in a fixed order. The realized
increments and final residues must be invariant under legal
reordering.

Here is one way to compare **every** available next request, even
an interior one outside the [two arms](crj-lifetime-balance.md).
Compute its greatest possible immediate charge relative to the
least full-input peak, over all fee assignments consistent with
the current observations. A finite dynamic program gives the exact
price. It uses no growth forecasts.

**Choosing the least such price can be arbitrarily bad.** This
happens even on a dense weighted path count where every comparison
is strict and every tested schedule buys the same events. On the
largest test this rule needed 65,793 live distinct arrivals. The
ordinary balance policy needed 8,450 and the optimum was 4,354.

```mermaid
flowchart LR
    subgraph Before
        A[Two strip tips] --> B[Compare external sums]
        B --> C[Extend an arm]
    end
    subgraph Diagnostic
        D[Public cell precedences] --> E[Possible release orders]
        F[Observed invoices] --> G[Zero unseen fees]
        G --> H[Price each release]
        E --> H
        H --> I[Whole peak and exposed peak per move]
        I --> J[Exact worst next charge]
        J --> K[Least immediate ratio]
        K --> L[Unbounded retained arrivals]
    end
```

## One-step game

Let `L` be the observed live charge including all prior retentions.
Fix a legal next cell `e`. The comparator may choose a completely
different legal order of the full input. The comparator uses
the same observed cell fees. Unseen increments can be arbitrary
nonnegative integers, and each unknown terminal retention is
between zero and the final charge. This abstract adversary is
allowed to choose profiles unrelated to graph topology.

Take the **base profile** agreeing with every observation and
using zero for every unseen increment and retention. A future
terminal still refunds prior growth in full. Omitting that refund
would change the problem. For each complete legal offline order
`π` on this profile, define two pre-refund prices.

* `Pπ` is the greatest charge throughout the order.
* `Gπ(e)` is the greatest charge from paying `e` through the
  **first** terminal of either endpoint of `e`, inclusive. If `e`
  is itself a terminal, this segment has just one payment.

Write `Δ` for the unknown sum of the two increments at `e`. For
this fixed sum, the least possible full-input optimum over
consistent profiles is

```text
min over π of max(Pπ, Gπ(e)+Δ).
```

Indeed all `Δ` must still be paid throughout the indicated
segment. No other change can reduce a base charge. Conversely
put the whole increment on the endpoint released first in `π`.
Its terminal is unseen. Leave every other unseen quantity zero.
This attains the displayed price on that order. Minimizing over
orders and profiles commutes. In particular an adversary does not
need to split the increment between endpoints or change two
unseen cells.

The greatest possible ratio of this next charge to the full-input
optimum is therefore

```text
Q(e) = max over π of [1 + max(0, L−Gπ(e))/Pπ].
```

Take the fraction as zero when `Pπ=0`, which forces `L=0`.
In the game itself omit zero denominators.

To see this, for fixed `π` maximize
`(L+Δ)/max(Pπ,Gπ(e)+Δ)`. The ratio increases to the breakpoint
`Δ=Pπ−Gπ(e)`, and then moves monotonically toward one. At least
one order has `Gπ(e)≤L`. Serve the observed prefix, then `e` and
any legal suffix. The unseen suffix cannot increase live charge
on the base profile. Hence the maximum is attained at a finite
integer breakpoint, using `Δ=1` if all base charges vanish.
The largest selected quote along an online run certifies that
run's peak ratio whenever the realized optimum is positive.
It can overestimate the actual ratio.

## Pricing only release orders

A terminal is a **cell** releasing at least one endpoint. Count
a simultaneous release once. Project any legal order to its
terminal word. At each terminal, buy all still-unserved
predecessors in topological order and finally the terminal itself.
No other terminal remains in that batch because the word respects
precedence. This purchase order has no greater whole or exposed
peak.

To prove both statements, note that every batch grows monotonically
until its last invoice, including the pre-refund part of that
invoice. There it has bought a subset of the cells paid at the
same terminal in the original order and taken exactly the same
earlier refunds. Moreover, whenever that batch contributes to the
exposed interval it has already bought `e`. So had the original
order at the corresponding terminal. The first terminal releasing
`e` is unchanged. Thus the subset comparison applies to the
entire exposed price even when `e` moves later. The two quantities
are simultaneously minimized for each terminal word.

A state is the downward closure of a completed terminal set. An
arc adds one eligible terminal and the missing part of its
closure. Label it by the base charge `w` just before its final
refund. Starting with `(0,0)` at the empty state, propagate

```text
(P,G) ↦ (max(P,w), max(G,w·active)).
```

Here `active=1` exactly when the arc head contains `e` and the
tail contains neither of its two terminal cells. Keep only
componentwise nondominated pairs at each state, preferring small
coordinates. Every extension is monotone in those coordinates
and the final expression for `Q` is nonincreasing in both. The
final frontier answers the quote.

These primitives have prior work. Signed acquisition and release
orders are standard in
[budget minimization on partial orders](https://arxiv.org/pdf/1905.13740#page=2)
and the
[node-sum formulation of peak scheduling](https://arxiv.org/pdf/2312.13526#page=18).
For context on the use of nondominated labels see
[Martins on multicriteria shortest paths](https://www.sciencedirect.com/science/article/pii/0377221784900778).
The specifics here are the first-exit interval, its transfer to
a release word, and the one-step comparisons under hidden charges.

### Cost and scope

Let the release graph have `s` states and `b` arcs. A frontier
has at most `b+1` pairs because `P` is either zero or an arc
price and only the least `G` for a given `P` can survive.
Thus one quote uses `O(b² log(b+1))` comparisons with sorting,
and at most `O(b²+s)` retained and pending pairs. The measured
implementation counts pairs entering the frontier routine,
including the initial pair, as `relaxations`. It reports surviving
pairs, largest frontier, and every arc growth read separately.
It computes arc prices once per observed prefix, with at most
`b` batches, each reading at most the support size `q`.

There can be exponentially many states on arbitrary sparse
supports. For a cover of the terminals by `w` disjoint chains
with lengths `lᵢ`, the number of states is at most `∏(lᵢ+1)`
and there are at most `w` outgoing arcs per state. Each chain
contributes a prefix. Dense products use two chains and the
[single exposed column](crj-lifetime-exposure.md) uses at most
three. Coincident terminals need just one chain membership.

The [reference](../bench/vldb/crj/rectangle_proof/lifetime_offers.py)
represents closures by `q`-bit integers and computes them by
unioning the preceding two closures in row-major order.
Compilation tests at most the number of terminals at each state.
It retains all `q` cell predecessor masks and the release graph.
A mask operation may itself use multiple machine words. All
quoted comparisons use exact integers or fractions. This is a
small-instance diagnostic. No time or space claim is made for a
native query operator.

## A forced bad order on weighted path counts

Apply the least-quote controller to a real graph traversal.
Use fixed positive-length directed reachability and ordinary
retained paired BFS, one neighbor or list end per event. A pair
is true on a direct hit or a common positive arrival. A full
unsuccessful search on either side refutes it. Each root clock
charges one per **distinct** arrival. It drops fully at its last
partner. Charges are independent of any interleaving respecting
both partner orders, since only the two involved roots can
determine the next paired step. The quote still considers every
abstract unseen profile. It does not infer fees from graph structure.

Choose `n≥2`, a fan length `l` and `r=ceil(√(nl))`, with `l>r`.
Take sources `s,u` and targets `t₀,…,tₙ`. All other IDs are
distinct and disjoint from these endpoints.

* Give `s` edges to `r` decoys and then a hub `H`. Give `u`
  just one edge, to `H`.
* Make the decoys a complete directed clique including loops.
* Give every `tⱼ` for `j>0` the same `l−1` other predecessors
  with no incoming edges, then `H`. They are separate from the
  clique.
* `t₀` has no predecessor. Give it one outgoing edge to an
  isolated sink to include it in the active graph.

Use one common sorted order with `s,u` first, then the clique,
the other predecessors, `H`, the targets and the sink. The right
side can repeat the same fan since paid arrivals are root-specific.

### Traversal

At `(s,t₀)` the empty reverse list ends in one step. The source
discovers its first decoy. At `(u,t₀)` the retained exhaustion
gives an immediate negative. Every `(s,tⱼ)` with `j>0` takes
exactly `l` paired rounds. Reverse first sees `l−1` other
predecessors and then the hub. No such other predecessor can
match the forward tape. By the last of those rounds the forward
side has found the hub.

The forward side takes `1+nl≤1+r²` events in total. Its first
list and the decoy clique give `r+2+r(r+1)` events before expanding
`H`, so no direct target is reached. After `(s,t₁)` this tape
keeps exactly `r+1` arrivals. At `(u,t₁)` the second forward
side buys the hub in one step while the reverse buys a list end.
All later positive cells in this row are already proved. Thus the
event count is `2nl+4`.

### Why every local choice is strict

After the compulsory first payment, the only possible next moves
are the next cell of row `s` or the first of row `u`. On the
one-step base profile, all future cells have zero growth. Right
now the whole peak can be one. The first cell of row `u` can
be postponed offline until after row `s` ends, so its exposed
peak can be zero. This gives quote two. Any move along row `s`
holds the one already paid on that row, so its quote is one.

Suppose the controller has next completed `j≥1` positive columns
of row `s` and has not finished the row. Its live charge is
`L=r+1+jl`. The base optimum is `p=r+1+l`. The first positive
payment forces that price, and a column sweep attains it by
emptying the completed reverse clocks one by one on the zero-growth
second row. This sweep places `(u,t₀)` immediately after
`(s,t₀)`, so its exposed price is at most one. For the next
request along `s` every offline order has exposed price at least
`r+1`, since the source cannot retire sooner. Consequently

```text
Q(next in s) ≤ 1 + (L−r−1)/p < 1 + (L−1)/p ≤ Q(first in u).
```

The first row therefore runs to completion. Its last cell
charges `r+1+nl` before releasing the source. The entire second
row costs at most `1+nl` live. A column sweep pays only `r+2+l`.
This is optimal. At `(u,t₁)` either `s` is still live, forcing
`r+1` on it with the new unit and `l` on `t₁`, or `s` has
finished. In the latter case all positive columns were still live
at the last payment of row `s`. The observed peak ratio is exactly

```text
(r+1+nl)/(r+2+l).
```

Taking `l=n³` gives `r=n²` and a ratio asymptotic to `n`. For
fixed `n` and increasing `l` it tends to `n`. The distinct-arrival
price ignores adjacency rereads, tape headers and allocator
capacity. The clique deliberately lets one side perform many
steps without acquiring new distinct IDs. This separation depends
on that price, and it does not imply a comparable runtime gap.

## Checks

The [weighted simulation](../bench/vldb/crj/rectangle_proof/lifetime_offer_paths.py)
gives the two sources weights 2 and 3 and target `j` weight
`1+(j mod 5)`. Each true cell contributes the product once.
All three policies give the exact analytic count and identical
per-cell Boolean answers, increments and paid events.
The unrestricted downset solver confirms every offline price.

| Positive targets | Events | Least quote | Ordinary balance | Column sweep and OPT | Weighted count |
|---:|---:|---:|---:|---:|---:|
| 2 | 36 | 21 | 21 | 14 | 25 |
| 3 | 166 | 91 | 65 | 38 | 45 |
| 4 | 516 | 273 | 146 | 82 | 70 |
| 8 | 8,196 | 4,161 | 1,090 | 578 | 120 |
| 16 | 131,076 | 65,793 | 8,450 | 4,354 | 235 |

The largest case used 35 release states, 50 arcs, 6,868 growth
reads and 2,550 label pairs entering frontier comparisons. Even
when an optimal column sweep exists, constructing it by minimizing
one-step prices is unjustified.

For independent quote verification, the
[all-orders checker](../bench/vldb/crj/rectangle_proof/lifetime_offer_checks.py)
enumerates 327 nonempty supports through `3×3` without empty
axes. It assigns one seeded profile per support and checks
2,965 proper prefix sets. For 4,351 next moves it compares the
complete nondominated sets with direct enumeration, tries both
endpoint assignments at a maximizing breakpoint and checks three
additional split or zero assignments. There are 367 moves with
multiple nondominated pairs.

The [diagnostic runner](../bench/vldb/crj/rectangle_proof/lifetime_offer_prices.py)
also compares against the previous single-exposure controls using
lexicographic ties. A quote above two flags risk even if the
realized profile never reaches it.

| Panel | Wins | Losses | Flagged above two | Realized above two |
|---|---:|---:|---:|---:|
| 560 small profiles | 178 | 59 | 98 | 0 |
| 450 sorted products | 282 | 84 | 34 | 0 |
| 3,080 binary profiles | 513 | 56 | 151 | 22 |

On the [three-row obstruction](crj-lifetime-exposure.md#sharpness-on-three-rows)
at `K=32,768`, the price improves from 98,306 to 65,537. The
worst binary case instead reaches three times the offline peak.
The diagnostics do not change execution defaults.

```sh
work=$(mktemp -d)
python3 -B -m bench.vldb.crj.rectangle_proof.lifetime_offer_checks
python3 -B -m bench.vldb.crj.rectangle_proof.lifetime_offer_prices > "$work/offers.json"
cmp "$work/offers.json" bench/results/crj-rectangle-proof/lifetime-offers.json
```
