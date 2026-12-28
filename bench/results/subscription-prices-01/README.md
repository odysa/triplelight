# Can a better price replace the search through cache histories?

In the [two-revision study](../repeated-subscriptions-01/README.md), a
dependency review can keep 64 answer words between requests. One cache
slot is valuable at some times and free at others. Can one price per gap
explain the entire gain from knowing the actual changes in advance?

**Sometimes even the best prices miss a conflict.** On the same 40
subscriptions, resetting at the update costs 41,244 logical units. An
oracle knowing which words change costs 41,051, saving 193. We certify
that the highest bound obtainable by any nonnegative real prices on
these capacities is 41,045.25. Rounding each subscription up separately
gives 41,047. Four subscriptions require additional reasoning. A signed
occupancy test with at most two parity bits certifies all four.

These are independent checks of the *same* optimum as the earlier branch
certificates. Each price lower bound now has a matching upper witness that
works against all prices. This distinction matters if an optimizer is to
decide when to stop trying different prices. A failed attempt to improve
a bound alone cannot answer that question.

## Reproduce

Use a complete checkout, Python 3.12 and its standard library. No solver,
engine or graph download is needed. Start in this directory.

```sh
(cd ../repeated-subscriptions-01 && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c SHA256SUMS
sh replay.sh
sh replay.sh --search
```

The first replay checks the bounds and the sensitivity outputs using
stored vectors. The second also rebuilds the entire proof packet in a
fresh temporary directory. Either verification step fails on mismatch.
Keep assertions enabled. The scripts use [the roster and demand
expansion](../repeated-subscriptions-01/subscriptions.py) as their input
specification. Their own expansion runs in [problem.py](problem.py).

## What the checks establish

| What to verify | Evidence |
| --- | --- |
| Lower bound at a fixed vector | [Independent outgoing-stay calculation](direct.py) with [sparse prices](witnesses/prices.jsonl) |
| Impossibility of improving that bound with any other prices | [Mixtures of relaxed histories](witnesses/mixtures.jsonl) or a single released feasible history |
| Four strict inequalities at integer bounds | [Signed weights and parity sets](witnesses/exclude.jsonl) |
| Capacity, bills, matching optima and per-roster failures of ordinary pricing | [Results](report.json) from [the verifier](verify.py) |
| Price search, frozen vectors, changed masks and failed steps to reach exactness | [Trial ledger](witnesses/search.jsonl) and [ablation sums](ablations.json) |
| Synthetic inputs, corrupted witnesses and removing individual tests | [Checks](checks.txt) and [code](tests.py) |

The earlier solver could branch on a keep decision. Here the verifier
runs a small state calculation per column with no split on a stay.
It still enumerates the few effective full-row offers. The discovery
code solves auxiliary linear programs and tries multiple candidates.
A small certificate does not establish faster construction.

## Does the timing of the charge matter?

The entries bound how much the update-aware oracle *could* save. Smaller
is tighter. Each entry uses the sum of per-roster ceilings of lower bounds
and the same total reset bill. We retain each vector on its own even when
a previous one was better. The clean column assumes every word is reusable.
The frozen column applies exactly those prices to the observed changes.
The refit column uses actual changed-word membership during the search.

| Search allowed | Clean | Frozen | Refit |
| --- | ---: | ---: | ---: |
| Repeat reset prices | 3,433 | 244 | 244 |
| Reprice update boundary alone | 2,841 | 1,568 | 244 |
| Reprice one position anywhere | 2,651 | 773 | 209 |
| Up to eight individual changes | 2,522 | 813 | 199 |
| Also allow paired changes | 2,471 | 744 | 197 |

The [earlier bound](../repeated-subscriptions-01/README.md) of 463 on
observed changes used the released service and write prices. Here we
minimize each priced column exactly. With repeated capacity prices alone
this gives 244. Refitting the update price leaves it there. Allowing an
internal price to move improves it to 209. Reusing the clean paired-change
prices weakens it to 744. These numbers concern the quality
of bounds. Changing a price does not itself save a single service unit.

The single-coordinate improvement uses two conditional breakpoints per
local time segment. [The derivation](PROOF.md) gives an O(N + TR)
sensitivity sweep over T positions and R+1 candidate values after demand
expansion. Whole-vector search has extra passes. A final simultaneous
price move changes four positions on roster 22. It raises the numerator
by four eighths on a plateau. The [discovery code](search.py) stops at a
replayable certificate. Its grid and stopping rule can fail elsewhere.

## A conflict between two positions

The [contiguous family](family/README.md) shows why this is more than a
rounding accident. A single edition with 65 rows, 64 slots and 196
batches has ordinary bound 212 and exact cost 213. Even knowing the exact
set of feasible column-history marginals at *each individual gap* and
adding all first-round half-integral capacity combinations as defined
in the [construction](family/PROOF.md) leaves the same gap. Two different
correlations between columns satisfy the local tests. No single feasible
plan achieves their mean. One mixed row per block together with one
capacity and one parity charge reaches the optimum while keeping the
priced objective submodular. Repeating blocks makes the additive gap grow.

This example uses synthetic contiguous requests. The four empirical
proofs use a different test. The two results do not imply that every
possible history problem admits a two-gap proof.

## Limitations and prior work

This is retrospective algorithm development on known examples. The
clean search takes the old reset prices and the demand only. The second
stage can see which words changed. A live subscriber may lack both
future demand and invalidation information. All results are logical
tariffs on released records, with no claim about latency, memory saved
by the engine or wall time of the solvers. No SPARQL answers are
regenerated here. Keep the earlier independent answer qualifications
and workload limitations.

The first development attempt at roster 21 missed a cut and admitted a
spurious assignment. A search that ignored implications found three
of the four proofs. The final checker optimizes directly over histories
with prescribed parity, independent of how the weights were found.
Other attempted tests and small-instance failures are described in
[the notes](NOTES.md).
