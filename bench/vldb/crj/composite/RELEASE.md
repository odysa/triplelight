# Admitting an immutable release capture

The historical profiles remain historical. They lack a trusted source-to-binary binding. This additional gate admits a new release receipt without changing those captures or assigning them a revision retrospectively.

## Trust boundary

Use a separate, trusted build record for the exact source commit. The release test must be tracked at that revision. If the source lacks the ignored test or policy, first commit an instrumented candidate, identify its exact revision and explicitly describe it as such. A working-tree overlay cannot establish the behavior of an earlier release. The executable is the **release-profile Rust test executable**, not the database server.

In clean release CI, verify the full source revision, tree, tracked harness and lock file against the reviewed source. Build the locked library test target with toolchain 1.100.0 into a fresh target directory. Select the single matching test executable from Cargo's compiler-artifact JSON, record its SHA-256, and preserve the executable for exact reruns. A rebuilt executable with a different digest needs a new build record. Keep the build record and its approved digest outside the candidate capture. The gate never fetches source, builds, installs dependencies or executes a binary during offline verification.

The build JSON has exactly these fields.

| Field | Required value |
|---|---|
| commit, tree, rustc_commit | Full 40-character lowercase hexadecimal IDs |
| lock_sha256, driver_sha256, binary_sha256 | SHA-256 of the committed Cargo.lock, committed capture driver and retained executable respectively |
| toolchain, target | 1.100.0 and the compiler target triple |
| profile | release |
| test | path::crj::tests::composite_oracle::capture_composite_oracle |

The driver digest must match one of the two reviewed fixture source encodings in pins.json. The registered generated driver starts with digest f2909ff1. The reviewed formatted source starts with digest a50f6487. The verifier checks all 64 digits. A different harness requires a separate review.

The trusted build pin is the SHA-256 of the build JSON sorted by key, with compact comma and colon separators, ASCII JSON string escaping and one final LF. The capture receipt pin is SHA-256 over the exact receipt.json bytes. These digests bind supplied artifacts. Authentication depends on the trusted build record and the independent evidence review. The checker cannot prove a compiler invocation, authenticate a party supplying its own pins or defend against concurrent tampering with the local executable.

## Build record for a fresh capture

The following recipe is for the native coordinator only. It is separate from offline replay. Set SOURCE to a clean dedicated checkout, REVISION to its reviewed full commit, CHECK to this verifier directory, and RUN to a fresh private directory outside the checkout. Use absolute paths. The Cargo cache must already contain the locked dependencies. The command deliberately omits all optional features.

```sh
set -eu
mkdir "$RUN"
TREE=$(git -C "$SOURCE" rev-parse --verify "${REVISION}^{tree}")
test "$(git -C "$SOURCE" rev-parse --verify 'HEAD^{commit}')" = "$REVISION"
git -C "$SOURCE" ls-files --error-unmatch Cargo.lock \
  crates/triplelight-exec/src/path/crj.rs \
  crates/triplelight-exec/src/path/crj/search/composite.rs \
  crates/triplelight-exec/src/path/crj/tests/composite_oracle.rs
state=$(git -C "$SOURCE" status --porcelain=v1 --untracked-files=all)
test -z "$state"
(
  cd "$SOURCE"
  rustc +1.100.0 -vV > "$RUN/compiler.txt"
  TARGET=$(awk '$1 == "host:" {print $2}' "$RUN/compiler.txt")
  test -n "$TARGET"
  cargo +1.100.0 test --offline --locked --release -p triplelight-exec \
    --lib --no-run --target "$TARGET" --target-dir "$RUN/target" \
    --message-format=json > "$RUN/messages.jsonl" 2> "$RUN/build.log"
)
test "$(git -C "$SOURCE" rev-parse --verify 'HEAD^{commit}')" = "$REVISION"
state=$(git -C "$SOURCE" status --porcelain=v1 --untracked-files=all)
test -z "$state"
python3 -IB -W error "$CHECK/build_record.py" --revision "$REVISION" --tree "$TREE" \
  --source "$SOURCE" --target-dir "$RUN/target" --compiler "$RUN/compiler.txt" \
  --messages "$RUN/messages.jsonl" --out "$RUN/identity"
```

The helper consumes an existing compiler log. It requires the successful build-completion event and exactly one optimized library-test artifact for the target crate under the expected release directory. It does not run Cargo, Git or a native binary. The output includes a canonical build.json, a candidate build.sha256 and a private binary-path file. Retain the actual executable in controlled artifact storage. The source and tree IDs are supplied by the trusted coordinator. They cannot be inferred from an arbitrary executable or a compiler log. Use a trusted clean build environment, since file status alone does not rule out external configuration or tool overrides.

## Capture, review and replay

After reviewing the build binding, supply BUILD_PIN independently and set the remaining variables from this private attempt. The capture subcommand explicitly runs the retained test binary once.

```sh
test "$BUILD_PIN" = "$(cat "$RUN/identity/build.sha256")"
TEST_BINARY=$(cat "$RUN/identity/binary-path")
BUILD_JSON="$RUN/identity/build.json"
ATTEMPT="$RUN/attempt"
python3 -IB -W error "$CHECK/release_gate.py" capture "$ATTEMPT" \
  --revision "$REVISION" --build-pin "$BUILD_PIN" \
  --build "$BUILD_JSON" --binary "$TEST_BINARY"
```

The binary must match the reviewed digest before and after execution. A zero-test success is rejected. The runner records stdout, stderr and the exit status next to the new raw directory. Failed attempts remain private in place. Successful captures produce a **candidate** bundle only after the full logical replay. Review receipt.json and meters.jsonl.gz separately from the private logs. Once approved, store the receipt pin and build pin in a trusted evidence revision. Keep that revision distinct from the source revision under test. Do not derive trust from a hash supplied by the candidate itself.

For offline CI set BUNDLE to the reviewed two-file directory. Use the trusted REVISION, BUILD_PIN and RECEIPT_PIN from the reviewed release record. Run both commands.

```sh
python3 -IB -W error "$CHECK/run.py" --test
python3 -IB -W error "$CHECK/release_gate.py" verify "$BUNDLE" \
  --revision "$REVISION" --build-pin "$BUILD_PIN" --receipt-pin "$RECEIPT_PIN"
```

A fresh native capture may differ in timing fields and hence in its receipt digest. Verify each approved receipt against its own digest. Never silently replace a pinned record with another successful run. The new receipt references the existing trace and answer streams by exact raw SHA-256. A formatting or semantic change to either stream requires a separate wire-version review. The new meter stream is retained in full. The two clocks can vary, and differences in three byte gauges are counted separately. All logical fields and the meter schema must match.

## Rejection behavior and scope

All 432 expected cases must appear once in the fixed order in **each** of the three streams. The 18 fixtures cover three prices, two evidence types, two selected directions and two inverse settings. The checker verifies 1,464 accepted rows with ordinals, 6,920 deliveries, 76 waivers, six groups and 14,184 offline cut positions. There are 24 zero-optimum jobs, excluded from ratios. The 36 incompatible separate-coordinate minima still require a single-plan comparator.

A missing stream, partial line, swapped record, duplicate replacing another case, omitted trace, unexpected counter, changed stable field, wrong row, unapproved build, missing receipt or modified archive rejects the entire release check. No pooled result is emitted for partial evidence. A historical success cannot substitute for a missing new case. Test-only synthetic identities exercise parser rejection and a temporary in-process round trip. They carry no native provenance.

Only the encoded row-filter and the stated fixed-order, exact-retention cost model are covered. This adds no elapsed-time, HTTP, memory-competitiveness, storage or workload-representativeness claim.

## Paired deferred policies

The new instrumented driver also accepts `TL_COMPOSITE_SCHEDULE` in
the test process. Without it the driver uses the original composite
schedule. The verifier accepts only reviewed driver digests and requires
this new driver for paired captures. The standalone historical harness
and its pins are unchanged.

To reproduce the [three-arm experiment](../../../results/crj-deferred-01/README.md),
use the exact runtime revision in its build descriptor and the checker
from this checkout. Use the preceding build procedure. Add `--deferred`
to both release gate commands. Capture launches the exact test three
times and supplies the control, repeat and both-tie selectors in fresh
processes. It retains every stream and a separate version 2 receipt.
Verification is offline. The version 1 and version 2 formats are disjoint.
The build record supplied to capture must be trusted independently.
