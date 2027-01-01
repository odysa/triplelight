# Reciprocal edges from common role ranks

The [full embedded run](../embedded-full-order-01/) refused
multiple_bgps/656 at 16 MiB in both arms. This connected two-pattern
query asks for every ordered pair satisfying both directions of the
same predicate. It has no LIMIT or aggregation. In the independent
HDT scan 1,415,011 directed edges of that predicate have endpoints
in the shared subject/object dictionary. Only 130 ordered pairs
survive. This is a targeted follow-up selected after observing a
failure. It does not revise the original completion totals.

## Semantics and physical choices

The parser requires an unmodified projection of two distinct variables
over exactly two reversed edges with the same constant predicate.
Projection order may be reversed. Shared role keys can denote IRIs
or blank nodes. Literals cannot be subjects. A loop contributes one
binding. A reciprocal pair of distinct terms contributes both orders.
Fallback is allowed before delivery only. The graph lease is returned
before each consumer callback, including dictionary reads.

* **Shorter tail** merges the compressed subject and object supports
  and visits each common term x. Walk its smaller adjacency list. For
  every y look up its missing role, then test the opposite edge.
* **Dense translation** first merges the same supports. At each common
  term record its physical source ordinal at its destination ordinal.
  Iterate mapped centers in order. For each physical edge translate
  the neighbor's destination rank into its source rank. Probe the
  reverse edge using local coordinates. Resolve RDF IDs only for hits.
* **Ranked translation** replaces that partial array with membership
  masks for the two ordered supports. Each 64-bit word stores a 32-bit
  prefix count in a parallel array. For marked destination rank d,
  count marked positions before d and select that zero-based ordinal
  among the marked source positions. Unmarked neighbors cannot match.

Both supports are in the same term order on the common domain.
Consequently the kth marked source and kth marked destination denote
the same term, regardless of the orientation of the physical frame.
Testing the reverse edge is still necessary. Each eligible row is
visited once. Every emitted pair satisfies both atoms. Every satisfying
pair has both endpoints in both roles and is visited by its row.
The mapping argument assumes a set of edges in one snapshot.

For source and destination support sizes S and D, the dense payload
is 4D bytes and the ranked payload is 12(ceil(S/64)+ceil(D/64)) bytes.
These exclude fixed cursor state and the output page. A new mapping
is built for each request. Ranked select uses binary search on word
prefixes and removes at most 63 preceding set bits. A full support
merge delays the first result. No worst-case wall-clock bound follows.

## Protocol

Fresh local readers, warm filesystem, no overlapping requests and
a 128 MiB graph target. Each four-run pass uses one binary in ABBA
order and a two-second deadline including ID consumption. Fast refusal
is not a completed answer. The default remains unchanged.
The separate 45-second lexical audit checks both projections and
retains failures for partial projection, LIMIT and FILTER on fallback.
The pipeline checks independent sorted bags before recording their
digests. The reference is built directly from HDT, without TripleLight
dictionary IDs. See [replay](replay.md) and [receipts](report.txt).

## Results on the original request

The first pass saw two general-plan memory refusals. Both shorter-tail
runs timed out after 113 rows. In the next pass the shorter-tail
control timed out after 114 and 113 rows. Dense translation completed
in 1.072 and 1.124 s with a tracked peak of 2,872,204 bytes.
The last pass compares the two mappings directly.

|Last pass|All rows ms|First batch ms|Tracked peak bytes|Process peak bytes|
|---|---:|---:|---:|---:|
|Dense 0|1,040.874|173.353|2,872,284|243,744,768|
|Ranked 0|1,105.673|179.434|301,104|240,205,824|
|Ranked 1|1,193.472|244.783|301,104|240,336,896|
|Dense 1|1,140.018|179.486|2,872,284|243,236,864|

Ranked translation used 89.5% less tracked operator space in the last
pass. It took 6.2% and 4.7% longer in the two pairs. The smaller
reservation is not a proportional reduction in process memory. Both
mappings produced 130 rows on every timed trial. All three independent
lexical audits compared the complete bag for each projection order to
the HDT reference. Three ineligible shapes declined and then encountered
a memory limit in each diagnostic run. No partial prefix was treated
as success. The report lists pass, mode, status, rows observed, total
ns, first batch ns, reservation, spill and process peak in bytes.

The initial consumer edit placed an extra reserve call in the wrong
scope and failed to compile. Removing that call restored the existing
flush path. A dense-mode test initially prohibited cancellation polling
before admission. Reading the physical orientation requires polling
while acquiring a lease. Separate tests now check no output on denial
and recovery after cancellation. A lint in the bitmap test was fixed.
The final private build passed 118 storage tests, the explicit ranked
fixture, Clippy and the structure check. The earlier reader passed 37
focused execution tests. The fixtures include a complete directed
relation, loops, blanks, literals, missing predicates, reentrant reads
and early stop. These results concern one selected query. Only the
rank translation is compressed here. This is not a claim about all
cyclic joins or the relative performance of other engines.

The [seven-predicate follow-up](panel/) includes both smaller and
larger outputs, asymmetric role sizes and an independent full-bag
verification. It uses substituted predicates and separate reader
processes. Do not pool its results with the original roster.
