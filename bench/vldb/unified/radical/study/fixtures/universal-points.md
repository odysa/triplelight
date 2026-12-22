# All six orders within the point opening allowance

This experiment extends the [PSO sweep](sweep-pso.md) to SOP and OSP.
It uses the same image and typed `PointIndex` as [native points](native-points.md).
Every full comparison uses a separate fresh open. With N actual rows
and W = ceil(N/64), each sweep needs at most 8W bytes of temporary
vectors. This is the scratch ceiling already required for opening.
Vector limits exclude process overhead and the sink. Run one order
at a time. A concurrently active second consumer needs its own budget.

```text
Earlier    SPO / POS / OPS direct      PSO / SOP / OSP per-stream heaps
                     │                           │
                fixed scratch               16S or 24P B

Now        SPO / POS / OPS direct      PSO / SOP / OSP derived
                     │                           │
                fixed scratch             one vector ≤ 8W B
                                         heap ⇆ membership mask
```

## Two invariants

Let y be a PO label, x a subject, i a local SPO slot and j a POS slot.
The permutation maps j to i. Each label's j interval increases strictly
in i. Any one subject can meet a label only once. The OP directory
maps a position z in object-major label order back to y. The image
checks these invariants before traversal.

**Grouping by object.** For a fixed object, restricting the local SPO
order gives precisely the desired order by (subject,predicate). The
ordered result is a union of the object's disjoint posting lists.
Their PO labels can be far apart. Traverse labels in OP order. A
one-label object uses its posting directly. For a larger group use
K = floor(W/2) as the maximum number of heap entries. If the label
at OP position z+K belongs to the same object as the group's first
label z, there are too many postings for a heap. If the lookahead
falls outside the catalog, the group fits. A smaller cap of P,
the predicate bound, also suffices since the labels of one object
have distinct predicates. Both lookahead and group-boundary checks
are charged.

For a fitting group stage each label and posting interval in two
words, then merge by local slot just as in PSO. For a larger one,
write the posting slots' direct images into the local bitmap and
retrieve labels through the sampled inverse in increasing local order.
The heap and bitmap never coexist. Each posting list is traversed
once, in its own order. OP lookahead, nonsequential selects and inverse
probes are extra reads.

**Grouping by subject.** A local subject interval selects distinct
labels. Their desired order for SOP is (object, predicate). For a
fixed object, ascending PO label breaks ties by predicate correctly.
The full u64 object fits in one scratch word and y in the other.
A one-entry row is direct. A row of at most K entries is sorted with
a binary heap of those pairs. For a larger row, mark the labels y in
a D-bit membership mask where D≤N is the label count. Walk the
existing OP permutation, emitting exactly the marked y. This requires
no inverse OP catalog. One walk of local slots and one inverse
recovery per slot suffice. Each oversized row pays for **one complete
additional OP label scan**, even for a very sparse selection.

For either new order a single subject permits direct OPS and a
single label permits direct POS. With a single predicate use SPO for
SOP and POS for OSP. With a single object both use SPO. These
equivalences follow from deleting the fixed coordinate and preserving
the priority of the other two. The counters include tests for
degenerate shapes and attribute the corresponding rows to
`local_rows`. The original PSO sweep is unchanged.

## Bounds and counterexamples

The same array stores either two-word entries or bitmap words. Reserve
min(W,2D) words for SOP and min(W,2D,2P) for OSP. Singletons can use
direct retrieval even when K=0. An overflowing OSP group requires over
K labels, and an overflowing SOP group requires over K local slots.
These are disjoint sets across groups of the same kind. Since K+1 is
strictly larger than N/128, at most 127 groups overflow. An overflow
also implies the vector has the full W words. In SOP the direct
label scan overhead is at most 127D probes and 127D bitmap tests.
In OSP the bitmap clearing and enumeration overhead is below 4D
word touches for nonempty input, plus marking. Heap work is at most
O(N log(2+K)). Charge sampled inverse cost, term lookups, directory
selects, comparisons and sink costs separately.

The bound 127 is attainable in both new orders. Set N=16,256. Give
each of 127 subjects 128 distinct labels with a unique object per
edge to force 127 full OP scans. Swap the roles by giving each of
127 objects 128 distinct predicates with a unique subject per edge
to force 127 bitmap enumerations. Both have D=N. The paired tie
controls use 128 groups of 127 labels, which exactly fill the same
scratch as heaps. The cutoff assigns the full vector
to a heap whenever the descriptors fit.

## Invocation and registered comparison

Build from the radical directory. The previous `plan` and `gate`
commands continue to report `open_vectors`. The named order without
`-sweep` still prices its original implementation. Supply a fresh
reference feed in the command's order with fields in the same order,
or omit `native-` for canonical [S,P,O] fields.

```sh
rustc +1.100.0 --edition=2021 -O -D warnings -C overflow-checks=on \
  --cfg 'feature="footprint"' study/points.rs -o "$OUT/universal"
"$OUT/universal" native-sop-sweep "$IMAGE" "$N" "$S" "$P" "$OPEN_VECTORS" "$SOP"
"$OUT/universal" native-osp-sweep "$IMAGE" "$N" "$S" "$P" "$OPEN_VECTORS" "$OSP"
python3 -B study/fixtures/universal_points.py "$OUT/generated.jsonl" --worker "$OUT/universal"
python3 -B study/fixtures/universal_points.py "$OUT/training.jsonl" --worker "$OUT/universal" --sources "$ROOT"
```

The [driver](universal_points.py) retains all nine previous synthetic
cases, adding two row and two object capacity boundaries, tied
full-width keys and a one-object graph. This includes the empty
relation, 193-row partial word and 321-row nonaligned full-width
control. A separate training panel repeats the same four graph hashes
and image digests. No wall time, held-graph or production inference.
One low-priority worker, 15 GiB free-volume floor, 2 GiB resident guard,
16 MiB file limit and a 180-second child timeout. Keep every failure.
Before either panel check strict native and canonical comparisons, a
truncated final record and one-byte short admission on all three
derived orders.

There are ten stages per graph, one construction, the six frozen
orders, and three derived alternatives. Require complete independent
reference comparisons, previously recorded image hashes and counters
where available, exact per-group routing from independently collected
profiles and a single opening charge per comparison. The SOP field
`tests` counts complete OP scans times D. For PSO and OSP it counts
bitmap runs times W. Heap comparisons and logical scratch accesses
are separate counters. The controller charges provisional range
descriptors, heap insertions and bitmap positions.

Freeze the [same scratch-price crossover](sweep-pso.md) for each order.
Let R and Q be packed scan reads before and after and T the byte sum
of logical reads and writes to new scratch. Give the prior scratch
zero charge. Report Q−R, Q+T−R and the strict upper price
(R−Q)/T for benefit, with no strict win when R≤Q and all nonnegative
prices admitted when T=0 and R>Q. Opening is common to both sides.
For the six-order total include SPO, POS, OPS with unchanged direct
charges. Additive packed traffic, weighted scratch, capacity, resident
peaks and the threshold are separate measures. Retain losses
at each boundary and within each order.
