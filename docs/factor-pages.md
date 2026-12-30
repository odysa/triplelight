# How a smaller RDF index changes the cost of a join page

A compressed index can reduce two different costs. It can share the
positions of triples that would otherwise be repeated across orderings.
It can also tell the executor how many matches a group contributes, so
the executor can skip those matches without constructing the bindings.

**The storage saving held throughout the Linux experiment. The time saving
depended on when the reader loaded the index and how it found the page.**
The read-only incidence store used 58.07% fewer bytes than four-order V5,
including the dictionary. Selecting a page by join weight made repeat
queries faster. With one first call and three repeats per process, the
weighted reader still spent 30–37% more time inside the API than V5 suffix.

## What changed

The [ten-arm comparison](../bench/results/factor-pages-cross-01/README.md)
uses one release on the same 1,253,567,798-triple graph. The diagram
follows two measured configurations from storage to the client. Times are
median API milliseconds for the **first call / subsequent calls**.
The SEG1 format is called SEG in the measurement tables.

```mermaid
flowchart TB
    subgraph Before["V5 · four retained orderings"]
        V["21.10 bytes per triple including dictionary"] --> S["Profile and certified suffix"]
        S --> I["Embedded Rust IDs • 88.64 / 12.89 ms"]
        S --> O["Embedded Rust owned • 101.58 / 14.14 ms"]
        S --> H["Loopback HTTP • 101.37 / 14.40 ms"]
    end
    subgraph After["SEG1 · one shared relation per predicate"]
        G["8.85 bytes per triple including dictionary"] --> W["Select by cumulative join weight"]
        W --> J["Embedded Rust IDs • 369.43 / 4.52 ms"]
        W --> P["Embedded Rust owned • 375.83 / 5.37 ms"]
        W --> T["Loopback HTTP • 378.41 / 6.68 ms"]
    end
```

The [storage inventory](../bench/results/factor-pages-cross-01/evidence/full/storage.csv)
counts one identical dictionary per layout. Numeric bytes per triple fell
from 18.64 to 6.39. The four V5 files store SPO, OSP, PSO and POS. This
experiment measured neither a six-order baseline nor ingestion.

## Separate the reader from the layout

Each row compares the same 13 pages, two reversed blocks and four calls
per block. A ratio below one means the trial used less summed API time.
These [paired ratios](../bench/results/factor-pages-cross-01/results/comparisons.csv)
use 104 calls per arm and interface. Dividing the medians in the diagram
would answer a different question.

| Trial / control | Rust IDs | Rust owned | HTTP |
|---|---:|---:|---:|
| SEG1 / V5 at fixed rank access | 0.525 | 0.527 | 0.528 |
| SEG1 / V5 at fixed profile | 1.663 | 1.649 | 1.623 |
| SEG1 / V5 at fixed suffix | 2.113 | 2.185 | 2.064 |
| Weighted / suffix within SEG1 | 0.619 | 0.628 | 0.631 |
| Weighted-sparse / weighted within SEG1 | 1.015 | 1.005 | 1.011 |
| SEG1 weighted / V5 suffix | 1.308 | 1.372 | 1.302 |

At fixed profile and fixed suffix, SEG1 lost every block. For HTTP the
[three-arm comparison](../bench/results/factor-pages-cross-01/results/decomposition.csv)
shows where the time went. Switching suffix from V5 to SEG1 added 7.970
seconds. Selecting by weight on SEG1 saved 5.711 seconds, leaving a net
increase of 2.259 seconds. The sparse continuation heap never activated,
so its value remains unmeasured.

**Process lifetime changes the conclusion.** SEG1 validates and retains
a predicate relation on first access. The first weighted call cost
2.71–2.77 times as much as the first V5 suffix call in aggregate. Repeats
won 76 of 78 matched blocks. With startup and teardown included, the
weighted workers took 33.1–33.5% of the V5 worker time. Peak RSS across
these two configurations was 391.4 MiB for SEG1 and 1,219.7 MiB for V5.
The [resource records](../bench/results/factor-pages-cross-01/results/resources.csv)
separate startup from worker lifetime. The same 1 GiB cache option
permits different retention policies. Reuse over many predicates remains
untested.

## How much does each decision save?

The [follow-up study](../bench/results/incidence-latin-01/README.md)
crossed the storage layout with the join algorithm in a single build per
interface. It added the weighted V5 arm missing from the earlier comparison.
Each setting ran the same 13 derived pages in four blocks,
with a fresh process for each page and a balanced launch order. Each process answered
one first request and three repeats. The two studies have separate clocks.

![API sums, then worker lifetimes. With weighted selection, four calls took 9.43 s on V5 and 20.32 s on SEG for Rust IDs, 10.02 and 20.52 s for owned Rust terms, and 10.47 and 21.18 s over HTTP. Worker time including startup favored SEG for every interface.](../bench/results/incidence-latin-01/figures/clocks.svg)

**Hold the layout fixed.** Weighted selection reduced four-call HTTP time
from 15.08 s to 10.47 s on V5 and from 33.18 s to 21.18 s on SEG1. On V5
it won only six pages. Removing two interior pages after the fact erased
the entire V5 gain. On SEG1 it won all thirteen HTTP pages. The
[per-page results](../bench/results/incidence-latin-01/strata.tsv)
show which requests changed the totals.

**Hold the join algorithm fixed.** With weighted selection, SEG1 took 20.25 s
for the first HTTP calls and 0.93 s for repeats. V5 took 6.00 s and 4.46 s.
Across all three APIs, SEG1 lost all 39 four-call comparisons. Its workers
spent much less time getting ready. On HTTP, launch through exit took 45.24 s
in total on SEG1 versus 126.31 s on V5. Each value sums 52 processes.
The store files had zero resident pages immediately before each timed launch.
Startup could repopulate the cache before the first request.

Which cost matters depends on the application. The experiment covers a
specific four-request lifetime. It does not estimate the crossover for a
longer session. See the [worker totals](../bench/results/incidence-latin-01/totals.tsv),
[public replay](../bench/results/incidence-latin-01/README.md#reproduction-and-evidence-boundary)
and [fresh Linux run instructions](../bench/results/incidence-latin-tools-01/README.md).

## What the experiment establishes

- **Scope.** These are bounded derivatives of WDBench 155 and 158.
  `LIMIT 127` and sampled offsets select first, interior, boundary, tail
  and empty pages. No complete join or full corpus was timed. The first
  request follows a check for zero resident file pages and process readiness.
  Repeats share a worker. Native clocks exclude JSON export. HTTP includes
  reading the response. Only one request was in flight.
- **Failures.** Under a 1 GiB query budget, both page-disabled arms refused
  every diagnostic. Of 3,510 assigned calls, 2,808 passed, 78 hit the
  memory limit and 624 were never issued. There is no ratio against a
  failed arm. The 90-call diagnostic pilot stays separate.
- **Answers.** [The Jena check](../bench/results/factor-pages-jena-01/README.md)
  binds all 2,808 successful responses to twelve distinct JSON documents.
  Full-image HDT and V5 ranks selected both physical page orders. Apache
  Jena evaluated the patterns on a 1,531-triple witness graph and parsed
  the projected RDF terms. All sampled bindings were IRIs. This provides
  no engine speed comparison. Without `ORDER BY`, other pages can be legal.
- **Other acquisitions.** In the separate [seven-arm V5 study](../bench/results/factor-pages-linux-01/README.md),
  suffix beat profile in every tail block but increased summed time on
  the other nine pages by 5.0% for IDs and 2.0% for HTTP. In the
  [synthetic macOS study](../bench/results/factor-pages-mac-01/README.md),
  skipping expansion won all 36 matched stress blocks per API. Adding
  rank access then lost 20 of 36 HTTP blocks. The trillion-row panel
  describes logical join output from 2,097,152 input triples. Its partial
  cells have no speed ratios.

## Reproduce the evidence

From the repository root with Bash, Git and Python 3.12 or 3.14, run
the five checks below. They need no graph, JVM, Rust build or network.

```sh
set -eu
export PYTHON=python3.12
bash bench/results/factor-pages-source-01/verify.sh
bash bench/results/factor-pages-mac-01/verify.sh
bash bench/results/factor-pages-linux-01/verify.sh
bash bench/results/factor-pages-cross-01/verify.sh
bash bench/results/factor-pages-jena-01/verify.sh \
  --archive ../factor-pages-cross-01/evidence/full/observations.json.gz
```

The last script changes to its own directory before resolving the ledger.
The [source kit](../bench/results/factor-pages-source-01/README.md)
checks identities and patches on shallow checkouts. With the three
recorded parent commits already available locally, pass `"$PWD"` to its
verification script to reconstruct all six source trees. The experiments
used historical builds. For current usage and opt-in flags see the
[read-only store guide](incidence.md).
