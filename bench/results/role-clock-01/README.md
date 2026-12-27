# Matched positive-path counts

These two experiments ask whether fewer search events reduce the time to count a weighted product of endpoints. On ordinary products, raw counting took less time than either guarded policy in every scored block on both layouts. Streaming avoided a large preparation cost on one layout. That cost recurred once per product in this protocol.

## Replay

Run in this directory with Python 3.11 or newer. Replay uses only the standard library and the two compressed files here. It makes no network calls and runs no benchmark.

```sh
python3 -B replay.py
python3 -B -m unittest -v test_replay
python3 -B replay.py --json
```

With a checkout at `edf1fb64fc968b89945c495f0030cd409ab05bf0`, use `python3 -B replay.py --source "$CHECKOUT"` for a second check against the published oracle, image digests, ordinary packets and reconstructed requests. The replay checks both ordered schedules, all answers, both directional event counts and starts, rounds, pairs, ends, meetings, reuse and guarded selections. It rejects missing calls, invalid clocks or any change to the original capture hashes.

| Campaign | Calibration | Scored | Failed or missing | SHA-256 of original inventory |
| --- | ---: | ---: | ---: | --- |
| Guard | 165 | 990 | 0 | `0f3d2077a93174e26e0c9edf4d300afa7c0e174d5ac8fa28fcd6db6509a77608` |
| Stream | 275 | 2,750 | 0 | `a2f88d97f9ab0fd60b29d176ba2144dfaaccd41ee9d24ca15c6ed067935ef3b4` |

`registry.json.gz` holds both plans and launch records, including SHA-256 digests of the worker, images, packets and requests. Each line of `calls.jsonl.gz` records the campaign, calibration flag, original process receipt and complete worker output. Replay serializes each receipt and output as compact, key-sorted JSON with a final newline, restores the empty stderr entries and reconstructs both original inventories. Both gzip headers use time zero. The hashes bind the measurements to the recorded plans. This offline check trusts the registered graph images and worker provenance.

## Inputs and execution

The 55 products use 39 distinct images. Each partition has 13 ordinary products across citations, GO-basic, 10M skew and five products on each of two YAGO views. Ten synthetic fixtures per partition form the supplemental set. Nine separate controls use the role layout.

At the revision above, `bench/results/role-prefix-panels/guard.json` supplies the 46 existing oracle prices. Select Meeting and star zero for Raw with guard zero and Marks with guard zero or one. Stream uses the corresponding Marks prices. The ordinary image identities come from `retirement.json` beside that ledger. Packets come from `bench/vldb/unified/radical/results/spans/registry` and `bench/results/role-prefix-yago/registry`. The supplemental images are in `bench/results/role-prefix-panels/guard-images`. See `docs/vldb/role_guard_builds.py` for their derivation. The oracle on original triples in `docs/vldb/role_guard_prices.rs` priced the new controls before measurement.

`replay.request` copies the predicate and both ordered lists of identifier and weight pairs unchanged. All arms use positive paths, source-major order, Meeting, positions and retirement after final use. Limits are 4,194,304 records, 1,048,576 owner keys and 524,288 mask words. R uses Raw identifiers on the same physical quotient. I and G use Marks with immediate and guarded credit. SI and SG use Stream with the same policies. Only G and SG set `guard=selected`. Changing policy also changes selection and accounting work.

The release worker from `bench/vldb/unified/trial` used the `fiber` feature and ran `relation-trial G-<partition> reach <image> <request>` on macOS arm64. Each call had a new process, a 420 s timeout, `LC_ALL=C`, `RAYON_NUM_THREADS=1`, `TL_SUCCINCT_CUTS=span`, `TL_FIBER_GAP=bounded` and `TL_FIBER_WALK=both`. File caches could persist. After calibration the guard run used all six arm permutations. The ten stream orders balanced arm positions and adjacent predecessors. Panels alternated between ascending and descending order by block. See `ORDERS` in `replay.py`.

Both studies used a 10-core Apple M1 Max with 64 GiB. The OS reported 19,552.62 MiB of swap in use and pressure level 1 at each boundary. The filesystem event service used about one CPU. The workstation remained active. No other benchmark or build was scheduled on this host during either study. A [follow-up comparison](../role-memo-01/README.md) varies which endpoint facts a count can reuse.

## Running a fresh comparison

The registered [endpoint packets](packets.json.gz) contain only the ordered
weighted endpoints, predicate and outer side. The live runner checks every
request against the original hashes. Run from the repository root on Linux
or macOS with Rust 1.100.0. For a historical rebuild, build the binary in
a checkout at the recorded revision and point the runner at that binary.
Use a new output directory for each run.

```sh
export CARGO_TARGET_DIR="$(pwd)/target/clock-trial"
cargo +1.100.0 build --release --locked --features fiber --manifest-path bench/vldb/unified/trial/Cargo.toml
worker="$CARGO_TARGET_DIR/release/relation-trial"
cd bench/results/role-clock-01
python3 -IB live.py "$worker" /tmp/clock-guard --study guard
python3 -IB live.py "$worker" /tmp/clock-stream --study stream
```

By default each invocation uses 20 supplemental panels and nine controls.
It decompresses the stored fixture images and builds the nine generated graphs,
checking the source and image digests before the first call. The portable
schedules have 609 and 1,595 calls. Use `--calibration` to check only the first
87 or 145 without running a scored block.

For all 55 products add `--scope full --images DIRECTORY`, with the ten ordinary
images under their SHA-256 filenames. The [historical image registry](../role-prefix-panels/retirement.json)
records the required hashes per panel. The replay checks the [YAGO packets](../role-prefix-yago/registry/)
and the [other source packets](../../vldb/unified/radical/results/spans/registry/)
as well. The ten large images are external inputs. The full schedules assign
1,155 and 3,025 calls. The output retains the new worker hash, plan, requests,
stdout, stderr, per-slot dispositions and file inventory. Every new run has
its own resource observations. Keep it separate from these published timings.

## Results

Count time includes demand preparation, search and scalar payment in `reach.rs`. It excludes image opening, reader preparation, SPARQL parsing and factor generation. Each arm column gives the median sum of count times per block in milliseconds. Ratios divide matched sums within each block, then take the median. Values above one favor the denominator. Brackets give the full block range. The JSON output includes every individual panel, all block vectors, preparation, opening and process times, memory and work counters. Peaks use maxima. A ratio with any zero denominator is null.

| Experiment and layout | Products | R | I | G | SI | SG | R/G | R/SG |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |
| Guard ordinary role | 13 | 596.99 | 718.95 | 699.21 | — | — | 0.851 [0.842, 0.856] | — |
| Guard ordinary joint | 13 | 583.27 | 675.31 | 666.86 | — | — | 0.877 [0.855, 0.888] | — |
| Guard supplemental role | 10 | 51.74 | 49.08 | 46.79 | — | — | 1.096 [1.080, 1.129] | — |
| Guard supplemental joint | 10 | 52.47 | 49.02 | 46.84 | — | — | 1.121 [1.101, 1.168] | — |
| Stream ordinary role | 13 | 592.19 | 703.83 | 701.21 | 709.89 | 706.59 | 0.845 [0.808, 0.859] | 0.835 [0.798, 0.856] |
| Stream ordinary joint | 13 | 579.18 | 674.34 | 667.47 | 688.26 | 678.89 | 0.867 [0.861, 0.909] | 0.858 [0.843, 0.892] |
| Stream supplemental role | 10 | 51.33 | 48.98 | 46.63 | 49.15 | 46.69 | 1.096 [1.072, 1.136] | 1.090 [1.046, 1.120] |
| Stream supplemental joint | 10 | 52.54 | 50.12 | 47.37 | 49.66 | 47.19 | 1.113 [1.095, 1.143] | 1.112 [1.084, 1.137] |

On ordinary role products, R delivers 653,028 events across both directions and all projected arms deliver 637,228. Logical search reads rise from 626,000,976 bytes for R to 718,695,868 for G and 725,840,472 for SG. These counters do not measure physical I/O. On ordinary joint products, events fall from 653,028 to 641,082. No ordinary panel saves events by changing immediate to guarded credit. Guard I/G is 1.0195 on role and 1.0173 on joint. Stream I/G is 1.0105 and 1.0229, and SI/SG is 1.0119 and 1.0174.

In the five-arm run, ordinary role G/SG is 0.9906 for count alone, 8.3469 [7.8066, 8.6063] for preparation plus count, 5.2425 including opening and 4.9822 for process wall time. G charges 7,749,513,968 logical preparation bytes and SG charges zero. With preparation, R/SG is 0.8350. Joint G already reads zero preparation bytes and its G/SG is 0.9833.

## Controls

- Ordered aliases have widths 2, 16, 128, 1,024 and 8,192. The count is four. R, I and G take respectively `k+2`, `2k+1` and `k+2` paired rounds. Each round delivers two events. At width 8,192 the five-arm I/G is 2.0675 and SI/SG is 2.0593. At width two both ratios fall below one.
- Common hubs have widths 4, 16, 64 and 128. Each source reaches every target through one hub. The count is `k²`. Raw takes `2k−1` rounds and all projected variants take one. At width 128, R/SG is 74.0453 and SI/SG is 0.9406. The projected policies share this advantage.
Both controls use predicate zero, unit weights and sorted unique triples. For a hub of width `k`, use sources `1…k`, hub `k+1` and targets `k+2…2k+1`. For an alias of width `k`, define `z=k`, `t=2k−1`, `u=2k`, `s=4k−3`, `r=4k−2`. Use ordered sources `[s,r]` and targets `[t,u]`. Send `s` to every ID in `[z,u]`, and `r` to every ID in `[1,z]` plus `t,u`. Add `1→u`, `t→1`, `u→z` and `u→t`. For each `0 ≤ i < k−2`, send `u+1+i` to `2+i,z,z+1+i,t` and `3k−1+i` to `z+1+i,u`. These recipes yield the row digests in the plan when written as little-endian unsigned 64-bit triples.

## Post hoc sensitivity

- Citations accounts for 84.4% and 85.4% of ordinary raw time on role and joint in the stream run. Without citations, R/SG stays below one in all ten blocks. Including just the unsuffixed product per YAGO view cuts role G/SG for preparation plus count to 2.5553. Dropping both views yields 1.1012. These subsets change the workload. Reader reuse was unmeasured.
- Removing the collision fixture reverses the supplemental result. Guard R/G becomes 0.9298 and 0.9305 on role and joint. Stream R/SG becomes 0.9274 and 0.9281. Every remaining block favors raw.
- All primary estimates retain stream block five. Joint citations slots 1377 and 1378 have wall time exceeding child user plus system CPU by 1.268 and 4.182 seconds. The cause is unknown. Across all blocks joint I/G ranges from 0.9989 to 6.6345 and SI/SG from 0.9921 to 2.8867. Omitting the entire block gives medians 1.0227 and 1.0112.

The ranges describe repeated first calls on one host. Shared images limit graph diversity. These results apply to the supplied weighted products and the measured operator.
