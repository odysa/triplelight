# How many inverse positions does a join need?

[The experimental incidence reader](incidence.md) stores a reverse list of
positions pointing into each forward relation. Can an index keep only
counts for a block and still locate an answer in the join? On one pair
of Wikidata predicates, **80.041% of the input slots** are in blocks where
counts suffice for all join prefixes, but those blocks account for just
**1.136% of the answers**.

The following offline experiments investigate what position information
a reader could omit. They leave TripleLight's on-disk formats and query
defaults unchanged.

## A small example

Consider two ordered subject slots, one for Ada and one for Ben. Each
has a single occupation, either X or Y. The index tells us X and Y occur
once each in the block. An inner relation lists two people for X and
five for Y.

| Possible forward assignment | After Ada | After Ben | Owner of answer 4 |
| --- | ---: | ---: | --- |
| X, Y | 2 | 7 | Ben, inner ordinal 2 |
| Y, X | 5 | 7 | Ada, inner ordinal 4 |

Answers and ordinals start at zero. The total is seven in both cases.
Answer 4 changes owner. Answer 1 always belongs to Ada with inner ordinal
1, but the object telling the reader which list to use can still be X
or Y. If the two inner lists have equal length, every boundary is fixed
and the binding can still differ.

```mermaid
flowchart TD
  M[Subject lengths and object counts] --> F[Feasible assignments]
  F --> P[Which weighted prefixes agree?]
  P --> A[Which ranks have a fixed slot and inner ordinal?]
  A --> K[Does the slot identify an object?]
  K -->|Yes| S[Read the inner posting]
  K -->|No| R[Recover the object from the forward order]
  R --> S
```

## From counting to direct access

For a fixed predicate, PSO orders triples by subject then object. POS
orders them by object then subject. Each outer PSO slot contributes the
length of the corresponding inner POS list. Let `W(i)` be the sum of
those lengths **before** slot `i`. The zero-based answer at rank `k`
uses the unique slot `i` with `W(i) ≤ k < W(i+1)`. The inner ordinal
is `k − W(i)`. Flat stretches correspond to empty inner lists.

The [prefix proof](../bench/results/join-prefix-proof-01/README.md)
tests when every assignment allowed by the observations gives the same
prefixes. Its interval checks enumerate 1,111,512 fillings in three small
panels. A [separate criterion](../bench/results/join-prefix-intervals-01/README.md)
asks whether one rank has a fixed slot and inner ordinal. Invariance of
the prefix before the slot, together with a sufficiently large minimum
weight for that slot, suffices. Both proofs depend on which coordinates
the reader can see and which assignments are legal.

## Weigh each block by the answers it contributes

For an outer P279 list and an inner P106 list, at a target block size of
64 slots, blocks with certain prefixes cover 80.041% of slots, 43.569%
of slots with a partner and 1.136% of answer ranks. The reverse direction
has the same 368,869,491 answers. Its certified blocks cover 3.511% of
slots and 4.121% of ranks. The [full census](../bench/results/join-prefix-coverage-01/README.md)
reports separate denominators at five sizes.

The largest benefit from looking at individual ranks arises on the
P279 self-join at a target of four slots. The [single-address study](../bench/results/join-addresses-01/README.md)
finds 152,277,067,979 additional fixed addresses. Only 3,359,685,338
of these also identify the object. The minimum degree in the block
alone explains 97.775% of the additional addresses.

These two predicates cover about 0.93% of the mapped graph. The physical
order matters. An unsorted SPARQL request need not choose this order, and
a count of fixed addresses by itself establishes no space or latency gain.

## Paying for missing positions

The [probe study](../bench/results/join-page-probes-01/README.md)
constructs a family in which a known owner can still hide the position
within the inner list. It connects RDF page access to the established
rank indexing problem. On one synthetic family with 4,096 independent
choices, an 80-byte summary puts worst-case search between six and
32 scalar data probes. The upper bound also uses summary reads. This
is a finite interval for that model. A machine instruction reading
several choices together has a different cost.

## Verify locally

From a checkout with Rust 1.100.0, rustfmt, Python 3.12 and Bash, run
the following checks. All outputs go to a fresh workspace or standard
output. The archive contains generated instances and aggregate records.
The full graph replay needs the mapped numeric SPO input described in
the [acquisition instructions](../bench/results/join-prefix-coverage-01/README.md).

```bash
set -euo pipefail
export PYTHON=python3.12
cd bench/results
out=$(mktemp -d)
bash join-prefix-proof-01/verify.sh
bash join-prefix-intervals-01/verify.sh
bash join-prefix-coverage-01/verify.sh
bash join-addresses-01/verify.sh "$out/addresses"
bash join-page-probes-01/verify.sh
cd join-prefix-coverage-01
"$PYTHON" -IBS -Werror addresses.py \
    --proof ../join-prefix-intervals-01 --ordinal ../join-prefix-proof-01 \
    | cmp - controls/addresses.json
```
