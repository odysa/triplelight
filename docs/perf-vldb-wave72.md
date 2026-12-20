# Wave 72. How much output does the WDBench cap hide?

In the [full baseline](perf-vldb-wave68.md), the embedded ID API produced **at least 1,763 complete result tables** on 2,658 attempts. Only 1,142 fit the typed comparison path. The 577 results over the row limit accounted for **99.71% of all rows with known totals**. Reporting only fingerprinted results would obscure nearly the entire output volume.

This counts rows in RAM, including repeated solutions. It gives no credit for an unverified answer. Use the [full coverage table](../bench/results/vldb-wave72/full.md) for the original outcomes, including 67 worker deaths. The original typed results still need an independent oracle.

## What completed

| Embedded ID outcome | Cases | Known rows across those cases |
|---|---:|---:|
| Complete typed digest | 1,142 | 7,262,100 |
| More than 100,000 rows | 577 | 2,798,530,331 |
| More than 32 MiB of exported answers | 1 | 87,054 |
| Blank nodes outside the supported comparison | 43 | 862,762 |
| No final count recorded | 895 | Unknown |
| **All attempts** | **2,658** | **2,806,742,247 known** |

The [embedded worker](../bench/vldb/wdbench/src/main.rs) receives a complete table before it checks the size. A stopped HTTP body or an interrupted Jena iterator gives no such assurance. The [count ledger](../bench/results/vldb-wave72/counts/full/wdoptional-ids-counts.json) records a null for every unknown size. It keeps zero for a known empty answer. Each memory reading is a cumulative cgroup high-water mark for one worker lifetime. The worker can serve many queries.

```mermaid
flowchart LR
  subgraph Before
    A[Attempt] --> B[Typed bag or failure class]
  end
  subgraph After
    C[Checked attempt ledger] --> D[Typed agreement]
    C --> E[Completed result size or unknown]
    C --> F[Worker peaks between restarts]
    E --> G[Output size distribution]
  end
```

| Rows in a result over the limit | Cases | Rows |
|---|---:|---:|
| 100,001 through 250,000 | 73 | 12,180,872 |
| 250,001 through 500,000 | 86 | 29,894,480 |
| 500,001 through 1 million | 100 | 69,936,602 |
| Over 1 million through 10 million | 251 | 1,177,527,271 |
| Over 10 million | 67 | 1,508,991,106 |

The largest result had 64,153,272 rows. A separate verifier willing to spool up to one million rows per case could target 259 of these queries. That still leaves 318 cases and says nothing about whether an independent engine would finish. Keep the primary caps fixed across systems.

## A change in outcome on the 30-query development gate

We reused the [Wave 68 protocol](perf-vldb-wave68.md) on the mapped 1,253,567,798-triple store. Each attempt had 60 seconds plus two seconds of grace. TripleLight used four workers, 6,144 MiB of cache, a 1,024 MiB query budget, a 12 GiB worker cgroup without swap and statistics disabled. Source snapshots for the two experimental builds are [sweep4](https://github.com/odysa/triplelight/commit/8a467228eb191f1fa36011010db7c6221f0a8f03) and [sweep7](https://github.com/odysa/triplelight/commit/fe5f68e8355b34469de5bdfe2dcbd95b23197988). They combine several path and join changes.

| Gate build | ID counts known | ID rows known | Typed bags per mode | Memory refusals per mode |
|---|---:|---:|---:|---:|
| wdoptional | 21 | 50,616,355 | 13 | 9 |
| sweep4 | 22 | 59,798,592 | 13 | 8 |
| sweep7 | 22 | 59,798,592 | 13 | 8 |

Only `c2rpqs/86` changed disposition in either mode. Both candidates returned a table of 9,182,237 rows to the embedded ID worker. The HTTP client stopped at the byte cap. The [gate tables](../bench/results/vldb-wave72/gate/report.md) show the same 13 typed answers agreeing with Jena on the mapped graph, totaling 65,701 rows. The original HDT is a separate comparison. This gate is a subset of the full suite and contributed zero new typed cases.

## Check the evidence

Run from the repository root with Python 3.10 or later.

```sh
w=bench/vldb/wdbench
python3 "$w/test_counts.py" -v
python3 "$w/test_report.py" -v
python3 "$w/test_count_receipts.py" -v
```

The last test verifies the [manifest](../bench/results/vldb-wave72/SHA256SUMS), binds all eleven count files to their packs, checks the size bins and gate transition and rebuilds both Markdown tables byte for byte. The [audit instructions](../bench/vldb/wdbench/audit.md) explain how to re-extract the counts from private ledgers. The public tests check consistency. Independent regeneration requires a fresh campaign with the pinned inputs.
