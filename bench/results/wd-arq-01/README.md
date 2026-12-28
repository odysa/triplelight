# Apache Jena verification of ten WDBench path queries

Apache Jena ARQ 4.3.2 matched **four of nine targets on the full mapped graph**.
The other five reached the 900-second query limit. In a separate check, ARQ
matched **nine of nine targets on query-specific graph projections**. Both
checks passed the same control. A [later full-graph check](../wd-saturation-01/answers/README.md)
matched all ten results, including the five that timed out here. The tables below
retain the original outcomes.

| Graph view | Control /234 | Targets | Match | Timeout | Disagreement |
|---|---|---:|---:|---:|---:|
| Full mapped HDT | pass | 9 | 4 | 5 | 0 |
| Query projection | pass | 9 | 9 | 0 | 0 |

| Case | Role | Reference rows | Mapped | Projected | Edges loaded | Edges retained |
|---|---|---:|---|---|---:|---:|
| /234 | control | 9 | pass | pass | 6,117,651 | 68 |
| /129 | target | 189 | timeout | match | 13,047,979 | 8,447,291 |
| /133 | target | 234 | timeout | match | 10,076,961 | 5,984,435 |
| /125 | target | 209 | timeout | match | 13,047,979 | 8,640,840 |
| /126 | target | 21,220 | match | match | 13,047,979 | 68,702 |
| /143 | target | 709,993 | timeout | match | 11,659,405 | 5,121,874 |
| /124 | target | 0 | match | match | 13,047,979 | 8,609 |
| /132 | target | 198 | timeout | match | 13,047,979 | 8,644,940 |
| /127 | target | 10 | match | match | 13,047,979 | 68,712 |
| /123 | target | 13 | match | match | 13,047,979 | 70,525 |

The case numbers are in the `c2rpqs` family, in execution order. Reference
rows are historical cardinalities. The timeout rows have no completed
direct answer. The zero for /124 is a verified empty bag on each graph.
Edge counts refer only to the projection, before and after query-specific
reduction. The same edges can be loaded by several queries.

## What this adds

The earlier combined V3 reference used Jena for /234 and an earlier HDT
evaluator for the other nine. That evaluator used its own joins and graph
traversal. ARQ evaluated the original SELECT text here. A match required the
same row count and typed multiset digest as both frozen references. This
preserves duplicate bindings. The references share evidence, so agreement
with both does not count as two independent votes.

The checks supply additional evidence for the same ten selected queries.
Historical grades, provenance, pricing denominators and timings stay fixed.
For example, /143 has 709,993 reference rows. It fits this study's one-million-row
limit and exceeds a 100,000-row full-corpus limit. A projected match changes
neither that limit nor any earlier stock timeout. No timing or policy decision
follows from these checks.

## Graph and execution limits

Both checks used hdt-jena 3.0.10 and the same `derived-55-v1` dictionary
mapping over 1,253,567,798 triples. The direct run gave ARQ access to the
whole mapped HDT through its reverse index. The projected run retained a
different subgraph for each query and used Jena's generic graph interface.
The two views share the source data and term mapping.

| Limit | Setting |
|---|---:|
| Java heap per fresh process | 4 GiB |
| Processors advertised to the JVM | 2 |
| Startup and exit per process | 300 s and 15 s |
| ARQ query and exchange grace | 900 s and 10 s |
| Answer rows per query | 1,000,000 |
| Response and separate sort allowance | 512 MiB each |
| Indexed extraction for the projection | 3,600 s |
| Support reduction per projected query | 600 s |
| Stored edges per table | 12,000,000 |
| Loaded edges per query | 24,000,000 |

The heap setting excludes mapped pages and native buffers. These are
limits, not elapsed measurements. Each study ran the control first, then
the same nine targets serially in fresh JVMs. Target grading followed
closure of each study. Timeouts and disagreements count against its nine.

## Why the projection is informative

The extractor checked seven full predicate streams, totaling 117,507,895
edges, against earlier sequential extraction commitments. It then kept
the union of required fixed-endpoint slices for one predicate. Subtracting
the three-table load of /133 from the corresponding four-table loads gives
2,971,018 edges in this shared table. The control independently yields
the same count after subtracting its other two tables.

For these queries the reducer preserves mandatory direct links and every
viable path witness. It tracks hidden sequence variables separately and
uses forward and backward reachability to keep intermediate edges.
Zero-length endpoints are anchored by required links. When a predicate
has several roles, their edge sets are combined. Thus every satisfying
assignment survives. Removing edges from these positive patterns cannot
create another assignment. This reasoning depends on the restricted
query forms and correct implementation of the mapping and reduction.

The reducer can settle part of a reachability question before ARQ runs,
especially for a fixed endpoint. The later full-graph check indexed seven
predicates and raised the query limit to 1,800 seconds. Their individual
effects on runtime are unknown. An independently built graph and term
mapping would additionally test the shared input assumptions.

## Reproduce the public accounting

With Python 3.11 or later, run these commands in this directory.

~~~sh
python3 -IBS -Werror check.py
python3 -IBS -Werror test_check.py
python3 -IBS -Werror check.py --table
~~~

The reader checks [the projected ledger](coverage.tsv), the fixed order,
control, target verdicts, historical cardinalities, edge constraints and
both displayed tables. The tests change copies in memory. This public
replay accepts the recorded grades. It cannot reproduce the private
acquisition or recompute typed bags from the table. An independent
execution requires the original queries, mapped graph and index,
matching adapters and reference verifier, with the projection procedure
and its stream commitments for the reduced view.
