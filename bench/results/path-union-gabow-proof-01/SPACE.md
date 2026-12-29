# Active storage and stack accounting

The **active length** counts unresolved vertices. **Depth** counts live DFS calls. Active length can reach n at depth two on the [fan](PROBES.md). Each returned but unresolved vertex already belongs to a block with an earlier root and thus to a cycle. At any time,

```text
depth ≤ active length ≤ depth + number of final answers.
```

This also holds for the respective peaks. The bound explains why reserving by depth alone is unsafe.

## Where the bytes go

Let `B(0)=0`. For x positive, repeatedly replace x by `ceil(x/64)` through the first 1. Sum these word counts and multiply by eight. This is `B(x)`, the size in bytes of a 64-way successor bitmap. There are at most six levels for `n ≤ 2³¹−3`.

An active slot in G holds a 32-bit rank with a self-loop flag in its high bit, and a 32-bit previous-slot link. Each group of 64 ranks shares one head. A rank opens once, so an inverse lookup examines at most 64 slots. Closing a suffix in reverse insertion order restores every affected head.

The path and candidate-root stacks independently mark live slot i at bit `c−1−i` for admitted capacity c. Both store their smallest set bit, making top inspection constant time. Pop clears that bit and asks the hierarchy for the next set bit. Each vertex enters and leaves each stack once. With hierarchy height h, stack updates cost `O(nh)` altogether, even when one hit merges many blocks. Fresh-rank jumps can also cost `O(h)` per lookup. These statements exclude storage probes and ID selection.

K instead reserves a 32-bit rank, 16-bit link and eight-byte frame per admitted slot. The frame stores a 32-bit cursor and 16-bit entry and lowlink. The 16-bit sentinel limits c to 65,535. The rank count n may exceed this.

For a 64-bit layout with 24-byte vector headers, c admitted slots and a allocated slots, the **SCC search reservations** are

```text
K    2 B(n) + 2 ceil(n/64) + 14 c
G    2 B(n) + 4 ceil(n/64) + 2 B(c) + 24 ceil(c/512) + 8 a
```

Both need fresh and surviving-rank bitmaps. G charges both stack bitmaps and all page headers up front. It chooses the largest c up to n affordable with `a=c`. On a nonempty domain it requests at least one slot and can be refused immediately. The initial allocation covers `min(c,512)` slots. Further pages are charged before allocation, with a trimmed last page. Pages persist until search ends. Thus a reflects the allocated high-water mark, even after a component closes. Another reservation can still prevent growth.

| n | c | K | G initially | G fully allocated |
|---:|---:|---:|---:|---:|
| 179,616 | 1 | 51,260 | 56,908 | 56,908 |
| 179,616 | 65,535 | 968,736 | 80,684 | 600,868 |
| 65,536 | 65,536 | exceeds index | 44,576 | 564,768 |

The comparison fixes c. A shared budget may admit different capacities. The formulas omit the compressed ID column, cursor reservations, input, output, allocator overhead and process memory. The only search payload held through delivery is `B(n)` for survivors. A 65,536-member ring needs another 2,097,152 bytes for single-column rows at 32 bytes each. Passing search admission alone cannot guarantee an answer under a 1 MiB allowance.

## Do the two stacks encode distinct information?

Fix active ranks `0,…,a−1` in that order, for active length a≥2. Pause just after the last push. Each interior slot can independently be a returned vertex, a live nonroot or a candidate root.

Link the current path top to the next rank. For either nonroot state add a back edge to the parent, processed before any later child. For the returned state give it no child and continue from its parent. Otherwise continue from this rank. Link an outside source to 0 and the last vertex to an outside sink. At the pause the active order, bucket links, self-loop bits, fresh flags, current cursor and both top slots agree across all `3^(a−2)` patterns. A fixed-length representation that must recover both memberships without inspecting the graph needs at least `ceil((a−2) log₂ 3)` additional bits, counting any stored lengths. This bound concerns explicit state recovery only. It does not bound all SCC algorithms or establish optimal space for G.

## Failure checks

The model checks all 1,093 patterns through eight slots, capacity thresholds, a 65,536-vertex ring, page reuse and a competing charge during growth. It injects cancellation and read failures on a small staged run and checks that rejected work publishes no partial result. A refusal leaves the ordinary path available in the engine. A storage error or interrupt must propagate. The Python meter and injection points model these contracts. They cannot establish allocator behavior, exact polling frequency or cancellation latency in Rust.
