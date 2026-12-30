# Which compressed pages determine an exact count?

Two equally long adjacency lists can have very different costs. One can occupy a new page while the other fits on a page another list already needs. This note asks how to select whole lists when the price is the **union of their pages**.

Consider this bag count with one fixed predicate.

~~~sparql
SELECT (COUNT(*) AS ?n) WHERE {
  ?x <urn:p> ?u .
  ?x <urn:p> ?y .
  ?v <urn:p> ?y .
}
~~~

Every central edge contributes the subject's outgoing degree times the object's incoming degree. The outer neighbors are independent and an edge can serve more than one pattern. Computing the scalar can avoid expanding the outer pairs. The remaining question is how many pages of the central relation must be bought to establish it.

A plan picks complete adjacency lists before seeing any replies and must be exact for every simple relation with the given degrees. Each list requires a fixed set of pages. Each page has a nonnegative price. A shared page is counted once. The only information available to the plan is the public input and the replies to complete list probes. The [earlier list-price model](../incidence-price-source-01/README.md) supplies the underlying margin decomposition and exactness criterion.

## A small separation

Three independent sets of unknown cells share two boundary pages. In this [worked example](BOUNDARIES.md#a-gap-even-at-frontier-width-one), the high-degree row class in the first piece occupies page X, that in the second occupies X and Y, and that in the third occupies Y. The middle piece has a cheaper class on W if priced in isolation. The globally useful choice is to pay for X and Y once.

| Choice rule on this synthetic page map | Distinct pages |
|---|---:|
| Compare original entry policies and vary the piece with highest local entry cost | 5 |
| Allow any single change to the local entry choices | 4 |
| Minimize each piece's own page cost | 3 |
| Minimize the joint bill | 2 |

This example distinguishes a candidate restriction from an error in pricing an individual candidate. An initial test expectation assigned five pages to both of the first two rules. Exhausting all 64 class combinations showed that changing an end piece reduces the second price to four. The [replay](examples.py) checks the two rules separately.

## Results and limits

| Setting | Result |
|---|---|
| One free margin piece and a product score | [Sweep degree classes and one-defect corners](THEOREM.md#rank-one-sweep). Pages shared by rows and columns are charged once. For other product scores use the corresponding message classes. |
| One piece and any fixed centered rank | [Enumerate spans of row differences](THEOREM.md#bounded-centered-rank). The polynomial exponent depends on the rank. |
| One piece, arbitrary weights and separate page roles | [A layered minimum cut](CERTIFICATES.md) solves each additive pivot without forming page cross products. Corners remain separate candidates. |
| One piece, arbitrary weights and overlapping page roles | [Vertex Cover reduces to permutation margins](HARDNESS.md) with one row and one column per page. |
| Multiple pieces with row-only page sharing | [Max-Cut reduces to the three-edge degree product](HARDNESS.md#degree-only-hardness-with-at-most-two-lists-per-page), with at most two lists per unit page. |
| Ordered pieces with few shared boundary pages | [An exact frontier algorithm](BOUNDARIES.md) remembers which crossing pages have been paid. Two separate contiguous posting streams in piece order need at most four states for product scores. |
| Arbitrary pieces and sharing | [A switch certificate](CERTIFICATES.md#global-four-page-obligations) gives a lower bound and an exact answer plan costing at most four times the minimum. The approximation concerns the price only. |

The [aligned SEG experiment](../incidence-page-source-01/README.md) charges 4,096-byte windows for F/V reads within each predicate. Its planner prices a specified candidate family, varying one piece when several are active. [The connection to the theorem](BOUNDARIES.md#the-aligned-seg-experiment) explains when the candidate minimum is globally exact. Data-dependent addresses, incidental fragments and adaptive probes change the information available. Device transfers, cache behavior, ingestion, HTTP and embedded latency require separate measurements. This packet contains synthetic checks only.

## Reproduce the checks

Run from this directory in a clean checkout with LF line endings. Use CPython 3.12 or 3.14 and its standard library. The checks generate tiny relations in memory and need no adjacent source tree, native build, network or graph.

~~~sh
python3.12 -IBS -Werror tests.py
~~~

The runner compares all files to [SHA256SUMS](SHA256SUMS) before and after replay and checks each line of output against its TSV. To verify a separately retained SHA-256 commitment, pass it as `--pin DIGEST`. Authenticate the runner before executing code from an untrusted copy. Standalone local hash equality checks detect changes but do not establish provenance.

| Output | Meaning of the numeric fields in order |
|---|---|
| [small.tsv](small.tsv) | 7 sorted free-margin signatures through 3×3, 336 list masks, 135,424 binary-weight cases |
| [pages.tsv](pages.tsv) | 6 page layouts, 768 layout-margin-purchase combinations, 393,216 binary-weight cases and 120 interval tests |
| [hard.tsv](hard.tsv) | 34 four-by-four fillings under all 256 masks, 64 four-vertex graphs, 41 graphs without isolates, then greedy cost 3, joint cost 2 and frontier width 1 |
| [certificates.tsv](certificates.tsv) | 240 signed-weight instances, 7,680 purchase checks, 96 layered cuts compared with exhaustive prices and 366 verified dual records |
| [examples.tsv](examples.tsv) | 5 corner fillings, prices 2 and 10, mixed switches 16 and 81, three-piece costs 5, 4, 3 and 2 with width 1, weighted prices 4 and 3, fragment prices 2 and 1, 376 path covers and minimum loop price 2 |

[verify.py](verify.py) groups fillings by the actual answers to purchased lists. It compares every binary weight assignment for the small grids and checks the graph reductions on finite menus. [certificates.py](certificates.py) verifies switch witnesses and dual capacities, compares every proposed separation with direct observations, and solves the layered network independently. [examples.py](examples.py) checks the boundary and visibility examples and all mixed-class switch witnesses at local parameters two and three. These finite checks complement the proofs. They do not enumerate all global fillings of arbitrary composed graphs.
