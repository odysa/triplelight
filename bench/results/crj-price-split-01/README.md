# How much can hidden reuse prices cost a reachability join?

Several searches can read the same posting. A single cost for every repeated read can hide an expensive direction. What can a competitive reachability join guarantee if the scheduler sees the replies but never learns their prices?

A single trace can have competitive ratio **2** for every common concave reuse price and **969/131** for an assignment varying only by orientation. In this synthetic example every posting is visited at most once by any one cursor. A cache hit may reduce the charge. Each cursor still needs its own reply. No measurement of wall time or claim about actual cache behavior is implicit.

| Graph information | Price information | Worst-case factor in reply cost |
|---|---|---:|
| Only disclosed replies | Known concave tariffs | 2 |
| Only disclosed replies | Unknown common price | 1+√m, also against randomization |
| Only disclosed replies | Unknown, independently varying across keys | 1+m, also against randomization |
| All menus and keys | Unknown, independently varying across keys | m, deterministic |
| All menus and keys | Same, fixed before random draw | (1+m)/2, randomized |

Each hidden price is nondecreasing and concave in the count of cursors served. It starts at zero, has first marginal one and is flat from the positive integer m. The table gives sharp uniform factors over finite instances with a positive optimum, in the limit of growing instances. Permitting the adversary to vary prices independently means it can assign different admissible curves to different keys. No statistical independence assumption is made. A role is part of a key. The two orientations have distinct keys even when they visit the same vertex.

The plateau m caps the number of *charged* occurrences. The graph can have more than m visitors to a posting. In the common-price row, 1+√m is the sharp uniform infimum. The existing integer reserve with resolution Q gives an additional 1/Q in the upper bound at m≥2 and Q≥64. The [complete product](bound.md#a-hard-limit-on-visitors) also establishes the deterministic and known-graph lower bounds for independently varying prices with at most m visitors. The randomized online lower bounds use larger populations. None gives a guarantee on elapsed time.

* [Online disclosure model, race, and lower bound](bound.md) gives the hidden-price upper and lower bounds and a graph realizing the common-price blind spot.
* [Randomized online lower bounds](traps.md) use bounded-degree DAGs and inputs fixed before the coins. A [simpler path argument](online.md) gives a weaker bound with fewer roots.
* [An exact trade-off](preference.md) gives all achievable pairs of guarantees when one bit swaps the prices between directions.
* [Fixed schedule audit](ratio.md) gives a cut oracle for the worst price, with an explicit comparator.
* [Known-graph lottery](lottery.md) gives the compact LP, its proof and the sharp guarantee.
* [Finite support](budget.md) proves Θ(1/k) worst additive loss at fixed m≥2 with at most k plans.
* [Structured exception](support.md) gives a different family with quadratic decay in the support budget and a matching leading term.

## Reproduction

From the repository root with Node.js 20 or newer, Python 3.11 or newer, Bash and diff, run

```sh
bash bench/results/crj-price-split-01/check.sh
```

There are no package dependencies, datasets, timing thresholds or services. The runner compares its deterministic output to [expected.json](expected.json) and pipes independently checkable rational witnesses to Python.

| Check | Coverage |
|---|---|
| Buyer and oracle | 522 graph, demand, certificate and cutoff cases, 128,296 prefix vectors, 90,380 feasible, 2,088 race runs |
| Hidden suffix | 700 cases varying cutoff, speed, demand rotation, favored direction and common-chain length |
| Hard visitor cap | 87,380 complete-product masks, 1,012 feasible, 128 hidden continuations |
| Sparse continuations | 272 small references with 1,088 cuts plus 144 targeted cuts and 168 order checks |
| Direction preference | 250,240 scalar cases with two inequalities each and 5,220 schedule runs checked against all feasible prefixes |
| Known-graph lottery | 490 games, 2,064 retained pure alternatives and 21,506 pricing scenarios in the matrix LP |
| Ordered groups | 13 graph sizes through n=32, 2,035 nonempty plan restrictions through n=9 |
| General lower bound | 26,980 vertices and edges, 69 demands, 8,192 reverse completion masks, 31 projected plans, 256 aggregate price vertices |

The two LP formulations share the small exact [simplex solver](simplex.mjs). It checks every primal and dual equality and inequality needed for an optimal certificate. A separate [rational verifier](audit.py) uses the opposite orientation to generate pure plans, recalculates costs from keys and checks the mixed strategy against every price and the dual against every retained plan. It also checks the sparse construction from the ordered family. Neither checker is a production LP solver. The [matrix](game.mjs) tests deliberately stay tiny enough to exhaust. The race and the comparator share a graph object. The online policy reads only the demands, roots and replies disclosed by the cursor adapter. This information boundary is a property of the code.

The experiment concerns fixed streams, fixed binary monotone certificate menus and reply counts. It allows retention of replies. The cost excludes upstream join enumeration, demand extraction, memory, eviction, signaling, cancellation and elapsed time. Cross-orientation sharing and adaptive prices require different proofs. No server, storage or execution defaults change.
