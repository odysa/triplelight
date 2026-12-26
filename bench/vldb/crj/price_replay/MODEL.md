# Model and replay rules

## Demands

A query projects `?s ?t ?w` for an ordered `VALUES` bag followed by a positive-length path over `<urn:mh:shared>`. Reverse controls swap the first two columns and invert the predicate. They ask the same logical question with the other physical role selected. The ticket `?w` distinguishes duplicate demands. An exact duplicate must still occur twice in an answer. Only distinct endpoint pairs in first-occurrence order become search pivots. The checker recomputes answers by walking named arcs separately from the numeric trace simulation.

The original inventory contains nine paired cases.

* `tie`, `long`, `threshold`, `heavy` and `gap` route 3, 4, 4, 9 and 9 origins through one hub. The respective counts of distracting outgoing arcs are 0, 10, 10, 30 and 30. The goal has 16, 51, 19, 320 and 49 distracting predecessors. Sorted postings determine which cells are relevant before a witness.
* `apart-hubs` gives four roots separate hubs. `early` and `late` keep the same answer bag and move two negative publishers before or after the positive origins. `end` lets the opposite search finish while the first selected traversal is incomplete.

The cap inventory adds `scc` with a self-loop, a two-cycle and ten reverse decoys. The online inventory adds `decoy`, `delayed`, `free-skip`, `direct`, `stutter` and `stop`. These distinguish a settled third root, an empty posting reached late, a wholly skipped pivot, an early direct hit, a repeated posting with a longer prefix and opposite exhaustion during a posting. The extra `mixed` query in every inventory has a second goal. It must decline the common-goal operator and preserve ordinary query semantics. A disconnected `apart` triple is included in the external-build vocabulary.

## Physical replay

Term IDs in this fixture equal `(1 << 60) | rank` for zero-based lexicographic rank over the complete spelling of each IRI in the graph, including predicates and the closing `>`. Query-only ticket terms do not join that dictionary. Neighbor order is ascending ID. [The replay](oracle.py) uses one fresh selected FIFO per distinct root and one shared, unpruned opposite FIFO from the goal in the transpose.

Every neighbor costs one delivery even when previously seen. Every delivered end, including an empty posting, costs one. The selected input cell is the pair of posting head and preceding neighbor, with a start sentinel. Only the selected side can repeat cells across pivots. Let F count selected deliveries, U distinct selected cells and R opposite deliveries. The two prices are `F+R` charged and `U+R` distinct. Seeks count logical requests. They provide no measurement of storage reads.

A direct hit requires an actual arrival. A meeting, when enabled, requires intersection of two actual arrival sets. A seed alone cannot witness a nonempty path. A funded pair completes both deliveries in physical forward-then-reverse order, including on success. Physical forward wins a direct tie. The verifier checks direct success, exhaustion and enabled meetings before consuming free certified skips at posting boundaries. It checks again after every skip and after every paid step, including unpaired selected deliveries.

Only an exhausted negative selected traversal between different endpoints can publish its reached vertices and origin, preserving the earliest owner. Its negative closure is complete, including previously certified pieces. The union never evicts. Positive traversals and opposite-only exhaustion publish nothing. Opposite exhaustion immediately stops further purchases, even if a pending free skip could complete the selected side. An earlier opposite arrival can settle a future pivot without selected work.

## Clocks

For each paid step the proposed selected cell already contributes to F and U. R still counts earlier opposite deliveries. One step buys at most one further opposite delivery. Let m be the declared distinct nontrivial roots and h the roots that have paid so far, including the current delivery. These fixtures have no free zero-length identities.

| Tape | Strategy after `union-` | Purchase rule |
| --- | --- | --- |
| 7 | `paired` or `meeting` | Always. |
| 8 | `watermark` | Only a fresh selected cell. |
| 10 | `balance` | `R < U` or `sR < F`, with `s = ceil(√m)`. |
| 11 | `harmonic` (Product) | `R(R+1) < FU`. Equality declines. |
| 13 | `ceiling-meeting` | Product and `(R+1)² ≤ mU²`. |
| 14 | `online-meeting` | Product and `(R+1)² ≤ hU²`. |
| 15 | `posting-meeting` | Same logical decisions as v14, with posting visit counters. |

Versions 8, 10 and 11 add `-meeting` to enable meetings. All strategies end in `-forward` or `-reverse`. Versions 13–15 have meeting evidence only. A blocked request passed the Product test and failed the cap. An idle fresh cell received no opposite delivery. A paid repeat funded one despite being a duplicate.

The trace emits physical deliveries with global selected ordinal, pivot pair, physical role, root, local paid ordinal, neighbor or null end, and immediate exhaustion. It omits heads and predecessors. The shadow FIFO reconstructs those conditionally on this graph and order. A posting visit starts at a paid sentinel. A visit increases the paid prefix exactly when it includes a new cell. Version 15 reports visit, commit and extension counts. Equal counts cannot establish internal access order or the number of machine instructions.

## Exact offline prices

The comparison class uses these same ordered FIFOs, witness rules and non-evicting certificates. It permits an offline opposite prefix of length r before paying for the remaining selected prefixes. It excludes arbitrary seeks, other path proofs, alternative adjacency orders, publication from partial searches, persistent positive caches and arbitrary graph indexes.

1. The full opposite tape gives length L and first nonempty arrival rank per vertex. At r = L it settles all roots alone.
2. For r < L every eligible negative still needs a complete proof. In fixed order, delete postings belonging to earlier complete negative closures from each ordinary selected tape. This preserves the remaining FIFO order because a closed set has no arcs to its complement. Already reached roots need zero selected deliveries. Each other root pays through its first direct witness, or the earlier enabled meeting against the opposite prefix, or exhaustion. Count the witness itself.
3. The fixed-order charged price is r plus the sum of these lengths. For the reordered charged price, complete eligible negatives first. Their union costs one edge delivery per outgoing arc and one end per vertex. Delete its postings from all other prefixes. Every proper reverse cutoff still owes this union, and positives cannot publish. This order achieves the smallest charged total at the cutoff.
4. For distinct price, union paid selected cells and add r. Moving eligible negatives first changes repeated charges but preserves the distinct set. On immutable sorted postings the delivered neighbor or end identifies the same cell uniquely as its preceding key. The offline calculation uses delivered values and the live replay uses preceding keys.
5. Check zero, exhaustion and every relevant arrival rank. Between these breakpoints the selected requirements stay constant and r strictly increases. Minimize each objective separately and break ties at the earliest r. Different optima may use different cutoffs.

The primary price comparisons are charged against fixed order and distinct against distinct optimum. For candidate factor `1+√k`, verify `cost ≥ optimum > 0` and `(cost−optimum)² ≤ k·optimum²` with integer arithmetic. Required checks use k=1 on charged only for v7, k=1 on distinct only for v8, k=s² on both for v10, k=m on both for v13 and k=final h on both for v14–15. Both v11 checks with k=m are diagnostics. Other declared-root and paid-root diagnostics, especially against reordered charges, are reported separately. Finite checks prove no universal guarantee.

## Repeated evidence and memory

[The cross-panel checks](match.py) require matching job layout, graph and workload pins within each inventory. Repeated cases must regenerate the same query and agree on all weakly connected components of the demanded terms under `shared`. This catches changes beyond the paid prefixes. Trace comparisons drop only the validated version and strategy. Name normalization replaces term columns in `pairs` (0, 1), `events` (1, 2, 4, 6), `decisions` (1, 2) and `skips` (1, 2, 3, 4), zero-based. Clocks, directions, flags, null ends, verdicts and skip order remain intact.

Each tiny trace is paired with the same input in a separate meter-only worker stream. Both must agree with the reference bag and with all reconstructed traversal counters. Price-table memory uses the meter-only request. `query_peak` is the full request's peak reserved bytes. `search_peak` includes operator input and scratch, with union and watermark directories inside scratch. `trace_*` reports the separate traced request. `off_query_peak` is the matching request with the operator unset. These are logical grant counters, excluding allocator overhead, RSS and cache traffic. Different worker positions and instrumentation can affect peaks. No inferred work is assigned to OFF, the guard responses or the mixed-goal decline.
