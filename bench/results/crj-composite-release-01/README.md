# Weighted common-goal reachability replay

A release build of the Rust operator produced **432 matching jobs and 1,464 retained rows**. Each of 18 fixed graphs is evaluated in three price regimes, two evidence modes, two search directions and both orientations of the property path. These are repeated variants of 18 graphs. They cover empty and absent predicates, loops, duplicate demands, shared postings, inverse paths, zero-length domain membership, skips and early termination.

Run from the repository root using Python 3.11 or later.

```sh
sh bench/vldb/crj/composite/replay.sh
```

The [capture protocol](../../vldb/crj/composite/RELEASE.md) gives the native build recipe. [The proof](../../vldb/crj/composite/MODEL.md) fixes the vocabulary, allowed evidence and comparator. The [summary](summary.json) is the release verifier output. A [separate audit](../../vldb/crj/composite/checkpoints.py) imports the fixture declarations alone, reconstructs FIFO words, repeated cells, closure ownership, row identities and the cut curves, and rejects eight deliberate mutations. Its [checkpoint results](checkpoints.json) preserve the interrupted cases.

## What the price buys

One selected delivery costs p. Its first visit to a particular posting and predecessor costs q more. Every opposite delivery costs K = p+q. An END counts as a delivery. A previously published negative closure can skip a whole posting. The scheduler buys the opposite event first if the proposed selected bill would strictly exceed the next multiple of K. It can then cancel the selected event if the new evidence settles the demand.

Both implementations checked **14,184 opposite cut positions**. For each job, choose one cut that minimizes the combined bill. Across 36 jobs the two objectives have no common minimizing cut. At equal prices the direct `floor` example costs 32. The exact optimum is 16. Combining the distinct minimum 7 and the delivery minimum 8 would create a false violation.

| Complete job outcome | Count |
| --- | ---: |
| Positive optimum, exactly twice optimal | 128 |
| Positive optimum, strictly below twice optimal | 280 |
| Zero optimum and zero paid cost | 24 |
| Above twice optimal | 0 |

## Two ways the guarantee can fail

**Interruptions.** The audit prices completed demands plus the current pivot through its latest delivered selected rank, allowing an earlier valid proof. It checks all 6,920 delivery positions. The proposal boundary matters. At 144 of 252 unresolved strict crossings, stopping immediately after the opposite event exceeds twice this partial optimum. The maximum additive excesses were 4, 1 and 2 for the quarter, equal and double regimes. In `start-union-composite-quarter-direct-forward-i0`, the middle of round 13 on pivot 11 costs 107 against twice 52. This is a logical interruption experiment. It does not measure service cancellation latency.

**Lookups.** The release issued 248 ambiguous posting-start previews and waived 76 proposed selected deliveries. Charging an additional unit for each such preview to the online policy alone breaks the unchanged bound in 32 jobs. Counting a delivery as a disk seek also fails for 48 synthetic ends after the largest possible ID. Directory lookups, storage seeks, time and allocator behavior need separate experiments.

## Scope and provenance

* The captured instrumented test uses the [operator source](../../../crates/triplelight-exec/src/path/crj/search/composite.rs) at commit `f783b96cc222797b3076aea66e01b77586b4b284`, tree `b5b59527849ec8b843008e2bb70ca9dc33a07980`. The evidence packaging commit is separate. The executable was built for aarch64-apple-darwin with Rust 1.100.0 and a locked release library test target. [The build identity](build.json) includes hashes for the compiler revision, lock, driver and executable. The receipts bind a particular local build and cannot attest to an independently rebuilt binary.
* [The bundle](bundle/receipt.json) preserves the new meter stream. The answer and trace streams share exact byte digests with the older [fixture archives](../../vldb/crj/composite/raw). Only the new collection has this build record.
* The test calls the row filter directly on an in-memory graph without a query memory ceiling. This replay supplies no HTTP, embedded application, persistent graph, Jena conformance or latency result. Unavailable or declined opportunities in real workloads require their own denominators. The policy stays opt-in.
