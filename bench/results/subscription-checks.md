# Which cache constraints must be checked together?

A repeated dependency query can leave an answer in memory for the next batch.
The planner must decide which answers are worth keeping across the graph update.
Pricing a slot separately at each gap can miss a conflict between two times.

## What the certificates say

For the [40 two-revision subscriptions](repeated-subscriptions-01/README.md),
resetting the 64-word cache at the update costs 41,244 logical units. The
offline optimum costs 41,051. Even the best
[independent slot prices](subscription-prices-01/README.md) certify only
41,047 after rounding each subscription up. Four subscriptions need more
information.

A stronger test asks whether the proposed retention histories can **coexist** at
a particular gap. Each test can choose a different joint distribution while keeping
every column's own history distribution fixed. Checking all individual gaps
closes three of the four remaining integer bounds. One carefully chosen pair
closes the fourth.

| Evidence | What changes when the check gets stronger |
|---|---|
| [All pairs on subscription 29](subscription-mixed-01/README.md) | Of 51,040 position pairs, only two affect the lower bound. Each adds half a unit to 1,949. One suffices after rounding. |
| [Arbitrary sets of gaps](subscription-mixed-01/joint/README.md) | The same formula covers any family of checks that includes the singletons. It depends on which of the two critical pairs occur inside at least one check. |
| [A designed family with repeated conflicts](subscription-family-01/README.md) | At 64 slots and four blocks, the original bound is 2,337/7 and the exact bill is 335. The proof quantifies the gain available from a limited number of two-gap inequalities. |

One proposed set of per-column distributions admits a separate coupling for
every pair drawn from gaps 56, 58 and 216. No coupling fits all three
gaps simultaneously. A different witness establishes the stronger result. The
[supplement](subscription-mixed-01/joint/PROOF.md) keeps the failed witness
and explains why agreement on the probability of an odd load can change
the bound.

## How to interpret these numbers

The subscriptions are fixed derived workloads. The block family is synthetic.
These prices and optima use the logical retention costs of the respective
models. They cannot predict query latency, bytes read or the savings of an
online cache. The two critical pairs are specific to subscription 29.

The linked studies contain proof details, exact replay commands and input
commitments. Replay requires Python and its standard library. No live endpoint
or external optimizer is involved.
