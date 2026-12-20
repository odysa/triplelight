# Factorized demands for competitive reachability

See also [two-label and bounded product schedules](crj-scheduling.md) for a follow-up experiment.

## Why the producer matters

A reachability filter can do very little graph work and still run out of
memory on the input relation. An independent product has `n m` candidate
cells even when an aggregate needs only one integer. We test three changes
separately. Filter pairs during production, discharge whole sets of cells
with a certificate, and choose pivots that spread work across distinct
endpoints. These options require explicit worker controls. Ordinary execution
and the query language are unchanged.

```mermaid
flowchart LR
  subgraph Before
    X[Basic graph pattern] --> Y[Materialized candidates]
    Y --> Z[Bound path filter] --> A[Aggregate]
  end
  subgraph After
    B[Basic graph pattern] --> C[Two axes or a center and two legs]
    C --> D[Candidate pair filter] --> E[Accepted bindings]
    C -->|Global count of independent axes| F[Distinct keys and weights]
    F --> G[Live columns and pending or labelled groups]
    G --> H[Paired cursor work and certificates]
    H --> G
    H --> I[Exact scalar count]
  end
```

`TL_CRJ=paired TL_CRJ_FACTOR=1` tests final pairs before owning surviving
rows. A two-arm fan stages one center at a time. Independent unary scans
stage two axes. The generic fallback still computes flat BGP bindings. It
cannot remove all expensive upstream joins. The count variants require
one empty input, one global non-distinct `COUNT(*)`, two disjoint one-slot
patterns and a known positive single-link closure between those variables.
An inverse path reverses the graph orientation. Grouped and distinct counts,
unbound endpoints and zero-length identities use the ordinary semantics.
An abandoned speculative computation contributes no partial count.

## Accounting and proof

For each distinct left and right key store its multiplicity $a_i$ and $b_j$.
A true cell contributes $a_i b_j$ once. Process a row of live columns at
a time. A positive-length arrival records its destination exactly once,
including a return to the root. A completed column pays its current cell
and later rows by scanning reverse arrivals, then retires. A completed row
scans its forward arrivals, paying only live columns still unvisited in this
row. Simultaneous exhaustion gives the column priority. An ordinary resolved
pivot owns just the current cell. This partitions the cells, including their
negative verdicts. The `retire` arm uses only these rules.

In `hub`, a cursor remembers its first discovered vertex outside the fixed
union of both endpoint sets. If the forward and reverse labels agree, the
two prefixes concatenate to a positive path. The exterior restriction
excludes a spurious zero-length meeting. The column partition is disjoint
and stores weight sums. A column may leave pending once, then leave its
group on exhaustion. A matching group pays its remaining weight for the row
in one step. Process classified groups before pending columns so that a
migration cannot pay the same cell twice. Partial scans during a change of
label or exhaustion still exclude visited cells.

`matching` zips the distinct keys and resolves each such pivot first.
This phase pays no answers. It retains the bought prefixes and groups for
the same discharge pass. It never assumes the chosen matching is optimal.
For a fixed certificate family, each paid round begins at an uncertified
cell. At least one coordinate is below any feasible offline allocation for
that family. Buying both next events decreases the remaining integer deficit
by at least one. Thus completed work costs at most twice the matching
family's optimum, including the initial probes. See the
[reference proof and limitations](crj-theory.md) and the
[separate label model](crj-bounded-meet.md). This is the underlying covering
argument applied to a new execution schedule. It bounds delivered edges
and list ends. It does not bound CPU time, cardinality of produced
bindings, or the work needed to find a new pivot.

The factor producer limits the sum of occurrence counts to $2^{24}$.
The product is at most $2^{46}$ and the count fits without saturation.
The staged estimate is 512 bytes plus 256 per input occurrence, separate
from the cursor reservations and storage cache. This first implementation
still retains explicit pivot verdicts and per-root search state. Input
compression alone gives no linear-space guarantee on the full algorithm.

## Same-boot synthetic experiment

The [attempts and summaries](../bench/results/crj-products-v1) cover 6,072
requests, including diagnostics, warm-ups and failures. Of these, 5,578
returned the independently generated typed count. There were no incorrect
completed answers. The GCP host was an n2-highmem-4 with four Rayon threads
and 32 GiB nominal memory. The two workers in each comparison used the same
boot, an immutable store built by the pinned control, 6,144 MiB cache and
statistics off. The OS cache was uncontrolled. These are serial synthetic
measurements. The embedded worker reports time inside Rust, the HTTP worker
reports the round trip and serial throughput includes worker exchange.
Maximum sampled process high-water memory includes warm-ups and failures
when the process was still readable. A process that exited before sampling
can make this an underestimate.

Pinned main was `8627e703a1f897a7360f9139994cb28000a8c15a`. The measured
[candidate](https://github.com/odysa/triplelight/tree/acdd32fcdbd980f8144031c33d88f603a2609b99)
precedes integration onto newer main. The disabled arm runs this same
candidate without either switch. A subsequent main includes an independent
BGP change, so the results identify these binaries only. The
[driver](https://github.com/odysa/triplelight/tree/e9c0787e5fa9a6cd76326ed25e049c56e9b3a541/bench/vldb/crj)
ran one diagnostic pass separately from timing.

### Small products

Seven graph families at sizes 16, 128 and 512 give 21 queries. Use a
256 MiB query budget and an eight-second limit. Each worker start runs one
warm-up and three measured repetitions per case. Two rotating mirrored
blocks give each arm 336 requests per mode, 252 measured. All enabled arms
finished all 336. Main and disabled each finished 272 and timed out 64 times
on common, decoy, split and inverse at 512. The latency and serial QPS
columns below use just the 17 cases all arms completed every time. Each
arm has 204 timed samples on this intersection. Quantiles use nearest rank.

| Mode | Arm | p50 ms | p95 ms | p99 ms | Serial QPS | Peak MiB |
|---|---|---:|---:|---:|---:|---:|
| Rust | main | 10.350 | 368.452 | 373.207 | 8.65 | 40.7 |
| Rust | disabled | 10.299 | 367.927 | 382.459 | 8.53 | 41.4 |
| Rust | paired | 2.341 | 54.849 | 56.754 | 110.77 | 105.6 |
| Rust | meeting | 2.401 | 51.966 | 53.820 | 126.08 | 95.4 |
| Rust | filter | 2.045 | 43.305 | 49.902 | 128.22 | 79.2 |
| Rust | retire | 0.227 | 11.539 | 12.185 | 462.88 | 74.7 |
| Rust | hub | 0.180 | 7.135 | 7.384 | 1090.56 | 77.1 |
| Rust | matching | 0.138 | 3.772 | 5.275 | 1415.05 | 59.0 |
| HTTP | main | 10.888 | 366.843 | 372.622 | 8.60 | 62.1 |
| HTTP | disabled | 11.006 | 370.053 | 378.650 | 8.50 | 65.4 |
| HTTP | paired | 2.958 | 51.303 | 55.103 | 106.12 | 192.5 |
| HTTP | meeting | 3.079 | 51.531 | 53.921 | 117.60 | 146.8 |
| HTTP | filter | 2.539 | 43.069 | 105.296 | 93.02 | 152.3 |
| HTTP | retire | 1.003 | 13.126 | 13.898 | 339.34 | 176.9 |
| HTTP | hub | 0.588 | 10.137 | 10.629 | 664.43 | 161.2 |
| HTTP | matching | 0.541 | 5.701 | 6.450 | 840.89 | 125.6 |

Matching's paired geometric ratios against pinned main were 50.09 and
48.75 in embedded Rust, 19.26 and 19.68 over HTTP. Each ratio takes the
geometric mean of per-query median ratios in one block. The two blocks
are descriptive replicates. They do not support a confidence interval for
unseen workloads. The disabled arm stayed near 1.0. Compared with hub,
matching lost on all three negative cases in Rust and four of 21 cases
over HTTP. It also used more sampled peak memory than main. No observed
ratio is a whole-corpus result.

The separate embedded diagnostic pass over 21 queries recorded 2,321,288
events for retirement, 1,138,242 for hub and 858,000 for matching. Matching
delivered 568,717 edges, spending 130.88 ms in the instrumented scheduler
and 48.58 ms in probes. Full meeting used fewer events, 580,654, yet spent
299.91 ms in the scheduler. The counters include clock overhead and omit
some work around the scheduler. Compare them only within diagnostic passes.

### Scaling and failures

The stress run uses sizes 2,048 and 4,096 with common, decoy, negative,
diagonal and skew, a 128 MiB budget, six seconds, one mirrored block and
one attempt per start. These are the timed outcomes in each interface.

| Arm | Typed | Memory | Timeout |
|---|---:|---:|---:|
| Main | 0 | 16 | 4 |
| Paired | 2 | 16 | 2 |
| Filter | 2 | 16 | 2 |
| Retire | 10 | 8 | 2 |
| Hub | 16 | 4 | 0 |
| Matching | 16 | 4 | 0 |

There is no common completed set for timing ratios. On the common-witness
4,096 square, matching returned a count of 16,777,216 with median times of
3.19 ms embedded and 4.79 ms HTTP. Both label policies failed on both decoy
sizes. One early private neighbor per side hides the useful shared witness.
At 4,096, the first matching attempt spent 4,202,489 diagnostic events and
fell back after opening 2,046 roots per side. The partial row-filter retry
also exhausted its reservation. Matching spent 10,625,014 diagnostic events
across the stress suite compared with 6,434,296 for hub, including partial
work. This failure motivates testing a second label and bounded residency.

## Reproduction

Use the pinned driver checkout to measure. Build both worker revisions with
Rust 1.100.0, `cargo build --locked --release --features server --bin triplelight`
and `cargo build --locked --release --manifest-path bench/vldb/wdbench/Cargo.toml --features spool --bins`.
Place each pair of binaries in its own directory `A` or `B`. Record SHA-256
hashes and check the boot and store manifest before and after.

```bash
export RAYON_NUM_THREADS=4
driver=bench/vldb/crj
for group in small scale; do
  if [[ $group == small ]]; then
    config=(--sizes 16 128 512)
    limits=(--memory-mb 256 --timeout 8)
    arms=(main disabled paired meeting filter retire hub matching)
    timed=(--blocks 2 --warmups 1 --runs 3)
  else
    config=(--sizes 2048 4096 --families common decoy negative diagonal skew)
    limits=(--memory-mb 128 --timeout 6)
    arms=(main paired filter retire hub matching)
    timed=(--blocks 1 --warmups 0 --runs 1)
  fi
  python3 -B "$driver/workloads/products.py" "$group" "${config[@]}"
  "$A/triplelight" build-disk "$group/graph.nt" "$group/store" --build-external
  "$A/triplelight" verify "$group/store"
  for mode in ids http; do
    for phase in diagnostic timed; do
      args=(--diagnostics)
      if [[ $phase == timed ]]; then args=("${timed[@]}"); fi
      python3 -B "$driver/trials.py" "$group" "$group/store" "$group-$mode-$phase" \
        --mode "$mode" --main "$A" --release "$B" --policies "${arms[@]}" \
        "${args[@]}" "${limits[@]}"
      python3 -B "$driver/check_trials.py" "$group-$mode-$phase"
    done
  done
done
```

The current driver can validate the published compressed receipts offline.

```sh
root=bench/results/crj-products-v1
python3 -B bench/vldb/crj/replay_campaign.py "$root" > replay.json
cmp "$root/summary.json" replay.json
TL_CRJ=paired TL_CRJ_FACTOR=matching cargo test --locked --test query reachability::
```
