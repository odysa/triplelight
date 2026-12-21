# When should an exhausted row pay the whole suffix?

This forecast compares one proposed mask rule with the
[combined hash policy](role-fold.md). It keeps the latter's logical
record accounting to isolate the decision rule. It does not price
bytes for packing or predict elapsed time.

```text
Before   final forward end -> length above C(h)+1 -> scan first-hit table
After    final forward end -> length above h+1    -> visit set bits only
         promoted row already exhausted -> check before the first target
```

## Price of the cut

Remove zero-weight occurrences and group each endpoint axis by
demand owner. Include the single empty owner whenever present. If
either count exceeds 128, retain the combined hash policy on both
orientations. Otherwise represent the set of reached demanded owners
by a mask and let $h$ be its population. In particular, two selected
literals in one class still occupy one rank. Clocks and tested literal
IDs remain necessary while the cursor is open.

Let $L$ be the number of remaining selected target slots, including
star identities. At the final forward list end all direct proofs are
complete. The same holds on a promoted source's subsequent row when
that cursor already exhausted on the first source. Fold the rest of
this row if $L>h+1$. In reverse-only search never fold. Each charged
hit tests the unique payer of its owner against the current selected
source and the remaining suffix. As in the [earlier proof](role-fold.md),
pay positive residual cell mass once. No reverse cursor is inspected
and no later event changes.

The former test required $L>C(h)+1$, with $C(h)$ the usable hash
capacity. Since $C(h)\ge h$, every old fold survives. New folds
remove $L-I$ visits, where $I\le1$ counts skipped identities.
Selected target literals are distinct even after promotion. Hence
a new fold strictly lowers visits plus scanned hits, and weakly
lowers that sum plus one per folded row. Even the latter statement
holds if the old scan pays $C(h)$ instead. It counts one unit for
considering a hit or a pair, ignores where they occur in memory and
makes no claim about their relative CPU cost.

This threshold is sharp for the latter price given only $L,h$ and
the possibility of one skipped identity. Give the source $x$ exactly
$h$ outgoing queried edges to distinct sinks, choose Raw and put one
unreachable target first. On star the remaining $h$ target IDs and
$x$ give $L=h+1$ and $I=1$. A forward search exhausts at the first
request. Visiting those $h$ pairs costs $h$, while charging a fold
and its $h$ hits costs $h+1$. An explicit identity lookup could
distinguish that case but has its own charge.

## Independent forecast

The [oracle](role_popcount.rs) runs the **unfolded** selected controls.
It notes the last forward advance in each row. If the cursor ends
exhausted, the slot after that advance is exactly the first possible
cut. Without an advance, an already exhausted cursor implies the
second representative and permits a cut before the first target.
There can be no later advancing pivot on the row. Therefore the
number of checks for a closed row stays unchanged. The oracle
enumerates every residual selected slot and evaluates each literal
and weight separately. The worker can instead enumerate set bits.

The [checker](role_popcount.py) first demands the complete original
event and payment totals at the registered G15 prices. Expand the
new receipt with `variants(lines, frozen)`, where `lines` comes
from one panel here and `frozen` is the same panel in `fold.json`.
The iterator gives the projection, policy and star indicator as
one key, then both owner counts, eligibility, old and new prices.
Each price contains the predicted search, fold charges and skipped
slot decomposition. Stream shares Marks traversal counts with the
old Stream peak. The two deterministic Meeting iteration orders
have their own [probe prices](role-overlap.md). A newly folded visit
cannot reach a meeting probe as its forward cursor already decided it.

```sh
python3 -B -m unittest docs.vldb.test_role_popcount
python3 -B -m docs.vldb.role_popcount
python3 -B -m docs.vldb.role_popcount "$ROW_ROOT" > popcount.json
cmp popcount.json bench/results/role-prefix-panels/popcount.json
```

The last two commands require the pinned [SPO inputs](role-guard-forecast.md).
The tests cover 128 and 129 ranks including a demanded empty owner,
a skipped identity, exact equality at the threshold, a promoted
source with payment on the second row and reversed factor order.

## Frozen totals

The following are predictions. Each ordinary row covers 312 schedules,
all eligible. Each additional row covers 240, with four fallbacks.
Capacity prices usable slots passed to a folded scan. In the mask
branch it counts visited set bits. In the fallback it counts usable
hash slots. It is not allocated memory.

| Inputs | Policy | Visits before | Visits after | Changed | Hits before | Hits after | Capacity before | Capacity after |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Ordinary | Forward | 16,116 | 16,116 | 0 | 4,992 | 4,992 | 12,984 | 4,992 |
| Ordinary | Reverse | 76,404 | 76,404 | 0 | 0 | 0 | 0 | 0 |
| Ordinary | Paired | 30,792 | 30,676 | 20 | 4,308 | 4,340 | 11,364 | 4,340 |
| Ordinary | Meeting | 30,888 | 30,772 | 20 | 4,308 | 4,340 | 11,364 | 4,340 |
| Additional | Forward | 77,350 | 77,290 | 15 | 26 | 46 | 39 | 54 |
| Additional | Reverse | 84,507 | 84,507 | 0 | 0 | 0 | 0 | 0 |
| Additional | Paired | 83,471 | 83,411 | 15 | 16 | 36 | 24 | 44 |
| Additional | Meeting | 83,471 | 83,411 | 15 | 16 | 36 | 24 | 44 |

For each paired policy the 116 ordinary visits saved come from
expanded YAGO label in both partitions (50 each) and the separate
neighbor classes of both YAGO views (eight each). Each such policy
predicts 32 extra folds and 20 extra credits. All additional changes
are on the collision fixture. Its Raw schedules have 131 demanded
owners per side, in both partitions and path forms, and use the old
hash rule. In its other projections, trading more scanned hits for
fewer explicit visits can **increase** aggregate scan capacity even
when every row's combined opportunity charge falls or stays flat.
