# Protocol and reproduction

## Verify the historical evidence

Use standard-library CPython 3.12 or 3.14 from this directory. The replay opens no engine, network connection or dataset. The optional tests use generated or deliberately damaged records. The session test creates and removes a temporary directory under `acquire`. Run it serially in a writable copy. Suppress Python bytecode because each inventory is exact.

```sh
set -eu
umask 077
D=$(mktemp -d)
python3.12 -IBS -Werror verify.py --tests
python3.12 -IBS -Werror prepare.py extract-driver "$D/restored"
python3.12 -IBS -Werror acquire/tests.py
python3.12 -IBS -Werror acquire/test_session.py
python3.12 -IBS -Werror acquire/geometry.py
python3.12 -IBS -Werror verify.py --render "$D/derived"
for f in calls.tsv pairs.tsv processes.tsv workers.tsv contrasts.tsv context.tsv RESULTS.md modes.svg
do
  cmp "$f" "$D/derived/$f"
done
```

The default replay verifies [SHA256SUMS](SHA256SUMS). The separate `--render` mode skips the outer inventory and writes derived files to a new directory. The inner driver, source and report checks still apply. The published [report](evidence/report.json) and [pair ledger](pairs.tsv) have the exact original bytes. Both original Python versions returned the same report SHA-256, `5a3c3e2317ba5a4b929a8726dbf881aa870090b2e1ac47da5bf40cde6af7c7f3`. Replay reports whether the recomputed report matches byte for byte. Across system math libraries it tolerates a relative floating-point difference up to 2 × 10⁻¹⁴ in recalculated summaries. The individual clocks, answer digests, ledger hashes and stored report bytes remain exact.

### Registration and sanitization

* [Commitments](evidence/commitments.json) preserve the original plan, begin, close, acquisition, source, machine-build inventory, index, report, call and pair digests. The plan was `517ce2d2c4c1069c531d275c93fc23c2f21fe4d01cda3f9d3f0234fd27063a89`. The close was `fee068055c09e3d62875a4455d4b4e54ae1b314ec7d10abc8b0fb39f673f8366`. [The original index](evidence/index.jsonl) commits to each worker receipt. The [public design](evidence/design.json) binds the schedule, settings, source digests, executable digests, expected answers and predicted block counts.
* Export verified the original plan and close hashes, matching boot commitments, receipt and log digests, command lines, answers and trace intervals. It replaced absolute working paths and binary locations with role labels. HTTP port labels are 49152 plus the worker slot. Only HTTP banners and associated offsets and log digests changed in stderr. Device identifiers, inode numbers, timestamps of files, executable stamps, interpreter hash and boot identifier are omitted or zeroed. All process and call timestamps share an offset from acquisition start. Durations are unchanged.
* [Sessions](evidence/sessions.jsonl) preserve each normalized receipt and log, including the original stderr digest. The six ordered replies per process are stored by SHA-256 with three distinct [wire bodies](evidence/bodies). Replay restores the bodies, validates the normalized commands, startup proof, per-request clocks, stderr boundaries and process exit, then applies the original [evidence parser](acquire/evidence.py) and [statistics](acquire/audit.py). Public data cannot recover the original local paths, reproduce private worker hashes or independently attest machine state. The reconstituted report retains those hashes from the original index.
* The [registered driver inventory](source/registered.sha256) hashes to `90cc57d0692d0c8e0e52656c99da7a0cd9189d382173e4cdce13876c686721cf`. The first sanitized copy omitted the historical README and replaced machine-specific metadata in `base.json`. The original trial used the candidate's worker for both stock and candidate dispatch.
* The [checkout inventory](acquire/SHA256SUMS) hashes to `031ebc9f8f45da0da4047de23fa09b2a66c448b76d9e1f7b3add2181d0a45198`. The checkout stores eight scripts with one terminal LF. The originals had two. [Replay](verify.py) first checks the checkout inventory, then appends one LF in memory to exactly `audit.py`, `evidence.py`, `geometry.py`, `pins.py`, `protocol.py`, `run.py`, `test_session.py` and `tests.py` under `acquire/`. It checks each restored program against its registered digest, along with all unchanged queries, predictions, transport files and the license. The recovered manifest must match `2e758b8d30d5a4594bfc1f77ae7a1fc13e547a6abae73166d4416ddccd29b20d`, the sanitized kit committed in the design and evidence. The separate `extract-driver` command writes that exact sanitized tree into a new directory. The checkout remains unchanged.
* An [earlier enrollment](source/early.sha256) expected `bgp/scan.rs` on both branches. The candidate moved this to `bgp/scan/mod.rs`. Registration failed before any assignments. Only the instructions and [enrollment source](source/early-pins.py.gz) changed for the successful registration. The revised code separately records stock and candidate source paths, including the merged scan observer and worker selector.
* [Preparatory checks](source/checks.json) include unsuccessful structural checks on earlier iterations, two relative-import failures in an earlier Python test invocation and an unresolved `MergeSip` import in one lint attempt. The final focused checks recorded zero exits for structural analysis, lint, worker checks, planning, runtime, CLI and binary tests. The last Python tests ran 99 cases on each version with one skip each. These are recorded local checks. They give no independent CI certification.

### Answers and operator eligibility

The [generator](source/graph.json) produces 880,000 products, each with type ⌊p/1000⌋ modulo 80 and producer (7p+1) modulo 11,000. Country is indexed by producer modulo ten. The three requests count products and distinct producers grouped and ordered by country. They use no comments or quoted strings sensitive to line folding. The [protocol](acquire/protocol.py) verifies original and flattened query hashes.

Each type selects eleven runs of 1,000 products spaced 80,000 apart. Modulo 11,000 those starts visit all eleven multiples of 1,000, and multiplication by seven permutes the producer residues. Thus types4 returns 4,400 products and 1,100 makers per country, types3 returns 3,300 and 1,100. Both yield ten rows. For feature7, satisfying at least one feature formula selects product residues 7 and 12 modulo 40. Coincident formulas give one RDF edge. Each residue selects 22,000 products. The producer step is 280, giving 11,000 / gcd(280, 11,000) = 275 different makers for each of US and CA. The independent enumeration checks the closed forms. The reply parser preserves projected names, exact URI and literal type, lexical spelling, multiplicity and row order. No Jena run was used for these derived queries.

The existing sorted merge requires at least 4,096 driving rows and a predicate range no larger than twenty times the input, in addition to the pattern and order checks. A 44,000-row driver exactly meets the ratio bound for 880,000 producers. A 33,000-row driver misses. The qualifying join has one PSO merge call, split into five batches of 8,192 inputs and one of 3,040. The filter examines the resident PSO directory before delivering any candidate batches. It can decline to the positioned scan. A 512-byte mask covers at most 4,096 blocks. Admission requires a span of at least four blocks and at most half selected.

[geometry.py](acquire/geometry.py) independently ranks decimal product identifiers in storage order. A digit precedes the closing angle in N-Triples, so an extension of a decimal suffix can precede the shorter suffix. The producer range begins at zero-based row 53,801,080. On this graph one producer triple belongs to each product. The modeled mask keeps the owning 256-row block and, at equality with its upper key, the next block. Each traced evaluation must match the [previously recorded batch predictions](acquire/placement.json). Its historical simulation fields D, E and F have no role here. For types4, admitted spans sum to 3,443 logical visits and retain 1,091. For feature7, modeled spans select every candidate, so admission fails for all six batches. Declined work contributes zero **accepted** visit counters. Repeated logical visits can touch the same block. There is no physical I/O or cache-miss counter.

The first [screening records](evidence/prior.json) are separate extracts with their original report digests. Four pilot and thirty expanded calls had no PSO merge. Six expanded Q4 calls failed the earlier answer check. Those calls receive no credit here and the earlier private reports are outside the replay.

## Timing design

The acquisition ran on a single Apple M1 Max, 10 CPUs and 64 GiB, macOS 27.0 arm64. The controller was Python 3.12.12. Both builds and the run had matching boot commitments. The controller reserved the session for this serial study. Background activity continued. Load averages before and after were 5.50/5.14/6.73 and 5.50/5.28/6.41. No CPU pinning, page eviction, network clients or concurrent request stream were used.

Every process used one requested Rayon thread, a 256 MiB cache target, a 1,024 MiB query memory setting, statistics disabled, a 10 s engine timeout and 3 s extra client allowance. Maximum accepted results were 128 rows and 65,536 bytes. Readiness had a 30 s deadline. Embedded startup verified the snapshot count. HTTP additionally verified a typed COUNT response for each of 56 starts. Normal HTTP exit was SIGTERM. Admission to new workers stopped after 28 minutes and full acquisition had a 30-minute ceiling. Actual acquisition including preflight and final diagnostics took 227.003 seconds from the begin record to close. One incomplete or invalid session would remove all timing credit.

The [schedule](acquire/protocol.py) dispatches twelve preliminary and twelve final workers around 144 timed workers. Each worker executes three queries, then repeats the order. Each timed block contains all three APIs and four arms. Within the six adjacent block pairs the API order and query order are fixed and the arm order reverses. Across the twelve blocks each API/arm occupies each absolute position once. Within an API each directed neighboring arm pair occurs three times. Each query permutation appears twice per API and arm.

Only O and F diagnostics set `TRIPLELIGHT_TRACE_MERGE_SIP=1`. All 72 explicit workload markers plus four HTTP count markers must parse and agree on effective policy, completion and geometry. O reports off for both merge cases. F reports accepted on types4 and declined on feature7. Both report absent on types3 and count. Omitted controls and timed requests require no markers. The driver checks the actual launch against the full enrolled environment, including the absence of inherited policy overrides.

* The ID clock covers query evaluation and consuming ID rows. The owned clock includes materializing owned RDF terms and consuming the rows. Both stop before validation export. HTTP covers a fresh loopback POST through complete response consumption. The caller wall clock encloses the respective protocol exchange. Worker lifetime includes startup, both passes, verification transport and teardown. These intervals overlap.
* [Calls](calls.tsv) use zero-based slot, block, turn and position. A dash indicates an absent field. Only timed calls receive credit. [Processes](processes.tsv) and [workers](workers.tsv) retain elapsed and API rates, peak RSS, user CPU and kernel CPU. RSS is each macOS child high-water mark in bytes. CPU is in microseconds. The wall and resource totals are descriptive. Neither startup nor these per-process totals isolate individual queries.
* The primary comparison is types4 F/O per API and pass. [Contrasts](contrasts.tsv) include the other cases, all six arm comparisons, nearest-rank tails, worst losses and omission ranges. Each mirrored estimate takes the square root of two ratios' product. The geometric mean of six mirrored estimates equals the geometric mean of the twelve individual ratios. Removing each whole pair in turn diagnoses sensitivity to placement. These are descriptive ranges with six pairs. They provide no confidence or independence guarantee.
* The [context table](context.tsv) adds exploratory order and no-merge comparisons after inspecting the results. A F/O ratio relative to types3 divides by that same mode, block and pass's types3 F/O. The sequence split uses first-pass query positions within the registered process. Time, neighboring queries and position can change together. No derived adjustment replaces a recorded measurement.

## Reconstitute the source

Use a local repository containing the #795 squash `e2bd37c96d01721388d3878f0d349fba43295bdf`. The measured delta predates #797. Set `REPO` to the repository's absolute path. Use the separate scratch directory from the replay commands above. The in-memory patch check verifies every [old file](source/before.sha256) and all [47 resulting files](source/after.sha256) without invoking Git or changing the tree.

```sh
BASE=e2bd37c96d01721388d3878f0d349fba43295bdf
for arm in stock431 sipcli426
do
  mkdir "$D/$arm"
  git clone --quiet --no-checkout --no-hardlinks "$REPO" "$D/$arm-src"
  git -C "$D/$arm-src" checkout --quiet --detach "$BASE"
  test "$(git -C "$D/$arm-src" rev-parse HEAD^{tree})" = 6ba4520e290aed681c2b696625ed3139e69e8577
done
python3.12 -IBS -Werror prepare.py check-source "$D/stock431-src" --patch "$D/sipcli426/intake08.diff"
git -C "$D/sipcli426-src" apply --index "$D/sipcli426/intake08.diff"
test "$(git -C "$D/sipcli426-src" write-tree)" = c18545bd32a30713290de4ab548d7df7ead49fb6
```

[Candidate patch](source/candidate.patch.gz) SHA-256 after decompression is `8f9496f726636ec5cb0f65f6fa16eb39e69068c1b7000c51c66a3df67191d901`. The source graph, dependency locks and candidate worker hashes are recorded in the design and [source inventory](acquire/source.sha256). Rebuilding in a different environment need not reproduce executable hashes.

## New acquisition

The following instructions are for an independent 64-bit macOS run. Use cached locked dependencies and Rust 1.100.0. The two builds, generated data and external sort require substantial disk beyond the packet. The historical acquisition reused a previously verified immutable four-order snapshot. Its registration compared file stamps and manifest, a 24-byte PSO header and eight 24-byte directory samples. It did not hash the entire store again.

```sh
export RUSTUP_TOOLCHAIN=1.100.0 CARGO_BUILD_JOBS=2 CARGO_INCREMENTAL=0 CARGO_NET_OFFLINE=true
for arm in stock431 sipcli426
do
  (
    build="$D/$arm"
    cd "$D/$arm-src"
    git write-tree > "$build/tree"
    export CARGO_TARGET_DIR="$build/target"
    { uname -mrs
      rustc -Vv
      cargo -V
      shasum -a 256 Cargo.lock bench/vldb/wdbench/Cargo.lock
    } > "$build/machine"
    rc=0
    cargo build --locked --release --features server --bin triplelight > "$build/server.log" 2>&1 || rc=$?
    echo "$rc" > "$build/server.rc"
    test "$rc" = 0
    cargo build --locked --release --manifest-path bench/vldb/wdbench/Cargo.toml \
      --features owned --bin wdbench-ids --bin wdbench-owned > "$build/workers.log" 2>&1 || rc=$?
    echo "$rc" > "$build/workers.rc"
    test "$rc" = 0
    cd "$build"
    set -- machine tree server.log server.rc workers.log workers.rc \
      target/release/triplelight target/release/wdbench-ids target/release/wdbench-owned
    if test "$arm" = sipcli426
    then set -- "$@" intake08.diff
    fi
    shasum -a 256 "$@" > SHA256SUMS
  )
done
```

The graph uses the registered generator and 13,974,446,481 bytes of N-Triples. [Graph references](source/graph.json) include six file hashes from a separate fixture with identical manifest and lengths. The following procedure is a candidate route to that physical image. A fresh build and its byte identity have not been validated by this offline replay. The binding step rejects different bytes. Keep any mismatches and treat a different image as a new study.

```sh
mkdir "$D/sip203"
python3.12 -IBS -Werror - "$D" <<'PY'
from pathlib import Path
import sys
root = Path(sys.argv[1])
sys.path.insert(0, str(Path("acquire").resolve()))
import protocol as p
ref = p.decode(Path("source/graph.json").read_bytes())
directory = root / "stock431-src/bench/vldb"
p.check(p.file_hash(directory / "workload.py") == ref["generator"], "generator")
sys.path.insert(0, str(directory))
import workload
file = root / "bi11.nt"
workload.gen_bsbm(str(file), scale=ref["scale"])
p.check(file.stat().st_size == ref["nt_bytes"] and p.file_hash(file) == ref["nt_sha256"], "source")
PY
EXE="$D/stock431/target/release/triplelight"
RAYON_NUM_THREADS=2 "$EXE" build-disk /dev/stdin "$D/sip203/base" \
  --orders=4 --build-external --build-memory-mb=1024 --parallel-load=2 < "$D/bi11.nt"
"$EXE" verify "$D/sip203/base"
python3.12 -IBS -Werror prepare.py bind "$D"
```

Binding restores the same sanitized kit as `extract-driver`, then stamps the separately verified base and recomputes the manifest in that new copy. The original source and results remain unchanged. Keep the new pins separately and reserve one uninterrupted session. The following command records the plan before any worker starts.

```sh
hash_file() { shasum -a 256 "$1" | awk '{print $1}'; }
K="$D/acquire"
R="$D/session"
python3.12 -IBS -Werror "$K/run.py" freeze "$R" --scratch "$D" \
  --kit "$(hash_file "$K/SHA256SUMS")" \
  --stock "$(hash_file "$D/stock431/SHA256SUMS")" \
  --candidate "$(hash_file "$D/sipcli426/SHA256SUMS")" > "$D/pin"
pin=$(cat "$D/pin")
rc=0
python3.12 -IBS -Werror "$K/run.py" acquire "$R" --pin "$pin" --exclusive || rc=$?
echo "$rc" > "$D/acquire.rc"
if test -f "$R/close.json"
then
  hash_file "$R/close.json" > "$D/close"
  python3.12 -IBS -Werror "$K/audit.py" "$R" --pin "$pin" --close "$(cat "$D/close")" --out "$D/report"
else
  python3.12 -IBS -Werror "$K/audit.py" "$R" --pin "$pin" --out "$D/unsealed"
fi
test "$rc" = 0
```

Any exception, interrupted stage, unmatched digest, incomplete worker or failed check disqualifies the new run. Preserve the acquisition directory, logs, controls and failures. Never replace individual observations.
