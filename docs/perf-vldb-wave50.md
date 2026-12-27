# Wave 50 · Fresh processes for HTTP and embedded Rust

TripleLight answered all 54 generated requests under each of the three
API profiles on the 10M-scale datasets from [Wave 22](perf-vldb-wave22.md).
In the eleven complete head-to-head comparisons it had lower latency on
**1,176 of 1,176 measured query pairs**. That count includes repeated
requests, correlated queries and six measurements per label. It describes
these runs. It cannot be used as an independent sample size. The BSBM
comparison with QLever failed the typed-answer gate. There are no timing
estimates for that pair.

[All 17 attempts](../bench/results/vldb-wave50/) ·
[Run the benchmark](../bench/vldb/blocks.md) ·
[Offline checker](../bench/vldb/block_table.py)

```mermaid
flowchart TD
  subgraph Before
    A[One warm process] --> B[Repeated requests]
    B --> C[Within-process medians]
  end
  subgraph After
    D[Freeze query hashes, inputs and answers] --> E[Six balanced pairs of fresh processes]
    E --> F[One warm pass and one measured pass]
    F --> G[Check typed digests of both passes and resource controls]
    G --> H{All paired starts complete?}
    H -->|Yes| I[Report per-query and paired suite distributions]
    H -->|No| J[Keep failures and withhold ratios]
  end
```

## What was timed

The comparison uses a single GCP `n2-highmem-4` boot, four vCPUs on
two physical cores, 31 GiB RAM, a 150 GB SSD and Ubuntu 24.04.
Six independent process starts per arm alternate AB and BA three
times. Every process consumes one complete warm-up pass and one timed
pass. Warm-up, startup, statistics, reference checks and offline export
are outside the timer. Results from both passes have to match the
typed reference, including duplicates, unbound variables and the
sequence of ordered results. Saved query and source hashes connect
the runs to the [Wave 22 load receipts and optimized Fuseki answers](../bench/results/vldb-wave22/).
A repeated text must always yield the same result.

* HTTP uses fresh loopback connections. The client measures from sending
  a form POST through receiving the final response frame. It requires
  complete SELECT JSON. Only QLever runs inside Docker.
* Owned Rust includes query execution, materializing terms and draining
  every row. Both implementations use the same timing loop. Result
  destruction is measured separately. ID results omit term decoding
  and are reported only for TripleLight.
* Every engine process tree has a 24,576 MiB cgroup v2 limit and zero
  swap. Clients and offline verification are outside. TripleLight has
  12,288 MiB of index cache, Fuseki has a 12 GiB heap, QLever uses
  `-m 12G` and Oxigraph uses its optimized store. Each QLever call
  follows an untimed result-cache clear with all recorded counters at
  zero. OS pages may be warm. Fresh process does not imply cold storage.

## Six paired blocks

Each time is the median of six complete **per-process suite sums** in
milliseconds. Each ratio divides peer time by TripleLight time for the
same block. `Sum` is the median paired ratio of sums. `Geo` takes the
geometric mean of paired request ratios within each block, then reports
the median and the full range across the six blocks. `Unique` repeats
the geometric calculation on the first occurrence of each distinct text.
Consult each `summary.json` for every observation, median, inclusive
quartiles and IQR. Each peer gets its own interleaved TripleLight arm.

| Dataset | API and peer | TripleLight ms | Peer ms | Sum | Geo | Geo range | Unique |
|---|---|---:|---:|---:|---:|---:|---:|
| BSBM | HTTP Oxigraph | 25.746 | 264.259 | 10.264 | 2.983 | 2.796–3.316 | 2.983 |
| BSBM | HTTP Fuseki | 26.621 | 4,086.746 | 152.239 | 14.186 | 12.278–16.382 | 14.186 |
| BSBM | HTTP QLever | — | — | — | — | 156/240 checks failed (13/20 labels) | — |
| BSBM | Owned Oxigraph | 11.292 | 233.571 | 20.659 | 5.088 | 4.835–5.585 | 5.088 |
| LUBM | HTTP Oxigraph | 220.716 | 19,748.230 | 88.959 | 11.224 | 10.384–12.091 | 12.102 |
| LUBM | HTTP Fuseki | 218.227 | 14,491.355 | 66.831 | 18.783 | 16.887–19.533 | 17.712 |
| LUBM | HTTP QLever | 199.301 | 3,210.400 | 16.021 | 12.030 | 11.340–12.799 | 12.051 |
| LUBM | Owned Oxigraph | 116.831 | 18,485.230 | 159.243 | 25.534 | 23.542–27.834 | 27.105 |
| WatDiv | HTTP Oxigraph | 47.097 | 41,734.680 | 874.533 | 12.855 | 11.748–13.529 | 12.855 |
| WatDiv | HTTP Fuseki | 45.857 | 10,261.382 | 220.916 | 13.942 | 12.585–15.157 | 13.942 |
| WatDiv | HTTP QLever | 48.817 | 1,970.541 | 40.949 | 21.024 | 19.828–23.508 | 21.024 |
| WatDiv | Owned Oxigraph | 24.030 | 40,231.119 | 1,674.486 | 34.657 | 32.023–36.887 | 34.657 |

The three ID-only medians are **11.550 ms BSBM**, **29.933 ms LUBM**
and **13.626 ms WatDiv**. The retained LUBM 100 suite has 14 labels
but 12 distinct texts. q1 and q10 coincide, as do q6 and q14.
BSBM pc28500 and WatDiv SF100 each have 20 distinct requests.

### How much does one request matter?

[WatDiv C3](../bench/watdiv/C3.rq) asks for a six-edge star and
returns 400,734 rows. Its HTTP median in the Oxigraph pair is 22.04
versus 40,666.30 ms. Keeping the other 19 requests and recomputing
each block sum yields 25.228 versus 1,068.660 ms over HTTP and 10.038
versus 1,042.659 ms for owned Rust. The corresponding HTTP sums without
C3 are 23.621 versus 449.052 ms for Fuseki and 24.922 versus 948.242 ms
for QLever. These are descriptive sensitivity checks. The full table
includes C3. Dividing the large suite sums would exaggerate the benefit
for a typical short request.

### Memory costs

Peak charged MiB below are maxima across the six measured processes
per arm, rounded to whole MiB. Each cell gives TripleLight / peer.
Cgroups include charged file pages. Ownership of shared cache pages
depends on prior reads. These peaks cannot be interpreted as private
heap size. No complete pair recorded a cgroup maximum event or OOM.

| Dataset | HTTP Oxigraph | HTTP Fuseki | HTTP QLever | Owned Oxigraph |
|---|---:|---:|---:|---:|
| BSBM | 224 / 121 | 212 / 1,866 | — | 160 / 55 |
| LUBM | 724 / 1,066 | 630 / 2,433 | 631 / 166 | 1,232 / 857 |
| WatDiv | 765 / 396 | 762 / 1,008 | 750 / 155 | 789 / 187 |

## Three incomplete attempts

The first [BSBM QLever run](../bench/results/vldb-wave50/bsbm-pc28500-qlever-http/)
lost the container at startup on a read-only mount. Disabling the metrics
writer allowed it to start. The [second run](../bench/results/vldb-wave50/bsbm-pc28500-qlever-http-readonly/)
failed the JSON decoder on QLever metadata. The driver now validates
the pinned metadata fields and cross-checks the reported result size.
The [third run](../bench/results/vldb-wave50/bsbm-pc28500-qlever-http-meta/)
completed all starts. All 240 QLever result digests reproduced its own
[earlier answers](../bench/results/vldb-wave22/qlever/qlever-default-bsbm-pc28500.json).
Thirteen of 20 queries still differ from the strict Fuseki reference,
on both passes of all six blocks, giving 156 mismatch records.
See [the earlier term-level diagnosis](perf-vldb-wave22.md).
All three attempts stay in the artifact.

## Reproduce and check

The executable sources are `b1ee041a`, Rust 1.100.0 release builds,
TripleLight `server` feature enabled. The first driver is `59cd962e`,
the metrics change is `ab5a3b59` and [PR 428](https://github.com/odysa/triplelight/pull/428)
adds QLever metadata support. See the [pinned engine setup](../bench/vldb/engines/README.md)
for Oxigraph 0.5.14, Fuseki 6.4.0 and the QLever image reporting
`173d20c`. The Linux [process driver](../bench/vldb/blocks.md) records
binary identities and checks the selected stores around each run.
Peer store checks use the RocksDB identity and selected manifest,
TDB2 statistics or QLever index metadata. These checks supplement the
source and answer receipts. They do not hash every peer data file.

The following command replays the saved starts. It must report all
17 directories, 14 complete, and exit with status 1 because three
attempts are incomplete. It also checks for a common boot, CPU set,
memory controls, verifier, store identities and executables per API.

```bash
r=bench/results/vldb-wave22
function block_reference {
    local name=$1
    printf '%s\n' "$r/receipt-$name.json" "$r/tuned/info-fuseki-optimized-$name.json" "$r/tuned/fuseki-optimized-$name.json"
}
python3 -B bench/vldb/block_table.py \
    --reference bench/bsbm $(block_reference bsbm-pc28500) \
    --reference bench/lubm $(block_reference lubm100) \
    --reference bench/watdiv $(block_reference watdiv-sf100) \
    bench/results/vldb-wave50/*/
```

These are qualification-scale, warm, single-client measurements.
They cover 150 starts in the 14 complete experiments, with 5,352
checked responses across both passes. They do not establish a
seven-engine ranking, 100M performance, cold-cache behavior or
superiority across workloads.
