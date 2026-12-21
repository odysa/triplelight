# How a cap on shared POS reads changes storage and query time

Halving the donor call allowance from 1,000 to 500 per thousand frames
raised total storage on all three synthetic graphs. The tighter cap
reduced cold Rust totals on the BSBM-like and LUBM-like graphs and
slowed one BSBM-like query at both interfaces on both cold launches.
No arm improved store size, loading and both cold and warm interface
totals in every paired position. All options remain experimental.

## Protocol

This follow-up to the [17-layout panel](shared-layout-study.md)
uses the same three synthetic generators and seven queries, on
the same GCP n2-highmem-4 host type. The labels WatDiv-like (4,291,667
triples), BSBM-like (9,207,080) and LUBM-like (9,720,000) refer to the
local fixtures. These runs do not measure the official query suites.

The [archive](../bench/results/shared-layout-v3/) has one Linux boot,
two timed builds per arm in forward and reverse order, then two
mirrored launches per query and interface. A fresh worker gets one
first request after advisory eviction and five warm repeats. The
controller checks zero resident store pages before the launch. Startup
itself can warm pages, and neither device caches nor VM neighbors are
controlled. No other benchmark was scheduled on this VM during capture.
The two launches expose reversals but cannot support precise tail or
significance claims. Three graph sizes or multiple warm repeats of a
worker are not independent boots.

The [worker identities](../bench/results/shared-layout-v3/capture.json)
separate within-binary comparisons from comparisons across builds.

| Program | Arms | Change |
| --- | --- | --- |
| `198e5420` | `main` | Frozen V5 comparison build |
| `a3355c41` | `adaptive` | Adaptive lanes with local POS payloads |
| `78912e40` | `direct`, `direct_coalesced` | Sliced subjects, runtime gap limit 0 or 128 bytes |
| `633d9747` | `cap500`, `cap1000` | Per-build cap of 500 or 1,000 extra OSP calls per 1,000 POS frames |

All except `main` use adaptive lanes. Direct and coalesced use the same
files and change only the read policy. The two capped builds use the same
executables. A comparison across these two families combines a different
build with the cap algorithm. The old binaries predate `TL_FAST_V5`.
The replay requires a pinned capture and independent wire-format checks
for this older schema. Fresh captures still require the explicit gate.

```mermaid
flowchart TB
    subgraph Before
        S[POS subject intervals] --> R[Runtime gap test]
        R --> D[One or two extra reads]
    end
    subgraph After
        A[Local and donated actions] --> B[Best action with 0, 1 or 2 calls]
        B --> C[Allocate the global call cap]
        C --> E[Encode the chosen request boundaries]
        E --> F[Inspect every descriptor after timing]
        E --> G[Decode sampled ordered rows against V5]
        F --> H[Check cap, requested bytes and physical size]
    end
```

A full-miss scan means one POS payload miss per frame, independently of
the seven timed queries. The model excludes directories and counts
application requests, including intervening bytes in a merged read.
With `s` stored POS payload bytes, `d` donor bytes and `c` donor calls,
the price used in the build is proportional to `2s + d`. A cap limits
the total `c` to the floor of the rate times the number of frames divided
by 1,000. The [pinned allocator and proof](https://github.com/odysa/triplelight/blob/7da53fd3cf5c066248557cb452ca611fdd4eb4e7/bench/vldb/pos_budget.md)
describe the two-slot marginal selection and integral boundary repair.
The capped reader stores a mandatory merge in marker 252, while marker
253 retains separate nonempty intervals. A zero-width source lane
requires no read. The independent audit checks the selected interval
boundaries and rejects mandatory merges with an empty side.

## Results

All 36 builds passed native deep verification. The independent decoder
matched 15,728,640 ordered row positions at 512 two-block windows per
permutation and candidate store. All 1,008 completed query responses
matched the typed oracle, including 465,605,856 rows counting repeats.
There were zero timeouts, caps or exclusions. The WatDiv-like
`direct_coalesced` arm beat `main` on all six pooled measures and fell
short on individual paired comparisons.

B/triple covers dictionary, manifest and all four indexes. Rates use
the median load duration, memory and scratch are peak MiB across two
builds, and each time column sums per-query medians in ms. Each pair
of times is cold / warm. Rust timers cover embedded ID execution.
HTTP includes response draining. See the [sampling definitions](shared-layout-study.md)
for the limitations of physical IO and temporary file counters.

| Fixture | Arm | B/triple | M triples/s | RSS / temp | Rust ms | HTTP ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| WatDiv-like | `main` | 12.060 | 1.450 | 256.0 / 211.9 | 115.8 / 59.9 | 198.8 / 127.8 |
| WatDiv-like | `adaptive` | 9.581 | 1.523 | 270.6 / 211.9 | 105.3 / 61.8 | 183.6 / 127.3 |
| WatDiv-like | `direct` | 8.389 | 1.492 | 279.8 / 211.9 | 108.6 / 58.2 | 182.4 / 130.0 |
| WatDiv-like | `direct_coalesced` | 8.389 | 1.489 | 273.9 / 211.9 | 108.5 / 57.9 | 185.4 / 124.3 |
| WatDiv-like | `cap1000` | 8.405 | 1.413 | 283.8 / 211.9 | 104.5 / 60.7 | 182.8 / 129.4 |
| WatDiv-like | `cap500` | 8.644 | 1.422 | 273.7 / 211.9 | 104.8 / 60.3 | 184.0 / 125.8 |
| BSBM-like | `main` | 13.353 | 1.567 | 294.2 / 526.8 | 483.4 / 176.7 | 466.8 / 182.5 |
| BSBM-like | `adaptive` | 10.482 | 1.586 | 290.0 / 526.8 | 340.9 / 179.1 | 337.2 / 181.2 |
| BSBM-like | `direct` | 9.580 | 1.547 | 281.0 / 421.5 | 367.6 / 176.5 | 357.5 / 181.6 |
| BSBM-like | `direct_coalesced` | 9.580 | 1.547 | 283.9 / 421.5 | 365.7 / 178.5 | 364.7 / 179.7 |
| BSBM-like | `cap1000` | 9.682 | 1.463 | 283.1 / 421.5 | 374.7 / 178.0 | 366.9 / 184.0 |
| BSBM-like | `cap500` | 9.842 | 1.461 | 293.1 / 421.5 | 348.2 / 178.9 | 361.8 / 182.1 |
| LUBM-like | `main` | 14.714 | 1.202 | 453.1 / 556.2 | 385.5 / 221.8 | 881.2 / 625.0 |
| LUBM-like | `adaptive` | 9.953 | 1.250 | 456.7 / 556.2 | 374.8 / 225.5 | 911.3 / 616.9 |
| LUBM-like | `direct` | 9.510 | 1.221 | 443.8 / 527.9 | 400.1 / 221.3 | 904.2 / 637.1 |
| LUBM-like | `direct_coalesced` | 9.510 | 1.220 | 431.1 / 527.9 | 404.4 / 223.0 | 906.4 / 630.1 |
| LUBM-like | `cap1000` | 9.509 | 1.170 | 418.2 / 527.9 | 390.3 / 222.2 | 887.8 / 629.5 |
| LUBM-like | `cap500` | 9.574 | 1.169 | 455.3 / 527.9 | 376.1 / 223.8 | 851.6 / 629.4 |

### Same program and identical files

On the WatDiv-like graph the 128-byte gap rule merged 14,643 of 29,479
extra reads, charging 745,482 additional bytes. On the BSBM-like
graph it merged 25,781 reads at a cost of 1,074,547 bytes. On the
LUBM-like graph it merged 8,663 at a cost of 591,563 bytes. In each
case both layouts had identical on-disk hashes. The cold LUBM-like
Rust total worsened on both launches. Neither BSBM-like cold HTTP
total improved. A smaller number of calls alone does not predict
end-to-end latency.

### Same program and different call caps

The three stores fully consumed both allowances. Tightening the cap
changed the following full-pass costs. Read bytes include the local POS
payload plus OSP requests, excluding identical directory sizes.

| Fixture | Frames | Calls 1000 → 500 | Store Δ B | Read Δ B | Storage + read Δ B |
| --- | ---: | ---: | ---: | ---: | ---: |
| WatDiv-like | 16,765 | 16,765 → 8,382 | +1,025,409 | −61,434 | +963,975 |
| BSBM-like | 35,966 | 35,966 → 17,983 | +1,471,894 | −316,698 | +1,155,196 |
| LUBM-like | 37,969 | 37,969 → 18,984 | +629,683 | +91,569 | +721,252 |

The last row illustrates a cap reducing calls while increasing both
physical size and modeled bytes read. Its cold HTTP totals improved in
both passes. Its warm Rust totals worsened by 1.23 and 0.91 ms.
For BSBM-like, `bi_q4_expr_not_exists` regressed by 9.33 and 7.73 ms
on cold Rust and 7.85 and 11.90 ms on cold HTTP. The aggregate cold
Rust advantage came from the other two queries. For WatDiv-like,
`cap500` lost both cold HTTP launches and won both warm ones.

This comparison supports a demand-sensitive guard. A global cap can
still concentrate costly donor reads on frequently visited intervals.
These data contain no per-query frame access traces, so that explanation
remains a hypothesis.

## Reproduction

The [summary](../bench/results/shared-layout-v3/summary.json) includes
logical store size, peak RSS, sampled peak allocated and temporary file
bytes, load throughput, verification time, request p50/p95/p99, serial
throughput, read counters, memory and outcomes. Its `contrasts` records
preserve the signed candidate-minus-reference change for each paired
launch and each query. A query is counted as a win or loss only when
both launches have the same strict sign. A zero difference is a tie.
A full-miss cost change uses POS payload plus requested bytes. Directory
and fixed header lengths cancel within each pair.

The [replay](../bench/vldb/layout_study.py) verifies the original
SHA-256 inventory, decompressed sample seals, executable identities,
physical files, query order, logical rank coverage and signed contrasts.
The [independent answer oracle](../bench/vldb/layout_oracle.py)
constructs typed bags directly from the generators, retaining duplicates.

```sh
python3 -B -m unittest discover -s bench/vldb -p test_layout_report.py
python3 -B -m unittest discover -s bench/vldb -p test_verify_frames.py
python3 -B bench/vldb/layout_study.py shared-layout-v3 | cmp bench/results/shared-layout-v3/summary.json -
```

Use the previous [binary build and fixture instructions](shared-layout-study.md)
on isolated Linux. In the `9a6bf04c` driver checkout, set `bin` to
the parent of the per-revision directories. The default four builders,
256 MiB advisory load budget, 2,048 MiB query budget, 6,144 MiB cache,
120 s timeout and answer caps are unchanged.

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
    --main "$bin/198e5420" --adaptive "$bin/a3355c41" --direct "$bin/78912e40" --cap "$bin/633d9747" \
    --arms main adaptive direct direct_coalesced cap500 cap1000 \
    --frame-windows 512 --blocks 1 --query-blocks 1 --runs 5
  python3 -B bench/vldb/layout_report.py "result-$suite" > "report-$suite.json"
done
```
