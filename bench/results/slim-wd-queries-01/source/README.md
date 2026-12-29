# Which TripleLight programs ran on WDBench?

**The timed comparison ran with optimizer statistics off.** Its 45,504 calls use an owned Rust benchmark and the original disk HTTP servers. A separate instrumented pair collected 2,528 diagnostic answers. The initial stock process with the ordinary startup policy died before readiness. These are three registrations with different executables.

## Replay from the published checkout

Run in `bench/results/slim-wd-queries-01`. The verifier uses the standard library and the [sealed directory experiment](../../slim-directories-01/source/README.md). It builds no binaries, starts no servers and writes no files unless an export is requested.

```bash
set -euo pipefail
(cd source && shasum -a 256 -c SHA256SUMS)
python3.12 -IBS -Werror source/verify.py --acquisition acquisition --activation activation
python3.12 -IBS -Werror source/tests.py -v
repo=$(git rev-parse --show-toplevel)
python3.12 -IBS -Werror source/verify.py --repository "$repo" \
    --acquisition acquisition --activation activation
```

The first check recomputes six source inventories from the captured stock list, transition hashes and replacement example. The second verifier invocation reads the two historical commits from a full local clone. It applies edits in memory, verifies the six complete Git tree identifiers in [source.json](source.json) and compares every staged file with its SHA-256. A shallow copy suffices for the first check. For detached packets, add `--source DIR` to both Python commands pointing to `slim-directories-01/source`. Add `--startup DIR` to the verifier to bind a [separate startup receipt](startup.json) to the public failure packet when available.

The optional campaign arguments check the timed study, exact arm order and all 144 process assignments, and compare the diagnostic registration, binaries and eight assignments to the [activation packet](../activation/README.md). Run the individual campaign verifiers for response grading, timings and counters. The source check validates bindings, without re-executing queries.

## Build inputs

| Export name | Files | Origin | Use |
|---|---:|---|---|
| `clean-http` | 722 | Clean selection from `799baa1f914c002aadba277f1fc5f6147225a443` | Original HTTP on stock |
| `rev05-http` | 738 | Revision 5 on `4e5f3b3b7d0338440f83c8d9bd400ecc7e965207` | Original HTTP on compact |
| `stock` | 735 | Second clean base, with HDT helpers and the owned example | Embedded on stock |
| `rev05` | 738 | Revision 5 with the same owned example | Embedded on compact |
| `diag-http` | 740 | Instrumented revision 5, with its original instrumented example | Diagnostic HTTP reconstruction |
| `diag02` | 740 | Same instrumentation with the guarded owned example | Diagnostic embedded |

Both clean commits yield identical selected files before the example change. The 13 HDT helpers account for the selection difference. `clean-http` hashes sorted names without a prefix. All other lists prefix each name with `./`. Git tree identifiers refer to reconstructed whole trees including unstaged documents. The exports contain just the named build selections.

The [Linux build root](build/ROOT) commits the original [plan](build/PLAN.md), [owned source](build/owned.rs), three example release lists and the [refused pre-check](build/NOTE). The first diagnostic pre-check encountered an example that was already instrumented. Its digest remains in [engine.files](build/diagnostic/engine.files). The replacement starts with the clean owned example and inserts exactly one request guard. The guarded SHA-256 is `208ed0bcf3b3aea98335ef7ce7752f374a00555848ef59ab1d07c32d1ee581ae`. The first attempted input never served as the embedded diagnostic worker.

[restore.py](restore.py) reconstructs the [cumulative diagnostic diff](build/diagnostic/ROOT) by replacing or adding nine complete file sections of the sibling revision 5 diff and retaining six. [instrument.patch.gz](instrument.patch.gz) contains those nine sections against the clean base. Applying it directly atop revision 5 would use the wrong context. The full diagnostic overlay includes a server guard, a storage reader with counter hooks and tests, and the original example guard.

The three owned example selections reproduce the exact source-list SHA-256 values in `build/*/SEALED`. Their `ready.rc` and `lint.rc` pins match `0` followed by LF. The two timed HTTP inputs and release pins come from the sibling source. For diagnostic HTTP, the complete selection is reconstructed from the instrumented tree and the diagnostic example build inventory. The registration pins its binary separately. A distinct original server compiler receipt is unavailable here. The packets omit executables, toolchain logs, query texts, private harnesses, snapshots and process paths. These hashes identify inputs and observations. They cannot prove which source produced a given executable or guarantee identical binary bytes across builds.

### Optional local rebuild

The example builds used Cargo and Rust 1.100.0 with LLVM 23.1.5 on Linux. Supply the toolchain, Clippy and the locked dependencies locally. Use an independent target directory per selection. The following reproduces the embedded build commands and provides a rebuild recipe for each HTTP selection. It assumes the full-history check above.

```bash
umask 077
work=$(mktemp -d)
work=$(cd "$work" && pwd -P)
for arm in stock rev05 diag02 clean-http rev05-http diag-http
do
    python3.12 -IBS -Werror source/verify.py --repository "$repo" --export "$arm" "$work/$arm"
    (
        cd "$work/$arm"
        export CARGO_TARGET_DIR="$work/target-$arm" CARGO_NET_OFFLINE=true CARGO_INCREMENTAL=0
        export RAYON_NUM_THREADS=1 RUST_TEST_THREADS=2 CARGO_BUILD_JOBS=4
        if [[ "$arm" == *-http ]]; then
            cargo +1.100.0 build --locked --release --features server --bin triplelight
        else
            cargo +1.100.0 build --locked --release --features server --example embedded_bench
            cargo +1.100.0 clippy --locked --release --features server --example embedded_bench --no-deps -- -D warnings
        fi
    )
done
```

Follow the [worker and protection protocol](METHOD.md) before considering a new run. A manual execution of a rebuilt program cannot reproduce the measured reservation, cache evidence or grading.
