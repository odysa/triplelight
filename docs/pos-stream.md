# Streaming POS construction under a 256 MiB operator budget

The [first ordered writer](pos-ordered.md) decides whether to store a
canonical POS frame or borrow one contiguous OSP slice. It keeps the
output frame plan and opens complete source directories. For the
[derived-55-v1 store](../bench/results/vldb-wave48/import.json), the
4,896,750 frames alone need 372,153,000 bytes to open PSO while the
raw directory and the decoded arrays coexist. The later placement
check charges another phase with a peak of 650,885,296 bytes including
8,604 predicate buckets. Either figure exceeds the target.

This experiment keeps the same V5/V6 file formats, costs and
placement decisions. Enable it explicitly with `TL_SHARED_POS=share`
and `TL_POS_OUTPUT=stream` during external construction. Set
`TL_POS_OUTPUT_TRACE=1` to report admission and frame counters.
`TL_POS_WEIGHT` and `TL_POS_CALL_BYTES` retain their
[definitions](pos-ordered.md). Streaming always replays OSP.
`TL_POS_STAGE_KIB` controls only the earlier staging experiment.
An admission or pricing refusal leaves POS to the ordinary external
sort, which can spill. The default builder is unchanged.

```mermaid
flowchart LR
    subgraph Before
        PSO[Full PSO directory] --> Buckets
        OSP[Full OSP directory] --> Frames[64 B per output frame]
        Buckets --> Frames
        Frames --> Body[Stage or replay payloads]
        Body --> Open[Reopen complete POS directory]
    end
    subgraph Streaming
        Prefix[PSO directory slabs and boundary frames] --> Routes[Predicate intervals]
        Routes --> Pass1[Checked OSP sweep]
        Pass1 --> Slots[16 B per logical rank]
        Slots --> Costs[Refund adjacent reads and compute positions]
        Costs --> Pass2[Checked OSP replay]
        Pass2 --> File[Disjoint POS body and directory writes]
        File --> Seal[Stream directory and seal footer]
        Pass2 --> Audit[Read-only comparison against original POS]
    end
```

## Representation and invariants

1. Scan the CRC-format PSO directory in 1,024-entry slabs. Decode a
   frame only when its final predicate differs from the current one.
   Sorted order implies that all skipped rows share the current predicate.
   Record the resulting exact POS rank interval per predicate. Verify
   SHA-256 over the header and entire directory. The skipped PSO
   payloads receive no integrity audit here.
2. Check every OSP frame's CRC-32C, decode all rows and verify order,
   fences and nonzero IDs. Placing each row into its next rank within
   the predicate interval yields increasing (O,S) order. Every interval
   must be exhausted and every logical frame must complete exactly once.
   A contiguous borrow ends at the rank that completes its frame.
   Since a frame contains at most 256 rows, only the current and the
   preceding OSP directory entries can contribute. The same 22-byte
   descriptor encoder serves both builders.
3. During scatter, charge all full-frame requests and one read per
   intersecting key. Record one 16-byte slot per rank. Four bytes hold
   the completion ordinal, four the CRC and eight the length, choice
   flags and temporary inverse order. The original audit revision
   stored the ordinal in its offset field.
   A frame is mixed if it contains multiple keys. A continuation bit
   compares the first row with the preceding object in the same
   predicate bucket. This comparison occurs when logical position
   zero arrives, including when a later position arrived first.
   Construction uses one choice bit. The audit uses six.
4. Scan slots in rank order. Refund one primary read at each legal
   coalescence. For the scatter counterfactual, consecutive completion
   ordinals give physical adjacency under every price since all
   emitted lengths are positive. Ordered output simply uses consecutive
   ranks. Only the suffix fill of the previous key is live. If a frame
   is mixed, its last key opens a fresh extent even when the first key
   continued. This determines the exact [cost](pos-ordered.md) without
   retaining first or last terms. The optional [schedule comparison](pos-buffer-results.md)
   uses the inverse completion order before replacing the temporary
   bits by the exclusive prefix sum of selected frame lengths.
5. Recompute the same OSP scatter. Verify selected payload lengths,
   CRCs and route completion. Write each body and directory entry
   directly to its disjoint destination, joining consecutive ranks
   in one bounded output buffer. Re-read the directory in slabs, check
   rank IDs, sizes, CRC fields and ordered last keys, then write and
   sync its SHA-256 footer. Input or output errors propagate. A failed
   output may leave an unsealed file in the unpublished build directory.
   No temporary permutation is created.

With B frames and P predicates the admission calculation is
`16 B + 16,384 P + 655,360` bytes. For each predicate the consumed
positions form a prefix of its interval. Only its leading mixed
frame and the frame at the advancing end can remain unfinished.
A completed interior frame is emitted immediately. A frame shared
by several predicates still counts only once. The per-predicate
allowance covers two 6,144-byte row arrays and routing state including
the replay copy. The fixed allowance covers two 256 KiB I/O budgets
and 128 KiB for slabs and codec scratch. For derived-55-v1 this
totals 219,971,296 bytes. The bound is an operator reservation.
Allocator overhead, the rest of external construction, filesystem
cache and process RSS are distinct.

## Bounding the best choice using a second price

Fix a placement, a nonnegative read frequency q, and a nonnegative
call price c. Use one ordered scan per nonempty (P,O) key. Each scan
reads the exact intersecting logical frames. Only physically adjacent
consecutive ranks can share a primary read up to cap C. Every
borrowed frame costs one complete donor request per intersecting
key. This last assumption excludes donor carry, batch discounts and
cross-request caches.

Let m be a frame's key multiplicity, L its local length, d its donor
bytes and R = 22. Define G(q,c) to include an eligible rank exactly
when

```text
(1000 + q m) (L - R) > q m (d + c).
```

**Theorem.** If every L is at most C/2, some optimal set S obeys

```text
G(q,c) ⊆ S ⊆ G(q,0).
```

*Proof.* Write the objective as a sum of independent storage, full
payload transfer and donor-call charges, plus q c times the number
of primary extents. The first sum is minimized by G(q,c). Turning
any omitted member of that set into a borrow strictly improves the
sum. Every primary read partition remains feasible after shortening
a frame. Thus all optima contain G(q,c).

Take an optimal solution and expand one chosen descriptor outside
G(q,0) back to its local frame. Ignoring calls, this cannot increase
the cost by the defining inequality. In each affected scan, consider
the old extent containing that descriptor. The bytes before and
after it sum to at most C − R. One side occupies at most C/2.
Attach the expanded frame to that side and, if needed, read the
other side separately. Each affected key gains at most one primary
request. Removing the donor saves exactly one request for that key.
The modified solution is therefore still optimal. Repeating this
step removes all descriptors outside G(q,0). Ties make the upper
inclusion existential. ∎

The cap is 262,144 bytes and the largest local encoding is 6,171
bytes. An unrestricted generalization to tiny caps is false. At
C = 80 take a single key, three frames with lengths 29, 54, 29
and just the middle eligible for a 22-byte borrow costing 65 donor
bytes. At q = 1,000 and c = 64, G(q,0) is empty. A borrow changes
three primary reads to one, more than paying for an extra donor
call and the one-byte loss after storage and transfer are combined.

Let A(X) count primary reads for X and J(X) be its total score.
Since shrinking a frame preserves every feasible partition, the
upper choice envelope gives a lower bound on the primary requests
of an optimum. Combining this with the separate minimum yields

```text
J(G(q,c)) − q c [A(G(q,c)) − A(G(q,0))] ≤ J(S) ≤ J(G(q,c)).
```

This improves or equals the earlier [overflow certificate](pos-order-bound.md)
because A(G(q,0)) is at least the number of unbroken physical runs.
Equal counts certify optimality without a dynamic program. For a
scatter policy permitted to fall back to independent ordered POS,
take the minimum of each endpoint with the independent score.
Logical order removes every avoidable adjacency break under this
model. The same ordered bound therefore applies to the best choice
across placements that preserve scan order without overread.

## Reproduction and limits

See [the immutable audit](pos-stream-audit.md) for the WD2 instructions
and controls. The [extended audit](pos-buffer-audit.md) exports
per-frame geometry for independent replay. The physical builder and
read-only verifier share the same admission and placement logic. The audit compares
canonical POS bytes and independently decoded rows with the incoming
stream, and re-reads every eligible borrowed slice via the existing
projection reader. It does not write the proposed POS, perform a
full rebuild, measure ingestion throughput, or establish query latency.
The placement model has no CPU charge, sparse seeks, cache reuse,
mixed scan frequencies or disk-page alignment. No switch is enabled
by these results.
