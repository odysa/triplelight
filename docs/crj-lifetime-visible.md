# Scheduling shared objects with partial lifetime information

A storage manager that reports only purchases and refunds can keep
peak charges within three times the best possible peak. **One purchase
quote per available candidate improves three to two.** Even a stale
quote works when another request has since activated some of the
same objects. For a useful subset including objects shared by both
endpoints of a cell, one ownership bit per purchase achieves the
same guarantee without any quotes.

| Information beyond sizes on purchase and refunds by object | Sharp uniform factor |
| --- | ---: |
| None | 3 |
| Same-axis ownership bit on purchase, trigger condition below | 2 |
| Immediate purchase price on request, once per candidate cell | 2 |
| Both signals, unrestricted valid triggers | 2 |

These factors apply against any legal order with full information.
They hold deterministically. Even private randomization against a fixed
input cannot improve the uniform constants as the grid grows.

```mermaid
flowchart LR
    subgraph Before
        A[All triggers and final owners] --> B[Offline release sweep]
        B --> C[Optimal word]
    end
    subgraph After
        P[Paid purchases and refunds] --> Q[Two sums by first trigger]
        Q --> R[Compare arms]
        H[Optional owner signal or next prices] --> R
        R --> T[Commit one available cell]
        T --> P
    end
```

## Model

Use the [shared allocation model](crj-lifetime-shared.md#scope)
on a dense ordered product. Every row visits columns in ascending
order and every column visits rows in ascending order. The product
and both orders are public. The visits can have sparse charges.
An object has fixed positive size, a set of triggers, a set of
owning row or column clocks, and a fixed permanent residue between
zero and its size. Its first visited trigger pays for the whole
object. Each clock completes after its final partner. The last
owner's completion returns all but the residue.

Let `r,c` be the last owner indices, using `−1` on an absent axis.
Require `i≤r` or `j≤c` for every trigger `(i,j)`. Thus all triggers
precede or coincide with final ownership expiry. New sizes are billed
together **before** any refunds, including purchases first seen on the
last request. The adversary fixes the entire instance in advance.
Objects, aliases, sizes, owners and residues can be arbitrarily
correlated. They are hidden except for the stated signals. Reusing
a ticket incurs no new payment. The model excludes early eviction,
time-varying prices and schedule-dependent trigger sets.

Write `OPT` for the offline optimum under these rules. The policy
receives the new object tokens with their prices once the committed
step has taken place, then any refunds identified by token. It never
gets to cancel a step. The bound prices live objects. Scheduler
storage and the cost of reporting events are accounted for separately
below. None of the results estimates execution time or resident memory.

## Partition by first purchase

Use the two partial strips of the
[clock scheduler](crj-lifetime-balance.md#the-online-policy).
Write `x,y` for the first unfinished row and column. Once the older
strips are removed, only prefixes on these two borders have been
processed. If the corner `(x,y)` is absent, serve it. Otherwise
extend one border by its next cell. If either border finishes, remove
it immediately and promote the next one. A promoted corner may already
be present. The order is feasible because each next row request has
all its column predecessors in the completed rows, and conversely.
Extending a border cannot leave the grid. On the last row or column
the forced corner completes a border at once.

Tag each object with the cell `(u,v)` that first bought it **in this
online history**. Sum its current size, including any residue, in
exactly one of these accounts.

```text
D     u ≤ x and v ≤ y
R     u ≤ x and v > y
C     u > x and v ≤ y
```

No purchase has both coordinates beyond the current corner. A forced
corner increases only `D`. An extension adds its whole new purchase
to the chosen arm only. Upon promotion, an object in `R` either
stays there or moves to `D`. The same holds for `C`. Refunds can only
decrease amounts. In particular an arm can grow only by extending
that very arm. These statements include objects with several triggers,
even when the offline order first pays for them elsewhere.

At any such position, including the instant just before a refund,

```text
D + min(R,C) ≤ OPT .
```

If offline finishes `x` first among `x,y`, inspect that pre-refund
instant. All cells with row at most `x` have occurred, so every tag in
`D+R` has occurred. The offline order has not yet released any row at
or beyond `x` or column at or beyond `y`. Every online charge that
still has an owner therefore remains in full. A permanent residue
is always covered too. If `y` finishes first use `D+C`. The common
last request covers both. This argument also applies at a forced
corner, even with an empty border or a one-cell product.

It suffices to maintain `max(R,C)≤OPT+e`. The measured peak is then
at most `2 OPT + e` by adding the two bounds before each drop.

## Prices and refunds alone

Choose the smaller full arm. Before moving its charge plus `D` is at
most `OPT`. If the step spends `δ` the new arm is at most `OPT+δ`.
Thus `e=Δ` suffices, where `Δ` is the largest total new payment on a
single extension, or zero without extensions.

All objects newly bought in one online step have that cell as a
trigger. At its offline visit every such object must be present at
full price, even if bought earlier, since ownership lasts through
every trigger. Hence `Δ≤OPT`, proving the factor three.

## One price per candidate

The manager answers a quote on a currently available border cell with
the sum of sizes it would newly purchase now. This is before any
refunds. A quote provides no owner or trigger identities and performs
no payment. Suppose we have quoted the row and column candidates at
some point since each first became an available option. Denote the
stored prices by `p,q` respectively. Choose the smaller of

```text
R + p     and     C + q .
```

The quotes are upper bounds on each candidate's actual new charges.
They can become stale because another cell first bought a shared item.
Yet the following bound still holds.

```text
D + min(R+p,C+q) ≤ OPT .
```

For example, let offline finish `x` first. It pays for every object
included in the stored row quote by the time it completes `x`. On
the online side, while the unserved row candidate `(x,j)` waits,
the only intervening visits are column extensions. The same row `x`
remains current. If `j` becomes the first unfinished column, the
candidate itself is the next forced corner. There is no intervening
fresh corner. Consequently any quoted object bought since the quote
has first tag on a row strictly beyond `x`. It cannot also be counted
in `D+R`. Moreover it still has an owner because the unvisited
candidate is one of its triggers. Thus the release proof covers
`D+R+p` with no duplication. Use the transpose if the column
finishes first. An object that appears in both quotes is harmless
because the proof uses just one of them at a time.

The chosen arm therefore stays at most `OPT` after its actual growth.
This proves the factor two. The implementation asks for the cheaper
unpriced arm first, using its cached price if available. If that
total already fits under the opposite unpriced arm, take it directly.
Replacing the unused quote by zero only weakens the lower bound.
Otherwise obtain the other quote and compare. Each side needs only its
pending candidate and price. A candidate can leave that slot only by
being served, possibly as a forced corner. Thus at most `mn−1` quotes
are needed, no more than two at any decision.

**Price error.** If the supplied nonnegative estimates at quotation
differ from the exact quotes by signed errors `ε_R,ε_C`, charge

```text
e = max over comparisons |ε_R − ε_C| .
```

Set both estimate and exact price to zero for a side omitted by the
early exit. Choosing the smaller estimated sum can raise the exact
chosen sum by at most the displayed difference. The same proof gives
`2 OPT + e`. Subsequent staleness contributes no additional error.
Rounding integer prices down to multiples of `h≥1` thus adds at most
`h−1` even if many more bytes were bought while a quoted cell waited.

## One bit on purchase

For a new row-arm ticket report whether any owning row is unfinished
at the purchase. Symmetrically for the column arm. Call a ticket
local while this bit was set **and** its purchasing row or column,
respectively, is still the current one. Thus the local portions are

```text
I in R     u = x and r ≥ x
J in C     v = y and c ≥ y .
```

Compare `S=R−I` with `T=C−J` and grow the cheaper side. Even an
object shared across both endpoints receives just one tag. The
scheduler never needs a future notification about the bit.

This gives the same **factor two** under the following trigger
condition. At every possible first trigger `(u,v)`,

```text
r = u    or    c = v    or    (r ≥ u and c ≥ v).
```

It suffices to check the coordinatewise minimal triggers. An earlier
trigger on both coordinates already buys the object in every legal
order. In particular each private charge at its own endpoint meets
the test. So does a single ticket held through **both** endpoints of
the charged pair. A mixture of separate and coalesced pairs requires
no prediction of which representation will be used.

Here is the proof including the cost of relaxing that condition.
Suppose `S≤T` and extend row `x` at `(x,j)` for price `δ`.
If offline finishes `x` first, the release argument on the post-step
state gives `R+δ≤OPT`. Otherwise inspect the later of the offline
visit to `(x,j)` and the final step of `y`. Again inspect after
purchases but before any refunds. Row `x` is still live then, as
are all later rows. Consider three disjoint sets.

* Tickets in `I` were purchased on row `x` before column `j`.
  They have all been triggered by that visit and remain fully
  charged thanks to their row owners.
* Every ticket in `T` has a trigger with column at most `y`, hence
  has already been purchased. If it has a row owner at or beyond
  `x` its full cost remains. If all owners had already finished
  online, we need only its permanent residue. The only possible
  loss is the refundable portion of tickets with `r<x` and `c≥y`
  still held online. Such a ticket in `T` must have `v<y` since
  otherwise it belongs to `J`. Its tag therefore satisfies
  `v<y≤c` and `r<x<u`.
* The new price `δ` is present in full. If `(x,j)` is the later
  step, use the trigger itself. Otherwise its objects have a row
  owner at or beyond `x` or a column owner at or beyond `j>y`,
  so all survive through the release step of `y`.

Writing `E` for that possible loss in `T` gives

```text
R + δ = I + S + δ ≤ I + T + δ ≤ OPT + E .
```

Under the trigger condition no such ticket exists. For arbitrary
triggers, the exceptional mass is at most `OPT`, since offline must
hold it all at the release of `y`. Apply the transpose for a column
choice. We get `2 OPT + max E`, with the maximum taken on the
opposite arm before each extension. This is an after-the-fact
bound. The policy need not know `E`.

**Why a strictly later owner matters.** On a `4×3` product use
three zero-residue objects and parameter `B≥2`.

| Trigger | Sole owner | Charge |
| --- | --- | ---: |
| `(0,2)` | row 1 | `B` |
| `(2,0)` | row 2 | `B−1` |
| `(3,0)` | row 3 | `B` |

A row sweep costs `B`. With row-first ties the bit policy completes
row zero, then pays the forced corner `(1,0)`. The earlier `B` is
now in `S`. Column zero therefore advances twice, paying `B−1` and
`B` while the first ticket is still live. The peak `3B−1` approaches
the factor three. This is a failure of the specified bit policy.
It gives no lower bound against other uses of ownership information.

## Lower bounds without advice

Use zero-based indices. All prices in these two examples are private
unit tickets with no residues. Unlisted cells are free.

**With both signals.** On `2×2` charge `(0,1),(1,0)`. Give both
tickets their own column as owner, or both their own row. The two
instances have identical cell prices, even if published in advance.
The first off-diagonal choice reveals the orientation too late.
Choosing `(0,1)` first is wrong for column owners and choosing
`(1,0)` first is wrong for row owners. The first ticket remains
when the second is paid. The correct sweep costs one.

**With receipts and refunds alone.** Use `3×3`. In the column
instance, charge `(0,1),(1,0),(0,2)` to their three distinct columns.
In the row instance transpose every tag and charge its row.
Before the first of `(0,2),(2,0)`, receipts agree and no clock has
retired. This is true even after paying for `(1,1)` or for both
common unit tickets. If `(0,2)` comes first, choose column owners.
The first two columns charged in row zero remain live through
`(1,0)` if that ticket is still pending, since no column can
finish before column zero. If `(1,0)` was already paid, it is
still live at `(0,2)`. In either case all three overlap. Transpose
for `(2,0)` first. The corresponding offline sweep uses one.
For a deterministic policy we can fix the input before execution
by simulating this common prefix.

**Oblivious randomization.** Repeat either side-`s` construction
on `g` consecutive diagonal blocks of a `gs×gs` product, choosing
orientations by independent fair bits. Each block uses its own
row and column clocks. All off-block cells cost zero.
Offline can finish a block's preferred axis one clock at a time,
extending each through its full tail of zero-price cells, then
complete the other axis before entering the next block. It retains
no old fees. Thus `OPT=1`. For any fixed random tape, a wrong
first decision within a block costs at least `s` by the same
local ordering argument. At the first differing block of any two
orientation words the first decision must agree, since all later
blocks are still unavailable and no distinguishing information from
the present block has been exposed. At most one word avoids every
error. Averaging over the fixed inputs then over random tapes gives
a worst fixed input with expected peak at least

```text
s − (s−1) / 2^g .
```

Uniform independent guesses followed by full block sweeps attain
this value on this family. This is the
[diagonal-block argument](crj-lifetime-markers.md) with an additional
three-ticket obstruction when ownership is hidden. No adaptive
adversary against private coins is required.

## Accounting

The [scheduler](../bench/vldb/crj/rectangle_proof/lifetime_visible.py)
keeps row and column prefix lengths and two ledgers indexed by the
opposite partner. The tag on a purchase records the side, opposite
rank, and, for a local ticket, the current strip generation. A corner
tag can be ignored thereafter. When an opposite rank is promoted,
remove its bucket. Later refunds for it no longer affect either arm.
Otherwise each refund is subtracted from the corresponding bucket
and score, with local refunds subtracted from the deferred total.
All refunds follow peak measurement.

To end a strip in constant time, transfer the entire deferred total
to the external score and advance the generation. A bucket's deferred
subtotal counts only if its stored generation matches. This also
handles first acquisition and last refund on the same cell.

With `q` objects and `p` total owner and trigger incidences, the
scheduler does `O(mn+q)` work and needs `O(m+n)` words plus a
constant number per ticket. If the manager stores the incidences,
it can prepare last owners and retirement buckets in `O(m+n+p)`.
At most two checks per trigger incidence are needed for purchase
membership, one during quotation and one at delivery. With indexed
tokens these are direct accesses. A quote still needs access to all
the new sizes in that list. This additional information may be
unavailable for an on-demand search. Retirement costs one update per
owner incidence or a check at each of the two last-owner positions.
These costs assume already addressable cell lists, using an empty
list on an uncharged cell. A sparse hash index adds expected
constant lookup work per visit or quote and `O(p)` words. They do
not remove the `mn` actual requests. The independent verifier instead
rescans the small input and history to check every decision.

## Checks

Run the [independent history check](../bench/vldb/crj/rectangle_proof/lifetime_visible_checks.py)
to regenerate the [receipt](../bench/results/crj-rectangle-proof/lifetime-visible.json).

```sh
python3 -B -m bench.vldb.crj.rectangle_proof.lifetime_visible_checks
```

The check enumerates every legal order for the offline comparison.
It repeats the [general trigger cases](crj-lifetime-shared.md#verification)
with additional random objects, then tries every `3×3` assignment of
empty, unit row-owned or unit column-owned fees. It measures payment
intervals independently, tests both tie conventions and covers the
ownership bit, blind comparison, exact quotes and quotes rounded
down to multiples of three.

| Cases | Profiles | Offline orders | Online paid steps | Quote calls |
| --- | ---: | ---: | ---: | ---: |
| General | 38,552 | 347,106 | 1,245,008 | 198,039 |
| Private | 19,683 | 826,686 | 1,417,176 | 418,176 |

The general cases include 2,121 checks of a quoted item already
bought by an intervening step and 683 opposite-arm comparisons
with positive delayed exposure. Each lower game was checked on
all its local orders and 1,364 pairs of truth and guess strings
through five blocks. The late-owner comparison was checked for
five sizes through `B=1,000`.

The same policies on the nominal
[paired allocations](crj-lifetime-shared.md#a-restricted-storage-comparison)
give the following peaks including the common fixed fee. Two values
show the range over tie choices. The blind and quoted policies happen
to have the same range here. This is conditional accounting on four
archived profiles, with no new engine or allocator measurements.

| Profile | Offline | Bit | Blind | Exact quote |
| --- | ---: | ---: | ---: | ---: |
| Scalar 4×4 | 98,294 | 103,734 | 103,734–105,926 | 103,734–105,926 |
| Scalar 8×8 | 117,278 | 119,310 | 119,310 | 119,310 |
| Scalar 32×32 | 332,878 | 332,878 | 332,878 | 332,878 |
| Proof 32×32 | 632,134 | 632,134 | 632,134 | 632,134 |
