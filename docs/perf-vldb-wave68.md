# Wave 68. Replayable answer checks and a full WDBench ID baseline

The first pass over the 2,658 frozen [WDBench patterns](../bench/vldb/wdbench/README.md) produced **1,142 complete typed bags**. The baseline returned 7,262,100 rows in those bags, including 104 queries with no rows. Treat all 1,142 as **unverified** in this pass. The 30-query gate separately checked 13 complete answers. This report makes no latency ranking.

## Which results can be checked

The [published packs](../bench/results/vldb-wave68/) contain one disposition for every case, with row counts and typed bag digests only on successful completions. Each pack binds the source manifest, graph, worker hashes and limits. TripleLight's records also include memory accounting for each worker lifetime. The [audit code](../bench/vldb/wdbench/audit.md) checks the private attempt ledger before emitting these fields. The public files support recomputing comparisons. Independent regeneration requires the pinned inputs and executables.

```mermaid
flowchart LR
  subgraph Before
    R[Private campaign] --> I[One in-run reference]
  end
  subgraph After
    A[Attempt ledger and worker events] --> P[Checked per-campaign pack]
    P --> C[Join typed outcomes by fixed query ID]
    G[Graph label and mapping scope] --> C
    C --> T[Matches, mismatches and incomplete pairs]
  end
```

The [source check](perf-vldb-wave49.md) compares HDT fields. The [derived graph](../bench/vldb/wdbench/variant.json) makes 55 object substitutions on 56 triples. All TripleLight measurements use the four-order derived store with 1,253,567,798 triples and manifest SHA-256 `6dba55f253a8fb23b1c81c0dde2050990ecae31d50756dab6e30b28be495d202`. The source and mapping digests bind the Java runs. Jena on the derived graph provides the same-graph comparison. Jena on the original HDT provides a separate mapping diagnostic. The [anchored proof](perf-vldb-wave64.md) covers 2,573 patterns under those substitutions. It leaves 85 unresolved.

## Full baseline

One GCP n2-highmem-4, Linux `7.0.0-1021-gcp`. TripleLight used four Rayon workers, a 6,144 MiB cache, a 1,024 MiB query memory budget and a 12 GiB cgroup v2 worker limit with swap disabled. Statistics were off. The campaign ran one attempt per query, with 60 seconds and two seconds of grace, 100,000 rows and 32 MiB of output. It used the embedded ID worker, which exports complete typed answers for comparison. This is distinct from the owned Rust API in the [fresh-process comparisons](perf-vldb-wave50.md).

| Family | Attempted | Complete typed bags | Worker OOM |
|---|---:|---:|---:|
| Single BGP | 280 | 203 | 0 |
| Multiple BGPs | 681 | 162 | 7 |
| OPTIONAL | 498 | 100 | 0 |
| Paths | 660 | 397 | 42 |
| Conjunctive two-way regular path queries | 539 | 280 | 18 |
| **Total** | **2,658** | **1,142** | **67** |

Of the remaining 1,516 attempts, 799 returned a query memory error, 577 exceeded the row cap, one exceeded the byte cap, 43 lacked supported blank-node comparison, 67 lost the worker to OOM, 27 timed out and two hit the client deadline. These are disjoint outcomes. No partial result contributes rows to a complete bag. A query budget error and a worker death have different operational consequences. The run recorded 70 worker lifetimes.

| Effect of substitutions | Cases | Complete | Rows | Complete empty |
|---|---:|---:|---:|---:|
| Covered by proof | 2,573 | 1,109 | 7,235,611 | 103 |
| Unknown | 85 | 33 | 26,489 | 1 |

## Fixed gate

The gate uses the same caps. Java used a 1,536 MiB heap. Its two runs each recorded 14 output cap hits, two timeouts and one client timeout. The table gives counts **per TripleLight mode**. Both HTTP and IDs had the same counts in these categories. The packs distinguish bytes from rows because their wire formats differ. The builds are development snapshots on several branches, with no implied single-change attribution. Source revisions are retained for reproduction.

| Pack | Revision | Complete | Output cap | Query memory | Worker OOM | Timeout |
|---|---|---:|---:|---:|---:|---:|
| wdphase | [aa240c8a](https://github.com/odysa/triplelight/commit/aa240c8aacd2ce7d64eb9bc4a9bdbf0d54f808f7) | 13 | 8 | 3 | 6 | 0 |
| wdoptional, also full IDs | [622a0fed](https://github.com/odysa/triplelight/commit/622a0fedfe071f20cc908ea0b3f5e36c8c65b978) | 13 | 8 | 9 | 0 | 0 |
| wdsafe | [96a840fb](https://github.com/odysa/triplelight/commit/96a840fbfe4518655fdafa897ea3b39fb50be4be) | 13 | 8 | 8 | 1 | 0 |
| wdguard | [98417e7e](https://github.com/odysa/triplelight/commit/98417e7e0be7d1db89d2f9ee891c47baf9d97b01) | 13 | 8 | 8 | 0 | 1 |
| allqueries | [a421b583](https://github.com/odysa/triplelight/commit/a421b583f27c1a0478c4c92c5c321f033e3f0a30) | 13 | 9 | 8 | 0 | 0 |
| sweep | [14572ed0](https://github.com/odysa/triplelight/commit/14572ed0a6487626e14f23d6f92091e2a1b990f3) | 13 | 9 | 8 | 0 | 0 |

Two Java runs and 12 TripleLight run/mode combinations yield 91 distinct pairs. **Every pair** matched the same 13 typed results, 65,701 total rows including three empty answers. The other 17 queries were incomplete on both sides of each pair. This is a repeatability check on 13 cases. The full baseline includes those cases once. In particular, zero OOMs at the gate for `wdoptional` did not predict the 67 seen across the full suite.

## Replay without the dataset

From the repository root, use Python 3.10+ and new output paths.

```sh
w=bench/vldb/wdbench
p=bench/results/vldb-wave68
python3 "$w/test_audit_receipts.py" -v
python3 "$w/audit.py" compare "$p/gate/derived.json" "$p/gate/sweep.json" \
  same-graph.json --scope "$p/scope.json"
python3 "$w/audit.py" compare "$p/gate/original.json" "$p/gate/derived.json" \
  mapping-control.json --scope "$p/scope.json"
```

The test verifies file digests, all gate pairs, baseline scope counts and the same-worker overlap. No query text, RDF values or machine paths are needed. The gate was used during development. Use the full attempt denominator to evaluate coverage.
