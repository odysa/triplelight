# Three more exact length identities

[Proof and architecture](../../../docs/vldb/injection/equations.md) ·
[Numeric report](equations.json) · [Tiny graph report](equation-fixtures.json)

This is a post hoc analysis of the [independent numerical pool](../wd-cardinality-paths/RESULTS.md)
and [projection checks](CHECKS.md). The pool here excludes any later
blank-node and OPTIONAL studies. Of 2,658 original queries the grammar
admitted 2,118, including 588 with a disconnected branch and 59 with
several distinct monomials. It declined the other 540. The counts include
hidden witnesses. The evaluator never opens TripleLight or a graph file.

**Three additional lengths** follow from measured counts of other queries.
Two C2RPQs had no embedded length. The other case was a multiple-BGP
query. They sum to 166,480,253,558,981 occurrences. All exceed the
100,000-row threshold and one has a prior Jena threshold. These are
symbolic lengths. They do not establish a new exclusion without further
overlap checks. They do not verify term labels, certify response order
or reduce the eight outstanding lengths of incomplete embedded requests.

## Short independent checks

The [small identity checker](../../../docs/vldb/injection/factor_products.py)
expands the tagged branches on both sides of $Q D=A B$ and compares
the full multisets of component exponents. The operands are independently
known numerical lengths. $D=1$ denotes no divisor. A positive measured
divisor and integer quotient are required otherwise. This replay bypasses
the elimination code and shares its parser and component naming. No source
used in these five identities depends on an earlier symbolic estimate.

| Prior projection status | Target terms | A | B | D | Deduced length |
|---|---:|---:|---:|---:|---:|
| Earlier symbolic | 1 | 2,938 | 95,752,854 | 1 | 281,321,885,052 |
| Earlier symbolic | 2 | 41,677 | 8,657,168 | 1 | 360,804,790,736 |
| Additional | 6 | 16,463,471 | 46,339 | 1 | 762,900,782,669 |
| Additional | 1 | 11,835,545 | 13,997,088 | 1 | 165,663,164,892,960 |
| Additional | 1 | 2,832,909 | 8,911,046,592 | 465,864 | 54,187,883,352 |

In the six-term case the same factor multiplies each alternative. It
suffices to know the sum of the six lengths. The last row cancels a
known positive factor from a measured product. These short checks
recover all three additions and two of the previous five unmeasured
projection equalities. That overlap gives a second arithmetic derivation
but supplies no new graph observation.

## Contribution by source and method

Run the three methods from scratch on each source pool. The columns count
additional exact conclusions beyond that pool. The target set shrinks
as observations enter. A decrease across rows can reflect confirmation
by later measurements. The linear method also uses tagged sums. The
simplified method first removes redundant atoms with all names retained.

| Sources included | Inputs | Product rules | Add linear equations | With simplification | Checked against later or withheld numerical lengths | Without a numerical length |
|---|---:|---:|---:|---:|---:|---:|
| Historical and calibrated direct | 2,003 | 25 | 26 | 27 | 21 | 6 |
| Add initial path diagnostic | 2,229 | 36 | 37 | 38 | 31 | 7 |
| Add path retries | 2,297 | 29 | 31 | 32 | 24 | 8 |
| Add secondary | 2,377 | 6 | 7 | 8 | 0 | 8 |
| Add earlier symbolic identities | 2,382 | 2 | 3 | 3 | 0 | 3 |

Every check with an available numerical length agreed. We simulate earlier
stages by withholding the later inputs.
The path outcomes had already been seen, so these are retrospective
controls. The original typed-control and resource qualifications of
the inputs carry through, including the failed 768 MiB path acquisition
and the separate 1,280 MiB diagnostic. All conclusions rely on those
references being correct. A zero in a column of observed checks does
not imply independent confirmation.

## Controlled validation and replay

Use the same [query checkout](../wd-cardinality-paths/README.md) as the
projection audit. The [fixture driver](../../../docs/vldb/injection/factor_tiny.py)
creates 85 query shapes, of which 72 pass the grammar. On each of
260 graphs it withholds each quarter in turn by query position, derives
sizes from the other three quarters, and checks against explicit bags.
Each method has 18,720 targets. Product-only recovered 9,834, the linear
extension 9,853, and simplification 10,893. Of the last set 9,093 were
positive. There were no contradictions. The tests cover powers,
fractional ratios, zero cancellation, aliases, repeated variables and
mutations that delete a tagged witness.

```bash
set -euo pipefail
p=docs.vldb.injection
d=bench/results/wd-path-projections
shasum -a 256 -c "$d/equations.SHA256SUMS"
python3 -B -m unittest "$p.test_factor_counts"
python3 -B -m "$p.factor_tiny" | cmp - "$d/equation-fixtures.json"
python3 -B -m "$p.factor_report" "$source" | cmp - "$d/equations.json"
```

For downstream reconciliation, `factor_products.counts(source)` returns
only the three new formulas. The product check requires no new HDT or
native-store access.
