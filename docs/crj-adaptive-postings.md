# Pricing repeated work without knowing the demand size

A reachability cursor can encounter an adjacency list seen by hundreds of
other cursors. A cache miss buys a reusable posting. Processing that posting
still costs one delivery per visiting root. This study separates three
questions.

* Can the scheduler protect both costs when the root population is unknown?
* How much of the optimum can an observer certify from edges already seen?
* Can the same decisions be represented with less temporary memory?

The switches below are opt-in. The store format, planner defaults, endpoint
multiplicities and SPARQL replay order are unchanged.

```mermaid
flowchart TB
 subgraph Before
  D[Unresolved pair] --> W[Fixed price for each new posting]
  W --> H[Hash table keyed by vertex and last neighbor]
  H --> Q[Individual cursor queues]
 end
 subgraph After
  E[Unresolved pair] --> M[Count opened source and target roots]
  M --> P[Increase price and preserve prepaid entries]
  P --> H2[Posting credits and deliveries]
  E --> A[Independent representation experiment]
  A --> V[One header per oriented vertex]
  V --> O[Shared prefix and stable per-root offsets]
  H2 --> R[Root-local BFS state]
  O --> R
  R -. observed edges .-> C[Offline certificate checker]
 end
```

## Work and storage are separate experiments

`TL_CRJ=balanced-paired` and `balanced-meeting` raise a miss price to
$\lceil\sqrt m\rceil$, where $m$ is the larger number of distinct roots
opened in either direction so far. This is a count of actual cursors. A
scheduler never needs to enumerate the Cartesian product to learn it.
A saturated credit remains usable without paying a later price increase.
A partly funded posting retains the absolute amount paid. Its next bid must
fund the remaining difference and the private delivery. The checker tests
these invariants for [each phase](crj-posting-oracle.md#increasing-the-price-without-knowing-the-batch-size).
For final phase $K$ the proved separate bounds are $2(K+1)$ on deliveries
and $4K$ on distinct postings against the respective optima. They imply a
$4K$ guarantee for any fixed nonnegative linear combination. These bounds
refer to prefix work. A faster clock, constant ratio for arbitrary sharing
degree, and optimal wall time do not follow.

The [observed-edge analysis](crj-posting-oracle.md#a-negative-certificate-using-only-observed-edges)
is an offline diagnostic with no further adjacency reads. For the ten active
billion-triple queries, greedy packing certifies 35,018 of 38,149 optimal
distinct items under pairing. The cut raises that lower bound to 37,121.
An exhibited counterexample rules out applying the same negative-only
argument to every stronger delivery model.

`arena-paired`, `arena-meeting` and their `arena-seal-` variants instead
change how the posting-union scheduler remembers adjacency prefixes. Each
direction indexes one header per visited vertex. The header holds an offset,
a length and an end-of-list bit. A root carries a list ordinal and the next
offset, so growing a list under an inactive cursor does not invalidate it.
A value at the high-water mark extends the list. Empty lists need only a
header. Cursors still maintain independent discovery order and cycle state.

A prefix of length $n>0$ grows in powers of two. Old relocated segments
remain charged until the batch ends. The sum of all segments for this
prefix is below twice its largest segment and below $4n$ slots. Allocation
slack and simultaneous old and new buffers on growth incur separate
charges. Every reservation uses the same query budget. Length and arena
index overflow decline speculation, preserving the original input for
fallback. The [40 paired checks](crj-posting-crossover.md#repeat-and-memory-checks)
found lower internal peaks in every comparison. The largest absolute saving
was 1,310,720 bytes. On the largest input most memory belongs to earlier
bindings. This representation alone leaves that problem intact.

## Controlled price experiment

The [driver](../bench/vldb/crj/posting_balance.sh) compares baseline
`adf1826bb29dd4ffcf7e0fd0198b901e267dfd56` with
`8410c57193ff663b1d01ca26b9eb13a406cb7b08` on the same GCP
`n2-highmem-4` boot. The baseline supplies the common store and verifies it.
Both workers use four Rayon threads, a 128 MiB page cache, a 256 MiB
query budget and a 10 s timeout. Each interface runs separately. Diagnostic
attempts collect scheduler and probe time. Timing uses uninstrumented
workers with warmup and mirrored order. OS pages are uncontrolled.
The representation experiment has its own worker and stays out of this
price comparison. The result on a fixed recorded execution for a chosen
price is [a different question](crj-posting-crossover.md).

Across 3,528 diagnostic requests, 7,200 warmups and 21,600 timed requests,
all 32,328 responses matched the fixture oracle. The controls in the
synthetic suite are included. Each timed policy has four visits across
two blocks. Each visit includes one warmup and three timed calls per
query. The reported percentiles pool timed requests within a split.
Rust measures the embedded ID path and HTTP measures a serial local
request. QPS uses summed request walls, excluding launch and validation.
RSS is the largest worker high-water mark in MiB. It includes memory
outside CRJ. Repeats on a single host cannot give independent-machine
confidence intervals.

[All receipts and query medians](../bench/results/crj-posting-balance/summary.json) ·
[Operation checks and individual regressions](../bench/results/crj-posting-balance/effects.json)

| Suite | Interface | Policy | p50 ms | p95 ms | p99 ms | QPS | RSS MiB |
|---|---|---|---:|---:|---:|---:|---:|
| held | Rust | main | 0.360 | 30.149 | 329.568 | 80.8 | 25.8 |
| held | Rust | meeting | 0.231 | 4.131 | 173.977 | 238.1 | 31.5 |
| held | Rust | seal-meeting | 0.239 | 4.151 | 173.233 | 240.5 | 32.3 |
| held | Rust | weighted4-meeting | 0.234 | 4.110 | 176.608 | 237.7 | 31.7 |
| held | Rust | balanced-meeting | 0.237 | 4.115 | 174.147 | 238.6 | 31.7 |
| held | HTTP | main | 0.895 | 31.295 | 349.501 | 76.8 | 81.3 |
| held | HTTP | meeting | 0.682 | 5.457 | 186.197 | 204.8 | 86.0 |
| held | HTTP | seal-meeting | 0.733 | 5.297 | 186.069 | 206.9 | 86.7 |
| held | HTTP | weighted4-meeting | 0.713 | 5.651 | 187.214 | 201.7 | 98.8 |
| held | HTTP | balanced-meeting | 0.704 | 5.599 | 186.627 | 206.1 | 98.8 |
| tails | Rust | main | 0.366 | 9.513 | 9.895 | 444.8 | 21.5 |
| tails | Rust | meeting | 0.534 | 8.221 | 8.771 | 404.9 | 33.4 |
| tails | Rust | seal-meeting | 0.212 | 13.928 | 16.225 | 657.2 | 47.3 |
| tails | Rust | weighted4-meeting | 0.571 | 14.290 | 15.814 | 349.6 | 45.4 |
| tails | Rust | balanced-meeting | 0.573 | 14.137 | 15.824 | 375.0 | 47.3 |
| tails | HTTP | main | 0.928 | 10.622 | 11.527 | 363.8 | 53.5 |
| tails | HTTP | meeting | 1.018 | 9.706 | 10.070 | 316.0 | 85.8 |
| tails | HTTP | seal-meeting | 0.914 | 16.491 | 21.615 | 444.7 | 121.5 |
| tails | HTTP | weighted4-meeting | 1.346 | 15.101 | 17.294 | 270.2 | 121.6 |
| tails | HTTP | balanced-meeting | 1.361 | 15.019 | 15.775 | 300.9 | 111.6 |
| tradeoff | Rust | main | 0.355 | 11.130 | 11.309 | 413.8 | 17.0 |
| tradeoff | Rust | meeting | 0.446 | 2.827 | 2.940 | 847.3 | 18.8 |
| tradeoff | Rust | seal-meeting | 0.441 | 2.338 | 2.428 | 1005.9 | 18.8 |
| tradeoff | Rust | weighted4-meeting | 0.840 | 7.842 | 8.369 | 399.0 | 26.8 |
| tradeoff | Rust | balanced-meeting | 0.957 | 9.870 | 10.181 | 265.9 | 26.8 |
| tradeoff | HTTP | main | 1.335 | 11.467 | 11.782 | 337.0 | 39.0 |
| tradeoff | HTTP | meeting | 1.224 | 4.067 | 4.194 | 519.9 | 59.3 |
| tradeoff | HTTP | seal-meeting | 1.118 | 3.824 | 3.992 | 560.7 | 67.3 |
| tradeoff | HTTP | weighted4-meeting | 1.299 | 8.525 | 8.628 | 297.7 | 103.4 |
| tradeoff | HTTP | balanced-meeting | 1.817 | 22.713 | 34.191 | 159.0 | 97.4 |

### Interpretation

On the 54 held-out shapes the adaptive policy is close to the other
meeting variants. Its geometric mean ratio relative to sealing, computed
as seal time divided by balanced time, was 0.981 in Rust and 1.010 over
HTTP. The larger shift relative to the original baseline comes from
enabling shared reachability. The evidence provides little reason to
prefer adaptive prices on these cases.

The adversarial series is more decisive. With the same meeting rule the
adaptive scheduler lost to sealing on all 15 embedded tail queries and
all six tradeoff queries on both interfaces. On the latter six, adaptive
pricing delivered 125,116 events and bought 12,128 postings. Sealing
needed 27,262 events and 5,388 postings. Peak charged scratch plus input
rose from 409,632 to 2,265,120 bytes. A simultaneous worst-case bound
does not by itself predict the best selector. The results motivate
separating certificate reuse from the choice of bid. Keep the new policies
disabled by default.

The checker reconciles all operation totals across the interfaces and
compares the 42 tail and tradeoff policy cases per interface to independent
phase replays. It also verifies the fixed-price and union controls. The
ledger includes the cases where fewer operations coincided with higher
latency.

### Reproduction

Build the two revisions in clean checkouts with Rust 1.100.0. In each,
build the server with Cargo and the embedded worker with its own locked
manifest. Put the executables in the matching bin directories. Run the
script from this review to generate a fresh private output directory.

```sh
cargo +1.100.0 build --release --locked --features server --bin triplelight --example embedded_bench
cargo +1.100.0 build --release --locked --manifest-path bench/vldb/wdbench/Cargo.toml --features spool --bins
bash bench/vldb/crj/posting_balance.sh "$BASE" "$CANDIDATE" "$NEW"
```

Replay the archived results without a cloud account.

```sh
r=bench/results/crj-posting-balance
python3 -B bench/vldb/crj/replay_campaign.py "$r" | cmp - "$r/summary.json"
python3 -B bench/vldb/crj/priced_effects.py "$r" | cmp - "$r/effects.json"
```
