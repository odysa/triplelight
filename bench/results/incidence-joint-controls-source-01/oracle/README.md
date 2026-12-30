# Query controls for a joint RDF degree histogram

Can a compressed predicate index answer a join without enumerating its
bindings? For a restricted family of aggregate queries, a small table of
degree pairs is sufficient. Its usefulness depends on how often requests
can forget endpoint identity, and how often the two degrees occur together.
This kit separates exact aggregate controls, adversarial failures and a
conservative syntax census. It contains no performance observations.

## Scope and proof

Fix one predicate `p` and one RDF graph with ordinary set semantics and
simple matching. Write `E` for the distinct subject–object pairs of that
predicate. For an edge `(x,y)`, let `d(x)` count its subject's outgoing
`p` edges and `e(y)` its object's incoming `p` edges. An occupied cell
`H[d,e]` counts **edges** with those two degrees. Both coordinates are
positive in every occupied cell.

For any fixed weight that depends only on this degree pair, grouping edges
by their cell gives

```text
sum over (x,y) in E of w(d(x), e(y)) = sum over occupied (d,e) of H[d,e] * w(d,e).
```

This identity needs no independence assumption. An exact integer reducer
must provide enough width for both products and sums. The Python oracle
uses unbounded integers. A checked implementation should preserve overflow
as a failure. A scan evaluates a constant-cost weight in O(nnz) time, with
`nnz` the number of occupied cells. This excludes building, loading and
authenticating the table. A maximum scans its support separately. It is
nonlinear in H.

Consider the bag count of the following basic graph pattern. Replace
`<urn:j:skew>` by one fixed predicate throughout.

```sparql
SELECT (COUNT(*) AS ?answer) WHERE {
  ?x  <urn:j:skew> ?y .
  ?x  <urn:j:skew> ?u1 .
  ?v1 <urn:j:skew> ?y
}
```

For every choice of middle edge, there are exactly d choices for the
outgoing leaf and e choices for the incoming one. Each leaf variable is
fresh. Each matching triple contributes once. Different variable names
may bind the same RDF term. A leaf may reuse the middle edge. Loops also
count. There is no hidden inequality or division by a symmetry factor.
With i independent outgoing leaves and j incoming leaves this gives
`d^i e^j` solution mappings per middle edge, including one-sided stars.

| Control | Computation | SPARQL interpretation |
| --- | --- | --- |
| n | sum H | Triple count for p |
| nnz | number of occupied cells | Distinct (out-degree, in-degree) groups |
| q11, q21, q12, q22 | sum H times d^i e^j | i outgoing leaves and j incoming leaves in that order |
| wedge | sum H times (d−1)(e−1) | q11 with a `!sameTerm` test excluding the middle edge at each leaf |
| balanced | sum H where d = e | Count edges between equal-degree endpoints |
| upper | sum H where d < e | Strict orientation matters |
| hubs | sum H where d ≥ 16 and e ≥ 16 | Both endpoints pass the threshold |
| maxprod | max d e on occupied cells, zero if empty | Maximum local q11 multiplicity |
| q31, bin62 | sum H times d³e, and H[6,2] | Extra tests separating a table from a fixed score vector |

The grouped queries compute one degree row per subject and one per object
using independent `SELECT` subqueries. Joining these rows to the middle
triple yields one solution per edge. The maximum query unions a single
integer zero before aggregation so the missing predicate has a defined
answer. `wedge` allows some equal terms. In
particular `?u1 != ?y` would compare values. Differently spelled integer
literals may have the same value while denoting different RDF terms.

## Witnesses for the information boundary

The synthetic graph has 192 N-Triples records, including a repeated line.
The RDF set has 191 distinct triples and 12 nonempty predicates. All terms
are IRIs. The 13th predicate is deliberately absent. The 159 requests
include both positive controls and queries whose answers cannot follow
from a histogram alone. The numbers below come from direct Python
enumeration of the synthetic bindings.

| Predicate pair | Data that agree | Answers that differ |
| --- | --- | --- |
| `paired`, `split` | Each labeled subject and object degree | q11 is 9 versus 8. Wedge is 1 versus 0. |
| `switch_a`, `switch_b` | Labeled degrees, n, nnz and all nine ordinary scores | q31 is 7,182 versus 7,176. H[6,2] is 1 versus 0. |
| `loop`, `disjoint` | H has one edge in cell (1,1) | Self join with the same variable at both ends, directed two-step path, single fixed object and a mixed-predicate join each yield 1 versus 0. |
| `cycle`, `squares` | Every labeled degree and H. All eight edges are in cell (2,2). | Closed oriented wedges are 0 versus 8. Distinct projected leaf pairs are 16 versus 8. |

The switch pair isolates the value of retaining occupied degree pairs
after precomputing a small list of moments. Four subjects with degrees
4, 4, 4, 6 receive one neighbor of degree two. Another four with degrees
3, 5, 5, 5 receive one neighbor of degree one. Exchange those assignments
while keeping all filler edges. The labeled subject and object degrees
stay fixed. The difference in the e = 2 column at d = 3, 4, 5, 6 is
`(−1,3,−3,1)`. The e = 1 column has the opposite difference. Dotting
the first vector with the values of any polynomial in d of degree at
most two gives zero. For d³ the difference is six. All switched rows
have d above both possible object degrees, so equality and strict upper
counts stay fixed. A common degree-seven subject adjoining a degree-two
object fixes maxprod at 14. Both graphs have 48 edges and nine occupied
cells. Such a collision makes an implementation that only returns the
frozen score vector distinguishable from a general histogram reducer.

The last two pairs give failures in the opposite direction. The relative
names of endpoints, their equality across roles and which other edges
link their neighbors are invisible to H. The mixed query always uses
`urn:j:seed` as the middle predicate and one of the two alternatives as
the leaf predicate. Its failure remains even if a separate histogram is
available for each predicate. The projected-pair and closure examples
also retain labeled degrees. Disconnected squares and a single eight-cycle
differ in their neighborhoods alone. This rules out using the same summary
as a universal SPARQL executor. A complete aggregate proof is needed for
each admitted query form.

## Reproducing the controls

Use an immutable kit directory, Python 3.12 or later and the separately
issued digest of `SHA256SUMS`. All output directories must be fresh and
outside the kit. The commands use the standard library. They never start
a database or open a network connection.

```sh
python3.12 -IBS -Werror verify.py --pin "$KIT" check
python3.12 -IBS -Werror verify.py --pin "$KIT" stage "$QUERY_FILES"
python3.12 -IBS -Werror verify.py --pin "$KIT" emit urn:j:skew "$ONE_PREDICATE"
```

`check` reconstructs the seven staged files. It compares explicit
binding enumeration with cell arithmetic on every one of the 512 binary
relations on three labels. It separately evaluates the raw leaf BGP bodies
by equality joins over all 16 two-label relations. It checks every atom
permutation for small supported forms, counterexamples, exclusions and
malformed answer fixtures. It does not run a SPARQL parser or time an engine.

| File | Meaning |
| --- | --- |
| `tiny.nt` | Synthetic input for a fresh default graph. Load with RDF duplicate elimination. |
| `frames.tsv` | Explicit local zero-based predicate order. An engine's dictionary order can differ. |
| `edges.tsv` | Distinct synthetic edges in that frame order. Terms are bare IRIs. |
| `scores.tsv` | Integer controls in the native per-frame score schema. Only nonempty frames occur. |
| `cells.tsv` | Exact occupied (d,e) coordinates with their edge multiplicities. |
| `queries.tsv` | Identifiers, purpose, SHA-256 and the exact one-line query texts. |
| `answers.tsv` | One expected nonnegative integer per query, including the missing predicate. |

`stage` materializes every request as `KEY.rq` without a trailing newline.
`emit` generates all controls for a chosen bare predicate IRI. It accepts
a narrow ASCII IRI grammar. The latter requests have no expected answers
on a new graph until independently verified. For a native score comparison
map using predicate identity first, since a frame ordinal is local to a
particular build.

For each API and treatment, retain every response, failure and timeout
from running the staged requests. Put only returned SPARQL Results JSON
documents named `KEY.srj` into a dedicated response directory. Keep
transport metadata, errors and logs separately. A missing file records a
missing observation. Save each attempt separately and never merge partial
successes from retries.

```sh
python3.12 -IBS -Werror verify.py --pin "$KIT" compare "$RESPONSES" "$FRESH_REVIEW"
```

The comparison requires exactly one binding for `?answer`, an XSD integer,
and at most 64 KiB per result. The output contains every planned position,
including missing, malformed, unsafe and mismatched responses. The command
exits nonzero after preserving the review if any answer failed or extra
files were present. Result equality here concerns scalar values alone.
The holder must independently bind queries to responses and protect the
identity and scope of the loaded RDF graph.

## WDBench syntax census

Use the original `Queries` directory at WDBench revision
`6767ee2612ad0cde510c3e2791f4ad7acf7794ab`. The five text files must match
the exact digests in `census.py`. Their counts are 280 single BGPs, 681
multiple BGPs, 498 OPTIONAL cases, 660 paths and 539 C2RPQs. The caller
supplies the files locally. This kit makes no claim about the observed
number of matches in those files.

```sh
python3.12 -IBS -Werror verify.py --pin "$KIT" census "$QUERIES" "$CENSUS"
python3.12 -IBS -Werror verify.py --pin "$KIT" replay-census "$QUERIES" "$CENSUS" "$CENSUS_PIN"
```

The first command prints the census manifest digest for independent
retention. Case keys use suite and source line ID. They are independent
of a shuffled run order. The benchmark requests wrap the original pattern
bytes, including trailing spaces, as `SELECT * WHERE { … }`. The public
summary records only digests, syntax classifications and counts.

**An original SELECT * requires bindings.** Each row therefore records
zero original answers authorized by this scalar rule. The census asks
three separate questions about the structure of these real requests.

1. Would changing projection alone to `COUNT(*)` suffice? The disjoint
   `count_joint` group admits one middle atom and fresh leaves on both
   sides with one fixed predicate. `count_star` admits one side only,
   and `count_edge` is the single-edge case. The latter two require no
   joint information. Every accepted body uses every original atom.
   `count_candidates.tsv` pins each changed query separately and gives
   the exponents i and j.
2. Does a fully recognized basic graph pattern contain an oriented
   same-predicate three-atom subpattern? A strict reduction with fresh
   leaf variables can be counted in isolation. Additional joins may still
   constrain the center. A leaf referenced in another atom is flagged
   separately. These windows cannot authorize rewriting the enclosing
   query, and their counts cannot be added to obtain its cardinality.
3. Which predicates occur in any three-atom oriented window? A separate
   workload in `new_workloads.tsv` keeps one new unanchored q11 query per
   middle predicate and the first source witness. That derivative reuses
   the predicate and replaces the rest of the window with fresh variables
   and same-predicate leaves. It can substantially change both the request
   and its result. It receives no benchmark coverage credit.

`cases.tsv` retains all 2,658 position identities and mutually exclusive
status labels. The disjoint scope breakdown in `summary.json` separates
full counts from strict reductions with no full candidate, remaining plain
patterns and unsupported requests. `centers.tsv` has one row per tested middle atom in each
accepted plain BGP, including zeros. The one-sided pair columns count
ordered choices of a compatible fresh leaf at a middle atom. A two-edge
star can appear with either choice of middle. Three-atom windows use
distinct atom positions and the orientation x→y, x→u, v→y. The four
variables must be distinct for a fresh window. `same_anchor` includes a
constant, and `same_alias` shares a syntactic variable. Mixed predicates
have separate categories. The motif totals in `summary.json` count cases
containing at least one such window. Those totals overlap. Predicate
digests hash the bare IRI bytes. Middle positions are one-based indices
within the body.

The recognizer is deliberately incomplete. It accepts space-separated
plain triple patterns with fixed absolute IRIs and a restricted variable
alphabet. It rejects unsupported syntax as a whole, including property
paths, OPTIONAL, filters, blank nodes, literals, abbreviations and variable
predicates. Repetition of one identical atom can be harmless on an RDF set
but still fails this fresh-leaf test. A parse rejection or an unmatched
shape gives no impossibility proof. Report the unsupported population
alongside each lower bound.

The following commands recover the exact variant selected by a case and
middle column. Use the corresponding digest from the relevant TSV to
check each emitted file. Both commands recheck all input files first.

```sh
python3.12 -IBS -Werror verify.py --pin "$KIT" case "$QUERIES" count "$CASE" "$MIDDLE" > "$FRESH_COUNT"
python3.12 -IBS -Werror verify.py --pin "$KIT" case "$QUERIES" new-q11 "$CASE" "$MIDDLE" > "$FRESH_Q11"
```
