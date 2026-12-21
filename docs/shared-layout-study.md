# When sharing a permutation saves space but costs reads

We rebuilt three synthetic graphs on one GCP n2-highmem-4 boot and tested
17 physical layouts. **No arm beat the main build in both passes on all
six dimensions** of store size, build speed, cold and warm embedded queries
and cold and warm HTTP queries. Four arms beat the control on the pooled
medians of all six measures on the BSBM-like fixture. The other two fixtures
had no such arm. These are exploratory results. All settings remain opt-in.

The [replay](../bench/vldb/layout_study.py) checks
[raw receipts and results](../bench/results/shared-layout-v2/),
including all 12 builds from a stopped first attempt. Each of the 2,856
successful query responses matched an independent generator-derived
signature. There were zero caps, timeouts, exclusions or wrong answers in
the complete panel. The tests exercise seven fixed queries on synthetic
data. They give no coverage estimate for the official suites or WDBench.

## Which comparison isolates a change?

`main` was main revision `198e5420` (#460) at the time of the build.
Its executable differs from the experimental branches in several modules.
Comparisons to it measure the complete binaries. Compare arms in the
same row below for the effect of a setting with the executable fixed.
All arms use four orders. The software revisions, build archive hashes,
driver and checksums are in [capture.json](../bench/results/shared-layout-v2/capture.json).
Each setup contains both CLI and Rust worker digests.

| Revision | Arms within the build | Question |
|---|---|---|
| `198e5420` | `main` | Conventional V5 store |
| `a3355c41` | `gap`, `dictionary`, `adaptive` | Restartable gaps, local dictionaries, or both |
| `a3355c41` | `adaptive`, `combined`, `filtered`, `budget`, `balance` | Local POS, contiguous OSP intervals, filtered intervals, priced intervals and priced partial endpoints |
| `34002a85` | `codec`, `codec_all` | V5 versus adaptive with a different narrow-lane decoder |
| `a81e0006` | `unbuffered`, `buffered` | Flush at completion versus grouping payloads for the same predicate up to 64 KiB within a shared allowance |
| `d75ab79d` | `sliced_plain`, `sliced`, `coalesced` | V5 versus adaptive subject slices, then coalescing reads across gaps up to 128 bytes |
| `78912e40` | `direct`, `direct_coalesced` | The same coalescing switch with direct subject decoding |

All four adaptive slice arms used byte-identical stores. The two codec
arms also reproduced the bytes of `main` and `adaptive` respectively.
`balance` and `unbuffered` had identical bytes. This makes it possible
to separate changes to the physical data from changes to the reader.
The older builds predate the [V5 fast-path switch](../bench/vldb/adaptive_frames.md).
Some historical options require their pinned development builds.
This release extends the benchmark and independent reader only.

```mermaid
flowchart TB
    subgraph Before
      A[OSP interval] --> B[22 byte POS reference or local payload]
      B --> C[Check complete source frames]
    end
    subgraph After
      D[OSP rank within predicate] --> E[Whole, filtered, partial, sliced or local]
      E --> F[Emit directory with logical rank]
      F --> G[Optional grouping by predicate]
      G --> H[Validate logical payload order]
      H --> I[Check OSP source and reconstruct ordered POS rows]
      I --> J[Compare with independently read V5 positions]
    end
```

A fixed predicate restricts both OSP and POS to the same lexicographic
order on object and subject. If the first and last row of a single-predicate
POS block have OSP ranks \(a,b\), all rows of that predicate in
\([a,b]\) belong to the block. An interrupted interval occupying one or two
source blocks can therefore use a 24-byte descriptor with an explicit
span and an implicit predicate. Borrowing only a prefix or suffix
requires keeping the complement inline. A slice stores checked subject
byte ranges, restarts and any required selection mask. The directory
provides the predicate and a constant object. Varying objects use a
local lane. The independent [Python reader](../bench/vldb/verify_frames.py)
checks the corresponding full donor rows as well as the slice data.

For a local or shared encoding with POS size \(s\), donor bytes \(d\)
per miss and \(r\) misses per thousand frames, the priced policies
minimize \(1000s+r(s+d)\) independently at each frame. Here \(r=1000\).
Comparing the winning encoding against a local payload of size \(L\)
gives \(s\le L\) and \(s+d\le 2L-s\). This bound is for the modeled
request and excludes coalescing. It does not bound device reads, cache
misses or query time. A coalesced pair of reads replaces a system call
with up to 128 extra requested bytes and still checks both original CRCs.

## Storage, ingestion and query time

B/t counts the four permutations, manifest and dictionary. M/s divides
triples by median build seconds and by one million. RSS and temporary
space are maxima in MiB. Latency columns sum per-query medians in
milliseconds. There is one WatDiv-like query and three each for the
other fixtures. Each column total reports the cost of that fixture's query mix.

| Fixture | Arm | B/t | M/s | RSS | Temp | IDs cold | IDs warm | HTTP cold | HTTP warm |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| WatDiv-like | main | 12.060 | 1.516 | 299.9 | 211.9 | 110.4 | 56.6 | 197.7 | 133.5 |
| WatDiv-like | adaptive | 9.581 | 1.545 | 304.2 | 211.9 | 106.0 | 60.6 | 187.4 | 127.9 |
| WatDiv-like | combined | 8.157 | 1.526 | 271.5 | 211.9 | 103.6 | 60.3 | 191.9 | 129.9 |
| WatDiv-like | filtered | 8.157 | 1.524 | 283.9 | 211.9 | 101.7 | 59.8 | 187.8 | 133.5 |
| BSBM-like | main | 13.353 | 1.561 | 291.5 | 526.8 | 478.3 | 182.5 | 446.6 | 181.8 |
| BSBM-like | adaptive | 10.482 | 1.587 | 299.2 | 526.8 | 336.6 | 178.9 | 335.4 | 180.0 |
| BSBM-like | combined | 9.616 | 1.561 | 295.9 | 421.5 | 372.7 | 180.3 | 360.0 | 182.3 |
| BSBM-like | filtered | 9.380 | 1.570 | 294.8 | 421.5 | 363.8 | 179.3 | 369.0 | 181.4 |
| LUBM-like | main | 14.714 | 1.203 | 416.6 | 556.2 | 371.3 | 220.9 | 860.1 | 615.8 |
| LUBM-like | adaptive | 9.953 | 1.250 | 451.9 | 556.2 | 370.1 | 222.5 | 890.8 | 621.3 |
| LUBM-like | combined | 9.669 | 1.224 | 436.9 | 527.9 | 397.8 | 223.4 | 870.8 | 613.1 |
| LUBM-like | filtered | 9.305 | 1.231 | 415.7 | 527.9 | 394.3 | 220.7 | 901.2 | 626.5 |

Three results inform the next experiment.

* On the BSBM-like fixture, adding contiguous sharing to `adaptive`
  saved 7,969,786 bytes. Cold HTTP reads rose from 70.15 to 84.29 MiB
  over both passes and all three queries. The cold HTTP total rose
  by 24.63 ms. Filtering saved a further 2,169,414 bytes, but increased
  reads to 89.14 MiB. The smaller file can be the slower layout.
* With identical sliced files on that fixture, coalescing changed cold
  IDs from 385.65 to 356.60 ms. The direct reader instead moved from
  348.70 to 354.62 ms. Coalescing also increased the LUBM-like cold IDs
  total from 381.35 to 404.61 ms for the original sliced reader.
* In the BSBM-like pooled comparison, `gap`, `adaptive`, `filtered`
  and `codec_all` all improved size, throughput and four latency totals.
  In one direction `adaptive` lost on warm HTTP and warm IDs.
  On the LUBM-like fixture `combined` beat `main` by 133 and 137 ms in
  build time while losing 26.54 and 26.36 ms in cold IDs.

The table below illustrates tails on the BSBM-like fixture. The full
[summary](../bench/results/shared-layout-v2/summary.json) retains
every arm and case, including peak worker memory and paired differences
from the control. Percentiles use nearest rank over the pooled query
mix, six requests for cold and thirty for warm. Cold p95 and p99 both
select the maximum. Serial throughput divides requests by total observed
worker wall time, excluding startup. The raw ID clock covers evaluation
and visiting the IDs. Its wall time also pays for producing and piping
the typed answer. HTTP includes reading the last response byte.

| Mode | Arm | p50 ms | p95 ms | p99 ms | Serial QPS | Peak worker MiB |
|---|---|---:|---:|---:|---:|---:|
| IDs cold | main | 101.46 | 340.77 | 340.77 | 6.26 | 131.8 |
| IDs cold | adaptive | 93.86 | 203.17 | 203.17 | 8.89 | 131.6 |
| IDs cold | combined | 98.25 | 225.95 | 225.95 | 8.03 | 131.6 |
| IDs warm | main | 30.53 | 150.49 | 150.60 | 16.45 | 141.7 |
| IDs warm | adaptive | 31.15 | 147.26 | 148.91 | 16.74 | 144.0 |
| IDs warm | combined | 31.35 | 156.54 | 157.96 | 16.27 | 136.0 |
| HTTP cold | main | 95.83 | 309.43 | 309.43 | 6.71 | 144.2 |
| HTTP cold | adaptive | 91.09 | 208.37 | 208.37 | 8.94 | 146.1 |
| HTTP cold | combined | 98.43 | 206.24 | 206.24 | 8.32 | 148.3 |
| HTTP warm | main | 32.07 | 149.96 | 151.12 | 16.35 | 171.3 |
| HTTP warm | adaptive | 31.97 | 145.56 | 151.32 | 16.46 | 172.1 |
| HTTP warm | combined | 32.06 | 146.90 | 149.25 | 16.35 | 171.4 |

## Experimental limits

One mirrored block ran the 17 arms in order and then in reverse, once
for builds and separately for each interface. Each request sequence used
a fresh process after `fsync` and advisory eviction. `mincore` saw no
resident pages from the six files before any of the 476 launches.
Worker startup includes a cardinality check and can warm the files.
Device caches were uncontrolled. The first request per launch is cold
and its five repeats are warm. Cold process read counters include startup
and kernel read-ahead. They cannot isolate OSP reads.

Each launch gets one per-query median when checking the sign of the
paired change. Five repeats of a process do not supply five independent
starts. The paired differences expose reversals, with too few mirrored
blocks for reliable statistical inference. The simultaneous comparison
checks size, ingestion and four time totals, leaving RSS, temporary space
and tails as separate outcomes.

Each load used four threads with a 256 MiB advisory build budget.
Build RSS comes from `wait4`. The monitor sampled allocated blocks of
named files in the disposable build directory every 25 ms, treating final
store files separately. Brief peaks, open unlinked files or files outside
the directory can be missed. Query memory was 2,048 MiB with a 6,144 MiB
cache, a 120 s timeout, a two second grace period, a two million row cap
and a 512 MiB answer cap. Service ran sequentially on the same boot.

## Correctness and the interrupted attempt

The [first attempt](../bench/results/shared-layout-v2/partial/)
stopped on the twelfth WatDiv-like build. The harness expected identical
files after grouping POS frames. Logical ordinals allow a different
physical order, which changes both POS and its manifest digest. The
revised harness still checks physical reproducibility within each arm.
For the grouping comparison it also hashes the header, every directory
entry and its payload in logical ordinal order. This digest was identical
for both arms on all three fixtures. Their file sizes match. The other
four files are byte identical. Each of the first attempt's twelve store
hash sets matched the corresponding store on the full restart. Their
timings stay out of the comparison.

Every build passed native snapshot verification. After timing, the
independent reader compared 1,024 deterministic windows of two 256-row
blocks in each permutation against `main`. All 100,663,296 ordered row
comparisons matched. Repeated comparisons across arms reuse the same
positions. Unsampled payloads have no independent row check here.

The [generator oracle](../bench/vldb/layout_oracle.py) derives answers
without a SPARQL engine or a TripleLight store. It relies on the
[fixture equations](../bench/vldb/workload.py) and pinned input digests.
A user contributes its number of likes times its number of distinct
friends. Each student matches one course taught by their advisor.
Department scores repeat every thousand students. Producer and reviewer
countries repeat every ten indices. Month windows repeat every twelve
product offsets. For anti-joins the oracle enumerates offers only for
type-zero products missing the chosen feature. It rounds the final
ratio and mean to binary32 and includes typed literals, variable order,
duplicates and ordered top tens in the digests.

The 3,233,374 rows of the seven independently computed answers agreed
with both HTTP and Rust. The 2,856 completed requests returned 1,319,216,592
rows counting repeats. Replaying the same check on the earlier
[sharing study](shared-permutation-storage.md) covers its 840 responses
and 388,004,880 returned rows as well. This comparison cannot detect
errors in the generator equations themselves.

## Reproduction

From the current checkout, validate the archived evidence with

```sh
python3 -B -m unittest discover -s bench/vldb -p test_layout_report.py
python3 -B -m unittest discover -s bench/vldb -p test_verify_frames.py
python3 -B bench/vldb/layout_study.py shared-layout-v2 > report.json
cmp bench/results/shared-layout-v2/summary.json report.json
```

The raw streams use gzip and decompress to the original sealed hashes.
For a new experiment build every pinned binary in its own checkout with
Rust 1.100.0, using a fresh absolute `CARGO_TARGET_DIR` per revision.

```sh
cargo build --locked --release --features server --bin triplelight --example embedded_bench
(cd bench/vldb/wdbench && cargo build --release --locked --features spool --bins)
```

From the `19015bae` driver checkout on an isolated Linux host, point
`bin` to a directory containing one release directory per revision
named by its first eight hex digits. Choose unused output paths.

```sh
export RAYON_NUM_THREADS=4
python3 -B bench/vldb/workload.py fixtures
for suite in watdiv bsbm lubm; do
  case "$suite" in
    watdiv) rows=4291667 ;;
    bsbm) rows=9207080 ;;
    lubm) rows=9720000 ;;
  esac
  python3 -B bench/vldb/layout_trials.py "fixtures/$suite.nt" "synthetic:$suite" "$rows" "result-$suite" \
    --main "$bin/198e5420" --adaptive "$bin/a3355c41" --codec "$bin/34002a85" \
    --chunks "$bin/a81e0006" --slice "$bin/d75ab79d" --direct "$bin/78912e40" \
    --arms main gap dictionary adaptive combined filtered budget balance codec codec_all \
      unbuffered buffered sliced_plain sliced coalesced direct direct_coalesced \
    --frame-windows 1024 --blocks 1 --query-blocks 1 --runs 5
  python3 -B bench/vldb/layout_report.py "result-$suite" > "report-$suite.json"
done
```
