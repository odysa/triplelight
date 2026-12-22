# Direct binary grammar for six RDF orders

The [theory](separable.md) allows an arbitrary common tree with
constant fanout. This **bounded binary implementation** works on
any ascending SPO stream. When a page cannot be represented by a
single tree, every additional tree and all merging work count.
The [one-pass algorithm](separable-build.md) determines a minimum
number of trees per fixed page under the chosen block cap.

```text
Before    axial page → expand values → stable groupings → order

After     sorted SPO → bounded stack → three packed ID streams
                                       + signed interval trees
                                            ↓
                      verified page directory and subject fences
                             ↙               ↓                ↘
                   box counts        direct ID merge     ordered visits
                                                        ↙            ↘
                                                   direct        heap merge
```

The prototype is independent of historical F images. It changes
neither the storage contract nor default behavior. The entry in
[study/separable.rs](../separable.rs) depends only on the standard
library and the common test harness. The [storage implementation](../../grammar/separable/mod.rs)
requires only the contract and standard library. Build at the
root of `bench/vldb/unified/radical` on a 64-bit machine.

```sh
RUSTFLAGS="-D warnings -C overflow-checks=on -O"
rustc +1.100.0 --edition=2021 $RUSTFLAGS --test study/separable.rs -o /tmp/sep-tests
/tmp/sep-tests --test-threads=1
rustc +1.100.0 --edition=2021 $RUSTFLAGS study/separable.rs -o /tmp/sep
/tmp/sep
/tmp/sep build greedy "$SPO" "$NEW_IMAGE"
/tmp/sep open "$NEW_IMAGE"
/tmp/sep check "$SPO" "$NEW_IMAGE"
```

The source is a headerless sequence of little-endian u64 triples.
An incomplete final record or decreasing row fails the writer.
Duplicates are removed, including across page boundaries. Output
requires a fresh file. A failed build may leave an unusable file.
No update, concurrency, recovery, cache, mmap or disk space
admission protocol is implied. Controls `points` and `pairs`
limit tree sizes to one and two respectively. Policy `greedy`
allows up to 64 leaves per tree.

## Two orientation bits suffice

One tree covers a consecutive packet in canonical SPO. Number the
left child before the right child in this order. Every child
occupies one interval in every order. Store three role-leading
streams S, P and O, sorted by SPO, PSO and OSP respectively.
The bit p denotes reversal of the children in PSO and the bit o
denotes reversal in OSP. Define E(X) to mean that the entire
node has a constant ID in role X, tested by checking the run
starts strictly inside that role's interval. The following table
gives every order's reversal test.

| Order | Reverse when |
|---|---|
| SPO | Never |
| SOP | o and E(S) |
| PSO | p |
| POS | p or (o and E(P)) |
| OSP | o |
| OPS | o or (p and E(O)) |

For a coordinatewise nondecreasing split, all six orders agree.
For a mixed split, every coordinate either separates the children
strictly or is constant throughout the node. This follows from
the unique mixed direction vector determined by the six comparisons,
as proved in [the construction note](separable-build.md).
The first nonconstant role of the requested order determines
direction. At a tied P or O, breaking that tie by S first agrees
with SPO. This gives the table. Neither per-occurrence permutations
nor six ordered adjacency copies are needed.

Fix any ordered binary tree on n canonical leaves. If the three
role catalogs each contain n distinct values and the catalogs
are held fixed, the two reversal bits at each split can be chosen
independently. Assign S in canonical order and P and O in their
respective signed traversals. Every role strictly separates the
two children. Every distinct choice changes the rank relation of
some cross pair and therefore changes the set of triples with
that S catalog. This gives 4^(n−1) possibilities even with known
topology, so a worst-case 2(n−1) bits are necessary for the
association beyond the catalogs in a fixed-size encoding. Ties
can substantially reduce the local possibilities. The bound
does not cover arbitrary forests without their boundaries.

## Exact image and instructions

IDs remain opaque, including both endpoints of the u64 domain.
There are T=ceil(N/64) pages. An empty image occupies 24 bytes.
The suffix consists of T+1 little-endian u64 byte offsets
including the end, then u64 row count N and eight ASCII bytes
`TLSG0001`. A page has n≤64 leaves, k packets and h=n−k
internal slots. All subfields below are little-endian.

1. Three bytes encode per-role widths in the low seven bits.
   Each width is the bit length of the difference between that
   role's page maximum and minimum, including width zero. The high bits mark
   sparse commands, all commands omitted, and a single packet.
2. A u64 bitmap marks packet starts, omitted when k=1. Packet
   starts are the same offsets in each role stream. For each
   role store a u64 minimum and a u64 run-start bitmap. Each
   packet starts a fresh run even if the ID is unchanged.
3. For each role X pack one unsigned delta per run, relative to
   the role minimum, in stream order. The next role begins at
   the next byte. Trailing padding bits are zero. Denote the run
   count by r_X and width by b_X. The three lengths total
   L=Σ_X ceil(r_X b_X / 8).
4. Reserve logical command slots in canonical preorder, one per
   internal node. A node's left subtree starts at the next slot,
   its right subtree at the current slot plus the left leaf count.
   A command has that count in the low six bits and signs p,o in
   bits six and seven. A subtree with no reversals at any descendant
   has only zero slots and is read as one implicit sequence. Let
   a be the number of nonzero commands. At a=0 store none. For
   a>0 and a+8<h use a u64 occupancy mask and the a nonzero
   bytes. Otherwise store h bytes including all zero fillers.
   Call this total C. Dense zero fillers are fully charged.

The disjoint `Size` fields sum over pages. Payload is 24+L.
Navigation is 24+8[k>1]+C plus the global 8(T+1) directory.
Framing is three bytes per page plus 16 global bytes. Replicas
are zero. The shared control byte combines topology and signs.
For s stored command slots, the exact split is 6s topology bits
and 2s orientation bits, including any dense fillers. The sparse
mask is additional navigation. There is no claim that the minimum
packet count minimizes bytes. An extra cut can erase many active
ancestors while adding few ID runs.

Construction takes linear work with fixed page size. The streaming
writer uses one page of rows and a per-page stack, node vector,
three lane arrays and packed streams, plus T+1 offsets and vector
capacity slack. The `Index::build` wrapper additionally owns the
whole image. Reopening reads and verifies the page directory, all
ID deltas, padding, command structure, mixed split separation,
strict SPO even across boundaries and exact size. Checking a
monotone subtree uses its three streams directly. Verification is
linear in bytes plus rows with depth at most 63. Opening copies
the validated image once. Corruptions that encode another valid
relation can pass. This format does not authenticate a snapshot.

## Execution and cost boundary

Bounded S ranges restrict the pages by binary search on actual
first and last S values. There is no P or O fence across pages.
A page may be skipped by the minimum and width envelopes. Within a
packet binary search maps each role's inclusive ID window to a
rank interval. Recurse through nodes intersected by its boundaries,
counting covered nodes whole and rejecting disjoint nodes.
Implicit monotone sequences use ordinary interval intersection.
A prefix and a range on its next role select a contiguous slice
in the requested order. Arbitrary boxes only consume the count.
With tree height H and k leaves in a packet, rank clipping visits
O(1+H) nodes because at most six interval boundaries pass through
each depth, plus O(log(k+1)) probes to find the interval endpoints. Navigation
to an individual leaf costs O(1+H). This executable does not use
the asymptotic microtables or general predecessor from the theory.

If the potentially varying roles in the requested order retain
canonical priority, matching slices concatenate directly. That
includes all tails, fixed-P PSO, fixed-O OSP and all SPO visits.
Two tails can thus be intersected by unpacking only their final
IDs, even when their role priorities differ. Other orders require
a heap over nonempty slices, holding one pending row per slice
and one page descriptor per contributing page. Hitting a limit
can leave many decoded but unemitted heads. With M contributing
slices and R emitted rows this adds O((M+R)log(M+1)) heap work
and O(M) temporary space, potentially linear in the relation.
No heap, reconstruction or sorting is needed for counts. A
non-subject query can still touch every page.

The cumulative `Work` meters follow the common contract.

* Nominal reads charge eight bytes for cardinality or starting
  a page range. Each page probe pays 16 directory bytes, the
  complete fixed and optional header, and the sparse mask if
  present. Every unpacked ID pays its intersected bytes including
  repeated and straddling probes. Width zero uses the header.
  Each fetched command pays one byte, including dense zeros.
  Header copies, scalar calculations and transient heap accesses
  do not reread the image. No hardware cache claim follows.
* Every full row constructed is a decode, including each pending
  head before any output. Counting and merging final IDs construct
  no full rows.
* Every heap offer is one sorted and one buffered row. Each cached
  page header is also one buffered position. Direct callbacks,
  iterator state, scalar count accumulation and call-stack frames
  add no queued positions. These counters are logical volumes,
  separate from peak RSS.

The executable compares every ordered row to independent sorts,
each longest tail to its prefix group, endpoint seeks and counts,
self-intersections, three boxes and three seven-result limits per
order. Six Rust tests additionally exercise every subset of a tied
binary cube and three 3×3 planes, independent split DP, 0 to 64
bit widths, repeated IDs, cross-order intersections and malformed
images. The shared test harness supplies 262 additional datasets.
