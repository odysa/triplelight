# Controlled open-sequence count trials

For `?s :p*/:q ?y`, a count can avoid enumerating every binding of the
intermediate vertex. We compared six ways to obtain and aggregate the
bindings. On 28 synthetic cases at 8 MiB the compact policy beat the
pinned reference on all 28 in both interfaces. Relative to lazy posting
discovery it won only three Rust cases. On a 32,768-key chain all
policies ran out of memory at 1 MiB.

[Design and proofs](crj-open.md) · [Independent HDT checks](crj-open-reference.md) ·
[All attempts](../bench/results/crj-open-projections/) ·
[Dispatch, coverage and timing losses](../bench/results/crj-open-projections/effects.json)

```mermaid
flowchart LR
  subgraph Before
    S[Star] --> P[All reachable pairs] --> Q[Suffix join] --> A[COUNT]
  end
  subgraph After
    F[Suffix keys and degrees] --> O[Positive overlap]
    O -->|Empty| I[Identity contribution]
    O -->|Present| H[Active predecessor postings]
    H --> L[Ordered union per middle key] --> W[Weight by suffix degree]
    H -->|Refusal| B[Reverse search or row fallback]
    I --> C[Verified scalar]
    W --> C
    B --> C
  end
```

## Protocol and limits

The reference was `26731d2a`, the measured candidate `5d3984ac` and the
driver `9bbd46d2`. The merged code gives the sequence operator ownership
of witness dispatch and shares the existing graph and budget scope.
These measurements belong to the named build. Each position in two
rotated mirrored blocks launched a fresh worker and ran one warm-up and
three measured repetitions. A separate diagnostic run recorded which
operator actually answered each request. The reference built and
verified every store. Both modes used four threads on the same
n2-highmem-4 boot, statistics off, a 512 MiB cache and a 60 s timeout.
These are warm, serial synthetic trials. The 1 and 8 MiB limits concern
query memory. Process RSS includes many other allocations.

Across **10,784 attempts**, 9,060 returned independently checked answers
and 1,724 reached a memory limit. There were no other failures. Coverage
counts a case only if all its attempts completed. The hard cases stay
in the denominator. No speed ratio is assigned when two policies have
no common completion. The checker also requires identical diagnostic
dispatch and fallback between HTTP and Rust.

## Small cases

The default suite has seven families, two directions and sizes 16 and
192. At 1 MiB the diagnostic pass completed 24 of 28 per mode on both
reference and disabled. Witness and overlap finished 26, and each
specialized count policy finished all 28. At 8 MiB all policies
completed every attempt. The quantiles below are in milliseconds,
QPS is serial throughput including the client exchange and RSS is
peak worker MiB.

| Suite | Interface | Policy | p50 | p95 | p99 | QPS | RSS |
|---|---|---|---:|---:|---:|---:|---:|
| default8 | Rust | main | 0.453 | 16.526 | 18.144 | 448.4 | 73.3 |
| default8 | Rust | disabled | 0.439 | 16.642 | 18.483 | 447.4 | 75.6 |
| default8 | Rust | open-witness | 0.117 | 29.624 | 31.599 | 419.0 | 81.5 |
| default8 | Rust | open-overlap | 0.103 | 29.617 | 33.072 | 416.1 | 77.6 |
| default8 | Rust | open-count | 0.055 | 8.475 | 8.582 | 1317.1 | 13.0 |
| default8 | Rust | open-pivot | 0.058 | 8.783 | 9.280 | 1264.8 | 13.1 |
| default8 | Rust | open-lazy | 0.046 | 8.925 | 9.099 | 1271.0 | 13.0 |
| default8 | Rust | open-compact | 0.054 | 8.484 | 8.618 | 1304.2 | 13.0 |
| default8 | HTTP | main | 0.902 | 17.332 | 20.229 | 365.1 | 119.5 |
| default8 | HTTP | disabled | 0.894 | 17.649 | 20.396 | 364.9 | 111.8 |
| default8 | HTTP | open-witness | 0.514 | 29.839 | 31.816 | 358.0 | 108.0 |
| default8 | HTTP | open-overlap | 0.492 | 29.668 | 31.643 | 361.4 | 97.8 |
| default8 | HTTP | open-count | 0.435 | 8.937 | 9.160 | 875.8 | 27.1 |
| default8 | HTTP | open-pivot | 0.437 | 9.252 | 9.581 | 858.0 | 27.0 |
| default8 | HTTP | open-lazy | 0.432 | 9.330 | 9.564 | 855.2 | 27.4 |
| default8 | HTTP | open-compact | 0.426 | 9.005 | 9.271 | 881.6 | 25.4 |

Per-case speed uses the ratio of medians within and across blocks.
The geometric mean speed of compact relative to the reference was
8.267× in Rust and 2.430× over HTTP. Relative to simple reverse counting
the same values were 0.977× and 1.025×. Relative to lazy discovery they
were 0.911× and 1.027×, with wins in 3/28 and 21/28 cases respectively.
Large cyclic cases have more influence on total time than on these
equal-weight summaries. The [full matrix](../bench/results/crj-open-projections/summary.json)
retains both block estimates, completion records and every case median.

## Pressure cases

All five cases use 32,768 keys and the forward orientation. Each entry
is the number of completed cases out of five for either interface.

| Policy | 1 MiB | 8 MiB |
|---|---:|---:|
| Reference and disabled | 0 | 0 |
| Witness and overlap | 0 | 0 |
| Reverse count | 0 | 4 |
| Pivot | 3 | 5 |
| Lazy | 4 | 5 |
| Compact | 4 | 5 |

The missed 1 MiB case for both lazy and compact was `chain`. Pivot
also missed `domain`. At 8 MiB the compact worker delegated `chain` to
reverse count after refusing its pivot. Its 10.324 ms embedded median
is slower than the pivot policy's 9.094 ms, which also used reverse
count. For `domain` compact measured 0.034 ms versus pivot's 5.305 ms.
All five pressure cases completed faster under compact than lazy at
8 MiB, with geometric means of 1.214× in Rust and 1.319× over HTTP.
At 1 MiB only four cases were comparable, with ratios of 1.037× and
1.578×. The full loss lists include the cases where compact was slower.

The [WDBench checks](crj-open.md#evidence-on-the-1253567798-triple-derived-graph)
keep original projections and new scalar requests separate. A successful
count cannot replace an oversized or blank-node result in the original
corpus. No end-to-end speed claim for WDBench follows from this experiment.

## Reproduce

```sh
d=bench/vldb/crj
r=bench/results/crj-open-projections
python3 -B "$d/replay_campaign.py" "$r" | cmp - "$r/summary.json"
python3 -B "$d/open_effects.py" "$r" | cmp - "$r/effects.json"
bash "$d/open_projections.sh" "$base" "$candidate" "$new_directory"
```

The final command takes two [binary directories](crj-producers.md#reproduction-and-independent-validation)
and a new Linux scratch directory. It verifies the boot identifier
and both executable sets. The archive keeps sanitized ledgers and
executable checksums. `open_metrics.py` verifies each live diagnostic
against the independently generated work record, including the sequence
of refused operators.
