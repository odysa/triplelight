# A one-bit workspace for strict PSO

The [native point worker](native-points.md) keeps one permutation from
posting slots in POS order to local slots in SPO order. Its ordinary
PSO replay merges one stream per subject, reserving 16S bytes. The
[transfer](../../results/staircase/point-transfer.md) showed higher PSO
packed reads than a general visitor on all four inputs. This experiment
removes the subject heap. It changes neither the point image nor the
default scans.

```text
Original    SPO slots → one stream per subject → S-way merge → PSO
Alternative PO starts → contiguous predicate batches
                            │
                one label  ─┼→ direct postings ────────────┐
                few labels ─┼→ local-slot heap merge ──────┼→ PSO
                many labels └→ scatter → bitmap → inverse ┘
             one predicate throughout → local SPO → PSO
```

## Observation and algorithm

Fix predicate p. The global SPO order restricted to p is exactly the
desired order by (subject, object). Moreover each PO posting is already
in strictly increasing local slots. The [two-order proof](slot-order.md)
ensures that these disjoint posting lists can be merged by local slot
only. No subject comparison is required. A subject can recur across
lists. It is the local slot that must be unique.

Let N be the actual edge count, D the number of PO labels,
W = ceil(N/64), K = floor(W/2). A single scratch vector has
min(W,2D) u64 words. Scan the PO boundary words once. A predicate spans
consecutive labels and one contiguous interval of posting slots. Until
the predicate ends, save at most its first K posting intervals. No
preliminary grouping pass, histogram, estimate or subject-size table is
required. On changing the predicate or reaching the end, use the
following rule with d labels for this predicate.

1. If d=1, drive the posting directly.
2. If 2≤d≤K, turn the saved intervals in place into two-word heap
   entries. The fields are local slot, PO label, next posting position
   and exclusive end, each a u32. Heapify once. Extract the minimum,
   replacing it from the same list or removing an exhausted list.
   Strict local order makes a downward repair sufficient.
3. If d>K and d≥2, discard the saved intervals, zero the same vector
   and scan the contiguous posting interval once. Set a bit at each
   direct local slot. Visit set bits in increasing order. The sampled
   inverse retrieves the corresponding label. Distinct slots rule out
   collisions, and the row directory supplies the subject rank.

With multiple labels but just one predicate, checked by the two end
keys, use the local order directly without scratch. A single label
still uses the direct route. Empty graphs emit nothing.

Every output in each batch is therefore in the required strict order,
and the batches themselves are ordered. The single-sweep claim counts
one driver traversal of boundaries and one visit per posting in its
own list. Light lists interleave. Bitmap and all-one-predicate outputs
also pay inverse probes. These can revisit permutation words. The
worker counts those and all repeated catalog accesses. A globally
sequential disk read is not implied.

## Size and work

A bitmap case necessarily has D>K, so the vector contains all W
words. The heap and bitmap are alternative interpretations of that
same allocation. Its capacity is bounded by the existing 8W-byte
opening scratch charge. It is allocated after validation and adds no
peak vector charge to opening. The fields fit even when an exclusive
end equals 2³²−1. For N=1,253,567,798 with S bounded by 92,498,623
the prior heap ceiling was 1,479,977,968 bytes. The new ceiling is
156,695,976. With a worst-case image and the same 16 MiB reserve,
the resulting total request falls from 23,247,051,577 to
21,923,769,585 bytes. Allocator slack, resident pages and process
overhead remain separate.

Every bitmap batch has more than K labels, and K+1>N/128. Because
label sets are disjoint and D≤N, at most 127 batches use the bitmap.
For b≥1 such batches, bW < 2b(K+1) ≤ 2D. Clearing and scanning
the bitmaps therefore costs fewer than 4D word touches in aggregate,
plus one read and one write per marked edge and the initial allocation.
The batch bound is tight. Use N=128·127 edges with a distinct subject
per edge and 127 predicates with 128 labels each. Then W=254 and
K=127. Change to 128 predicates with 127 labels each at the same N
and all batches fit the heap. The switch controls size and clearing
cost. It cannot guarantee lower read traffic on both sides.

For light batches with e edges, heap work is O(e log d). Direct
permutation reads total one per posting outside the local shortcut.
Bitmap outputs each add one sampled inverse with stride 16, with
further charged probes for coordinates and terms. For S small, the
old subject heap can use fewer bytes during traversal. In particular
a single long row has an ordinary 16-byte heap. Reporting only the
maximum of opening and replay would hide this tradeoff.

## Why the inverse matters

A deliberately narrower streaming lower bound explains a limitation.
Assume a deterministic reader sees posting slots only in stream
order, no inverse or other edge lookup, and must finish each predicate
before consuming the next. Give it the term catalogs and group starts.
For even N, use N subjects of degree one and two predicates with N/2
distinct singleton PO labels each. All these public fields are fixed.
The first N/2−1 postings may be an arbitrary ordered injection into
subjects 1 through N−1. No PSO output can yet be committed. The last
posting for this predicate might choose subject zero or another
unused positive subject, changing the required first result.

Now append the common last posting for subject zero. Before seeing
the next predicate the reader must distinguish every earlier injection.
The sorted output includes the unique object identifying each posting.
The state needs at least log₂((N−1)!/(N/2)!) bits, or Ω(N log N).
If only the sorted subject set is requested, the same construction
gives log₂ binom(N−1,N/2−1) bits, N−O(log N). The complement can
always be completed under the fixed metadata. This bound assumes
no random access, auxiliary mapping or cross-predicate delay. It
does not establish optimality for our index. Its inverse samples are
precisely a way to recover labels from the membership mask.

## Scope and prior work

Heap merging, bitmaps and switching representations by capacity are
established. See [integer set threshold algorithms](https://r-libre.teluq.ca/261/1/symmetricbitmap.pdf#page=10),
[heap and dense sparse-matrix accumulators](https://people.eecs.berkeley.edu/~aydin/spgemm_p2s218.pdf#page=5)
and [Roaring's equal-space cutoff](https://arxiv.org/pdf/1402.6407#page=2).
[RDF permuted tries](https://pages.di.unipi.it/pibiri/papers/RDF19.pdf#page=4)
cover wildcard patterns by storing sorted tries for SPO, POS and OSP.
[HDT-FoQ](https://www.rdfhdt.org/hdt-internals/) combines sorted
SPO with predicate and object access structures. Here the narrower
claim concerns a complete PSO output stream from a single slot
mapping, reuse of the same planning space on overflow, and the
global charging proof for unbalanced batches. No priority claim is
made for the component algorithms.

## Reproduction and registered controls

Run in the radical directory with a fresh output path.

```sh
rustc +1.100.0 --edition=2021 -O -D warnings -C overflow-checks=on \
    --cfg 'feature="footprint"' study/points.rs -o "$OUT/sweep"
"$OUT/sweep" native-pso-sweep "$IMAGE" "$N" "$S" "$P" "$OPEN_VECTORS" "$PSO"
python3 -B study/fixtures/sweep_points.py "$OUT/generated.jsonl" --worker "$OUT/sweep"
python3 -B study/fixtures/sweep_points.py "$OUT/training.jsonl" --worker "$OUT/sweep" --sources "$ROOT"
```

Use `pso-sweep` for [S,P,O] fields in PSO order and `native-pso-sweep`
for [P,S,O]. Each accepts a file or stdin via `-`. The existing budget
report still gives `pso_vectors` for the original subject heap.
The new sweep uses `open_vectors` and reports `sweep_vectors`.
Its `reads` count covers the packed image only. `loads` and `stores`
are logical u64 touches of the scratch vector including heap swaps and
initializations. The counters exclude stack scalars, arithmetic and
output traffic. `comparisons` counts heap-key comparisons. `sorted`
counts rows submitted to the bitmap or heap, and `buffered` adds each
provisional range, including discarded prefixes. Peak reservation
uses actual scratch bytes, not cumulative submissions.

[The driver](sweep_points.py) compares the original and new PSO
paths, always including a separate structural open. Retain all
failures, both sides of the exact threshold, a single predicate,
one object per predicate, mixed widths, a giant row, the empty graph,
a partial word and a 321-row unaligned tail with full-width IDs. A separate training panel uses the four exact images in the
[prior transfer](../../results/staircase/point-transfer.jsonl).
Require byte hashes, full strict independent order comparisons,
opening charge and all prior subject-merge counters unchanged.
Recompute the route counts from the degree profiles separately.
Charge scratch and image traffic separately. The old heap has no
word-level scratch meter, so totals cannot be directly compared.
Use one low-priority worker, 15 GiB free-volume floor, 16 MiB output
file limit, 180-second child timeout and 2 GiB resident check. No
timing claims or decisions based on timing.

The route crossover is the exact K-label capacity above, with equality
using a heap whenever the batch has at least two labels. Freeze a
second, conservative crossover calculation before the panel. Let R be
the prior subject merge's nominal packed bytes, Q the new value and
T = 8(loads + stores) the new temporary traffic. Give the prior
scratch traffic zero cost. Report both Q−R and the conservative
difference Q+T−R at unit scratch price, plus the strict break-even
price (R−Q)/T for a benefit when charging a nonnegative price per
scratch byte. With R≤Q there is never a strict improvement under this
model. If R>Q and T=0 there is always a strict improvement. Opening
is required for both and cancels in this difference. Comparisons are
counted separately. Actual traffic, cache behavior and speed can differ.
