# Factorizing numeric stars

Admission requires a terminal scalar over a simple default-graph BGP, one
subject variable shared by all arms, fixed predicates and distinct leaf
variables disjoint from the subject. The same predicate may occur twice.
An optional conjunction compares individual leaves with supported integer
constants. Correlations, DISTINCT, missing ordered slices or an unsupported
numeric operation decline the path. The snapshot must certify its tagged
POS layout. Both numeric and ordinary range pushdown must be enabled.

## Why there is no Cartesian buffer

For a common subject s let A_i(s) be the set of matching RDF objects
on arm i after that arm's predicates, and d_i its size. Independence
gives exactly the product of these sets as compatible mappings. For
each term on arm j, its multiplicity in this product is the product
of all d_i except d_j. This also holds for repeated predicates since
the variables are independent and may bind to the same term.

The executor intersects PSO subject runs monotonically, accumulates
the other degrees and folds each qualifying target term with that weight.
COUNT uses total multiplicity, AVG divides the weighted sum by that
total, and extrema ignore positive repetitions of the same term.
Distinct tied spellings at the winning extreme require ordinary execution
to pick the actual term. The checked mass bounds from the
[single-arm fold](../wd-fold-01/method.md) apply with repetitions.
Unsupported numbers and arithmetic overflow cause a full retry before
any scalar is emitted. Failure late in a scan can therefore waste work.

## Why candidate pruning is safe

In POS, select the inline integer and signed decimal intervals including
every scale at a matching value. Retain every other tag band unconditionally.
The union is a superset because residual objects have no certified order.
Each distinct object contributes a sorted subject stream. A common subject
must appear in the union for every filtered arm. One such union therefore
suffices to skip subjects. Multiple streams voting for the same subject
produce a single candidate. Only PSO runs determine weights, including
different lexical terms of equal value. Recheck residual comparisons with
the evaluator's numeric parser. One-sided bounds must admit residuals
outside the entire i64 domain.

A union is considered only if it has at most eight object runs and at most
floor(minimum input arm length / 32) postings. Choose the smallest eligible
posting count, otherwise merge directly. These are provisional heuristics.
The O(k) heap vector holds k arm descriptors and is charged before allocation.
The candidate union has fixed stack capacity. No subject-sized bitmap is
allocated. Budget counters omit stack, parsing, dictionaries and snapshot
storage. The measured peak includes only instrumented reservations. The
generic fallback need not have the same space bound.

## Failures retained

* The initial merge pilot left unfiltered COUNT to ordinary execution.
  Its warm median was 6107.90 µs versus 6069.71 µs in arena. That
  version also had the two defects below. Use only as a historical record.
* In the selective prototype a positive residual above i64::MAX was
  lost by an implicit upper cut. A one-sided COUNT returned 0 instead
  of 1. The regression covers both signs.
* Repeated occurrences of a single winning MAX term triggered unnecessary
  fallback. Only distinct RDF terms at the same winning value require
  a tie witness.
* A separate test exposed an existing cross-layout difference for
  MIN over equal-valued integer spellings. Ordinary arena selected "1"
  while ordinary tagged storage selected "01". The star path declines
  this case. Test both exact agreement with optimization disabled on the
  same snapshot and membership in the set of winning RDF terms. Cross-layout
  lexical identity in this case remains unresolved.

The failure excerpts are in raw.zip. The billion-row stress case is a
logical bag over 3,000 generated triples, distinct from physical scale.
