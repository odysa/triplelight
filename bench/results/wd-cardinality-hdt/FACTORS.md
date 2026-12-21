# Four exact bag formulas for residual shapes

These controls follow the initial [residual timeouts](PRIMARY.md).
They operate on anonymous relations. The source check verifies term
equality patterns, variable status, direction and every group boundary
against the original fixed query labels. The synthetic sweep exhausts
explicit small edge universes. No HDT traversal, native execution or
new WDBench cardinality is claimed here.

Assume an RDF set graph, mandatory triple patterns followed by flat
positive optional BGPs, and unrestricted `SELECT *` bags. For a predicate
`p` write `p(s)` for its object set and `p⁻¹(o)` for its subject set.
Sharing an endpoint means RDF term identity. A term present solely as an
object has no outgoing facts. Distinct assignments with equal projections
still count separately.

## A four-cycle with two class tests

Let `C` be the endpoints satisfying the same fixed class restriction.
For mandatory edges `Q(s,t), P(s,x), P(t,y), T(y,x)` the exact count is

$
 \sum_{s\in C}\sum_{t\in Q(s)\cap C}
 \sum_{x\in P(s)} |P(t)\cap T^{-1}(x)|.
$

Indeed, fixing `s,t,x` leaves precisely those compatible choices for `y`.
Starting at the edge between leaf values instead gives

$
 \sum_{(y,x)\in T}\sum_{s\in C\cap P^{-1}(x)}
 |Q(s)\cap C\cap P^{-1}(y)|.
$

These expressions enumerate the same assignments in different orders.
Replacing the innermost count by Boolean support loses multiplicity.
Neither order requires enumerating all pairs of class members first.
The independent [order control](DIAGNOSTIC.md) changes the first edge
only. These formulas are an algebraic check and make no claim that the
JVM intersects postings in this manner.

## Two shared values

If `s,t∈C` must share one value `x` of `P` and another value `y` of
`Q`, define `d(x,y)=|C ∩ P⁻¹(x) ∩ Q⁻¹(y)|`. Then

$
 N=\sum_{x,y} d(x,y)^2.
$

After fixing the two values, the two class member roles are independent
ordered choices. Equality between them is allowed. Count every emitted
feature pair once per member. Updating a bucket from `d` to `d+1`
increases the total by `2d+1`. Thus one can aggregate the exact product
during a single pass over the per-member feature pairs. This avoids the
final enumeration of all ordered member pairs. Memory still scales with
the distinct feature pairs. For a bounded partition, route each entire
pair key to one partition or include all missing cross terms when merging
partial squared sums.

## A repeated optional

For each class member `s` the mandatory independent degrees are `a_s`
and `b_s`. The first two optional groups repeat the exact same atom,
including its variable. Its degree is `d_s`. The last optional has a
private variable and degree `e_s`. The exact count is

$
 \sum_s a_s b_s \max(1,d_s)\max(1,e_s).
$

When the earlier repeated group succeeds, its new binding identifies one
graph fact and exactly one compatible later extension. When it fails,
the immediately repeated probe fails on the same mapping. In each case
the second group is idempotent. Two independent optional variables
would instead square the optional factor. Intervening bindings or
different predicates would require a new argument.

## An optional two-edge block

Let the mandatory class roles range over `S,T`, with independent
mandatory fan-out `w_s` from the first. Let
`d(t,s)=|Q(t)∩R⁻¹(s)|` count paths through one optional auxiliary
variable. The count is

$
 \sum_{s\in S} w_s\sum_{t\in T}\max(1,d(t,s))
 =\sum_{s\in S}w_s\left(|T|+\sum_{t\in T} d(t,s)
                       - |\{t\in T:d(t,s)>0\}|\right).
$

The right side starts with every mandatory occurrence and adds only
witness surplus. It can be accumulated by walking nonzero paths if
pair support is deduplicated exactly. Subtracting distinct endpoints
globally loses the pair identity. Taking a maximum only after summing
witnesses loses unmatched incoming rows. In general, finding support can
still be as expensive as visiting the distinct reachable pairs.

## Exhaustive synthetic checks

```mermaid
flowchart LR
  P[Prior failed shapes] --> E[Equality and group-boundary checks]
  S[Synthetic RDF subsets] --> B[Enumerate each compatible bag]
  S --> F[Factorized counts]
  S --> W[Unsafe simplification]
  B --> A[Compare each exact integer]
  F --> A
  W --> A
  E --> H[Output commitments]
  A --> H
```

The [checker](../../../docs/vldb/cardinality/residual_factors.py) tests
the four source patterns in the same order as the original timeout
roster. For each synthetic edge universe, every subset is a distinct
RDF set graph. A direct Python interpreter enumerates compatible triples
and optional fallback mappings. The formulas agree on all 5,120 bags.
The final two columns show how often an intentionally incorrect
simplification changes the size and one smallest counterexample in
that particular universe. They are diagnostic mutations.

| Form | Graphs | Positive | Mutant differences | Smallest example, correct vs mutant |
|---|---:|---:|---:|---|
| Cycle collapsed to Boolean support | 2,048 | 56 | 8 | 8 facts, 2 vs 1 |
| Repetition treated as independent | 1,024 | 240 | 32 | 5 facts, 2 vs 4 |
| Squared frequency replaced by frequency | 1,024 | 495 | 49 | 6 facts, 4 vs 2 |
| Optional correction applied across all targets | 1,024 | 288 | 81 | 4 facts, 2 vs 1 |

These checks are exhaustive within the four chosen universes only.
All four analytical forms depend on restricted variable sharing.
Filters, hidden correlated bindings or different projection semantics
require separate analysis. The [receipt](factors.json) contains graph
universe digests and integer masks. Bit `i` of a witness selects the
zero-based edge `i` of that universe. Source equality uses the pinned
text checkout without publishing original question text.

```bash
set -euo pipefail
r=bench/results/wd-cardinality-hdt
shasum -a 256 -c "$r/factors.SHA256SUMS"
python3 -B -m unittest docs.vldb.cardinality.test_residual_factors
python3 -B -m docs.vldb.cardinality.residual_factors "$WDBENCH" | cmp - "$r/factors.json"
```
