# A 16-byte direct register for small factors

The [ordered lookup](role-lineup.md) compares each delivered owner
minimum with the remaining sorted demand ranks. Its Finger variant
saves the lowest position still possible in the current list. This
experiment keeps all lookup and payment rules. It changes only the
physical width of the two masks for small requests.

```text
Before     ranks <= 128 -> two u128 masks, last ID, list position
After      ranks <=  16 -> two u16  masks, last ID, list position
              17 .. 128 -> original u128 arm
                 >= 129 -> combined map for both directions
Replay     same cut -> live cursor count and four simultaneous table prices
                    -> exact header threshold and high water mark
```

## Frozen dispatch

Use the maximum of the two numbers of owner classes in the positive
endpoint factors. Repeated occurrences, star promotion and multiple
selected literals within a class do not create a second owner.
A missing class counts as one ordinal even though no delivery can
register it. Use the same maximum in both directions on Forward,
Reverse, Paired and Meeting. In particular, never choose the smaller
width from just the axis on which the first search happens to run.

For at most 16 ordinals keep the two masks in separate 16-bit words.
Retain all 64 bits of the literal cut. Keep the same list position
and direction policy as Finger. No ID acts as a sentinel. For every
other admitted size keep the original 48-byte cursor field. The
16 jobs above 128 keep the [combined map](role-fold.md) with its
16-byte clock field and separate direct payload.

### Preservation

At a fixed list cut, the previous-list mask contains precisely the
owners registered on completed lists. The recent mask contains
owners first registered on this list. A newly registered owner has
a rank below the selected width. An absent owner has no searchable
rank. Its sentinel maps to the empty bit, including at width 128.
Consequently zero extension before each lookup and narrowing on each
successful registration are exact inverses on all live bits. The
union at list end remains representable and the position resets.
All positive arrivals advance the same literal cut, even when no
rank was issued. These facts give induction over individual events,
including suspension after a selected alias and positive returns
to the seed. A mask width change preserves the candidate set, the
position, every direct verdict, and all fold and lookup operations.
A payable cell keeps its original weight and payer. The logical
record limit continues charging one record per reached owner.

A local Rust 1.100.0 arm64 layout control confirms these sizes
for the fields shown below. The following accounting
uses eight-byte alignment for the last literal, two bytes for the
optional list position and its policy, and sixteen-byte alignment
for a pair of u128 masks. Widths 32 and 64 are counterfactuals only.

| Owner limit | Two masks | Last ID | Position and policy | Rounded header |
|---:|---:|---:|---:|---:|
| 16 | 4 | 8 | 2 | 16 |
| 32 | 8 | 8 | 2 | 24 |
| 64 | 16 | 8 | 2 | 32 |
| 128 | 32 | 8 | 2 | 48 |

## The simultaneous price

Use the same uninstrumented schedule as the [joint observer](role-rank-replay.md).
The preparation buffer reaches capacity $C$ before the first cursor,
with setup peak $A\ge C$ including replacement buffers. For occupied
payload let $A=C$ equal the final number of live selection bytes.
For a fixed header of $h$ bytes and a fixed table layout, let $T_k$
be the largest concurrent table payload observed while exactly $k$
guard cursors were open. The combined price is

$$
P(h)=\max\left(A,\ C+\max_{k>0}(T_k+kh)\right).
$$

An empty walk pays only $A$. This price combines the selection
buffers, live direct headers and the measured table payloads. It
excludes queues, other cursor fields, preparation of graph readers,
the common factor representation, table control bytes, internal hash
resizes, allocator overhead and process RSS. No assumption that a
header occupies dedicated storage in an enclosing Rust struct is
needed to define this charge.

The calculation is exact in this model. At each fixed $k$, the
header charge is constant, so the cut attaining $T_k$ attains the
maximum for that group. Setup and the groups cover the whole
execution. Thus for a budget $B\ge A$ the largest permitted integer
header is

$$
h^*(B)=\min_{k>0}\left\lfloor\frac{B-C-T_k}{k}\right\rfloor.
$$

An empty walk imposes no bound. A negative value means even a free
header is too large. The [observer](role_small_meter.rs) groups
the four table maxima by live cursor count at each transition,
including acquisition, expansion and retirement. Reverse finishes
one column class at a time. Its interleaved simulation charges just
that class. The [ledger](../../bench/results/role-prefix-panels/small.json)
expresses bytes in units of eight. It stores the four prices in the
order given by `fields`, starting with one live cursor. Chronological
witness vectors are disabled.

### Relation to the hash control

At a common cut write $d_i$ for the direct register size of cursor $i$.
Let $D=\sum_i d_i$ for occupied payload or $D=\sum_i C_H(d_i)$ for
usable capacity with the [earlier hash growth rule](role-rank-replay.md).
The map pays $16k+16D$ and a mask pays $hk$, in addition to their
identical discovery and selection payloads. Folded suffix visits
can differ between these two controls. Every removed visit reuses
a completed forward cursor without opening a reverse cursor or
advancing either clock. Removing them preserves the set of cuts
needed to price a maximum. The extra map entries can therefore
be counted on the same retained search.

Width 16 weakly reduces both charges at **every** cut. It need
not strictly lower the peak. At widths 24, 32 and 48 the respective
pointwise tests are $D\ge\lceil k/2\rceil$, $D\ge k$ and $D\ge2k$.
For capacity, contributions start at three slots per nonempty map.
Having at least $\lceil k/6\rceil,\lceil k/3\rceil,\lceil2k/3\rceil$
nonempty maps suffices respectively. The peak test can still pass
when a particular cut fails. Its exact threshold follows by inserting
the map peak as $B$ in the preceding display. This is a retrospective
price and would require the other cursor profiles in advance.

### Boundary controls

The [independent fixture](role_small_boundaries.py) includes $m$ equal
to each width limit, that limit minus one, and that limit plus one.
Give one source $8m$ private neighbors and links to the next $d$
of $m$ targets after the first, with $d=0,1,2$. Tag all terms by
private self edges under a second predicate. The first, unreachable
target forces a complete forward search. This creates $1+8m+d$
visited origins and a single growing cursor with $d$ demanded owners.
Its large discovery table exceeds the setup peak under either
layout. The exact occupied threshold is $16(1+d)$. The capacity
threshold is 16 if $d=0$ and 64 otherwise. Thus no constant header
larger than 16 can dominate the map over all inputs, even in the
32- and 64-owner cases. The fixture is separate from the main
forecast. Its cases above 128 price hypothetical registers only.

## Forecast on the 46 inputs

The `small` worker should use the same plan, image and query
packet as Finger in each slot. Change the guard name, charge the
selected header once per open cursor, and leave all lookup and
fold fields and the logical peak unchanged. With no cursor the
reported header and header increment are both zero. The reported
selection peak is $\max(A,C+hk_{\max})$. Hash iteration can still
change meeting probes within the [prior interval](role-rank-replay.md).
The four simultaneous prices are independent observer outputs. They
cannot be recovered by adding the worker's separately reported peaks.

| Slots | Requests | Starts a cursor | Smaller selection peak than Finger | Smaller combined capacity than Finger | Lower / same / higher combined capacity than map |
|---|---:|---:|---:|---:|---:|
| Ordinary, 16 owners | 1,248 | 1,248 | 624 | 1,144 | 1,144 / 104 / 0 |
| Supplementary, at most four owners | 752 | 704 | 689 | 704 | 584 / 168 / 0 |
| Supplementary, 128 owners | 192 | 192 | 0 | 0 | 168 / 0 / 24 |
| Supplementary, 131 owners | 16 | 16 | 0 | 0 | 0 / 16 / 0 |

The 24 regressions against the map occur on Forward for the
`role-end` and `joint-end` inputs. They retain the larger mask.
For example, `role-end` Stream star needs 12,496 bytes against
12,464. For occupied bytes, 144 of the 192 requests at width 128
exceed the map. No request in the small dispatch does.

On sixteen ordinary requests, adding the maximum live header
charge to the maximum table capacity overstates the combined
peak. On `role-expanded-neighbors` Raw Paired star, $C=1,280$.
The largest table payload is 2,400 with 16 cursors. With 17
cursors it is only 1,952. The combined charge peaks at
$1,280+2,400+16\cdot16=3,936$, versus 3,952 from independent
maxima.

No factor in the registration has maximum width 17 through 127.
The following sensitivity changes the header charge alone on
inputs with live masks. A fit means the resulting peak is no
larger than the map peak. The two central columns price the
32- and 64-bit layouts if their rank limits suffice. No smaller
representation is assumed for width 128.

| Class | Metric | 16 bytes | 24 bytes | 32 bytes | 48 bytes |
|---|---|---:|---:|---:|---:|
| Ordinary | Capacity | 1,248 | 1,248 | 1,248 | 1,248 |
| Ordinary | Occupied | 1,248 | 1,248 | 1,016 | 488 |
| Small supplementary | Capacity | 704 | 584 | 584 | 536 |
| Small supplementary | Occupied | 704 | 584 | 536 | 85 |

The comparison excludes the [alternative without a saved cut](role-threshold.md).
It would replace the literal register with a separate delayed-slot
rule and charge extra comparisons at delivery. No such change
enters the forecast.

## Replay

```sh
rustc +1.100.0 --edition=2021 -Dwarnings docs/vldb/role_small_layout.rs -o "$OUT/layout"
"$OUT/layout"
python3 -B -m unittest docs.vldb.test_role_small
python3 -B -m docs.vldb.role_small_boundaries
python3 -B -m docs.vldb.role_small
python3 -B -m docs.vldb.role_small "$ROW_ROOT" > small.json
cmp small.json bench/results/role-prefix-panels/small.json
```
