# What the proof checks establish

Run [verify.py](verify.py) from the installed proof directory with Python 3.12 or 3.14. It uses the standard library and the files listed in [SOURCES](SOURCES). All paths are relative to this directory. The tests require no query files, service access or native executable.

~~~sh
shasum -a 256 -c SHA256SUMS
shasum -a 256 -c SOURCES
python3.12 -IBS -Werror verify.py
python3.14 -IBS -Werror verify.py
~~~

The verifier checks both manifests and compares each program's output with its saved report. Each program can also be run directly with the same Python flags and no arguments.

## What was recorded

The [acquisition plan](../raw/PLAN.md) documents three incomplete attempts at enumeration. The first exceeded the class limit on an intermediate network. The second expired on the same game. The third reached the final network but still exceeded 128 free milestone classes. Each had reached sixteen cases before query 143 with meetings. The original projection limits were 128 classes and 4,096 plans.

The fourth registration changed the object being recovered. [The inspector](../raw/resolve.py) refines every possibly purchased frontier, using [the residual checks](../raw/residual.py). [The chain calculation](../raw/moves.py) then collects integer increments, independently replays the two extreme prefix vectors against the input and checks the price of each move. It does not replay every chain member or enumerate every plan. The published data retain [the earlier sixteen cases](../raw/prefix.jsonl) and [twenty chain records](../raw/faces.jsonl). An absent earlier enumeration is distinct from a face containing no plans.

The [registered arithmetic replay](../raw/inspect_slots.py) compares the earlier projections where present, checks the support against the [price ledger](../../crj-price-game-01/evidence.jsonl) and computes the [draw bounds](../raw/slots.json). Its minor calculation uses at most three positively priced coordinates. Its subset test relies on at most two individually effective components on these records. Neither condition is a hypothesis of the general chain theorem.

The [original small tests](../raw/check.json) covered 12,750 binary cuts and 351,044 rooted prefix vectors. They reconstructed 3,324 minimizing rooted vectors with no nonzero paid steps. The additional rank-two fixtures here exercise genuine changes. None of these public checks reconstructs the private networks underlying the twenty preserved cases. The aggregate records do not supply the graph, individual flow proposals or component dependency orders. The conclusions about those cases remain conditional on the archived model, verified cuts and inspection records. Queries 125 and 132 repeat the same input within each rule.

## Additional tests

| Program and report | Scope |
| --- | --- |
| [check.py](check.py) · [report](report.json) | Exhaustive binary cuts, prefix products, basis equality, witness heights and rooted examples |
| [bridge.py](bridge.py) · [report](bridge.json) | Component correspondence, registered frontier refinement, projected schedules and period replay |
| [independent.py](independent.py) · [report](independent.json) | Standalone graph construction, cover enumeration and reductions without project imports |
| [audit.py](audit.py) · [report](audit.json) | Draw sumsets, equality cases, scaled trees and binary certificates |

[chain.py](chain.py) stores every free component, including auxiliary-only components. Its numbering and forced-side labels differ from the recorded implementation. The comparison in [bridge.py](bridge.py) matches components by their purchase vertices and compares the signed increment on each such component. Auxiliary-only increments must vanish. This tests 270 synthetic objectives and twelve rooted cases across the paired and meeting rules. In the rooted cases the actual inspector performs 30 refinements. All 30 projected components have nonzero steps. The test checks 804 multisets of up to three draws against their nested threshold cuts.

The same program applies full-dimensional Hermite reduction directly to all twenty recorded increment multisets, with rational targets reconstructed from the exhibited support. It compares the periods with the projected minor calculation and checks equality with the exhibited denominators. Ten cases give a larger period than the target denominator alone. Both replays share the same public game and chain records.

The reference checks exhaust 10,200 binary cuts on 320 random graphs and 203,366 prefix vectors on 240 synthetic networks. For 960 prices they check the complete paid images against the chain and compare integer bases. For 939 faces they compare all two-draw paid totals with all admissible integer heights. Among 7,664 tested schedules, thresholding strictly reduces an unpaid cost in 394. The tests also challenge cross-role cells, unfinished purchases, saturated prefixes, impossible heights and nonmodular caps.

[weighted.py](weighted.py) constructs 80 further rooted games of rank two. For 320 rational targets the period agrees with a separate gcd of minors check and exceeds the original target denominator in 36 cases. These programs share graph and flow code with the earlier CRJ price game. Prefix enumeration provides an independent baseline on the synthetic cases.

The standalone check tests 2,109 nonempty labelled graph and clique-size pairs on four and five vertices. It constructs a connected first-family example and exhausts 25,000 whole-search covers. For the second family it builds connected examples with and without the nonempty-start strengthening and verifies both orientations of a dependency. It checks every cap through saturation on a family of covers containing a subset of every feasible cover. Its draw-count tests cover the earlier lower-bound construction, which can require strictly more than $2D$ draws.

The composed construction is tested separately. Exact sumsets include all four orientations of the two large blocks. Tests for $D=1$ through $8$ give 272 draw-count checks with and without the preliminary half-target step. Seven further cases exclude any two-plan law at the no-case minimum. The checker evaluates 1,056 knots of the piecewise linear cap bounds for 64 proposed laws. A five-vertex graph with one edge demonstrates why the earlier construction alone gives no equality guarantee at $2D$.

Two small rooted realizations each have 7,899 vertices and 5,601 demands. The CRJ oracle checks positive-length and reflexive semantics, before and after connecting the center, under both proof rules. The price network checks all 49 caps through saturation and the supporting price. The compressed certificate uses a 201-bit draw count. The larger draw constructions are checked by arithmetic. These finite tests supplement the proofs and make no timing claim.

## Mathematical antecedents

The cut and game conventions come from the [CRJ marginal formulation](../../crj-price-uncertainty-01/MARGINALS.md), [price game](../../crj-price-game-01/GAME.md) and [earlier support argument](../../crj-price-game-01/MINIMUM.md). The latter addresses support size. Equal draw counts introduce a different integer condition.

- The description of minimum cuts by residual closure is the classical Picard and Queyranne result, *On the structure of all minimum cuts in a network and applications* (1980).
- The chain proof uses modular functions on a finite distributive lattice and the diminishing-returns inequality. Related background includes Edmonds, *Submodular functions, matroids, and certain polyhedra* (1970), and Lovász, *Submodular functions and convexity* (1983).
- The common threshold and largest-coordinate bound specialize order-polytope and submodular optimization arguments. The [earlier literature note](../../crj-price-uncertainty-01/PRECEDENTS.md) links work by Stanley, Hazan and Kale, Ogryczak and Tamir, and Veldt, Benson and Kleinberg.
- The index and basis arguments use standard Smith and Hermite normal forms. Polynomial algorithms are classical, including those of Kannan and Bachem (1979). The small Euclidean reference reducer here has no claimed polynomial bit bound.
- The hardness proofs use CLIQUE from Karp, *Reducibility Among Combinatorial Problems* (1972). The positive parameter bound invokes H. W. Lenstra Jr., *Integer programming with a fixed number of variables* (1983).

The proofs specify how these tools apply to oriented posting cells, milestone contraction and equal-draw witnesses. They do not establish a priority claim for the general tools.
