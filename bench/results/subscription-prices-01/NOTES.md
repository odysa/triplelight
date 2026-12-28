# Findings, attribution and scope

## What was already known

- A price per capacity cut is Lagrangian relaxation. A distribution over
  histories meeting expected capacities is the familiar convex combination
  in a decomposition master problem. Matching primal and dual objectives
  proves optimality of the relaxation. We use that fact as a compact check,
  without a new general duality claim.
- Block-aware caching already studies the cost of fetching a subset of a
  block and limitations of natural relaxations. See [Coester, Levin, Naor
  and Talmon](https://arxiv.org/abs/2205.12249). Here the cache holds
  answers, service may buy overlapping rows or columns and each changed
  word forbids its crossing. The two models have different admissible
  choices and tariffs. Do not transfer either competitive ratios or gaps.
- Conditional minima, dual coordinate updates and graph cuts are established
  techniques. [Lange and Swoboda](https://proceedings.mlr.press/v139/lange21a.html)
  coordinate binary subproblems using decision diagrams. [Lim, Jung and
  Kohli](https://arxiv.org/abs/1307.7793) study multidimensional prices
  for constrained binary optimization. In this experiment a two-word
  conditional minimum has at most two breakpoints. Its constancy over
  consecutive gaps permits a single sweep of all individual repricings.
- The closure structure of minimizing sets is classical. See [Picard and
  Queyranne](https://publications.polymtl.ca/5993/1/EP-R-79-15_Picard.pdf)
  for network cuts. Our discovery code obtains implications from tied
  paths in a short-state dynamic program. Verification uses neither
  residual arcs nor the implication list.
- Half-integral rounding and parity cuts have an extensive literature,
  including [Caprara and Fischetti](https://www.dei.unipd.it/~fisch/papers/theory_on_012_cuts.pdf#page=1).
  The [family proof](family/PROOF.md) specifies exactly which first-round
  inequalities its mixture survives. The repair itself is available by
  two rounds of half-integral rounding. There is no new general cutting
  plane method here.

## Failed shortcuts

An update price alone cannot repair history before or after the update.
It left the bound on oracle savings at 244 on the observed masks.
Reusing a vector optimized under an assumption of no changes was worse
than doing nothing to the reset prices. See [all stages](ablations.json).
A larger number of clean-coordinate updates does not imply a better
bound on another problem.

The search for an equality obstruction originally missed the implication
needed at roster 21. Omitting cut 20 left a compatible assignment.
Collapsing the two parity masks into a single check also fails. The
[removal tests](tests.py) check each alarm and signed coefficient
separately at the released prices. These tests do not exclude different,
possibly shorter proofs.

There is also a distinction between a strict inequality and a higher
priced value. Consider a single key requested twice per edition, dirty at
the update, capacity one, singleton service two, prices (0,8,0,2) in
eighths. No stay crosses the update. This example is checked by
[the tests](tests.py). The relaxed value is 38. There is no way for a
minimizer to saturate the charged update or terminal cut. Excluding
equality at 38 does not change the ceiling of 5, and the true cost is
6. An earlier development check incorrectly demanded that evaluating a
finite perturbation at step zero would strictly improve an equality
obstruction. We make no such assertion. We test the signed criterion
directly and only use it to improve integer-valued lower bounds here.

Discovery is a retrospective fit. The baseline costs and difficult
rosters were known when these procedures were chosen. In particular
a hand search on roster 22 motivated testing joint directions. The
released search reconstructs its own direction without a roster-specific
override. The independent verification does not use the search history.

## Trust boundary

[The verifier](verify.py) reads prices, signed tests and mixtures, plus
the earlier subscriptions, answer tables and start lists. It derives
the dirty set by comparing corresponding 64-bit words. It checks capacity
and service from the actual starts of both schedules. Optimality is for
those masks and the given logical tariffs. The earlier study establishes
the provenance of the workloads. No guarantee extends to a different
capacity, another granularity of invalidation, online competitive
scheduling, changes in real program memory, or repeated SPARQL execution
with a different policy.
