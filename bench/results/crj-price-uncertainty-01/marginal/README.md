# Exact checks for uncertain prices on retained traversal prefixes

This standalone artifact constructs small instances and checks a marginal threshold rule and a minimum-cut construction. It uses Python 3.10 or later, the standard library, integer capacities and exact rational probabilities. Every input is generated locally.

## Replay

From this directory run

```sh
set -eo pipefail
shasum -a 256 -c SHA256SUMS
python3 -IBS -Werror toy.py | cmp - toy.json
python3 -IBS -Werror verify.py | cmp - report.json
```

[The implementation](prefix_pricing.py) accepts a list of ordered cell labels for each forward and reverse cursor. A clause `(a,i,b,j)` requires position i of forward cursor a or position j of reverse cursor b, with all indices starting at zero. Cells include the role. A cursor has no repeated cell. Free demands can be removed first. If no clause remains, the empty plan suffices and the checks avoid division by zero.

## A four-root separation

[The toy generator](toy.py) builds an explicit directed graph and records a delivery for each neighbor and each list end, including an empty list. A cell records the role, current vertex and previous neighbor, with a separate symbol for the beginning of a list. Four sources share a two-edge suffix in pairs. On the reversed graph four targets have two private edges to a shared vertex and then two common edges. The two components are disjoint. The [complete edge list](toy.json) specifies all inputs.

All 16 demands are false. Each requires exhaustion of its forward source or reverse target. If any source is incomplete, every target must be complete. Thus every feasible plan contains one of two plans. Let Cₖ charge min(k,m) for a cell read m times.

| Plan | C₁ | C₂ | C₃ | C₄ |
|---|---:|---:|---:|---:|
| Complete forward | 18 | 28 | 28 | 28 |
| Complete reverse | 21 | 26 | 31 | 36 |
| Separate minimum cuts | 18 | 26 | 28 | 28 |
| Expected ratio at forward probability 26/33 | 205/198 | 35/33 | 45/44 | 35/33 |

Forward alone attains both endpoint optima. For all caps the exact worst expected ratio is **35/33**. The displayed lottery gives the upper bound. A second cut minimizes 4 C₂ + C₄ and returns 140. Any lottery meeting ratio T on both caps pays at most T(4 × 26 + 28) = 132 T for this fixed combination. Thus T ≥ 140/132 = 35/33. The individual optima supply a lower bound on the combined optimum, with strict inequality here.

The price is fixed independently of the random draw. Allowing it to depend on the sampled plan raises this lottery's expected worst ratio to 37/33.

## What is tested

**Threshold.** A feasible marginal vector x is nonincreasing along each cursor, lies in [0,1] and satisfies x_f + x_b ≥ 1 per clause. For one common t in [0,1), take forward i when t < x_i and reverse i when t ≥ 1 − x_i. The finite evaluator sorts all breakpoints, uses each interval's left endpoint and assigns its exact length as probability. This convention covers threshold ties. It returns at most one more outcome than the number of events.

Positions of the same cell have nested inclusion intervals because the role is part of the cell. The expected cap cost equals the sum over cells of the k largest marginals with zero padding. For any other lottery with the same marginals those k positions can contribute no more than the cap, so this simultaneous equality is best possible. The tests also compare with the hinge formula minimizing k s + Σ max(0,x_i − s) over s ≥ 0 separately for each cell and cap. A common nondecreasing concave price with g(0) = 0 is a nonnegative combination of caps by taking consecutive drops in its increments and appending a final zero increment.

**Cuts.** Selected forward events are on the sink side, selected reverse events on the source side. Infinite implications go from earlier to later for forward prefixes, later to earlier for reverse prefixes and forward to reverse for clauses. For each forward cell add source → auxiliary of capacity k and auxiliary → event of capacity one. Reverse cells use event → auxiliary of capacity one and auxiliary → sink of capacity k. Choosing the auxiliary side charges the smaller of k and the selected multiplicity. With n events, n + 1 suffices for hard arcs. For nonnegative integer cap weights w the code uses separate weighted gadgets and hard capacity 1 + n Σw. Every cut is checked against a flow, then decoded to a feasible plan with equal direct cost.

**Finite experiments.** [The verifier](verify.py) checks the following cases. [Exact output](report.json) retains all counts.

* All six irredundant threshold patterns per root pair on two length-two cursors per role give 1,296 instances. All clause subsets on three one-event cursors per role give 512 more. Another 25 disconnected chain graphs vary two lengths from one through five. In total 63,308 feasible prefix vectors independently check 4,178 single-cap cuts and 1,833 weighted cuts.
* For 1,320 nonfree two-cap instances, direct mixtures of cost points, dual supporting prices, weighted cuts and threshold reconstruction agree. Six instances require a ratio above one. The remaining 1,314 have a common minimizer.
* On two fixed systems the grids with denominators two and three contain 1,266 feasible marginal vectors. Every one passes exact reconstruction, prefix and clause checks, and all 3,532 cap equalities. Among 702 two-plan lotteries with weights 1/3 and 2/3, threshold reconstruction strictly improves at least one cap in 152 and worsens none.
* On the four-root toy, 69 nonzero nonincreasing increment vectors with entries in 0…4 give worst ratio 35/33. In 31 cases the sum of separate weighted minima is strictly smaller than the joint minimum.
* Sixteen mutations expose wrong arc directions, weak implications, per-cursor charging, mixed roles, incorrect breakpoint handling, independent draws, incorrect cap linearizations and adding separate optima as an equality.

The scripts evaluate the threshold construction on supplied marginals, solve individual weighted prices by cuts, and give exact certificates for the selected games. They do not implement a general multi-cap LP solver. The finite tests use synthetic instances and make no engine-performance claim.
