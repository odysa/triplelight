# Full V5 edge stream

`fullfeed STORE ORDER [--smoke]` reads the retained 1,253,567,798-triple V5 stock snapshot of `derived-55-v1` through its immutable `DiskSnapshot`. Pass PSO, POS, SPO or OSP in uppercase. Each stdout record is exactly three unsigned little-endian 64-bit keys in the requested physical order. There is no header, separator or trailer. Numeric tuple order must increase strictly. The producer writes directly to a pipe in bounded batches without files for the raw data, temporary runs or sorting.

| Scope | Records emitted | Bytes emitted | Rows scanned |
|---|---:|---:|---:|
| Full, any order | 1,253,567,798 | 30,085,627,152 | 1,253,567,798 |
| `--smoke`, PSO or POS | 11,659,405 | 279,825,720 | 11,659,405 |
| `--smoke`, SPO or OSP | 11,659,405 | 279,825,720 | 1,253,567,798 |

Smoke selects every P106 and P279 row, 8,531,447 and 3,127,958 respectively. PSO and POS can read just those two prefixes. SPO and OSP must filter the entire input to preserve physical order. For calibration use PSO or POS.

## Linux commands

Start in this kit's directory with `SOURCE` pointing to the complete isolated page580 source tree, `STORE` to the V5 stock directory, and `RUN` to a fresh path outside the kit, source and store. Use Bash with a Rust 1.100.0 toolchain, the repository's cached dependencies and Python 3.9 or newer.

```bash
set -euo pipefail
umask 077
kit=$PWD
mkdir -m 700 "$RUN"
sha256sum -c SHA256SUMS
sh build.sh "$SOURCE" "$RUN/build" >"$RUN/build.log" 2>&1
sha256sum -c "$RUN/build/binary.sha256"
feed="$RUN/build/fullfeed"
```

The build copies the source and inserts a binary into the copy's storage crate. It uses at most two Cargo jobs and honors an optional absolute `CARGO_TARGET_DIR`. No query engine, evaluator or server is used by the worker.

The caller should verify the complete pinned snapshot once before the run or authenticate equivalent stable retained receipts. This preflight reads the whole storage input and affects cache state. Keep it out of timed measurements.

```bash
(cd "$STORE" && sha256sum -c "$kit/graph.sha256") >"$RUN/graph.check"
```

Calibration with a streaming digest consumer requires only small JSON files.

```bash
for order in PSO POS; do
    "$feed" "$STORE" "$order" --smoke 2>"$RUN/$order.feed.json" |
        python3 -IBS verify.py --sink >"$RUN/$order.sink.json"
    python3 -IBS verify.py "$RUN/$order.feed.json" --consumer "$RUN/$order.sink.json"
done
python3 -IBS verify.py "$RUN/PSO.feed.json" --peer "$RUN/POS.feed.json"
```

If the separate realproof606 oracle succeeded on this snapshot, also use `--proof PATH/TO/stats.json` on either PSO or POS report. It compares the exact SHA-256 of both selected predicate slices with the independently scanned slices.

For the full build remove `--smoke` and stream directly to a consumer. For example, with the sibling segment builder in `RECT` and a suitably provisioned separate target, use its agreed interface.

```bash
"$feed" "$STORE" PSO 2>"$RUN/full.feed.json" |
    "$RECT" segment build 1253567798 "$RUN/segments" >"$RUN/segments.jsonl" 2>"$RUN/segments.log"
python3 -IBS verify.py "$RUN/full.feed.json"
```

Capture stderr to a file or drain it concurrently. A per-predicate report can exceed the OS pipe buffer. Require successful exit codes from **both** processes and a verified receipt before relying on output. A late storage or flush failure may follow valid partial bytes. Preserve failed outputs and never treat a partial stream as a complete run. For exact read-back verification pipe the consumer's reconstructed order into `python3 -IBS verify.py --sink` and pass the resulting JSON via `--consumer` with the producer report from that same physical order.

## Validation and counters

At startup and completion the worker checks exactly six regular graph files, their lengths, V5 block headers, the manifest commitment, and stable device, inode, mtime and ctime metadata. It verifies the dictionary IDs of both calibration predicates, the full count, the selected prefix lengths when applicable, tuple order across batch boundaries, predicate identity, nonzero endpoints and both final calibration counts. Every PSO/POS predicate total is rechecked against its snapshot prefix count. Storage and write errors fail the command. No valid success report can result from an early close by the consumer.

Stderr receives one JSON object. A successful result has `ok=true`, version `v5-fullfeed-01`, scope `full` or `P106+P279`, the order and the manifest hash. The `rows`, `bytes`, `sha256` and `checksum_rows` fields cover exactly the bytes fed into stdout. `scanned_rows` and `batches` cover source reads. The named P106 and P279 entries contain decimal string IDs and observed counts.

For predicate-first orders `predicates` is keyed by decimal ID string. Each entry has row and byte counts, SHA-256 of that predicate's contiguous records including all three keys, the number of distinct second keys in `groups` and the largest second-key run in `max_degree`. The report also includes `predicate_count`, `predicate_checksum_rows` and `largest_predicate` by count, breaking ties by lowest ID. Other orders omit per-predicate work, with an empty map and null leader.

The `sum64` and `xor64` fields aggregate a per-row mixer after reordering each triple into canonical SPO. These are inexpensive diagnostics for mismatches across different orders. They cannot prove multiset equality. Use exact stream hashes for a given order. The 64 MiB storage cache target excludes directory memory, the 1 MiB stdout buffer and reporting allocations. The worker retains one 4,096-triple batch plus a 96 KiB encoding buffer and O(number of predicates) summaries. `elapsed_ns` covers startup, preflight, scan, hashing, pipe backpressure, final flush, prefix checks and completion checks. It is not an isolated index scan time.

## Test scope

```sh
rustc +1.100.0 --edition 2024 -D warnings -C codegen-units=1 --test main.rs -o ../feed-tests
../feed-tests --test-threads 1
python3 -IBS -Werror test_verify.py
```

Local tests use tiny Rust adapter mocks and a byte-recording substitute for the production SHA-256 implementation, checking exactly which bytes enter each digest. They cover all four orders, both modes, eight batch lengths, split groups, several groups per batch, malformed input, duplicate and inverted rows, wrong totals, dropped writes, failed flushes and late storage errors. Python tests exercise the independent standard-library SHA-256 sink and receipt comparisons. These checks leave the production Cargo build, real storage reads and measurements to the scheduled Linux run.
