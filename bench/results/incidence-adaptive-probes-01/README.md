# When a singleton chooses the next posting

One cheap lookup can identify which expensive adjacency list matters. In the [example and proof](PROOF.md#three-answers), a fixed set of whole lists costs $2t^2$ entries in the worst case. Read a singleton row first and follow its reply to at most one column. The exact worst cost falls to $2t+1$ for every integer $t\ge3$. Each list costs its original degree. All row and column degrees are already known.

**The ability to skip matters.** A fixed order that may only stop at a prefix still costs $2t^2$ in the worst case. Let that order pass over lists whose replies are already determined, and it matches the two-probe strategy. No entry is determined initially. The [price table](PROOF.md#statement) also covers overlap discounts and a stronger discount for all currently implied positives.

For one simple RDF predicate, the score counts this bag of solutions.

~~~sparql
SELECT (COUNT(*) AS ?n) WHERE {
  ?s <urn:p> ?o .
  ?s <urn:p> ?v .
  ?u <urn:p> ?o .
}
~~~

Each central edge has $r_s$ choices for `?v` and $c_o$ for `?u`, including choices reusing an edge. Subject and object are separate roles even when the term IDs agree. The example has $4t^2+3t+1$ edges and $5t+2$ labeled degrees. Even a linear pass over those degrees leaves the two-probe method linear in $t$.

## Reading guide

* The [six-cell witness](PROOF.md#a-six-cell-witness) forces the fixed price directly. The [one-direction bounds](PROOF.md#one-direction) show why the cheap row and a column are both useful. A [certificate](PROOF.md#both-directions-and-certificates) describes which replies would settle one instance. Finding those replies can cost more.
* Under a [uniform prior on labeled fillings](PROOF.md#uniform-labeled-fillings), let $h$ be the probability that the singleton names a high column. The minimum expected price for an exact adaptive policy is $1+2th$, or $1+(2t-1)h$ when charging only once for each observed positive or discounting all implied positives. This prior gives each feasible matrix equal weight. It gives neither the three scores nor their degree classes equal weight.
* The [general rule](PROOF.md#a-sufficient-rule-for-other-messages) bounds a strategy for arbitrary integral endpoint weights. Compare that bound to a [fixed plan](../incidence-price-source-01/README.md) before probing. Optimality of the two probes is specific to the constructed family.
* The [background on earlier results](../incidence-price-source-01/README.md#earlier-results-and-scope) covers the degree statistic, matrix interchanges and priced views. The proof uses elementary switches and cycle rounding. The oracle uses standard finite decision trees. The claims concern this precise access model. They do not assert historical priority, a distribution for RDF workloads, physical skipping capabilities or engine speedups.

## Replay

Use a clean copy with LF endings, CPython 3.12 or 3.14 and only the standard library. Run here. The first command is the short CI check. The second adds the offline exhaustive checks on the bounded cases below. Neither imports the fixed planner or needs the sibling packet.

~~~sh
python3.12 -IBS -Werror tests.py
python3.12 -IBS -Werror tests.py full
~~~

The [runner](tests.py) compares every file to [SHA256SUMS](SHA256SUMS). Add `--pin DIGEST` to check that inventory against its independently obtained SHA-256. Authenticate any untrusted code before execution. Each child in the [offline replay](oracle/verify.py) has a 30-second timeout.

**Short check.** Regenerate [tiny controls](oracle/tiny.json) and the [seed](oracle/seed.json), a separate $4\times6$ example with 108 fillings. Fixed probes cost six, the best adaptive strategy costs four and the prescribed order with terminal stopping costs seven. Skipping determined lists in that same order costs four. Count the family at $t=2,3$. Independently recompute the scores of 333 [witness fillings](oracle/witness.json) and find a pair of different answers differing on precisely the four chosen lists for each of the 189 choices of $p,q,j,\ell$.

**Offline replay.** Regenerate all six JSON outputs and compare their bytes and [digest map](oracle/replay.json). Alongside the seed, a [padding control](oracle/padding.json) adds a universal row and column. At the [boundary](oracle/boundary.json) $t=2$, all 750 fillings give a dynamic row-only optimum of seven. Extrapolating the theorem to nine would fail.

At $t=3$ the [adversarial subset](oracle/witness.py) contains 333 of 12,383,280 fillings. Restricting the possible inputs can only decrease the minimax optimum, including when extra inferences reduce fees. The subset alone forces whole-price lower bounds of 18 fixed, 7 adaptive, 22 adaptive rows and 18 adaptive columns. It also forces 6 for adaptive dynamic prices. These match the full-space upper bounds. Its other discounted directional values are only lower bounds. Its frequencies have no role in the uniform-prior result.

The [separate counting program](oracle/counts.py) counts labeled choices and caches suffix counts by the sorted remaining capacities. It checks the forward and reverse switch identity for $t=2$ through $6$. The [census](oracle/counts.json) gives integer sums for the proved two-probe policy when $t\ge3$. Divide by `total` for the mean. Only the small complete cases use exhaustive expectation optimization.

## How to read the oracle

[exact.py](oracle/exact.py) enumerates binary matrices with the supplied margins and sums the degree products directly. A state $S$ is the set of fillings compatible with the replies so far. Stop for zero additional cost exactly when their scores agree. Each informative probe partitions $S$ by its entire reply into children $S_i$. For fee $f$ at this state, minimize $f+\max_i V(S_i)$ for worst cost, or $|S|f+\sum_i V(S_i)$ for the sum of costs over all fillings. The uniform mean divides that sum by the number of fillings. Each selected tree is replayed to check the objective and coverage. Fixed masks must separate every pair of different scores. An individual certificate need separate only the pairs involving its own filling.

List indices and mask bits start at zero with rows first. `costs` gives pairs of fee and frequency. `tree` hashes the visited nonterminal states, actions and fees. `initial` excludes only initially implied positives. `skip` charges a whole degree unless the reply is fully determined. The union control minimizes the worst number of distinct observed edges over fixed masks. Exponential search is capped at 12 lists for complete enumeration, 17 for the supplied subset, 1,024 fillings and 200,000 solved states per objective.
