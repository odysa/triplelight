# Can a redirected file be built in parallel?

The [positional reader](https://github.com/odysa/triplelight/pull/770) produced
**24 verified images in 24 attempts** on an Apple M1 Max. The original produced
**16 in 24**. Its eight failures were all the attempts to read a redirected
regular file with two or four workers. The input was identical in every case.
A file opened again through `/dev/stdin` can share a seek position on this
platform. The fix reads at an explicit offset per shard.

The primary time comparison used **two workers and a named file**. The geometric
mean of the four paired elapsed-time ratios was **0.993425**. The first block
regressed by 3.54%. Dropping one other block can move the ratio above 1.
This panel establishes a correctness improvement. It provides little evidence
of a speed difference at the primary setting.

## Design

We used a deterministic [BSBM-inspired generator](../../vldb/workload.py) at
scale 1. Its 1,256,488,391 bytes encode 9,207,080 distinct triples. We requested
four index orders, an external build and a 1,024 MiB advisory memory budget.
The identical six-file snapshot totals 122,944,421 bytes, **13.353248 bytes per
distinct triple**. The denominator comes from the reference indexes. All 40
successful jobs passed structural verification and matched every
[reference file digest](reference.sha256). This checks image identity. It does
not independently adjudicate RDF parser semantics.

The [frozen protocol](protocol.md) fixed 48 positions in four blocks on one
macOS boot with 10 logical CPUs and 64 GiB RAM. Each block rotates worker counts
and orders all four combinations. At each worker count all positions and
within-group ordered transitions occur equally often. The collector hashes
the executable and reads and hashes the input before **every** build. File
residency was unmeasured. There was no page-cache purge.

| Arm | Reader | Transport |
|---|---|---|
| A | Original | Path |
| B | Positional | Path |
| C | Positional | Freshly opened regular file redirected to standard input |
| D | Original | Same redirection |

The sampler uses macOS `/usr/bin/time -l` for peak resident bytes. The wall
clock includes process launch, sampling overhead and exit. It excludes input
verification and post-build checks. Pooled throughput divides four times the
number of triples by the sum of four wall times. All entries use the original
issue order in [jobs.json](records/jobs.json).

## Resource measurements

| Workers | Arm | Verified | Median s | Million triples/s | Peak RSS B | Workspace B | Scratch proxy B | Allocated B |
|---:|:---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | A | 4/4 | 6.186761 | 1.489 | 289964032 | 340004509 | 340004509 | 348016640 |
| 1 | B | 4/4 | 6.181508 | 1.489 | 288096256 | 337925164 | 337925164 | 345935872 |
| 1 | C | 4/4 | 6.14936 | 1.494 | 291307520 | 340004509 | 340004509 | 348016640 |
| 1 | D | 4/4 | 6.159205 | 1.497 | 289996800 | 340004509 | 340004509 | 348016640 |
| 2 | A | 4/4 | 3.402083 | 2.701 | 428294144 | 339567162 | 339567162 | 340238336 |
| 2 | B | 4/4 | 3.34488 | 2.718 | 426967040 | 336439303 | 336439303 | 337108992 |
| 2 | C | 4/4 | 3.424921 | 2.662 | 424476672 | 339567162 | 339567162 | 340238336 |
| 2 | D | 0/4 | — | — | — | — | — | — |
| 4 | A | 4/4 | 2.17551 | 4.279 | 664010752 | 346214029 | 346214029 | 346234880 |
| 4 | B | 4/4 | 2.092284 | 4.405 | 663175168 | 345427657 | 345427657 | 345448448 |
| 4 | C | 4/4 | 2.115914 | 4.330 | 663584768 | 339660935 | 339660935 | 339681280 |
| 4 | D | 0/4 | — | — | — | — | — | — |

Workspace and allocated space are sampled maxima over regular files within
the build area, using logical length and allocated blocks respectively. The
scratch proxy excludes the six final basenames. Early staging files still
count. The monitor waits 25 ms after each walk, so brief peaks, unlinked
files and writes elsewhere can escape measurement. RSS and disk maxima may
come from different jobs. There were no timeout or free-space stops. All
eight rejected attempts have raw counters in the ledger.

## Paired results

Smaller ratios favor the numerator. The omission columns give the range of
geometric means after dropping each single block. [report.json](report.json)
contains every individual ratio, omission, losing block and excluded sequence.
A partial cell receives no time comparison.

| Workers | Pair | Geometric mean | Maximum | Omit min | Omit max | Slower blocks |
|---:|:---:|---:|---:|---:|---:|---:|
| 1 | B/A | 1.000569 | 1.026293 | 0.992138 | 1.006235 | 2 / 4 |
| 1 | C/B | 0.996211 | 1.005017 | 0.993292 | 1.000107 | 1 / 4 |
| 1 | C/D | 1.001621 | 1.006061 | 1.000145 | 1.005031 | 3 / 4 |
| 2 | B/A | 0.993425 | 1.035374 | 0.979823 | 1.000161 | 1 / 4 |
| 2 | C/B | 1.020957 | 1.082485 | 1.001235 | 1.042758 | 3 / 4 |
| 2 | C/D | — | — | — | — | withheld |
| 4 | B/A | 0.971925 | 1.011090 | 0.959211 | 0.986860 | 1 / 4 |
| 4 | C/B | 1.017022 | 1.064935 | 1.001535 | 1.023762 | 2 / 4 |
| 4 | C/D | — | — | — | — | withheld |

The four-worker path result improved on three blocks and its worst omission
was 0.986860. Positional input by redirection still cost more than the same
reader by path at two and four workers. Original redirected builds at those
counts returned exit 1 with parser errors. The failing zero-based sequence
numbers were 2, 10, 15, 19, 29, 33, 36 and 40. No failed attempt was retried.
This is a small synthetic panel on one machine. There is no HTTP, query,
cold-cache or other-platform inference here.

## Replay the observations

Use Python 3.12 or 3.14 from this directory. The offline checks require only
the standard library.

```sh
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror test_replay.py
python3.12 -IBS -Werror replay.py | cmp - report.json
```

[project.py](project.py) verifies the original private acquisition manifest and
emits a path-free projection. It retains the acquisition and plan digests, each
issued collector record, file sizes and hashes, resource counters, artifact
commitments and [sample series](records/samples.tsv.gz). Absolute paths, host
details identifying the boot, raw process logs and free-space readings are
omitted. [replay.py](replay.py) reconstructs the per-record commitments, the
file-list digests, the schedule and the sample peaks. Private log hashes are
commitments only. A third party can recheck the reported computations or run
a fresh acquisition. The public projection cannot authenticate the machine
or recover the private logs.

## Repeat the experiment

Both measured workers used the [#768 source](https://github.com/odysa/triplelight/commit/56359de8806eabff486e94ca136fecffc7925f8b).
The second included the complete patch merged as #770. The intervening #769
change left the engine sources unchanged. In the protocol, "staged on #769"
refers to applying that patch on top of the #769 checkout. The binary hashes
are in [registration.json](records/registration.json). Rust paths and compiler
configuration can change binary hashes, so a fresh run records its own.

Run from the root of a full clone on macOS with Cargo 1.100.0, Python 3.12,
room for two builds, and at least 9 GiB free during measurement. Use a new
empty location. The generated source and the independent reference list
are pinned in [acquire.py](acquire.py).

```sh
set -eu
P="$PWD/bench/results/positional-file-input-01"
R=$(mktemp -d)
base=56359de8806eabff486e94ca136fecffc7925f8b
before=4e0cee042f0c7b4b7023bf61476d0d822c21458e
after=191c5e1b8d4da83499071dd0ab64b0ea3ac722a0
git worktree add --detach "$R/original" "$base"
git worktree add --detach "$R/positional" "$base"
git diff --binary --full-index "$before" "$after" > "$R/reader.patch"
echo '8ef611cc45c39487ad9ff8728a05b5107f8492c1d9f6290dfa2b0fecb521eb39  reader.patch' |
  (cd "$R" && shasum -a 256 -c -)
git -C "$R/positional" apply --index "$R/reader.patch"
for tree in original positional
do
  (cd "$R/$tree" && CARGO_INCREMENTAL=0 CARGO_TARGET_DIR="$R/$tree/target" \
    cargo +1.100.0 build --locked --release --bin triplelight)
done
(cd "$R/original/bench/vldb" && python3.12 -BS -c \
  'import sys,workload; workload.gen_bsbm(sys.argv[1], scale=1)' "$R/input.nt")
python3.12 -IBS -Werror "$P/test.py"
python3.12 -IBS -Werror "$P/acquire.py" plan "$R/run" \
  --old "$R/original/target/release/triplelight" \
  --new "$R/positional/target/release/triplelight" \
  --input "$R/input.nt" --gold "$P/reference.sha256"
pin=$(shasum -a 256 "$R/run/protocol.json" | cut -d' ' -f1)
rc=0
python3.12 -IBS -Werror "$P/acquire.py" run "$R/run" --pin "$pin" || rc=$?
echo "collector exit $rc"
seal=$(shasum -a 256 "$R/run/SHA256SUMS" | cut -d' ' -f1)
python3.12 -IBS -Werror "$P/project.py" "$R/run" "$seal" "$R/observed"
python3.12 -IBS -Werror "$P/replay.py" "$R/observed"
```

A sealed acquisition returns 1 if any position fails. Preserve the ledger.
A missing seal or a projection rejection requires inspecting the original
files. A fresh run may produce different outcomes as the shared-cursor
failure depends on scheduling. This panel is separate from the earlier
72-case [diagnosis](https://github.com/odysa/triplelight/pull/770).
