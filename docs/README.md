# Documentation

**Start here**
- [README](../README.md): what TripleLight is, quickstart, language bindings.
- [Embedded Rust API](embedded/README.md), including the async API.
- [Build the documentation site](site/README.md) with local search and benchmark charts.
- [Short technical report](report/technical-report.md) and the [demo paper](paper/main.pdf).

**How it works**
- [Architecture](../DESIGN.md) and [design rationale](design/first-principles.md).
- [Persistence and disk formats](persistence.md), [lazy dictionary design](lazy-dictionary-design.md),
  [parallel loading](parallel-load.md).
- [Optimizer](optimizer.md).

**Measurements**
- [Embedded comparisons](competitors.md#embedded-queries), [HTTP servers](competitors.md#http-servers)
  and [coverage by engine](competitors.md#coverage-by-interface), including failed qualifications.
- [BSBM Explore](../bench/results/bsbm-peer-01/README.md) compares first and repeated
  calls in Rust and over HTTP. A separate breakdown measures opening the Rust stores.
- For WDBench, compare [full runs](experimental-evidence.md#seven-direction-policies)
  with [ten selected path queries](experimental-evidence.md#ten-selected-path-queries).
  Then check [answers and traces](experimental-evidence.md#checking-wdbench-answers-and-traces)
  and explore [opt-in prices for shared reads](experimental-evidence.md#opt-in-prices-for-shared-reads).
- [Reader costs on ranked triples](experimental-evidence.md#reader-costs-on-ranked-triples)
  and [other replay guides](experimental-evidence.md) explain the timing boundaries.
- [Experiment ledger](vldb/experiments.md), [architecture of a weighted count](vldb/architecture.md)
  and [research roadmap](vldb/roadmap.md).
- [Benchmark overview](benchmark-overview.md) and [full benchmark method and results](benchmarks.md).
- [Evaluation summary](report/evaluation.md).
- [Embedded-store inventory](embedded-store-inventory.md): which other engines were evaluated, and how.
- Each `*-qualification-v1/`, `*-v1/` and `*-v3/` directory is one registered measurement or diagnostic, with its
  method, raw data and receipts.
