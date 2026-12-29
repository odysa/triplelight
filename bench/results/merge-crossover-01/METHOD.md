# Method and reproduction

## Verify the released run

From this directory, use standard-library CPython 3.12 or 3.14. Historical replay opens no store, engine, connection or source checkout. The tests synthesize and damage receipts in memory. Suppress bytecode generation because the inventory is exact.

```sh
set -eu
umask 077
D=$(mktemp -d)
python3.12 -IBS -Werror verify.py --tests
python3.14 -IBS -Werror verify.py --tests
python3.12 -IBS -Werror acquire/tests.py
python3.14 -IBS -Werror acquire/tests.py
python3.12 -IBS -Werror verify.py --render "$D/derived"
for f in calls.tsv workers.tsv pairs.tsv contrasts.tsv controls.tsv profiles.tsv processes.tsv counters.tsv RESULTS.md transfer.svg
do
    cmp "$f" "$D/derived/$f"
done
```

Default verification checks [SHA256SUMS](SHA256SUMS). The separate render mode writes derived files to a fresh directory and skips the outer inventory. In both modes the inner driver, identities, responses and report checks run. The replay can tolerate a relative difference of 2 × 10⁻¹⁴ in derived report floats across math libraries. Original report bytes, integer clocks, call and pair digests, and the capacity table remain exact. Both Python versions reconstructed all three original reports byte for byte on the release host.

| Cache target | Study | Original report SHA-256 |
|---|---|---|
| 256 MiB | [Primary](evidence/report256.json.gz) | `c35bf7edfeffc455abe069285f7830abe15ec3aec8fb4499551e796b5206da5e` |
| 128 MiB | [Diagnostic only](evidence/report128.json.gz) | `644bfe61fc31a53730b45dd16b3e95e5898e6d52bed7ef1574a52b69b4c5d015` |
| 384 MiB | [Diagnostic only](evidence/report384.json.gz) | `ee09cf06009d967cb9b51c65720a9ec87bb7ceac29f104e3f6934571366c08d9` |

The [capacity summary](evidence/summary.json) has SHA-256 `8357ff71ac478e26e8ef4dfcf5f22a5db325db614342e6388418f5ecd3fc1300`. The [counter ledger](counters.tsv) has SHA-256 `1495a4aed3474271513788733509f988610855e7a3eebb5872fdf805279913ae`. Both retain their acquisition bytes.

### What the archive preserves

* [Registration](evidence/registration.json) records plan, begin, close, index, schedule, report and original ledger digests. The exported sessions contain the exact original index entries, normalized worker receipts and unmodified stderr. There is one archive for each [256](evidence/sessions256.jsonl.gz), [128](evidence/sessions128.jsonl.gz) and [384](evidence/sessions384.jsonl.gz) MiB study. Each call points to one of three exact [wire answers](evidence/bodies) by digest.
* Before export, the original audit rechecked each plan and close, worker and log hashes, boot commitments, launch environment, request digests, answer semantics, phase boundaries and clocks. The capacity join verified the same build, host, boot, input and other settings. Public copies replace private locations with role labels, omit the boot and interpreter identifiers, drop executable stamps and retain only file sizes from local store stamps. One common time translation places the primary begin tick at zero. The other two sessions retain their relative positions.
* [Verification](verify.py) regenerates every assignment, restores each wire reply, invokes the [receipt parser](acquire/evidence.py) and [statistics](acquire/audit.py), checks the original index digests, reconstructs every report field and repeats the [capacity join](acquire/capacity.py). It also tests fourteen damaged copies on request. The public receipts cannot reproduce the original private receipt hashes, plan paths or boot attestation. The original index is a commitment to that private evidence. Public replay establishes consistency of the released data.
* The [registered acquisition inventory](source/registered.sha256) hashes to `0a5720d8c44753f91b5b6a1c92e095958b735f847ba973d0792000a16a3bdb7f`. The public [acquisition package](acquire) omits the private README, replaces local metadata, compresses the native patch and lets the native-patch test read gzip. It trims a final empty line from seven scripts. Verification reverses these packaging changes in memory and checks every retained program, query, patch, dependency lock and driver against the registered bytes.

## Scope and design

The [previous experiment](../merge-request-01/README.md) fixed policy for the full process. Its order dependence motivated this follow-up. We selected a query pair on that evidence. These results are separate from the previous measurements and the [earlier probes](../merge-request-01/evidence/prior.json), including six Q4 answer failures.

The graph uses scale-11 synthetic BI data. The [generator oracle](acquire/protocol.py) independently enumerates the matching products and checks closed forms. Product p has type floor(p / 1,000) modulo 80 and producer (7p + 1) modulo 11,000. Features form an RDF set. Feature 7 selects residues 7 and 12 modulo 40. The three SELECTs group by country, count products and distinct makers, and order the result by country. The checker validates every projected variable, IRI, integer datatype, lexical value, multiplicity and ordering. There is no Jena reference for these derived shapes.

| Query | Driving rows | Expected answer per country | Diagnostic route when F is requested |
|---|---:|---|---|
| [types4](acquire/queries/types4.rq) | 44,000 | 4,400 products and 1,100 makers in ten countries | One PSO merge, six accepted batches |
| [feature7](acquire/queries/feature7.rq) | 44,000 | 22,000 products and 275 makers in CA and US | One PSO merge, six declines |
| [types3](acquire/queries/types3.rq) | 33,000 | 3,300 products and 1,100 makers in ten countries | No merge |

Sorted driving keys select predicate–subject–object (PSO) blocks by their upper fences. [Independent geometry](acquire/geometry.py) ranks product identifiers lexically, partitions keys into batches of up to 8,192 and selects the owning 256-row block plus the successor on equality. The producer run has 880,000 rows. At most twenty producer rows per input are eligible, ruling out types3. The coverage gate admits a span of 4 to 4,096 blocks when at most half are selected. The admitted types4 work covers 3,443 logical visits, 1,091 selected and 176 fence hits. Repeated visits count. Counter deltas need not equal these logical counts.

### Four process histories

| Panel | Sequence in one fresh worker |
|---|---|
| active | types4(A) → feature7(B) → feature7(B) |
| bypass | types3(A) → feature7(B) → feature7(B) |
| prewarm | feature7(O) → types4(A) → feature7(B) → feature7(B) |
| fresh | feature7(B) → feature7(B), with A a sham label |

A is the earlier policy. B applies to the target and its repeat. O is explicit off. F explicitly requests the fence. There is no implicit choice, HTTP or owned arm here. The worker opens a fresh snapshot for each panel/arm/block. No requests overlap. Prewarm uses a fixed off request before the experimental sequence.

One Apple M1 Max with ten CPUs, 64 GiB and macOS 27.0 ran all three sessions in one boot. The controller used Python 3.12.12. Every worker requested one Rayon thread with optimizer statistics disabled, a 1,024 MiB query memory setting, a ten-second engine timeout, three additional seconds for transport and a 30-second startup limit. Readiness checked the triple count. Answer caps were 128 rows and 65,536 bytes. Background activity, thermal state, CPU placement and OS cache residency were uncontrolled.

The [assignment](acquire/protocol.py) uses sixteen complete blocks. Panel indices follow the table. Arm indices follow OO, OF, FF, FO. In zero-based block b, rotate the Williams row [0, 1, 3, 2] by adding b modulo 4 to every panel index. For each panel, add floor(b/4) − (b modulo 4) + panel index to the same row modulo 4 to obtain arm order. Each cell appears once in each of the sixteen absolute launch positions. Each directed panel transition, and each within-panel directed arm transition, occurs four times. These deterministic comparisons neither randomize query populations nor establish independent samples.

Sixteen separate diagnostic workers precede timing, and the reverse sequence follows. At 128 and 384 MiB only those two sweeps run. One invalid worker or inconsistent route blocks later launches. An invalid run, machine or store drift, or an incomplete close removes all timing credit. Stop admitting new workers after 780 seconds and require a full close by 900 seconds. The three observed durations were 102.465, 12.063 and 11.433 seconds.

### Measurements

* [Calls](calls.tsv) use cache target and worker slot as the process key, and zero-based position within the process. `ns` covers ID evaluation and consumption, stopping before typed export. `wall_ns` covers the enclosing pipe exchange. `begin_ns` and `end_ns` are relative caller ticks. `credit_ns` is populated only for timed calls. A dash denotes an absent value.
* [Workers](workers.tsv) retain startup, elapsed time, macOS peak RSS in bytes, user and kernel CPU in microseconds, load samples and exit status. The [profiles](profiles.tsv) divide calls by summed ID time. The [process rates](processes.tsv) include opening, transport and teardown. Their denominators overlap. At 16 samples the nearest-rank p95 and p99 both equal the maximum.
* The primary endpoint is the effect of A on the active first target. Let OO, OF, FF and FO denote the four ID times in a block. The A ratio is √[(FO × FF)/(OO × OF)]. The B ratio is √[(OF × FF)/(OO × FO)]. The interaction is (FF × OO)/(FO × OF). FF/OO changes both choices. For the two-query total, first sum the two ID clocks in each cell. The warm-up and repeat do not enter this sum.
* The [paired table](pairs.tsv) preserves all cells. [Effects](contrasts.tsv) report geometric means, pooled ratios, extremes and sensitivity to omitting each consecutive group of four blocks. [Controls](controls.tsv) divide the active target effect by its comparison within each block. The [results](RESULTS.md) additionally show descriptive median differences. No outlier trimming or censoring is applied.
* Only the separate diagnostic processes enable merge and block-cache tracing. They buffer the reply until both stderr records arrive. Every capacity has eight accepted, 32 declined, 48 off and eight absent calls. Traces establish the routes for those diagnostic workers. Timed workers require silence.
* Each cache delta covers evaluation and typed export in a process with one outstanding request. Slots zero through eight cover SPO, SOP, PSO, POS, OSP, OPS, dictionary by term, dictionary by ID and quad orders together. Each records hits, misses, read calls, bytes and evictions. The counter table uses slot 2. Its conditional columns are signed differences, such as FO minus OO. Its interaction is FF − OF − FO + OO. Before and after observations remain separate. These software counters do not resolve block identity, physical device reads or the timing contribution of a cache operation.

## Independent acquisition

### Source delta

The engine is the earlier candidate, tree `c18545bd32a30713290de4ab548d7df7ead49fb6`. The historical [engine inventory](source/engine.json.gz) binds 539 Rust, TOML and lock files before and after compiling the separate worker. Its [prior build record](source/engine-build.sha256) identifies the earlier source patch. The new [release manifest](source/build.sha256) records the private worker digest, test and build exits and build input commitments.

The [new worker](acquire/native/src/main.rs) differs from the earlier ID worker only in its private request protocol, readiness proof, diagnostic cache capture and associated tests. It requires O or F, a tab and the pinned single-line SELECT. The frame digest excludes the pipe newline. The worker applies the configured policy independently on every request and creates a fresh budget. The old ID timer is unchanged. [The compressed delta](acquire/native.patch.gz) includes the standalone manifest with a relative engine path and no other worker binaries. The worker lock and optional memory module are unchanged. The test suite reverses the patch in memory to verify both original files. The engine, query shapes, placement prediction and Python transport are the same as in [merge-request-01](../merge-request-01/README.md).

### Recreate the earlier engine

Use a local clone with the #795 squash, a 64-bit macOS host, Rust 1.100.0 and cached locked dependencies. Set `REPO` to the absolute repository path. Start in this packet and reuse the fresh scratch directory D from the verification commands. This procedure creates isolated copies and uses the earlier packet to check its candidate patch. Verification of historical evidence above is standalone.

```sh
PREVIOUS=$(cd ../merge-request-01 && pwd -P)
BASE=e2bd37c96d01721388d3878f0d349fba43295bdf
mkdir "$D/sipcli426" "$D/stock431" "$D/sip203"
for source_name in stock431-src sipcli426-src
do
    git clone --quiet --no-checkout --no-hardlinks "$REPO" "$D/$source_name"
    git -C "$D/$source_name" checkout --quiet --detach "$BASE"
    test "$(git -C "$D/$source_name" rev-parse 'HEAD^{tree}')" = 6ba4520e290aed681c2b696625ed3139e69e8577
done
python3.12 -IBS -Werror "$PREVIOUS/prepare.py" check-source "$D/stock431-src" \
    --patch "$D/sipcli426/intake08.diff"
git -C "$D/sipcli426-src" apply --index "$D/sipcli426/intake08.diff"
git -C "$D/sipcli426-src" write-tree > "$D/sipcli426/tree"
python3.12 -IBS -Werror prepare.py check-source "$D"
```

### Rebuild or supply the fixture

Historical acquisition reused a previously validated four-order snapshot. Identity checks used existing file stamps, the manifest, the PSO header and eight sampled directory entries. The [fixture reference](source/graph.json) comes from the earlier packet's separately verified image with matching manifest and file sizes. The historical run did not rehash the entire graph.

To try a fresh build, reserve space for 13,974,446,481 bytes of N-Triples, external sort files, the resulting graph and release builds. The following recipe targets that reference. This packet's offline replay has not tested a fresh build. If a byte-matched snapshot is already available, place it in the separate scratch path `$D/sip203/base` and skip the generation and store build.

```sh
export RUSTUP_TOOLCHAIN=1.100.0 CARGO_BUILD_JOBS=2 CARGO_INCREMENTAL=0 CARGO_NET_OFFLINE=true
(
    cd "$D/stock431-src"
    export CARGO_TARGET_DIR="$D/stock431/target"
    cargo build --locked --offline --release --features server --bin triplelight
)
python3.12 -IBS -Werror - "$D" <<'PY'
from pathlib import Path
import sys
root = Path(sys.argv[1])
sys.path.insert(0, str(Path("acquire").resolve()))
import protocol as p
ref = p.decode(Path("source/graph.json").read_bytes())
code = root / "stock431-src/bench/vldb"
p.check(p.file_hash(code / "workload.py") == ref["generator"], "generator")
sys.path.insert(0, str(code))
import workload
path = root / "bi11.nt"
workload.gen_bsbm(str(path), scale=ref["scale"])
p.check(path.stat().st_size == ref["nt_bytes"] and p.file_hash(path) == ref["nt_sha256"], "input")
PY
CLI="$D/stock431/target/release/triplelight"
RAYON_NUM_THREADS=2 "$CLI" build-disk /dev/stdin "$D/sip203/base" \
    --orders=4 --build-external --build-memory-mb=1024 --parallel-load=2 < "$D/bi11.nt"
"$CLI" verify "$D/sip203/base"
```

### Bind, build and reserve the host

[Preparation](prepare.py) checks the engine inventory and every full fixture digest. Keep any mismatch as a separate outcome. A different physical image is a different experiment. Binding writes a fresh acquisition copy with local file stamps. It stages the historical engine manifest as provenance next to the tree label and patch. Those historical executables are not part of the packet. The new binary and build receipts live in a different directory. The original registered program bytes are restored in the acquisition copy. Only the machine-specific snapshot metadata, inventory and omission of the private README differ.

```sh
python3.12 -IBS -Werror prepare.py bind "$D"
K="$D/checkpoints/sipcross454"
BUILD="$D/sipcross454-build01"
digest_of_file() {
    shasum -a 256 "$1" | awk '{print $1}'
}
KIT=$(digest_of_file "$K/SHA256SUMS")
python3.12 -IBS -Werror "$K/tests.py"
/bin/sh "$K/build.sh" "$KIT" sipcross454-build01
COMMIT=$(digest_of_file "$BUILD/SHA256SUMS")
```

Keep the printed acquisition and release digests independently. Inspect test and build logs and the two zero exit files. Rebuilding may produce a different binary digest. Freeze all three plans on one boot before acquiring them. The registered 256 MiB study is the only plan with timed workers.

```sh
for cap in 256 128 384
do
    set --
    if test "$cap" != 256
    then
        set -- --diagnostic-cache-mib "$cap"
    fi
    python3.12 -IBS -Werror "$K/run.py" freeze "$D/sipcross454-$cap" \
        --build "$BUILD" --kit "$KIT" --commit "$COMMIT" "$@" > "$D/$cap.plan"
    cat "$D/$cap.plan"
done
```

Save the plan pins separately. Run the following serial section only after reserving the machine for this experiment. Avoid builds, parallel experiments and manual OS-cache changes. Preserve every root on failure. A new attempt needs a new root and a new registration. No replay command should overwrite existing evidence.

```sh
for cap in 256 128 384
do
    R="$D/sipcross454-$cap"
    pin=$(cat "$D/$cap.plan")
    status=0
    python3.12 -IBS -Werror "$K/run.py" acquire "$R" --pin "$pin" --exclusive \
        > "$D/$cap.log" 2>&1 || status=$?
    awk '/^close SHA-256 / {print $3}' "$D/$cap.log" > "$D/$cap.close"
    cat "$D/$cap.close"
    test "$status" = 0
    test -s "$D/$cap.close"
done
for cap in 256 128 384
do
    python3.12 -IBS -Werror "$K/audit.py" "$D/sipcross454-$cap" \
        --pin "$(cat "$D/$cap.plan")" --close "$(cat "$D/$cap.close")" --out "$D/audit-$cap"
done
python3.12 -IBS -Werror "$K/capacity.py" \
    --mib256 "$D/sipcross454-256" "$(cat "$D/256.plan")" "$(cat "$D/256.close")" \
    --mib128 "$D/sipcross454-128" "$(cat "$D/128.plan")" "$(cat "$D/128.close")" \
    --mib384 "$D/sipcross454-384" "$(cat "$D/384.plan")" "$(cat "$D/384.close")" \
    --out "$D/capacity"
```

A failed session with a close pin is still auditable. Without a close pin, omit `--close` to recover available receipts without timing credit. An invalid audit returns a nonzero status. Keep any new results separate from the historical packet.
