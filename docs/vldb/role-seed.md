# When a search root needs a table entry

A [minimum witness](role-reuse.md) removes a whole set of
literal IDs. It also changes the width of a discovery entry.
In particular, a fresh, nonempty root can pay 24 bytes instead
of 16 before it has witnessed anything. An active cursor already
knows this root. We can count it as visited immediately and defer
the table insertion until a **positive arrival at its class**.

The [frozen forecast](../../bench/results/role-prefix-panels/seed.json)
compares strategies under Meeting, the paired policy that can
stop at a common positive ID. Use the same support, retirement,
axis order and alias exposure as the [G11 grid](role-reuse.md).
Predictions for the new methods were fixed before testing them.
The G11 controls were already running. We model occupied bytes,
a conditional capacity price and logical records separately.

```mermaid
flowchart TB
    subgraph prior["Before · seeded discovery"]
        K[Live root] --> M[Reserve a discovery entry]
        A[Positive arrival] --> M
        M --> R[Only read after a positive arrival]
    end
    subgraph now["After · delayed insertion"]
        B[Live root] --> F[Cursor field]
        F --> D[Suppress duplicate expansion]
        H[Positive arrival] --> T[Update table by class]
        T --> D
        T --> W[Read minimum for meetings]
    end
```

## Exact transfer

For one active cursor at an arbitrary cut write

- $D$ for the number of visited expansion keys, including the root,
- $L$ for the number of distinct positive arrival IDs,
- $e$ for the indicator that the common empty key is in the
  discovery set, and
- $r$ for the indicator of a **live** root still lacking a positive
  arrival at its expansion class.

Here live means a represented key. In Raw every term has an
identity key, even if its list is empty. In a class projection
the live test is global to the direction, over all predicates.
A projected empty root still incurs its ordinary discovery
charge. In Cells, Marks and Stream, a subsequent globally empty
continuation is omitted. The G11 discovery map has $h=D-e$
nonempty entries.

**Delayed insertion.** Keep the seed as a field of the cursor.
Use the presence of a live key in the map to signify a positive
arrival in that class. A key is visited if it is the seed, a live
map key or the visited empty key. Keep the same empty-key flag
as in G11. On a hit, compute all first-visit and direct-credit
conditions before changing membership, then update the least
positive ID and its opposite key. Replacing the seed field's
implicit membership by its first map entry adds no queue entry.
The cursor can test membership in either direction, including
at a previously paused cut.

By induction on events the visited set is unchanged. The table
is exactly the G11 map with its unread live seed omitted. Each
new live entry has a positive ID, and each such ID belongs to
one expansion class. Hence the map size $M$ satisfies

$$
             M=h-r\le \min(D,L).
$$

The [least-witness lemma](role-reuse.md) and every direct test
therefore give the same decisions. The argument applies at each
cursor, so independent suspensions and releases are allowed.
For `+` a seed alone provides no path. For example, with
$0\to1$ and $1\to1$, the first positive arrival from $0$
is literal $1$ in the source class of $0$. The new entry holds
$1$, although the class leader is $0$. A direct terminal test
still uses the *incoming* role of $1$. Reversing both edges
and both bags exercises the other orientation. For `*` keep
the original active-term diagonal and remove its identities
from the residual weights [as before](role-support.md). No
free identity inserts a positive entry.

The `seed` variant retains the old discovery charge $D$.
The `late` variant charges $D-r$ instead. The cursor record
and the initial FIFO record are still charged in full. Charge
one additional record on the first return of a live class,
including the sibling example above. Use the actual charge on
release. For identical direct policies the live record difference
is the sum of $r$ over active cursors, even during alias exposure.
All results are for executions with a sufficient cap. Refused
executions may stop at different points. A loop at the root
can make the two peaks equal.

## Occupied bytes and capacity

Count entries in discovery, standalone literal and direct tables.
Price a key of type `Option<u64>` at 16 bytes, a term ID at eight,
and a triple of key, literal and opposite key at 24. These widths
are checked on the measured platform. Count the empty flag, root
fields, epoch stamps, queue, active lists and table headers outside
this meter. Bucket metadata, allocator rounding, rehash overlap
and peak resident memory also lie outside it.

**One map.** Discovery plus literals occupy $16D+8L$ bytes in
the separate design and $24h$ in the original minimum design.
The excess in the latter is at most $8r$, tight for a fresh live
root. Delayed insertion gives the pointwise bounds

$$
  24M \le 16D+8L,\qquad
  24C(M)\le16C(D)+8C(L).
$$

The second inequality holds for **any common nondecreasing**
capacity rule $C$ on these append-only per-cursor tables.
Both follow from $M\le\min(D,L)$. They carry through summation
over concurrent cursors and taking maxima over cuts. The occupied
comparison extends to an identical direct policy when it retains
the same keys. Adding direct-table capacity requires a separate
argument about how those tables grow and expire.

On the development host, a [small check](role_seed_capacity.rs)
with `rustc 1.100.0` found these capacities at each append-only
size through 8,192 for all three types, 24,579 observations in
total. The largest discovery and literal sets per cursor in the
Meeting forecast each contain 8,133 elements.

$$
C(0)=0,\quad C(1..3)=3,\quad
C(n)=7\cdot2^{\lceil\log_2(n/7)\rceil}\quad(n\ge4).
$$

These are observations. The public Rust interfaces for
[HashMap](https://doc.rust-lang.org/std/collections/struct.HashMap.html#method.capacity)
and [HashSet](https://doc.rust-lang.org/std/collections/struct.HashSet.html#method.capacity)
describe how much the collection can hold before reallocation.
They do not require this growth curve.

**Direct tables.** Direct keys can expire. For current size
$d$, largest live size $p$ so far and cumulative successful
insertions $z$, use the following conditional interval in entries.

$$
 \max\{d,C(p)-(z-d)\}\ \le U\le\ C(z).
$$

We assume the table starts empty, uses the same nominal growth
levels, never shrinks or reserves explicitly, and reaches a new
level only after at least as many total insertions as a fresh
table would need. The nominal level is then at least $C(p)$ and
at most $C(z)$. Assume a deletion can leave at most one unusable
slot and stale slots have no other source. There have been $z-d$
deletions and $d$ live entries must fit. This proves the interval
under those assumptions. The point forecast uses $C(p)$.
Different slot histories or a different library may change the
outcome. Apply this price independently to each live cursor
before taking the peak. Direct and discovery peaks may occur at
different cuts.

## Two smaller representations

**Recovering both fields from a key.** In Raw or with joint
classes, each delivered ID $x$ with live expansion key $k$ has
terminal key $k$. This follows by identity in Raw and equality
of the two nonempty roles in the joint refinement. Every list
that contains a positive ID in a terminal class contains its
leader. The lists are ascending and the masks retain every
terminal leader. Thus in either orientation the first positive
arrival of the live class has $(x,\mathrm{terminal})=(k,k)$.
No subsequent event can lower that minimum. Recover both fields
from $k$ and store only a set of 64-bit positive keys. Together
with the separate seed rule the discovery prices become $8M$
and $8C(M)$.

There are two boundaries to this deduction.

- On a joint image the class directory covers both roles. The
  reader's `role` lookup still returns no key in an orientation
  with no incident edges. See `bench/vldb/unified/hybrid/reach/mod.rs`
  at measured source `7c93e4f2`.
  For $s\to t$ with $t$ a sink, $t$ is a positive terminal hit
  with no forward continuation. Different such hits still need
  individual direct credit, either explicit or through an epoch.
  An empty term discovered as a continuation cannot witness an
  interior meeting because the other direction would require
  an edge in its missing orientation.
- In separate roles a positive class minimum may be smaller
  than a different terminal leader. Let $a<b$, with
  $s\to a,b$, $u\to b$ and $a,b\to t$. The two siblings have
  equal outgoing and unequal incoming neighborhoods. From $s$
  both terminal leaders arrive, yet the minimum in their sole
  common continuation class remains $a$. Testing direct reach
  of $b$ by looking only at its literal minimum would fail.
  The reverse example is obtained by transposing all edges.

**Immutable split.** For a new positive live class store just
its key in a set if the first witness is $(k,k)$, even when the
roles are separate. Otherwise place it in the full map. Membership
tests consult both stores. The first kind never needs to change
and the second stays in the map even if a later decrease makes
its witness $(k,k)$. This rule permits no migration. Use the
same minimum and opposite-owner test whether visiting an
implicit or explicit value.

For $c$ canonical entries and $a=M-c$ exceptions the new
occupied cost is $8c+24a\le24M$. The usable capacity price
$U=8C(c)+24C(a)$ obeys the sharp bounds

$$
 U\le \tfrac43 \cdot24C(M),\qquad
 U\le \tfrac76 \cdot24C(M)\quad(M\ge4).
$$

The first bound uses monotonicity alone. For the second, the
smaller table holds at most $\lfloor M/2\rfloor$ entries. For
$4\le M\le7$ its capacity is at most three. Above seven, the
smaller capacity is at most half by geometric rounding. The
larger table is at most $C(M)$. Giving the larger capacity to
the wider type proves the second bound.

The bounds are attained for $(c,a)=(1,1)$ and $(4,8)$ respectively.
A single source points to $M$ vertices. Give each vertex a unique
private outgoing child. Partition the vertices into $c$ nonempty
groups and give each group a private predecessor under a second
predicate. In the completed first source list all continuation
keys are distinct and precisely the $c$ incoming leaders have
a canonical witness. The source seed still has no positive
return. Thus these counts occur at actual cursor cuts.
This proof concerns per-cursor discovery capacity. Its ratio
also bounds sums over matching cuts and therefore peak prices,
but need not be attained in a full query.

## Frozen predictions and reproduction

Keep the `minimum` variant's explicit direct credits for methods
starting with `min`. Keep the `epoch` variant's outer stamp and
inner direct-credit rules for methods starting with `epoch`.
Each comparison below uses its own direct policy on both sides.

| Suffix | Live discovery storage | Charge per cursor, excluding other records |
| --- | --- | --- |
| `seed` | One map with positive keys only | $D$ |
| `late` | Same map | $D-r$ |
| `unit` | Key set under Raw or joint, otherwise `seed` | $D$ |
| `split` | Immutable set and map | $D$ |

For the 26 graph and partition panels with six projections each,
the new seed placement reduces peak occupied bytes on all 156
under either direct policy. This includes 35 cases where the old
minimum design with explicit credits exceeded the separate
baseline and 12 where its epoch counterpart exceeded it.
Charging late strictly lowers all 156 predicted record peaks
under either policy. The same two comparisons are strict in
all 48 stress cases, four inputs with both partitions and six
projections each. This strictness is empirical. For example the
root loop in the tests ties on logical records.

The scalar shortcut lowers occupied peaks on 91 main cases
under each direct policy. The split improves occupied peaks on
152 cases with explicit direct credit and 151 with epochs.
Its discovery capacity improves on 143, ties on five, and rises
on eight. All eight regressions occur on the separate-role YAGO
subClassOf packets, in both encodings under Coalesced, Cells,
Marks and Stream. The measurement unit is the maximum per
individual run. Do not interpret a sum of peaks as a working
set.

The [one-pair separation](role-reuse.md) has $k=128$ in the
following Marks forecasts. All methods give mass one and 129
events in each direction. Triples below give peak records,
occupied table bytes and capacity bytes, in that order.
This pair owes no direct credits.

| Variant | Separate roles | Joint classes |
| --- | ---: | ---: |
| Baseline | 280 / 2,160 / 3,680 | 1,042 / 6,224 / 10,752 |
| Minimum | 22 / 144 / 144 | 784 / 6,240 / 10,752 |
| Minseed | 22 / 96 / 144 | 784 / 6,192 / 10,752 |
| Minlate | 20 / 96 / 144 | 782 / 6,192 / 10,752 |
| Minsplit | 22 / 32 / 48 | 784 / 2,064 / 3,584 |

Use the same snapshot directory as the support simulation.
The ledger comparison checks both quoted support and discovery
prices. The tests also regenerate eight stress panels and
exercise two nonleader seed returns, empty seeds and a loop.
None of the 204 sampled runs had a return through a different
literal from its expansion leader.

```sh
python3 -B -m docs.vldb.role_seed
python3 -B -m unittest docs.vldb.test_role_seed
rustc --edition=2021 -O -Dwarnings -C overflow-checks=yes \
  docs/vldb/role_seed_capacity.rs -o /tmp/role-capacity
/tmp/role-capacity
python3 -B -m docs.vldb.role_seed --compile /tmp/role-seed
python3 -B -m docs.vldb.role_seed /tmp/role-seed "$SNAPSHOTS" \
  | cmp - bench/results/role-prefix-panels/seed.json
```
