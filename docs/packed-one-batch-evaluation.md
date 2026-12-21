# What a single bounded mask batch saves

The [fixed allocation study](packed-one-batch-protocol.md) used 128 fresh
debug processes and four direct calls per process. Every assigned
process completed. The replay independently reconstructed each V5 POS
frame, predicted all admissions and recomputed each frame read from the
source IDs. The worker checked exact counts and, in callback modes, the
ordered IDs. No output escaped a refusal.

At a 64 MiB cache, both readers accepted the same 28 shapes. The
single-batch reader reduced the credit and the observed live high water
on 24. Four larger sources reverted to rolling and tied. **Caller
materialization was unchanged.** The largest streaming high water
remained 123,450 B on the unchanged 1,025-row three-way control.

## Matched calls

The table reports sums across 28 paired admissions on a shared Darwin
arm64 host. Each figure is in bytes. Peak is the maximum increase in
simultaneously outstanding allocator layout sizes during one call,
summed across the independent calls. Callback peak samples the same
balance only at callbacks. Gross requested bytes include all successful
allocation and reallocation requests, counting the full new size.
Prepaid credit follows the runtime's conservative reservation rule.
The totals do not represent simultaneous memory across processes.

| Mode | Measure | Roles | Single | Pairs smaller / tied / larger |
|---|---|---:|---:|---:|
| Stream | Prepaid | 4,130,341 | 3,173,197 | 24 / 4 / 0 |
| Stream | Gross requested | 3,334,707 | 2,761,457 | 24 / 4 / 0 |
| Stream | Peak | 2,682,429 | 2,214,781 | 24 / 4 / 0 |
| Stream | Callback peak | 1,519,580 | 1,179,972 | 18 / 10 / 0 |
| Stream | Direct POS payload | 900,993 | 898,293 | 4 / 24 / 0 |
| Count | Peak | 2,682,429 | 2,214,781 | 24 / 4 / 0 |
| Collect | Gross requested | 3,532,179 | 2,958,929 | 24 / 4 / 0 |
| Collect | Peak | 2,754,070 | 2,286,422 | 24 / 4 / 0 |
| Collect | Output capacity | 99,072 | 99,072 | 0 / 28 / 0 |

Streaming prepaid credit fell 23.17%, gross requested bytes fell
17.19%, and summed high water fell 17.43%. The six affected empty
intersections produced no callback. A streaming consumer received
7,595 IDs with no worker output vector. Count also needed no vector.
Collect delivered the same IDs and grew an independent vector with
identical capacity on both readers. Every measured count, stream and
collect call returned to its pre-call allocation balance after dropping
the output.

With 1,024 source rows the candidate vector has the same capacity in
both readers. Peak still dropped 8,711 B in each of the four streaming
cases. An early target flush previously overlapped the source buffer.
On this input a delayed batch also avoided one repeated target frame
in each case, worth 1,051, 283, 1,051 and 315 bytes in the registered
order. Those four changes explain the entire 2,700 B of direct payload
savings. At 769 source rows, reaching the rolling flush threshold on
the final frame still nests the readers but need not repeat a frame.
The `all` case reduced peak by 16,209 B without changing direct bytes.

The initial warm-up count is preserved separately. The four 1,025-row
controls had one **more** gross requested byte each in single mode.
Nineteen declined 11 MiB pairs also had this one-byte increase. These
differences occur only during first use, consistent with reading a
six-character policy name in place of a five-character one. The probe
cannot attribute individual allocations. We retain the observed
differences and the 64 B initialization balance seen on accepted
calls.

## A smaller budget changes the executed work

At 11 MiB the POS pool had 97,528 B available. No rolling case fit.
The single-batch option newly accepted nine cases and declined
twenty-three. No admission was lost at either cache budget.

* All four 32-row cases fit. The three targeting the longest prefix
  paid 91,227 B each, including one empty intersection.
* The five larger `first` cases through 1,024 source rows also fit.
  Their charges ranged from 50,542 to 93,494 B.
* A 31-row source remained below the existing floor. The 1,025-row
  cases retained the original rolling budget requirement.

The nine new streaming admissions emitted 1,405 IDs. Their summed
prepayment increased from zero to 678,853 B, direct payload from zero
to 121,169 B and observed peaks from 2,512 to 461,893 B. These are
additional operations following a prior refusal. The probe stops on
refusal and never executes the scalar alternative. They supply no
end-to-end performance comparison.

## Scope

The graph contains 119,500 triples. All direct reads use ordinary POS
V5 frames and no edge cache. The strict 64-ID spacing realizes the
largest possible number of occupied words for this cardinality. The
same graph supplies the thresholds and the measured arms. The
[protocol](packed-one-batch-protocol.md) explains the memory proof,
cancellation point and limits of the standalone allocator. Rust tests
cover blocked consumers, concurrent refusal, nested readers, one-byte
shortage, grouped reads, coverage, shared frames, cancellation and a
corrupt last source frame.

The process meter here observes requested Rust heap bytes in an isolated
debug binary. It does not measure RSS, OS bytes or allocator-internal
peaks. A separate typed SPARQL study measures
[boundary reuse](packed-payload-replay.md) without this mode. This
experiment supplies no query-latency, throughput or default-policy claim.

## Reproduction

Run the offline replay and tests from the repository root.

```sh
p=bench/vldb/packed_study
z=bench/results/vldb-packed-batch/observations.json.gz
python3 -B "$p/batch_verify.py" "$z" > batch-report.json
shasum -a 256 "$z" batch-report.json
python3 -B -m unittest discover -s "$p" -p 'test_batch*.py'
```

The [receipt](../bench/results/vldb-packed-batch/observations.json.gz)
has SHA-256 `5ff33304b44c88f0a16c7d9399196716bc323f593e176eadc048b55426b943dc`.
The report has SHA-256
`833007a03560442d24b72bc5a95f33f2608396a4f984a2c2a86d68365b381d23`.
The worker's source revision was
`f2e3c5ce6d86bb5426f2d259536213dbeadf9800`. Its executable digest and
all observed values are pinned by `test_batch_receipts.py`.

To repeat the collection, use a fresh disposable checkout for the
diagnostic. Copy the meter only there, where it is compiled as an
explicit example. The default build includes no replacement allocator.
The original source is on `codex/vldb-packed-envelope-pin`. The
fixture is on `codex/vldb-lease-preflight`. Fetch both branches
before running these commands in a single-branch clone.

```sh
set -eu
src=$PWD
tmp=$(mktemp -d)
source_dir=$tmp/fixture
loader=$tmp/loader
pin=f2e3c5ce6d86bb5426f2d259536213dbeadf9800
git worktree add --detach "$tmp/load-src" 6970eab1b94a4c56be38da709698a2d6f0930c3f
git worktree add --detach "$source_dir" cf750de224ce0d6e8a247a8ba2ee5eea54ba96da
git worktree add --detach "$tmp/work" "$pin"
mkdir "$tmp/worker" "$loader"
export CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0 RAYON_NUM_THREADS=1
export CARGO_PROFILE_DEV_DEBUG=0 CARGO_PROFILE_TEST_DEBUG=0
export CARGO_TARGET_DIR=$tmp/target
(
    cd "$tmp/load-src"
    cargo +1.100.0 build --locked --release --features server --bin triplelight
    cp "$CARGO_TARGET_DIR/release/triplelight" "$loader/"
    git rev-parse HEAD > "$loader/revision"
    cd "$loader"
    shasum -a 256 revision triplelight > checksums
)
(
    cd "$tmp/work"
    example=crates/triplelight-storage/examples/batch_probe.rs
    mkdir -p "$(dirname "$example")"
    test ! -e "$example"
    cp bench/vldb/packed_study/batch_probe.rs "$example"
    cargo +1.100.0 build --locked -p triplelight-storage --example batch_probe
    cp "$CARGO_TARGET_DIR/debug/examples/batch_probe" "$tmp/worker/"
    cd "$tmp/worker"
    echo "$pin" > revision
    shasum -a 256 revision batch_probe > checksums
)
p=$src/bench/vldb/packed_study
python3 -B "$p/batch_collect.py" "$source_dir" "$loader" "$tmp/worker" \
    "$tmp/private" "$tmp/new.json.gz" --revision "$pin"
python3 -B "$p/batch_verify.py" "$tmp/new.json.gz" > "$tmp/report.json"
```

The schedule is fixed. Compiler, target, policy parsing and libraries
can affect executable hashes and observed allocator activity. Compare
new results independently and keep the original receipt.
