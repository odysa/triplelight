# Reproducible YAGO subset for path and RDF term tests

This suite fixes 38 SELECT queries and two nested subsets of YAGO 4.5.0.2.
It supplies the same N-Triples and typed reference interface to each tested
store. A separate logical experiment uses the compact graph to explain
when a single traversal direction can match the exact offline optimum.
See the [reference results and proof](../../results/system-yago-v1/).

```mermaid
flowchart LR
  subgraph Before
    G[Generated IRI fixture] --> O[Oxigraph reference] --> C[Typed cases]
  end
  subgraph After
    S[Two pinned YAGO ranges] --> N[Ordered N-Triples subsets]
    N --> X[Oxigraph]
    N --> J[Jena ARQ]
    N --> E[Direct graph equations]
    X --> V[All references and discrepancies]
    J --> V
    E --> V
    V --> T[Typed cases]
    E --> P[Weighted endpoint factors]
    P --> M[Rectangle cut and directional bounds]
  end
```

## Provenance and changes

The YAGO team at Télécom Paris distributes [YAGO 4.5](https://yago-knowledge.org/downloads/yago-4-5)
under [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/).
Please cite Fabian M. Suchanek, Mehwish Alam, Thomas Bonald, Lihu Chen,
Pierre-Henri Paris and Jules Soria, [YAGO 4.5: A Large and Clean Knowledge Base with a Rich Taxonomy](https://doi.org/10.1145/3626772.3657876),
SIGIR 2024. Preserve attribution, the description of changes and the
share-alike terms when distributing the adapted datasets. This repository
contains scripts, probes and receipts. Graphs and source ranges stay outside it.

[The source reader](yago_source.py) requests bytes 0–12,582,911 and
12,360,796,505–12,362,922,809 inclusive from the official 12,362,922,810-byte
[ZIP file](https://yago-knowledge.org/data/yago4.5/yago-4.5.0.2.zip).
It validates the HTTP range, length, compressed hashes, local ZIP headers
and decoded lengths and hashes. Both complete members have CRC checks.
The facts member ends at the last whole newline in the decoded prefix.
A partial entity can remain. There is no claim about a complete facts CRC.
Replication stops on a different version of the archive.

[The graph builder](yago_graph.py) parses the full schema, full taxonomy and
the prefix of `yago-facts.ttl`, in that order. It uses PyOxigraph 0.5.13
to serialize one default graph. It keeps the first occurrence of each
canonical triple, excludes `rdfs:comment` from facts and emits three segments
in order. The first segment retains all schema and taxonomy triples and
the remaining facts except `schema:mainEntityOfPage` and language-tagged
facts outside Arabic, English, French and Japanese. The second adds the
remaining multilingual facts. The third adds page links. Compact contains
segment one. Expanded contains all three. The [manifest](../../results/system-yago-v1/manifest.json)
pins every cumulative byte boundary, including the intermediate split.

This deterministic prefix favors early entities and the English-Wikipedia
facts file. We selected anchors after inspecting graph structure. Both
sizes are exploratory. They share the IRI graph and most answers. General
claims about YAGO, Wikidata or independent workloads require other data.

## Run

Offline verification uses the standard library on Python 3.11 or newer.

```sh
python3 -B -m unittest discover -s bench/vldb/yago
bash -n bench/vldb/yago/replay.sh
```

The full run also uses uv, Maven, JDK 21 and network access to the pinned
inputs and dependencies. Set `YAGO_WORK` to a fresh private path outside the
checkout. The retained inputs and N-Triples require about 218 MB, plus the
package caches and JVM heap. The shell driver keeps one subject live at a time.

```sh
bash bench/vldb/yago/replay.sh "$YAGO_WORK"
```

To regenerate just the dataset and use the published targets, set `YAGO_WORK`
to an existing private directory with no `panel` subdirectory and run

```sh
uv run --isolated --with pyoxigraph==0.5.13 python -B \
  bench/vldb/yago/yago_graph.py "$YAGO_WORK/sources" "$YAGO_WORK/panel" --fetch
cmp "$YAGO_WORK/panel/manifest.json" bench/results/system-yago-v1/manifest.json
```

Use `panel/compact.nt` or `panel/expanded.nt` with the corresponding
`bench/results/system-yago-v1/<scale>/{queries.json,manifest.json}` files.
Each `yago-suite-v1` manifest binds a graph hash and size, query hashes,
method and version, status and typed target per case. Pass the single-line
SPARQL text to the interface unchanged. Compare the full result using
[the shared digest](../run_queries.py) with each case's `ordered` bit.
Only `ordered-airports` paginates. Its distinct IRI endpoints have a total
order under `STR`. For other cases compare bags including duplicate rows.

The external workers run in the foreground under the
[existing supervisor](../wdbench/worker.py) with 60 s startup, 8 s per query
and 2 s grace. ARQ uses a 1,536 MiB heap, one advertised processor and an
8 s query timeout. PyOxigraph uses one Rayon worker and the outer deadline.
ARQ parses the N-Triples as Turtle. Both stores must report the expected
cardinality before serving a query. `arq.jsonl` and `ox.jsonl` preserve
the 38 assigned rows and all failures. New timings or timeouts can differ.
The replay compares deterministic graph, direct answers, confirmed cases
and logical profiles. It retains freshly generated journals separately.

## Interpretation

[Direct graph equations](yago_oracle.py) share the PyOxigraph parser but
use Python sets, counters and traversals in place of a query evaluator.
Every published target needs this direct result and agreement from at least
one external store. If neither agrees, the case remains a reference error.
The two external journals and the direct answers remain visible even on a
split. [The diagnostic](yago_splits.py) repeats three labels after the
initial run. Normalizations in that diagnostic have no effect on typed
targets. External reference times came from a shared host and cannot be
used as a controlled latency or throughput comparison.

[The profile](yago_profile.py) and [directional bounds](yago_margin.py)
measure logical work for five positive-length paths with independent
endpoint factors. These scripts do not change the engine, select a default
or supply a runtime cost estimate. They use a fixed lexical IRI order,
so a store with different ID ordering can have different event counts.

[The follow-up cohort](../../results/system-yago-v2/) retains the typed-targets memory incident,
adds 48 structural probes and compares the general cut to an exact two-target sweep.
