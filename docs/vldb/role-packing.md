# Packing the order of positive arrivals

The [deterministic scan](role-overlap.md) needs both exact membership
and the order of first positive arrival, independently for each live
cursor. Can the two structures together stay within the payload budget
of the previous unordered set? For every recorded endpoint in the
46-input study the answer is yes, including growth, under the usable
capacity model below. An out-of-domain ID can break the budget.

```text
Before   insert 64-bit literal -> membership set
                             -> append to separate 64-bit order

After    check lossless width -> test membership once before insertion
                              -> if full, copy order BEFORE replacing index
                              -> insert into set and append to order
         first wide arrival   -> decode in order, widen this cursor once
```

## Which bits survive?

For a literal ID $x$ keep the high four and low 28 bits.
Accept only if all 32 intervening bits are zero. No two accepted IDs
have the same packed value. The test is per ID, including ID zero.

```text
fits(x) = (x & 0x0fff_ffff_f000_0000) == 0
pack(x) = ((x >> 60) << 28) | (x & 0x0fff_ffff)
wide(y) = ((y >> 28) << 60) | (y & 0x0fff_ffff)
```

Compute shifts in a type wide enough for the result. A lookup for an
unrepresentable ID in a narrow set always misses. This still counts as
one logical membership call in the order comparison. Only inserting
such an ID widens a cursor. A packed ID compared against a wide set
is decoded first. On promotion preserve every previous ID in order.
The extra width never changes a literal, an endpoint multiplier, or
the rule choosing which set to scan. In particular a seed is still
absent until an actual positive arrival.

The OR of **all** subject and object IDs bounds the required bit
positions, independently of the predicate sampled or selected starts.
A symbol with an empty continuation still matters. The
[receipt](../../bench/results/role-prefix-panels/packed-literals.json)
records this OR and the number of distinct endpoint IDs for each
input. In a production migration strategy there is no need to scan
the image for admission.

| Rows | OR in hexadecimal |
|---|---|
| Synthetic ten million | `000000000007ffff` |
| Citations | `1000000000007fff` |
| Ontology | `100000000000ffff` |
| Compact YAGO | `300000000003ffff` |
| Expanded YAGO | `30000000000fffff` |
| Supplemental, union | `00000000000003ff` |

These values also fit four high and twenty low bits. A three-byte
array on each side would use $6C$ bytes at matched capacities, or
$7C$ for a four-byte hash key and a three-byte order entry. This is
a possible extension. No packed comparison or hashing time is inferred.

## Capacity contract

Count occupied and usable *element payload* of positive literal sets
and their order vectors. A peak is simultaneous over all live cursors
within a request. Charge the order vector even when it stores the same
numeric value as a set entry. Other tables, hash control bytes and
unused physical buckets beyond reported capacity, allocator slack,
cursor and vector headers, temporary scalar registers, and the graph
image are separate. This model also excludes an allocator retaining
a logically freed block. The count is neither a resident-memory bound
nor an end-to-end worker reservation.

Let $C(n)$ be the reported capacity after $n$ distinct arrivals.
The checked curve starts at zero. Its positive capacities are
$3,7,14,28,\ldots$ and it grows only when the old table is full.
Use the same usable capacity for the accompanying order vector.
All widths share this curve in the standalone checks on rustc
1.100.0. Neither [HashSet](https://doc.rust-lang.org/std/collections/struct.HashSet.html#method.with_capacity)
nor [Vec](https://doc.rust-lang.org/std/vec/struct.Vec.html#guarantees)
promises this exact curve across releases. Verify reported values
when applying the calculation to another build. Insertion-ordered
sets such as [IndexSet](https://docs.rs/indexmap/latest/indexmap/set/struct.IndexSet.html)
are established. The question here is the simultaneous storage needed
by this pair of literal representations on a fixed traversal.

A distinct-insertion curve requires a membership check *before* asking
a full table to insert. On this toolchain, repeating an existing ID
in a three-element set with capacity three returned false from
`insert` and increased reported capacity to seven. The
[observer](role_packed.py) guards inserts explicitly. The earlier
order oracle called `insert` directly. All 20,744 resumed-scan
capacities in its journal agree with $C(n)$ and the new replay
requires each complete original journal to match, including misses.

### Steady and temporary payload

A narrow cursor with $n$ distinct positive arrivals consumes $8n$
occupied and $8C(n)$ usable bytes, exactly the unordered 64-bit set.
Appending to a normal independently growing vector is insufficient
to prove this. For instance the first arrival can reserve three
table slots plus four vector slots, costing 28 bytes against 24.

Let $C$ and $C'$ be the old and new capacities of one cursor at
growth. A fresh-growth operation can proceed as follows.

1. Check that the key is new. Price the next capacity and reserve
   the operation before publishing a result.
2. Allocate a new dense vector of capacity $C'$. Copy the old
   entries, converting width when necessary. The old index is
   still live.
3. Drop the old vector and old index. Build the new index from
   the new vector. Insert the arriving ID into both structures.
   A failed allocation must not publish a partial query result.
   Reconstruct from the retained dense sequence or abort this
   attempt and restart from its frozen demand. This result assumes
   no concurrent observer of the temporary index.

The intermediate payload for narrow growth is $4(2C+C')$, at most
$8C'$ since $C'\ge2C$. The final index and vector consume $8C'$.
The result includes the old logical table payload while it is
needed. Ordinary wide growth doubles both costs and preserves
the inequality. For a narrow-to-wide lift the intermediate cost is
$8C+8C'\le16C'$, since a lift never shrinks capacity. A same-capacity
lift therefore also fits. Concurrently unchanged cursors add the
same cost to both sides. Taking the maximum over operations proves
equality of the staged and steady high-water marks.

Growing the hash first, then allocating the vector, can instead use
the new final payload plus the old vector. The earlier index
replacement fits this charge because the old capacity and width
do not exceed the new ones. Retaining both old structures until
both replacements are populated adds the entire old payload.
The receipt prices these distinct choices as `staged`, `hash_first`
and `hold_old`.

### How much gets copied?

Without a lift, after $n$ insertions the exact number of previously
stored keys copied during growth is

$$
 B(n)=\max(0,C(n)-4).
$$

At capacity three the sum is zero. At seven it is three. Every
later doubling adds the entire former capacity, preserving the
formula. If a first wide ID arrives at insertion $j$, add $j-1$
exactly when $C(j)=C(j-1)$. Otherwise that copy is already included.
At most one conversion occurs per cursor. If rebuilding the index,
there is one reinsertion per copied key. Fresh arrivals cost separate
insertions. The byte count `copied_bytes` uses the destination vector
width at each move.

The movement bounds $B(n)<2n$ and $B(n)+(j-1)<3n$ for positive $n$
are asymptotically tight. Starting at any filled $c=7\cdot2^p$,
take one extra key for $2n-6$ moves with no additional lift cost.
Take two extra keys and make the last the first wide ID for $3n-9$
moves. The inequalities sum over independent cursors without charging
a released prefix again.

## Independent forecast

The [Rust observer](role_packed.rs) tracks each fresh arrival and
release on the frozen Meeting traversal. Its aggregate fields use
the same 552 trials, both directions, projection order and retirement
as the scan registration. Insertion order and newest-first use
identical space in this model. For every trial the observer checks
the complete scan journal against the registered
[overlap packet](../../bench/results/role-prefix-panels/overlap.json).
The base traversal reads sorted triples and never imports the worker.
All values are forecasts. No native timing is used.

| Input pool | Trials | Set alone | Set and default 64-bit vector | Packed staged | Hash first | Hold old |
|---|---:|---:|---:|---:|---:|---:|
| Ordinary | 312 | 517,888 | 1,026,816 | 517,888 | 525,056 | 532,224 |
| Supplemental | 240 | 232,960 | 499,200 | 232,960 | 233,408 | 233,856 |

Cells are separate column maxima in bytes. The default-vector column
is steady. Its corresponding vector growth bound reaches 1,026,816
and 500,224 bytes. On the ordinary pool, using two 32-bit structures
but leaving default vector growth would exceed the old set's usable
peak in 242 requests and reduce it in 70. At matched capacities,
hash-first growth exceeds the steady peak in 288 ordinary and 100
supplemental requests. Staging ties the old set's payload for every
trial. The ordinary requests together insert 2,781,532 distinct
per-cursor literals. The 26,160 growth operations including initial
allocation move 4,127,556 old keys, or 16,510,224 vector bytes.

### Outlier sensitivity

To test the domain limit without changing any ordering, designate
a suffix of the sorted distinct graph endpoint IDs as wide. An
equivalent relabeling sets bit 32 for every ID in that suffix. On
the registered domains this preserves all endpoint comparisons,
including across tags, and all equality classes. Relabel predicate
occurrences consistently if they share a term. This is a symbolic
test of widths. It does not build another dictionary or change
the frozen physical images.

| Ordinary suffix | Requests with lift | Cursor lifts | Old keys at lift | Peak staged bytes |
|---|---:|---:|---:|---:|
| None | 0 | 0 | 0 | 517,888 |
| Largest ID only | 24 | 24 | 120,460 | 632,576 |
| From rank $\lfloor N/2\rfloor$ | 200 | 3,214 | 395,880 | 1,035,776 |
| All IDs | 312 | 7,412 | 0 | 1,035,776 |

Ranks are zero-based among $N$ distinct graph endpoints. A lift counts
even at the first insertion, when no keys need copying. The largest-only
case is the important negative control. One exceptional term can make
the full membership and order tables of a large cursor wide. A design
with sparse exceptions needs its own membership, order and migration
accounting.

## Verification

```sh
python3 -B -m unittest docs.vldb.test_role_packed
python3 -B -m docs.vldb.role_packed
rustc --edition 2021 -O -Dwarnings -C overflow-checks=yes --test \
  docs/vldb/role_pack_check.rs -o /tmp/check-literal-order
/tmp/check-literal-order --nocapture
python3 -B -m docs.vldb.role_packed "$ROW_ROOT" > packed-literals.json
cmp packed-literals.json bench/results/role-prefix-panels/packed-literals.json
```

The first four commands need only public files. The last two require
the registered snapshots. The [standalone allocation tests](role_pack_check.rs)
check all tags, every single forbidden bit, capacities through 131,072
keys for three-, four- and eight-byte entries, and distinct membership
and exact order after every possible first lift through 257 insertions.
The [independent arithmetic checks](test_role_packed.py) cover every
lift through 1,024 and larger boundary cases. They verify the movement
formula and simultaneous old/new payload inequalities separately
from the graph replay.
