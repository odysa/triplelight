# How far can a frame-local rule be from globally priced POS?

For the [ordered builder](pos-ordered.md), a local decision omits
savings from crossing the primary read cap. The result below bounds
this omission. It applies to a specific **request-byte objective**.
Claims about query latency, CPU, physical disk reads and wall time
need separate evidence.

## Domain and statement

Fix nonempty logical POS frames in rank order. Each rank i has a
positive inline size Lᵢ and at most one eligible 22-byte descriptor.
The sum of the one or two referenced OSP frame lengths is dᵢ.
An inline rank has no donor cost. Both representations occupy a single
logical rank, and inline sizes are greater than 22. All choices are
independent and per-rank metadata costs are equal. Donor bytes and
one donor call are paid independently per overlapping key scan.
There is no donor coalescing, reuse or retry in this model.

Each nonempty key (P,O) occupies a contiguous interval. Request that
interval in ascending rank order, reading every overlapping frame in
full. All scans cost q per thousand, and a read costs its requested
bytes plus c. The fixed cap is C. Consecutive ranks can share a
primary call only if physically adjacent in the same order. No gaps
are read. All payloads fit the cap. The model permits arbitrary
physical permutations of the ranks but requires a single common
permutation for all requests. Assume nonnegative q and c.

For a choice X let sᵢ be the selected length, mᵢ the number of keys
in rank i, rᵢ the descriptor indicator and A the total number of
primary calls. All costs below are in thousandths of a byte.

```text
F(X) = 1000 Σᵢ sᵢ + q Σᵢ mᵢ [sᵢ + rᵢ (dᵢ + c)]
J(X) = F(X) + q c A(X)
```

The inline alternative is taken on a tie. Let G be the local rule
minimizing F independently per rank. Let M be the maximum selected
length in G, at most 6,171 in the implementation. For any fixed
placement, let R be the total number of maximal consecutive physical
pieces per key, **without** the cap. It depends only on key intervals
and rank permutation. For OPT, the minimum J under that placement,

```text
F(G) + q c R ≤ OPT ≤ J(G)
J(G) ≤ [1 + q c / ((1000 + q)(C − M + 1))] OPT.
```

The additive gap between the two certificate endpoints is exactly
q c (A(G) − R). Taking the minimum with independent POS preserves
both bounds, using the same fallback for the comparator. In logical
order the factor holds against the joint optimum over **all**
placements and admissible reference subsets.

## Proof

1. The choices in F are separable. Subtracting a descriptor's cost
   from the local cost gives the selector in
   [the implementation](../crates/triplelight-storage/src/disk_index/transpose/cost.rs).
   Every layout pays at least R primary calls at its fixed placement.
   Hence F(G) + q c R is a lower bound.
2. In one physical piece the reader repeatedly packs the longest
   prefix that fits. Each first cut of a competing feasible solution
   ends no later. Removing the greedy prefix leaves a suffix of its
   remaining feasible groups, possibly discarding empty groups.
   Induction gives the minimum number of calls. Exactly A(G) − R
   groups terminate because the next frame would exceed the cap.
   Each such group has at least C − M + 1 integer bytes.
3. **No rank can pay twice for a cap cut.** If a rank lies in a
   group closed by capacity during a scan of k, there is a later
   logical rank in the same scan. In particular k is the final key
   in this rank. No other key can be final. One key visits the rank
   only once and its groups are disjoint. This argument also covers
   mixed frames with many overlapping keys. Therefore

   `(A(G) − R)(C − M + 1) ≤ Σᵢ sᵢ(G)`.

4. Every rank has at least one key. Thus
   `(1000 + q) Σᵢ sᵢ(G) ≤ F(G)`. Multiply step 3 by q c and use
   this inequality. Adding the certificate's lower endpoint gives
   the stated factor. For any independent fallback I and factor
   α ≥ 1, `min(J(G), I) ≤ α min(OPT, I)`.
5. For any fixed selection, the cut positions from an arbitrary
   placement are feasible in logical order. A logical-order reader
   may merge yet more groups. No other term in the objective depends
   on the placement. Hence one logical ordering simultaneously
   minimizes primary calls for every selection and every key.

For C = 262,144, M ≤ 6,171 the multiplicative upper bounds are
1.000091 for (q,c) = (100,256) and 1.000126 for (1000,64), rounded
up. These bounds include storage and requested bytes, which can
dominate a modest call penalty by construction.

### Extension to nonuniform demands

A separate scan weight qₖ for each key replaces q mᵢ in F by the
sum of weights touching i. R and A become weighted sums. Let U be
the largest key weight. Charge each cap-closed group its key weight
times its bytes, and let T be the sum. The disjointness proof gives
T ≤ U Σᵢ sᵢ(G), and T also cannot exceed the total weighted primary
bytes. Consequently F(G) ≥ (1 + 1000/U) T for U positive. The same
bound follows with U in place of q. With all weights zero the local
choice is optimal. The Rust implementation evaluates the uniform case.

### Overlapping intervals and joint donor choices

The argument also works for a collection of ascending logical-rank
intervals with arbitrary nonnegative weights. They may overlap.
Use logical placement. Let U be the maximum, over ranks, of the sum
of weights of requests that contain the rank **and also reach a later
rank**. This excludes a request's terminal rank. A single request can
charge a rank at most once to a cap closure. Summing these charges
across requests still gives T ≤ U Σᵢ sᵢ(G). The weighted primary
bytes also upper bound T. Apply the preceding proof verbatim with
this U. Zero continuation load implies zero extra calls.

Separability is needed for the simple local solver. The bound only
uses that G minimizes the cost with the compulsory primary calls
and without cap-induced calls. Any exact solver of this problem can
include a joint, nonnegative donor cost independent of the primary
placement. If it optimizes a relaxation, the lower endpoint is still
valid. Add the gap to a verified feasible donor schedule to the upper
endpoint and to the multiplicative bound as an **additive** term.
Without a certified minimizer the primary calculation alone does
not establish optimality.

The [interval audit](../bench/vldb/packed_study/interval_bound.py)
checks these inequalities by direct prefix sums and binary search
for each cut. It accepts integer weights and an externally certified
donor charge. Tests enumerate every encoding and every primary cut on
80 small instances with overlapping donor requirements. The published
measurements use the separate donor charges defined above.

## Exact offline check

The [dynamic program](../bench/vldb/packed_study/pos_oracle.py)
scans ranks in logical order. A state stores the byte fill of the
unfinished extent of the last key. For each feasible encoding, charge
the separable cost and mᵢ primary calls. Subtract one call when the
previous key continues and its extent fits the physical adjacency and
byte limits. Only the same single key can carry the old fill across
the entire new rank. A mixed rank resets the fill to sᵢ.

Keep the minimum score and then fewest references at each fill.
An equal or cheaper state with a smaller fill can simulate every
future cut of a larger one. The greedy reader can only save calls.
For equal costs retain the smaller-fill state as a dominator when it
also has no more references. The recurrence enumerates all possible
encodings and discards no improving completion. The implementation
keeps witness bit sets and replays each through an independent
per-key partition. At most C integer fills survive per rank. Sorting
the proposed states costs O(C log C) per rank in the worst case,
excluding the cost of copying and comparing the Python witness
integers. The oracle is an offline check. The builder uses the
linear scan and a fixed-size slot per rank.

The [exhaustive test](../bench/vldb/packed_study/test_pos_oracle.py)
checks every reference subset and independently minimizes contiguous
cuts for 220 seeded instances in both placements. Empty, mixed,
reversed, fragmented and zero-priced cases are included.

## A realizable nearly tight example

Use 237,312 RDF triples with consecutive IRI subjects and a constant
predicate and object chosen from those subjects. There are 927 full
V5 frames. Every POS and OSP frame takes 283 bytes and admits a
single aligned reference. At q = 1000 and c = 239 the local choices
tie, because `2(283 − 22) = 283 + 239`. The builder declines the
projected plan. Independent storage takes 262,341 primary payload
bytes and two groups. Substituting the last descriptor reduces this
to 262,080 primary bytes in one group. The added donor call and bytes
are already included in F.

| Result | Scaled cost |
|---|---:|
| Local choice and independent fallback | 525,160,000 |
| One-reference witness | 524,921,000 |
| Certificate lower endpoint | 524,921,000 |

The witness attains the lower endpoint, proving optimality. The
observed cost ratio is 1.000455307 against the instance bound
1.000456348. This is a constructed negative case for the selector.
The [generator](../bench/vldb/packed_study/pos_tie.py) builds real
files and checks all four stores with native verification. It also
checks every rank against the independent decoder.

The [first witness attempt](../bench/results/vldb-pos-order-v1/tie-first.txt)
opened the Python reader before the buffered writer flushed. The
directory check failed. The file after close was byte-identical to
the corrected rerun. The retained stack removes private paths.
The [verified rerun](../bench/results/vldb-pos-order-v1/tie.json)
uses an explicit flush. The example is additional to the predeclared
[physical controls](pos-order-results.md).
