# Reproduce the stride experiment

## Compact verification

Use a 64-bit Unix host with standard CPython 3.12 or 3.14. Keep the four pinned siblings in the same results directory. [INPUTS.sha256](INPUTS.sha256) lists the exact public files consumed. [SHA256SUMS](SHA256SUMS) lists this release. Run from this directory.

~~~sh
PYTHON=python3.12 ./verify.sh
PYTHON=python3.14 ./verify.sh
~~~

With a separate checkout use `./verify.sh --history /path/to/bench/results` or set `TRIPLELIGHT_RESULTS` to that directory. No database, compiler, network or external Python packages are needed for these checks.

| Public input | Use |
|---|---|
| [Coarse source](../incidence-coarse-source-01/README.md) | Original pack, audit, input adapter staging, ordered driver, fixed 8,604-frame plan and point reader |
| [Coarse evidence](../incidence-coarse-01/README.md) | Physical A length and SHA-256, per-frame sizes, both ordered ledgers |
| [Reversible archive](../incidence-reversible-01/README.md) | Validated SEG reader, per-predicate census and independent ordered commitments |
| [Index extents](../incidence-extents-01/README.md) | Matching V5 POS and PSO physical lengths |

[Audit code](audit.py) reconstructs the exact selected and single-frame plans, byte charges, native text ledgers and full directory. It independently checks ordered commitments, the original rejection, all retry process records and the 192 probe outcomes. It regenerates [costs.tsv](costs.tsv) in memory. Synthetic tests cover unaligned sample widths, both real tuple widths, shifted directories, truncation, changed slots, order swaps, modified hashes, false materialization claims, a missing failure and the strict memory boundary.

### What the evidence preserves

* [design.json](evidence/design.json) is the original paired design. [failed.json](evidence/failed.json) packages its registration, failure reason, exit code, source identities, charges and ledger commitments. No successful original receipt exists.
* [registration.json](evidence/registration.json) records the **subsequent** single-frame protocol. Its expected substitute hashes were known from the first attempt. Its prior-manifest digest identifies the historical local inputs. That local manifest and traceback are omitted. The [pair](evidence/pair.seal) and [split](evidence/split.seal) code seals are historical metadata. They are not distribution manifests.
* [finished.json](evidence/finished.json) is the unmodified split receipt, SHA-256 `655b394bf71e013b6dbfcc4521c37e8549ecaf6f0b2708f37827a55861a56092`. [records.json](evidence/records.json) groups original JSON documents under their relative ledger names. The verifier reserializes each one and matches the receipt. Per-frame results have an intermediate status awaiting the final RSS gate. The terminal decision is in `finished.json`.
* [full.jsonl](evidence/full.jsonl) and [tiny.jsonl](evidence/tiny.jsonl) are the original registered paired measurements. Each matched across the failed attempt and the split attempt. Answers are hashed. Each counter represents one invocation. For 24 observations the nearest-rank p50 and p95 are observations 12 and 23 in sorted order. The quantile of the paired difference uses the 24 individual differences.
* The checker accounts for every named split artifact by digest. It recovers the Rust sources, per-frame TSVs and empty diagnostics, and binds [the historical toolchain string](evidence/compiler.txt). The historical executable is represented only by its recorded digest. A compact receipt cannot authenticate a host, regenerate unseen bytes, or prove that a traversal took place. Actual graph and ordered-byte rechecks require the replay below.

## Fresh acquisition

Use preinstalled Rust 1.100.0 with `rustc` available on PATH. The [historical host](evidence/compiler.txt) was arm64 macOS. The public runner also handles Linux RSS units. Memory observations, binary hashes and allocation sizes may differ by host. The fixed 2.5 GB bounds apply on fresh hosts too. The original coarse baseline uses its [own limits](../incidence-coarse-source-01/METHODS.md).

The script below writes only into the supplied fresh workspace, except for ordinary toolchain behavior. Use a parent directory outside the source releases. A one-argument call uses the ten-predicate generated control only and requires no real graph.

~~~sh
set -eu
work=$(mktemp -d)
PYTHON=python3.12 ./reproduce.sh "$work/control"
~~~

For the real replay supply an immutable, verified `TLSEG001` file of 8,004,449,712 bytes with SHA-256 `4ccfd450416cd6efd4e2cea88ca3b6543b767cf95cb418e487071a1eea30fca8`. The [SEG release](../incidence-billion-01/README.md) describes the source. A public source kit does not grant access to the data. Reserve at least 8 GB of additional space, plus filesystem and compiler headroom. No emitted triple streams are saved.

~~~sh
set -eu
work=$(mktemp -d)
export PYTHON=python3.12
./reproduce.sh "$work/experiment" "$STOCK_SEG"
cat "$work/experiment/anchors.txt"
~~~

[reproduce.sh](reproduce.sh) stages the pinned baseline through the public source kit, builds the unrestricted native auditor, runs its fixtures and, for a real acquisition, rebuilds and verifies the full physical A. It launches two separate supervisors. Each first runs the miniature. The paired supervisor also compares the entire unrestricted miniature B against the projected byte stream. Its two real frames are retained in one physical archive. The split supervisor reads this archive as immutable evidence. It unlinks only its newly written individual frame files, after successful byte comparison, audit and child checks.

Only a completely checked pair reaching the terminal RSS gate may continue after an RSS failure. The public wrapper permits that specific exit code 3 while retaining the negative status. An unrelated error stops acquisition. The split supervisor must exit successfully. Never replace an incomplete run or infer success from the presence of a data file.

### Existing verified A

To avoid rebuilding A, supply the original source kit's build directory as `BUILD`, the original or byte-identical `image.coarse` as `IMAGE_A` and the matching SEG as `STOCK_SEG`. A's required hash is `61068f8448415f67e2f9585ca8bf236f4c5253257d17c30efbbcc298005fcb50`. The runner rechecks both input hashes. Use two fresh sibling output directories.

~~~sh
set -eu
export RUSTUP_TOOLCHAIN=1.100.0
work=$(mktemp -d)
python3.12 -IBS -Werror acquire.py pair "$work/pair" \
  --build "$BUILD" --seg "$STOCK_SEG" --baseline "$IMAGE_A" \
  || { rc=$?; [ "$rc" = 3 ] || exit "$rc"; }
python3.12 -IBS -Werror acquire.py single "$work/single" \
  --build "$BUILD" --seg "$STOCK_SEG" --baseline "$IMAGE_A" --pair "$work/pair"
~~~

Keep the printed receipt hashes independently. For either fresh run, verify with its own seal. On a pair, `--rehash` also reads the retained selected archive and a resource rejection is reported again as exit 3. On a single-frame replay there is no retained real frame to rehash.

~~~sh
python3.14 -IBS -Werror acquire.py check "$RUN" --seal "$RECEIPT_SHA256" --rehash
~~~

### What is identical on replay?

The native sources, selector definitions, geometry, projection, probe schedule and byte comparisons are pinned. [study.py](study.py) reconstructs the source reader from the public SEG reader, then applies the two historical view hooks. [pair.rs](pair.rs) keeps two original directory entries after complete validation. [single.rs](single.rs) admits one registered entry per process. Neither changes the encoder, on-disk grammar or independent auditor. The two Rust source sets must reproduce all six historical source hashes per build. [splice.py](splice.py) and [probes.py](probes.py) are byte-identical to the historical implementations.

The Python orchestration is adapted for public paths, cross-host build identities, compact evidence and fresh checks. It records direct child high-water marks even for a new paired acquisition. The historical paired acquisition recorded only aggregate parent and child maxima. The operational order of non-timed checks can differ. Historical resource observations, wall-clock behavior and even the occurrence of an RSS failure are not deterministic predictions. The verifier requires matching geometry, image bytes, both orders, and complete logical probe logs. No speed measurement is part of this experiment.
