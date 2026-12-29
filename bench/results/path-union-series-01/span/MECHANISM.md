# What fits, and what costs time

## Correctness argument

Take the union of the selected forward predicates. Every vertex on a positive closed walk has both a predecessor and a successor on that walk. Intersecting the subject and object supports therefore keeps every qualifying walk. The induced graph adds no edges. A vertex qualifies exactly when its strongly connected component has several members or it has a self-loop. One binding per qualifying endpoint suffices even if several alternatives witness it. This argument applies to an admitted positive diagonal. Zero-step identity, other path operators and bindings have separate controls.

All three membership variants use an iterative lowlink search. I and T keep a bitmap of undiscovered ranks with one summary bit per nonempty word, recursively. An edge to a discovered rank cannot lower a minimum already at zero. At that point the search can skip discovered ranks beyond the current root. It still tests the root itself to guard against missing a singleton self-loop. Unvisited candidates remain reachable by following the hierarchy. On expanded `dense`, L issued 4,922 adjacency seeks. Both I and T issued 816. Their equality matters when attributing any time difference.

When all ranks have final verdicts, the hierarchy is empty. T inserts precisely the surviving ranks, then visits them in increasing order for each predicate arm. A successful emission removes the rank. Any outgoing edge on the earliest arm establishes native subject order, even if the edge leads to a sink outside the candidate domain. This preserves one occurrence and the registered order for sliced queries. A refused private attempt discards its staged rows before fallback.

## Why packed rank access works

A block holds a base `b` and up to 128 successors. For strictly increasing IDs `x[j]`, the residual `x[j] − b − j` is nonnegative and nondecreasing. The last residual determines the bit width. A consecutive run needs zero payload words. Otherwise each residual occupies a fixed number of bits and touches at most two 64-bit words. If packing would use one word per successor, T stores absolute successors. Selecting by rank uses division and remainder by 129. A lower bound finds the last eligible base no greater than the target and searches that block. If all lanes are smaller, its end is the next block's first rank or the end of the column. Clamping to the requested starting rank preserves monotone seeking.

A power-of-two directory charges 40 bytes per slot on this 64-bit build. For a nonempty column with `d` slots and blocks of `m` successors using width `w`, retained bytes equal `40d + 8 Σ ceil(mw/64)`. Raw capacity costs eight bytes per slot. For five candidates even a single empty-payload directory slot already costs as much as five exact raw IDs. Small `blank_mixed` retained 72 bytes in T and 40 in I.

## Three budget witnesses

For n ranks, the membership search workspace is `Q = 4n + H + V`. H counts the hierarchy bytes, zero for L. V is the highest accepted stack charge. Full provision uses 16n bytes for the stacks. If that does not fit, the algorithm can start with marks alone and grow. Moving frames before active ranks from a to b entries requires `max(16a + 12b, 4a + 16b)` bytes during overlap. Occupancy can exceed current DFS depth because unresolved vertices outlive their frames.

The table compares accepted **search arrays** in bytes for the 1 MiB profiles. Both interfaces recorded the same values. Search arrays include retained IDs and Q. The last column is T's reported component peak.

| Case | n | I IDs | T IDs | I stacks | T stacks | I search | T search | T component |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `pressure40 / pressure_empty` | 40,960 | 327,680 | 61,120 | 64 | 655,360 | 496,792 | 885,528 | 885,528 |
| `boundary1 / boundary_deep32` | 65,536 | 524,288 | 85,512 | 5,120 | 5,120 | 799,880 | 361,104 | 361,104 |
| `guard1 / boundary_deep32` | 65,536 | 524,288 | 85,512 | 253,364 | 327,680 | 1,048,124 | 683,664 | 683,664 |

The first row is a counterexample to assuming fewer ID bytes imply lower search reservations. Compression freed enough space for T to reserve both full stacks. I used limited growth. In the other two rows both used limited growth. The deeper guard increased depth from 256 to 8,194 and changed selected edge count. The guard checks feasibility. It cannot isolate the effect of depth on timing.

For T with retained IDs D, construction peak P and staged output W, the component peak is `max(P, D + Q, D + H + W)`. On expanded `mixed`, search fell from 43,208 to 32,928 bytes. T's output stage instead set its peak at `2,008 + 200 + 49,152 = 51,360` bytes. The raw layouts expose no equivalent output-inclusive counter. The process also holds input, probes, runtime, allocator and backend state. On the guard the T embedded worker reached 11,911,168 bytes RSS across its 19 calls. A search reservation cannot predict that peak.

See [all measured footprints](footprint.tsv), [challenge decisions](pressure.tsv), [source pins](evidence/synthetic01/SOURCE.sha256) and the [independent witness checker](evidence/independent/README.md). The measurements cannot separate the costs of packing, lookup and survivor enumeration. They also say nothing about persistent index size.
