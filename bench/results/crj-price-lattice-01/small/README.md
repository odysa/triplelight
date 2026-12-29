# Testing nonzero changes on a minimum-price face

The earlier two-vertex check found 1,432 free classes in 1,728 rooted games. **Every paid increment was zero.** An extractor returning an all-zero change table could pass those cost checks. This kit adds 336 rooted games with 379 nonzero increments, including 143 faces of rank two and one of rank three.

A separate result concerns how much randomness exact optimality requires. The [construction and proof](QUADRATIC.md) give acyclic graphs with 14 demands, a fixed optimal ratio of $13/12$ and an integral target on every cap. Every individual cap passes the period-one test. The joint minimum number of equiprobable draws grows quadratically in graph size, even though a lottery on three plans suffices. This order is tight under the stated three-coordinate and integrality assumptions.

## Reproduce

Run from `bench/results/crj-price-lattice-01` using a local checkout. The dependencies are the sibling `raw` and `proof` directories, [the original price game](../../crj-price-game-01/GAME.md) and local Python CRJ modules. The [source list](SOURCES) pins the original files by installation location. The checker selects Python flow verification and disables the optional native proposer. No dataset, external dependency, network, compilation or live query execution is involved.

```bash
python3.12 -IBS -Werror small/verify.py --pins --check
python3.14 -IBS -Werror small/verify.py --pins --check
```

Both versions reproduced [report.json](report.json) byte for byte. Without `--check` the script prints the computed JSON. The `--raw`, `--proof` and `--game` arguments override the three directories for staged installations. With `--pins`, `repository/` in the source list refers to the root of the game checkout. Omit `--pins` when testing a modified implementation against the same results.

## Coverage

| Family | Games | Nonzero increments | Rank 0 | Rank 1 | Rank 2 | Rank 3 |
|---|---:|---:|---:|---:|---:|---:|
| Full prefix products with ties or a positive demand | 12 | 15 | 0 | 9 | 3 | 0 |
| All directed dependency subsets on three tied blocks | 64 | 135 | 0 | 18 | 46 | 0 |
| Seeded weighted trades with shuffled IDs and acquisition order | 128 | 220 | 0 | 36 | 92 | 0 |
| Seeded uniform directed graphs on three vertices | 128 | 0 | 128 | 0 | 0 | 0 |
| Four supported caps and an unpaid counterexample | 2 | 5 | 0 | 1 | 0 | 1 |
| Quadratic draw family | 2 | 4 | 0 | 0 | 2 | 0 |
| Total | 336 | 379 | 128 | 64 | 143 | 1 |

[Cases](families.py) use genuine ordered FIFO streams. The three-vertex sample uses seed 381 and tests the nine possible directed edges independently with probability one half. The weighted pairs use seed 338 and deliberately construct ties. Their forward sides share a tail while reverse streams are disjoint. The sample retains the all-zero outcome on the uniform graphs. Case frequencies do not estimate prevalence in natural workloads.

## Verification paths

1. [Prefix enumeration](cuts.py) uses the original explicit walk and verdict matrices. It visits 1,926,793 unrestricted prefix vectors. For additional all-negative instances it first checks every pair of lengths against the condition that one side is exhausted. A nonempty proper prefix cannot settle such a pair. Deleting it strictly lowers the supported cost because the maximum cap has positive weight. Thus the endpoint product is exhaustive for optima on these instances. It contributes a separate 247,808 vectors. The two enumerations together admit 325,911 feasible candidates.
2. The same module sums directed capacities on every binary assignment, including auxiliary vertices. A Python integer holds a bit for each assignment in a batch. A carry propagates between cost bits independently per assignment. Filtering from most to least significant bit retains exactly the minima. This covers 37,017,136 assignments across the final networks. Every winning cost is rechecked by scalar addition. An additional 10,220 scalar cuts on 180 random capacity graphs check the packed enumeration with forced batch splits.
3. [Agreement checks](agreement.py) compare every minimum cut with both residual closures. All 926 optimal binary cuts project to 892 distinct prefix vectors, including 34 excess auxiliary choices. The independent FIFO enumerator yields exactly those prefixes. For 268 games a separately materialized complete one-sided network also agrees. The remaining cases allow positive meeting witnesses. At every refinement the reference solver checks the pending roots. In 32 rounds the canonical minimum had already finished while another minimizing plan still required inspection.
4. Vertices with equal membership columns across the complete optimum set form a semantic class. This reconciles opposite terminal labels and different component orders between the two extractors. Every single-class addition is priced by subtracting directly enumerated vectors. There are 637 such comparisons, 515 nonzero. The checker runs the incremental ledger on all 417 admissible orders across the games. The two solvers selected different projected orders on 64 games. Their per-class changes agreed.
5. [Integer checks](arithmetic.py) compare the basis of the incremental changes with the basis of every optimum minus the origin. An independent gcd-of-minors calculation checks rank, index and 1,332 convex-combination targets. In 227 checks the joint period exceeded the target's coordinate denominator. Each target uses a directly known attainable distribution.

For the last check, projection away from the last coordinate is injective on the supporting hyperplane because its coefficient is positive. Let $L$ be the projected lattice, $a$ its origin before translation and $q$ the least denominator of the full target $T$. Add $q(T-a)$ after projection to form $L'$. For targets in the affine span the ranks agree. The ratio of the two maximal-minor gcds is $[L':L]$, the order of the added vector modulo $L$. The required arithmetic period is $q[L':L]$. This is a necessary divisibility condition for general games. Attainability in [the quadratic family](QUADRATIC.md) follows from a separate explicit lottery.

## Why a zero price matters

Two tied blocks with two and four forward roots share one hub along with a forced forward root. They can instead buy one and two private reverse tails respectively. The supporting price pays only caps 1 and 7. The four minimizing vectors are

```text
15 16 17 18 19 20 21
16 17 18 19 20 20 20
17 18 19 19 19 19 19
18 18 18 18 18 18 18
```

The paid lattice has rank one. A diagnostic that assigns the remaining axes zero weight after the solve extends the two chain steps to rank two, but the actual difference vectors have rank three. Their minor on columns 1, 2 and 4 has absolute determinant one. The inferred off-chain vector begins `17 17 17` where the direct vector begins `17 18 19`. Enumerating all optimum intersections and unions identifies exactly caps 1 and 7 as modular, in agreement with the reference criterion. Only positively priced coordinates or separately verified modular coordinates are justified by the chain.

These checks exercise logical posting costs and exact integer schedules. They provide no runtime comparison or evidence for a production default.
