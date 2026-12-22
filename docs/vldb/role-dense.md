# Pricing cursor positions in dense arrays

A [sealed cursor](role-terminal.md) returns its search body once
its queue empties. Can we avoid even the per-owner key and box?
We replace only how cursors are located. This is a counterfactual
on previously registered searches. It does not measure a native
implementation, allocator usage or time.

```text
before    owner key -> hash entry -> pointer -> live body
                          | closed -> reached owners
after     owner rank -> active position -> body and direct register
                    \-> closed position -> reached owners
          position -> owner rank           repairs on removal
```

## Four lanes

Bound both axes by 128 owners, including the absent class.
Keep one dense array of live cursors and one of closed masks
per direction. On the corresponding factor axis, add four
one-byte lanes to each existing owner slot. Two map owner rank
to position, one in each array. Two give the inverse maps,
indexed by position. Use 128 for a missing entry. Position zero
and every term ID remain available. A slot holding an eight-byte
ID, presence, sorted rank and encounter rank plus these lanes
needs 15 bytes, still 16 under eight-byte alignment. This
assumes the owner slot exists on both sides and lanes use
one-byte storage with no additional alignment or borrow flags.
An implementation must check its concrete layout.

Only one of the two positions may be set. Start a search by
appending and writing both directions of the mapping. On removal
fill the hole from the tail if needed, repair that owner's two
entries and invalidate the removed owner's forward lane and
former tail's inverse lane. The tail case omits the move.
On exhaustion remove from the active array and append the
reached-owner bits to the closed array. No pending lower
literal remains after the last list end. A closed cursor's
direct answer suffices for every future pivot, including a
promoted endpoint. The independent [selection rule](role-guard-forecast.md)
still owns identity and multiplicity. Retire an outer owner
after its final occurrence.

At a common cut let $p$ be present, $a$ active and $c=p-a$
closed. Write $H=8,16,32$ bytes for the direct register at
maximum axis widths 32, 64 and 128. A live body costs 336.
The occupied payload difference in bytes is exact.

$$
(336a+(H+24)p)-((336+H)a+(H/2)c)=24p+(H/2)c.
$$

Price initialized payload, usable reserved payload and overlap
on buffer replacement separately. Exclude constant container
headers, stack temporaries, allocation metadata and growth inside
the discovery tables. One local closed mask suffices across an
active removal and closed append. Release discovery payload
before appending that mask. Retain array capacities to query
end. Pay both old and new buffers during growth and copy all
previously occupied elements. No in-place growth is assumed.

## Simultaneous cuts

The [raw observer](role_dense_trace.rs) uses the independent
ordered search from [the guard model](role_guard_prices.rs).
It checks every original traversal counter, including weighted
answers, against the selected control. It replays full ordered
pivots even where a later implementation [folds a suffix](role-fold.md).
Those extra accesses do not change any array or discovery state.
Reverse groups requests by reverse owner, preserving original
order within each group.

A new segment begins at each opening, closure or retirement.
The first and highest occupied and usable discovery costs within
that segment suffice. Every discovery charge is nondecreasing
between these transitions. An advancing pair can close on either
side only in its final round. Recover the state immediately before
that round, then apply forward and reverse in order. This captures
even a forward refund preceding the reverse delivery. For example,
the transient price in a segment with capacity $A$, discarded
buffer $B$, first discovery reserve $u$ and peak $v$ is
$A+\max(v,u+B)$. For the complete reserve add the selection
capacity and take the maximum with its setup growth.

In the [trace](../../bench/results/role-prefix-panels/dense-trace.json.gz),
each row begins with mode, policy, star bit and two axis widths.
Each following group gives the transition code and the first
occupied, first usable, peak occupied and peak usable discovery
pressures in eight-byte units. Code zero initializes an empty
state. Otherwise the code is $256(1+2o+d)+r$, with $o$ the
zero-based operation in opening, closure, retirement order,
$d$ the direction bit and $r$ the owner rank in first positive
factor encounter order. Marks and Stream have the same logical
state transitions and are counted separately.

## Results

The [replay](role_dense.py) matches the sealed forecasts at
every eligible setting for peak counts, occupied and usable
discovery, cursor payloads, overlapped map growth and joint
peaks with discovery. There are 1,248 ordinary and 944
supplemental settings. The other 16 exceed the width limit
and retain the previous algorithm.

Clip starts at one and doubles up to the axis width. The
four-slot model starts at four and doubles without clipping.
Full reserves an entire axis per array on first use. Exact
adds one slot at a time. Oracle reserves each array's maximum
on its first append. Exact minimizes reserved capacity at every
cut among retained arrays, since each array already needs its
own running high water. Oracle minimizes peak transient cursor
payload alone because all four high waters coexist at the end
and it never needs a replacement. These statements do not
extend to dropping unused buffers.

The table sums per-request peaks in bytes. Increases compare
a request against its sealed counterpart. Joint includes
selection and discovery at aligned cuts, without cursor buffer
replacement overlap. Cursor transient includes that overlap.

| Ordinary arm | Cursor reserved | Cursor transient | Transient increases | Joint reserved | Joint increases | Growth copies in bytes |
|---|---:|---:|---:|---:|---:|---:|
| Sealed | 1,584,448 | 1,667,584 | — | 442,992,896 | — | — |
| Clip | 1,329,712 | 1,752,768 | 408 | 442,754,992 | 72 | 679,648 |
| Four-slot | 3,004,736 | 3,274,048 | 1,248 | 444,429,248 | 1,248 | 404,480 |
| Full | 10,176,288 | 10,176,288 | 1,248 | 451,597,664 | 1,248 | 0 |
| Exact | 1,295,440 | 1,917,952 | 408 | 442,720,080 | 48 | 3,762,752 |
| Oracle | 1,295,440 | 1,295,440 | 0 | 442,723,008 | 48 | 0 |

Occupied cursor peaks decrease on all ordinary settings,
from 1,426,240 to 1,285,280 bytes in aggregate. Clip still
raises reserved cursor peaks on 24 and joint peaks on 72.
Even Exact raises 48 joint peaks on the YAGO location panels.
In the expanded role panel with Raw projection it pays 3,272
against 3,216 for Paired and 3,744 against 3,688 for Meeting,
for both path forms. The problem is retaining inactive storage
when discovery demand rises elsewhere.

Clip on supplemental settings lowers the occupied sum from
3,274,016 to 2,847,484. The 48 cases with no open cursor
tie. Cursor transient sums fall from 4,238,656 to 4,066,592
despite 126 increases. Growth copies 2,381,556 bytes, compared
with 149,855,988 under Exact.

Count movements on top of growth. Ordinary settings require
368 tail relocations moving 126,592 bytes, 156,288 initialized
lane bytes and 169,232 lane updates. Supplemental settings
need no relocations, 108,608 initialized bytes and 94,552
updates. The [ledger](../../bench/results/role-prefix-panels/dense-results.json)
also records pushes and breaks down totals by policy.
Actual memory traffic, lookup time and query completion
remain unmeasured.

## Replay

```sh
python3 -B -m unittest docs.vldb.test_role_dense
python3 -B -m docs.vldb.role_dense > dense-results.json
cmp dense-results.json bench/results/role-prefix-panels/dense-results.json
```

To reproduce the transitions from the registered raw graph
inputs, use the same root as the [guard replay](role-guard-forecast.md).

```sh
python3 -B -m docs.vldb.role_dense_trace "$ROOT" > dense-trace.json
gzip -dc bench/results/role-prefix-panels/dense-trace.json.gz | cmp - dense-trace.json
```
