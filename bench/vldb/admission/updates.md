# Embedded queries after updates

Build [the same Rust driver](../../../examples/overlay_bench.rs) in each checkout.
Copy just that file into an older checkout if necessary. Use the same toolchain,
flags and allocator for both builds. Run the Python 3.10+ harness on Unix.

~~~sh
cargo build --release --locked --example overlay_bench
python3 bench/vldb/admission/updates_test.py
RAYON_NUM_THREADS=4 python3 bench/vldb/admission/updates.py \
    /path/to/A/target/release/examples/overlay_bench \
    /path/to/B/target/release/examples/overlay_bench results.json --trace
~~~

For a smoke test add `--subjects 16384 --pages 0 1 --requests 3`. Set `--rounds`
to repeat the ABBA sequence per case. The baseline builds and verifies a single
four-order disk base. Every process opens a fresh disposable copy, waits for
statistics, holds a read snapshot and issues three full grouped queries to warm
both predicates. The cache budget defaults to 6144 MiB per process.

## Workload and checks

Each of 400,000 consecutive subject IRIs has one integer key and one integer
value. Check the actual ID interval after import. Spread the selected pages
across that interval and start each edit at offset 2048 in a 4096-ID page.
The zero-page case skips the update. For each of 1, 8, 32 and 64 pages,
replace either one value or 64 consecutive values per page. One clustered
page and 64 sparse pages therefore change the same number of subjects.
Each replacement deletes the old triple and inserts its successor in one
atomic SPARQL update for the batch. No run inherits another run's changes.

The [independent bag oracle](cases.py) reads the N-Triples to compute each
key's count and sum. Each changed subject adds one to its group's sum.
Compute decimal averages from the updated counts and sums. Each timed request
excludes a different key via HAVING, retaining the first changed subject's
key. Every typed result must match the oracle, including the warm-ups, the
pre-update snapshot queried after the timed series, then a final current read.
The harness also checks the number of deleted and inserted triples.

## Interpreting the JSON

Each case has paired AB and BA trials. The primary `queries_only` curve starts
on the first request after the update, with eight requests by default. Each
sample times `Database::query` through consumption of all owned rows. Result
serialization, oracle checks, output, destruction and durable updates are
outside that timer. The `including_update` curve adds each `update_ms` once.
Both use [the admission break-even rule](README.md). Positive cumulative
milliseconds favor B. Inspect both orders and the raw samples, especially
when a crossover occurs near the final request.

The optional `--trace` flag replays each case once per binary in additional
processes after timing it. Plan events follow the three warm-ups, timed
request sequence, held snapshot and latest snapshot in order. These replays
also check the answers. The filesystem cache can remain warm across trials.
