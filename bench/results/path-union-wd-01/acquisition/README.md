# Completing a WDBench path query under a 1 GiB query budget

The target asks which vertices can return to themselves along a nonempty
path through the union of two edge relations. On the 1,253,567,798-triple
mapped graph, stock hit the query limit on every attempt. The patched binary
with its selector unset did the same. Both opt-in strongly connected component
(SCC) strategies returned the independently verified 235-row bag on **16 of
16 timed calls each**. This is a completion result for one query. A rejected
request supplies no baseline time for a speedup.

![Stock and unset hit the budget on every target call. Both explicit strategies matched in both interfaces. Compact reduced the two reserved charges by 1,436,928 bytes.](completion.svg)

[All results, paired losses and measurements](RESULTS.md)

## What the two strategies trade

A vertex can return to itself by a nonempty directed path exactly when its
SCC has another vertex or the vertex has a self-loop. This lets the
engine test membership without enumerating all pairs of reachable vertices.

The packed and compact diagnostics both saw 179,616 candidates. Compact reduced
reserved SCC state by 8 bytes per candidate, from 28 to 20. With the shared
8-byte candidate charge, the subtotal fell from 6,466,176 to 5,029,248 bytes
(22.22%). Compact performed 718,011 edge seeks versus 717,598 for packed.
Both strategies already fit. The compact representation alone cannot explain
why both variants complete. On the target, peak Rust worker RSS ranged from
3,720.68 to 3,720.82 MiB for stock and 1,766.98 to 1,767.36 MiB for compact.
These process peaks include far more than query scratch. The cgroup also
accounts for the collector and file cache.

Three singleton controls exercise the same builds without triggering the
union strategy in the diagnostic pass. All 192 timed control calls matched.
Among 48 paired native observations per contrast, packed took longer than stock
18 times and compact 20 times. Against the same binary with its selector unset,
the counts were 26 and 24. For control D on cold HTTP, packed took 12.85% longer than unset by
paired geometric mean. On D's HTTP repeat the compact/unset ratio reached
1.36029 in one block. These losses matter even though the target completed.
The preselected panel gives no estimate of how often the strategy applies
across WDBench. Four blocks support descriptive comparisons only.

## Reproduce the analysis offline

Run from this directory with standard-library Python 3.12 or 3.14.

```sh
python3 -IBS -Werror verify.py
python3 -IBS -Werror tests.py
python3 -IBS -Werror verify.py --source ../source --out new-results
```

The first command verifies the sealed files and phase hashes, reconstructs
the schedule, checks the exported records and compares regenerated Markdown
and SVG byte for byte. The last command optionally checks the sibling
[source packet](../source/README.md) and writes the tables, chart and machine-readable
`summary.json` to a new directory. Use `--json` for the statistics alone. No graph engine or
network is required.

## Registered design

All processes used the same mapped stock image and Linux boot with optimizer
statistics disabled. The independent HDT reference used the same mapped graph.
The case letters below follow the frozen panel order and are local to
this study. They do not index the full WDBench ledger. Singleton denotes
one branch, regardless of result count.

| Panel position | Case | Role | Reference cardinality |
|---:|---|---|---:|
| 1 | T | Positive two-branch diagonal | 235 |
| 2 | A | Singleton control | 30 |
| 3 | B | Singleton control | 46 |
| 4 | D | Singleton control | 204 |

| Arm | Executable | TL_PATH_UNION |
|---|---|---|
| S | Stock | Unset |
| U | Patched | Unset |
| P | Patched | packed |
| C | Patched | compact |

P/U and C/U hold the binary fixed. P/S and C/S change the build as well
as the requested strategy. Since the controls emitted no union event in
diagnostics, their timing differences cannot be assigned to SCC work alone.

Each worker handles one arm, case and API. The pilot runs T on C, HTTP
then Rust IDs. The diagnostic covers all four cases in panel order with
PCSU in Rust and the reverse order in HTTP. The first API alternates,
starting with HTTP. Both phases set `TL_PATH_UNION_TRACE=1`. Their clocks
remain available for inspection and are excluded from latency comparisons.

The timing phase disables traces. Each block uses the following order,
with a separate launch per case, arm and API. The API that goes first
alternates by case within each block.

| Block | Cases | First API on first case | Rust IDs arms | HTTP arms |
|---:|---|---|---|---|
| 1 | TADB | Rust IDs | SUCP | PCUS |
| 2 | ABTD | HTTP | UPSC | CSPU |
| 3 | BDAT | Rust IDs | PCUS | SUCP |
| 4 | DTBA | HTTP | CSPU | UPSC |

Each arm occupies each position once for each case and API. The schedule
also balances directed adjacent arm pairs. Every timed worker issues the
same query twice. Cold means zero source pages observed across both source
images immediately before opening. Snapshot startup and the HTTP readiness
count can warm pages. Repeat means the second call on that process. Neither
label guarantees device state. The two passes are dependent.

The study used four engine threads, a 6,144 MiB cache, a 1,024 MiB query
budget, 60 s engine timeout and 2 s client grace. Startup allowed 300 s.
Each isolated unit had a 12 GiB memory limit and swap disabled. Admission
and post-exit checks guarded source identity, residency, process identity,
service limits and read-only access. The reply caps were 100,000 rows and
32 MiB. The private auditor compared the complete sorted typed bags, including
multiplicities, and checked the Rust ID row header. Every reference row here
has one bound URI. Timeouts, over-limit responses and incomplete transfers
cannot count as matches.

## Scope of replay

The public files let a reader recompute the analysis, including the failures.
They cannot reproduce input acquisition, inspect answer terms or independently
validate host state. Those checks depend on the private, sealed audit. The
files omit query text, bindings, private identifiers, individual answer
digests, host names, paths and absolute timestamps.

* [The call table](data/calls.tsv) keeps all 290 assignments. Unit numbers start at
  one within each phase. Block zero denotes a traced phase. A dash means
  absent. Memory-limit responses have no credited rows or body. HTTP reported
  503 for these responses. Both clocks remain even on failure.
* [The worker table](data/workers.tsv) keys all 162 launches by phase and unit.
  Readiness is in nanoseconds. CPU counters use microseconds. Residency
  counts post-exit source pages. RSS uses KiB and cgroup peaks use bytes.
  Kernel block counters do not directly measure storage bytes read.
* [The trace table](data/traces.tsv) retains all six observed events. Each charge
  and probe count belongs to its traced process. The separate timed workers
  cannot establish which branch executed inside an individual request.
* [Phase reports](data/reports.json) keep aggregate audit counts and digest
  commitments. The verifier reconstructs each canonical report and checks its
  SHA-256. Digests inside those reports refer to the private inputs. The
  separate [manifest](SHA256SUMS) covers the redacted files in this packet.

The registered reducer keeps two clocks per successful setting. Rust IDs
measures native execution before typed export. Loopback HTTP includes a
new connection and the response drain. Request wall includes the helper
exchange and excludes startup, grading and archival. For controls, the
`control_clocks` field gives block clocks in nanoseconds, the second sorted
observation as nearest-rank p50, and four divided by the sum of the clock
seconds as `service_qps`. This rate excludes startup and driver gaps and
cannot estimate concurrent throughput.

The reducer takes the geometric mean of within-block time ratios only
when all four blocks match on both arms. The verifier checks a numeric fingerprint
computed independently from the private statistics export. It uses the public case letters, sorted
entries, exact integer fields and ten significant digits for floating-point
values. This covers all 64 cells and 152 comparisons. It includes the eight
matched C/P target comparisons and the registered nearest ranks. The
completion-first tables present the 144 paired control comparisons. This
presentation choice avoids emphasizing target latency when its stock and
unset baselines both failed. With four observations, both p95 and p99 are
simply the maximum.

The private observation inventory has SHA-256
`7248f8a98b6401fb74382cb5b0b4f789aebdf42e6f6de8dcb2d05da8bce7c0cb`.
The optional source check compares the four public cardinalities and one
commitment to the complete typed-reference table. Replaying that commitment
alone cannot establish answer equivalence.
