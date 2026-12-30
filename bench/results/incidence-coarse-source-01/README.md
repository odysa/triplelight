# Reproduce the coarse numeric relation

The [full acquisition](../incidence-coarse-01/README.md) recovered both predicate-first orders of **1,253,567,798 triples** from a 4,814,939,928-byte file. That is 3.8410 bytes per triple across 8,604 predicates. The experiment replaces the original forward object labels and inverse positions with one residual representation per predicate and a directory of block counts. The [method and inversion argument](METHODS.md) explain what remains duplicated, why reconstruction works, and why a point lookup can do more work.

This kit reproduces the numeric conversion and ordered-stream checks. It contains no graph, term strings, executable or native library. Dictionary storage, unknown-predicate routing, the four other orders, RDF ingestion, SPARQL answers and service performance are outside this experiment.

## Recheck without a graph or compiler

Use a 64-bit Unix host with standard CPython 3.12 or 3.14. Run from this directory with the [reversible release](../incidence-reversible-01/README.md) in its sibling location. For a different checkout, add `--public PATH_TO_REVERSIBLE_RELEASE` to the verifier. Keep generated files outside both source trees.

```sh
PYTHON=python3.12 ./verify.sh --plan
PYTHON=python3.12 ./verify.sh \
  --result ../incidence-coarse-01/evidence \
  --seal 279bbc2e6f1fcf223665582d4a007eb7059ea2343b909ff2562e9d7096e3ba0d
```

[Preflight](preflight.py) checks the file allowlist, package and historical digests, public frame and stream commitments, and the exact staged SEG reader. It generates ten small predicates in Python, sorts both orders independently, checks eight negative controls and exercises the [independent point reader](core/access/README.md). The first command also regenerates **every byte** of [plan.tsv](core/plan.tsv) from the public [frame ledger](../incidence-reversible-01/evidence/frames.tsv). The second checks all nine historical metadata files and the recorded image digest, including its link to the original fixture and toolchain receipts. Only the full replay below can hash the actual image and emitted rows again.

## Build and test the exact worker

Use preinstalled Rust 1.100.0, `rustc`, and `sha256sum` or `shasum`. No Cargo build or third-party Python package is needed. Start with a fresh workspace and retain it for conversion.

```sh
set -eu
work=$(mktemp -d)
public=$(cd ../incidence-reversible-01 && pwd -P)
export PYTHON=python3.12
./verify.sh --stage "$work/core"
"$work/core/build.sh" "$public" "$work/build"
./verify.sh --fixture "$work/build/tests"
```

The acquisition core has an [inner manifest](core/SHA256SUMS) of eleven files. [The staging code](release.py) restores one final blank line in `build.sh` and restores the archived filename `make_plan.py` from its `.in` file. It checks all eleven original digests before use. The archived planner references the original relative experiment directories and exists solely to reproduce the historical source hash. Neither build nor execution invokes it. Use [plan.py](plan.py) for the public regeneration. The [outer manifest](SHA256SUMS) covers the actual distribution, including the independent reader, audit tools and documentation. Its roster is closed and capped at 1 MiB.

[prepare.py](core/prepare.py) specializes the pinned sibling `src/base.rs` only in the fresh source directory. The native build requires warnings and overflow checks. Its [fixture suite](core/fixtures.py) compares every raw row of both orders against a separate sort on 45,968 triples, verifies all 25 structural refusals and tests a valid-looking subject change that only the semantic digest comparison rejects. The additional `--fixture` step checks the generated files, refusal roster and the separate Python reader's 67 positions in **each** order. Binary and host-specific diagnostic strings can differ on a fresh build. The commitments in [tiny/NOTE](core/tiny/NOTE) refer to the original build products, which are omitted.

## Repeat the full acquisition

Supply the immutable `TLSEG001` snapshot as `STOCK_SEG`. See the [V5 conversion](../incidence-billion-01/README.md) or [direct builder](../incidence-direct-01/README.md). Reserve at least 5,081,380,056 free bytes for the new result beyond input and build, plus filesystem headroom. Allow 3 GiB of virtual address space per child and memory for the Python supervisor. The [resource policy](METHODS.md) distinguishes the frame charge, process limits and durable bytes.

```sh
"$PYTHON" -IBS -Werror "$work/core/run.py" \
  "$public" "$work/build" "$STOCK_SEG" "$work/result"
seal=$("$PYTHON" -IBS -Werror -c '
from hashlib import sha256
from pathlib import Path
import sys
print(sha256(Path(sys.argv[1]).read_bytes()).hexdigest())
' "$work/result/verified.json")
printf '%s\n' "$seal"
./verify.sh --result "$work/result" --seal "$seal"
```

Keep the printed seal separately. A fresh `verified.json` can differ from the original because it includes executable, toolchain and memory observations. The verifier requires the recorded image hash and extent to match the historical target. The acquisition itself hashes the source, new image, every predicate in both orders and both complete concatenations. It writes no raw order files. Only a successful exit with `verified.json` completes the run. Keep failed directories and retry with a fresh path. Use trusted immutable inputs and tools.

| Commitment | SHA-256 |
|---|---|
| Historical acquisition manifest | `d62bab4206cbf2f21fbc457e77f9dd97784c6acf82ea6228f161e9ee2650fa88` |
| Point reader manifest | `8531b36aa7a9664a03b0ccb9d6054e3e1d67a15ad19b857071383870e32c7ac8` |
| Plan | `6b7669d42c2f97346da8ce2ecd28d58607281172a9cfe72a0f91762b57e26702` |
| 8,004,449,712-byte source | `4ccfd450416cd6efd4e2cea88ca3b6543b767cf95cb418e487071a1eea30fca8` |
| 4,814,939,928-byte image | `61068f8448415f67e2f9585ca8bf236f4c5253257d17c30efbbcc298005fcb50` |
| 30,085,627,152-byte PSO stream | `fec93e51161b4925197b1fc9fb0fdc962d551c2173d9a5f443f31b0303f6d74c` |
| 30,085,627,152-byte POS stream | `53032d0a5983df9afad60b3a86b8bd2de8a0ba64379a280f4c32418b226ce29e` |
