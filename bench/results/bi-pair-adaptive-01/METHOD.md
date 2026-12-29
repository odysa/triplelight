# BI adaptive projection protocol

The measurement used two existing, immutable four-order snapshots. It measured repeated **query execution**, including the first access and any construction inside the query. Graph ingestion, storage construction, third-party speed, parallel clients and cold OS pages are outside the experiment.

## Replay with no engine

Install beside [bi-pair-fold-01](../bi-pair-fold-01/) or use `--previous PATH` to point to that packet. Run commands from this directory. Keep generated files outside both packets. A clean inventory is required.

```sh
set -eu
umask 077
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror verify.py --tests
python3.14 -IBS -Werror verify.py --tests
D=$(mktemp -d)
D=$(cd "$D" && pwd -P)
python3.12 -IBS -Werror verify.py --extract "$D/source" --render "$D/tables"
```

The first two verifier invocations are standalone CI checks. They verify the inventory and compare eight derived files byte for byte. `--render` instead creates a new directory for inspecting the derived files. It skips the inventory and output comparisons, so run the ordinary check first. `--tests` exercises the ten recovered driver tests, 18 mutations to the observed sessions and decimal-order checks. The recovered tests use synthetic records. They start no servers and perform no queries.

### Verification boundaries

* [Commitments](evidence/commitments.json) identify both builds, the four executables, source patches, digest of the registered design, ordered capture set, activation ledger and stage receipts. [Recovery](recover.py) checks the exact predecessor patch and the two cumulative intakes. It applies the new two-file delta to the prior changes in memory and requires identical output to the accepted cumulative patch, representing untouched base lines by their positions. This checks the relation between patches without a checkout.
* The [registered inventory](source/registered.sha256) binds every acquisition module, query and reference fixture. Only changed modules live [here](source/driver/). The previous packet supplies the unchanged collector, framing, oracle, query text, input manifest, Jena responses and historical Q4. The original machine-specific launcher and instructions are omitted. The extracted driver gets its own inventory. The verifier substitutes the archived inventory digest when checking the original design. The [new launcher](acquire.sh) is for fresh acquisitions only.
* [Compact worker records](evidence/sessions.jsonl.gz) retain all assignments, response wire digests, selected environment flags, cache and strategy markers, ticks, exit state, CPU seconds, RSS bytes, and file hashes. Clocks use validation entry as zero. Volatile details after the control-plan fields are omitted. Statistics file identities become stable anonymous numbers. Host, boot, process, network port and path identifiers are removed. Each capture hash is replayed over its ordered answer filenames and digests plus the archived launch, exit and stream hashes. The original private files are absent. The normalization cannot independently prove the link between a private stream and its retained fields.
* [Verification](verify.py) checks canonical JSON, exact fields, types, stage envelopes, schedule, absence of overlap, HTTP clock arithmetic, switches, sidecar identities and every route. A second activation check compares the stock and omitted paths, ordinary cache events across all four arms, and the selected path against the expected forced or ordinary trace. Traced timing samples are rejected. The independent [table computation](tables.py) derives all block clocks, metrics, signs and square-root geometric means directly from session clocks and checks the archived driver computation. A full-precision effect hash is informational because math libraries can round differently. All published values and displayed losses must reproduce.
* Archived private registration, validation, timing and report digests are provenance commitments. They cannot prove an executable was compiled from its claimed tree, that the host was idle, or that a new sort will reproduce an image. Offline replay regenerates the measurement tables and verification outcome. It does not rebuild Rust, regenerate the graphs or run Jena.

## Answers

The six frozen Q1, Q3 and Q4 answers come from Jena on the generated BI data, using memory at scale 1 and TDB2 at scale 11. The [fixture pins](../bi-pair-fold-01/source/driver/fixtures.json) bind graph and query bytes. The generator provides a second check of Q3. Product `p` has reviews `p + tN` for `0 ≤ t < 20` and `N = 80,000 × scale`. The month is `1 + (p + (N+5)t) mod 12`. Compute the two counts independently by residue modulo 12, require both positive, rank by the float ratio then lexical product IRI and check the tenth and eleventh products. At scale 11 the qualifying products have `p ≡ 1 mod 3` and counts (5, 5).

There are six further controls per scale. They cover overlapping ranges, zero and erroneous score-only ties, missing scores with a product tie-breaker, ascending product with OFFSET 3 and descending product. They use arithmetic answers without a separate Jena claim. The tie-only cases deliberately check preservation of the ordinary encounter order, a stronger constraint than SPARQL imposes on unresolved ties. At scale 1 this is first occurrence in review-subject ID order. At scale 11 it is product dictionary order. The serialized IRI terminator sorts after the digits. A separate iterative decimal traversal checks the registered recursive calculation. Filtering precedes OFFSET.

The public verifier reconstructs 18 response byte strings in temporary storage. It checks **every** observed wire hash against a reconstructed string, then checks typed terms, projected variables, missing bindings, multiplicity and order. For the 80 wrong Q4 replies it uses the [earlier observed answer](../bi-pair-fold-01/source/driver/prior-q4.json) as a witness for the wire hash and Jena as the reference. Ordered digests are `a9ed64f2aedafa085a07f054e96e6bbcc34f64c73819784f331c158cb1defcad` and `2be062a4256cd3dc9b85e0b724000af8d74edb9ce34e427fc168a1a85edb8094` respectively. A different mismatch, mixed Q4 status within or across stages, or an unverified slot bars all comparisons. The same historical error throughout permits only the unaffected comparisons.

## Crossover and clocks

The machine recorded macOS 27.0, Apple M1 Max, 10 CPUs, 64 GiB and Rust 1.100.0. All stages shared one boot. Load averages before and after timing were 9.40/8.96/7.78 and 8.70/9.84/8.84. The controller serialized workers. Unrelated host activity remains a potential confounder.

Before timing, each combination of scale, API and arm ran in two fresh traced processes. One replicated the timed sequence. The other issued Q3 twice and then the six controls above. Both sequences ran twice per worker. Timed workers each issued six Q3 calls, Q1 and Q4 in that order, then repeated the sequence. Timing used the following schedule at scale 1 and then scale 11.

| Block | Rust IDs | HTTP | First API | Metadata |
|---|---|---|---|---|
| 1 | S O A J | J A O S | IDs | Fresh |
| 2 | O J S A | A S J O | IDs | Reopen 1 |
| 3 | J A O S | S O A J | HTTP | Fresh |
| 4 | A S J O | O J S A | HTTP | Reopen 3 |

Every arm occupied each position once. Each directed adjacency appeared once per API across the four rows. Each opening has two mirrored rows. The unit of comparison is a matched block. Repeated calls in one process are dependent. Neither the APIs nor the two openings are pooled.

* Each launch used four Rayon threads and a 6,144 MiB aggregate cache target with no explicit query memory budget. The server retained its worker pool. Time limits were 450 s per worker, 300 s for readiness and 90 s per HTTP socket operation. A capture can hold up to 1 MiB per response.
* Fresh and reopened workers both start a new process. Embedded fresh starts lack a statistics sidecar. Reopening requires the unchanged checked file. Internal statistics origin is unobserved. Read-only HTTP rebuilds statistics on each launch. Detached backing images share file pages within a graph, and preflight reads can warm the page cache.
* Rust ID time runs through full consumption, excluding JSON export and drop. Each HTTP clock covers a new loopback POST through complete receipt. Embedded readiness measures native opening and statistics. HTTP readiness includes launch and polling every 25 ms. In [workers.tsv](workers.tsv), `ready_ns` is a duration and `start_ns` and `exit_ns` are relative timestamps. RSS is the lifetime process peak. HTTP exit −15 is the requested shutdown after the last response.
* [calls.tsv](calls.tsv) uses one-based request positions and zero-based turns. Trace time is diagnostic only. Dashes indicate absence or an empty loss set. The four-call summary uses the median of calls 3–6. Repeat and twelve-call sums exclude the two intervening controls. Their execution can still affect the second sweep. [sensitivity.tsv](sensitivity.tsv) adds intermediate horizons and ratio-of-sums checks to the registered comparisons. Its first and second block columns follow the two block numbers for that opening.

## Source reconstruction

`adaptive.patch` is the **only new Rust delta**, SHA-256 `89f222b46375d0a86518838106b1fa7a7c7b3e13a0782d16ac5aee671ad7d71a`. Apply it once over the previous measured pair tree `8d3ad47cf68b1b96247741e9aa480ae8730a325b`. It changes the admission path in `crates/triplelight-exec/src/agg/shared.rs` and the test in `crates/triplelight-storage/src/disk_snapshot/pair_fold.rs`. For a clean base use the cumulative `trial.patch` alone.

| Extracted file | SHA-256 | Applicability |
|---|---|---|
| `trial.patch` | `3b99edf70e94a16b5e2ae2a5acf14bce77b8e14b9d74d68e42f2d343d1945c44` | Accepted cumulative revision on #795 |
| `stock.patch` | `3ef4d4680cff7105e524b9397171db3cdd574b9f8c726a01b581041f75c8b805` | Independent stock build on #795 with an unrelated `ordered_decode` example |
| `rejected.patch` | `856d72ddc9c2cf685a3815033946125b55a1f2b8111edf2e0b49693b1a499ba8` | First cumulative revision, excluded from timing |

The [initial structural rejection](source/rejected-deslop.txt) found direct test access to a snapshot field. The [accepted revision](source/adaptive-deslop.txt) reopens the same data using a public 23 MiB aggregate cache setting for the constrained test. The recorded focused checks passed 4 core, 12 reader, 1 fold, 5 aggregation and 6 order tests, plus lint and structural checks. These are historical focused checks only.

Use independent disposable clones of a local repository containing #795. Set `REPO` to its absolute location. Continue with the same `D` used for extraction. The #795 squash and the previous PR head share the same base tree. Offline builds assume the locked dependencies and Rust toolchain are already cached.

```sh
BASE=e2bd37c96d01721388d3878f0d349fba43295bdf
export RUSTUP_TOOLCHAIN=1.100.0 CARGO_INCREMENTAL=0 CARGO_BUILD_JOBS=2 CARGO_NET_OFFLINE=true
for arm in stock trial
do
  git clone --quiet --no-checkout --no-hardlinks "$REPO" "$D/$arm"
  (
    cd "$D/$arm"
    git checkout --quiet --detach "$BASE"
    test "$(git rev-parse HEAD^{tree})" = 6ba4520e290aed681c2b696625ed3139e69e8577
    git apply --index "$D/source/$arm.patch"
    git write-tree > "$D/$arm.tree"
    if test "$arm" = stock
    then
      test "$(cat "$D/$arm.tree")" = efe6326c15f76e8a45bd59ea1eea30cc59f6c2ab
      set -- --example ordered_decode
    else
      test "$(cat "$D/$arm.tree")" = 28bcec0317c1cb82af12556fa1eb2f882fcb1795
      set --
    fi
    export CARGO_TARGET_DIR="$PWD/target"
    cargo build --release --locked --features server --bin triplelight --example embedded_bench "$@" \
      > "$D/$arm.log" 2>&1
  )
done
```

## New acquisition

Use just the generator and `build-disk` block from [the earlier input instructions](../bi-pair-fold-01/METHOD.md#inputs-and-a-new-acquisition), with the same `D`. It produces `$D/bsbm` and `$D/bi11`. Alternatively supply exact, independently verified snapshot directories at those locations. Freeze checks all twelve [base file hashes](../bi-pair-fold-01/source/driver/inputs.json). The controller needs about 1.57 GB for detached copies plus room for statistics, builds and captures. Regeneration requires additional room for large graph files and sorting. The macOS copy uses clone support on the source filesystem. A different physical image requires separate registration.

The archived executable hashes identify the recorded build. The following extraction binds the copied driver to newly built stock binaries, keeping the archived driver unchanged. The new acquisition obtains distinct seals. The candidate executables and all build histories are frozen before the diagnostics. Keep one machine and one boot, preserve every file and run one stage at a time.

```sh
python3.12 -IBS -Werror verify.py --extract "$D/new" --local-stock "$D/stock/target/release"
sh acquire.sh "$D" freeze
sh acquire.sh "$D" validate || test "$?" = 1
```

Inspect `$D/preflight` before proceeding. Only `qualified=true` permits timing. A strict failure remains a failure even when the historical Q4 exception applies.

```sh
sh acquire.sh "$D" run || test "$?" = 1
python3.14 -IBS -Werror "$D/new/driver/study.py" report --work "$D/capture" \
  --seal "$(cat "$D/seal")" --validation "$(cat "$D/validation")" \
  --receipt "$(cat "$D/receipt")" > "$D/replayed" || test "$?" = 1
cmp "$D/report" "$D/replayed"
```

The stage commands and `study.py report` return 0 for strict success, 1 for the uniform historical exception and 2 for disqualification. Preserve incomplete stages, all logs and all blocked assignments. For an interrupted stage omit its missing seal when inspecting the report. An unsealed stage never authorizes effects. Do not replace individual cells or combine a fresh trial with the archived timings.

## Source representation

The repository omits terminal blank lines from the Python driver files. Extraction restores the original trailing bytes before checking the registered source hashes. Run the extracted driver for a new study.
