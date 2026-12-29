# Which vertices can return to themselves?

For `?x (:p|:q)+ ?x`, a path can leave on one predicate and come back on the other. Searching the predicates separately misses those cycles. Enumerating all reachable pairs can exhaust memory even when no vertex returns. Instead, intersect the incoming and outgoing supports of the union. Every vertex on a closed walk survives. Search the induced graph for nontrivial strongly connected components and self-loops. [Why this works and where it stops](adaptive/PROOF.md).

```mermaid
flowchart TD
  D["Possible return vertices"] --> P["P · packed search"]
  P --> C["C · smaller search state"]
  D --> A["A · collect once, adapt rank width and grow stacks"]
  D --> I["I · raw IDs and an index of unvisited vertices"]
  I --> T["T · compress candidate IDs"]
  T --> R["R · reuse cursor evidence to skip probes"]
  R --> V["V · probe to obtain more evidence"]
```

## What changed the outcome?

1. [Cycle search](original/README.md) helped on these selected shapes. On the strict 6,547-triple panel, first-pass stock time divided by packed time was **7.351 for embedded Rust IDs and 2.742 for HTTP**. The [Jena check](jena/README.md) accounts for all 4,944 strict calls. There were 4,862 direct matches, 64 different legal slices without `ORDER BY` and 18 memory refusals. The earlier pilot remains separate because its IRIs failed strict parsing.
2. [Adaptive state](adaptive/pressure.tsv) changed what fit. At 1 MiB, A answered all six `pressure40` challenges across both APIs. C answered none. With 65,535 candidates A succeeded at depth 256 and failed at depth 8,194. Candidate count alone cannot decide admission.
3. [Compression](span/README.md) reduced search arrays on 12 of 22 graph and query combinations. T lost to I in 36 of those 48 native comparisons. On expanded Rust repeats, stock/T was 7.998 while I/T was 0.775. I beat T in all 18 blocks.
4. [Routing](route/README.md) cut expanded logical seeks from 26,545 to 25,040 per API. T/R stayed below one in all eight ordinary comparisons, the closest at 0.99989. With fully overlapping labels V added 257 probes per request over R. Fewer probes alone did not predict latency.

Ratios are geometric means of matched block totals within one study. Higher than one favors the denominator. The ordinary timing panels used 11 selected queries on 835 and 6,547 triples. The Rust clock stops before exporting answers. HTTP includes the response. First and repeat share a process. File caches were uncontrolled and background services were active. Pressure cases are diagnostics. These synthetic results support keeping the modes opt-in.

## Offline replay

From here with CPython 3.12 or 3.14, run

```sh
PYTHON=python3.12 bash verify.sh
PYTHON=python3.14 bash verify.sh --history "$FULL_CLONE"
```

The first command works in a shallow checkout. The second also checks historical Git objects. Keep the adjacent [source kit](../path-union-source-01/README.md) and [integrated source snapshot](../path-union-wd-01/README.md) in place. No database, Java runtime or network is required.

The wrapper checks all five packet inventories, stages isolated copies, binds each study to its exact source, runs the nested tests and rebuilds the reports. It joins the two Jena ledgers to all 9,888 original calls and checks the ten shared profiles across the three later studies. The four overlapping profiles reuse three strict ARQ references because control and pressure share inputs. Later profiles use independent graph checks. A declined optimization can still yield a valid fallback. An API refusal supplies no answer.
