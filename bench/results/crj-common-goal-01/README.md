# Exhaustive common-goal reachability checks

[Reproduce the oracle](../../vldb/crj/common_goal/README.md) and read the [price definitions](../../vldb/crj/dual_cost/README.md) and [integer bounds](../../vldb/crj/dual_cost/ROUNDING.md). This is a finite check of FIFO posting work on immutable directed graphs. It exercises no database, wall clock or external benchmark. A logical delivery includes an end-of-list result. Repeated use of one posting cell adds a delivery each time and adds to distinct work once per direction.

## Replay

Use Python 3.11 or newer from the repository root. All inputs are constructed deterministically. No engine or network access is needed.

```sh
python3 -B -W error -m unittest discover -s bench/vldb/crj/common_goal -t .
python3 -B -W error -m unittest discover -s bench/vldb/crj/dual_cost -t .
python3 -B -W error -m bench.vldb.crj.common_goal --vertices 3 | cmp - bench/results/crj-common-goal-01/exhaustive.json
```

The [result](exhaustive.json) covers all 512 directed graphs on three labels including loops. Each graph has three possible goals, two path operators and 15 ordered nonempty root subsets, giving **46,080 batches**. Every batch repeats a demand. Free identities, absent edges, empty lists, self-returns and publication after negative exhaustion matter to the verifier.

* Both witness rules agree with transitive closure. Exact serial pricing matches the independent dynamic program in 92,160 comparisons. The 43,008 comparisons for each of permutation and interleaved pricing operate on unordered root sets under both witness rules.
* Completing both directions of a paired step but also checking meetings reduced the charged work on 12,963 batches. Funding only fresh cells sometimes costs more deliveries. All 580 losses remain counted.
* Two Product schedules and two witness rules give 184,320 replays. The fixed cap passed 92,160 distinct and 46,080 meeting-enabled delivery comparisons against the exact optima.
* The streaming cap ran once per batch with meetings and passed 92,160 comparisons across the two prices. The checker saw 21,596 roots with no selected delivery. It verifies each selected and opposite cell against a second ordinary traversal and tests the factor using only the number of roots that actually paid.

There are no small-graph violations for the uncapped distinct cost or the direct-only delivery cost in this enumeration. Larger unit fixtures show both fail. A two-root instance with an exit path costs 17 distinct cells against 7 offline before the cap, and 16 with it. A direct-only example costs 25 deliveries against 10 offline even with the cap. Use the meeting premise for the simultaneous guarantee.

## Scope

The scheduler buys at most one opposite delivery on each selected step. The opposite search is persistent, negative certificates remain available and work is priced in two ways. The distinct comparator can reorder roots. The delivery comparator keeps their given order. The tight deterministic lower bound assumes the stated FIFO proof rules and adjacency disclosures. It does not extend to arbitrary graph indexes, extra metadata or other proofs. The calculation excludes hashing, lookup work, memory management, storage access, output and elapsed time.
