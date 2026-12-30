# Local permutation shortcut experiment

[THEORY.md](THEORY.md) gives the construction, bounds, prior methods and decision rule. The existing numeric image is 4,814,939,928 bytes. Its 30,673 I lanes contain 937,257,820 slots. The deterministic sidecar ceiling of **198,931,080 bytes** keeps the two numeric files below four bytes per triple by **400,184 bytes**. One inversion needs at most **14 checked residual fields** plus metadata. After trusted admission at most 13 suffice.

This is an optional experiment. No engine switch, SPARQL planner or production reader is changed. The size calculation is based on [an aggregate count of lane lengths](geometry.tsv) and the measured base file size. The point bound applies to local permutation inversion. It does not include the histogram and axis work to resolve an object or term. The kit is designed for correctness and logical work accounting. It sends complete lanes to the worker, so its own traffic and timing cannot stand in for a sparse reader.

## Cheap checks

Use a 64-bit Unix host and CPython 3.12 or 3.14. Run all commands in this directory. Use absolute paths. The optional second argument to [verify.sh](verify.sh) checks only the two small source ledgers, `pack.tsv` and `storage.json`. The self-contained check requires neither.

~~~sh
bash verify.sh python3.12
bash verify.sh python3.14 "$COARSE_RUN"
~~~

[oracle.py](oracle.py) checks 23,652 exhaustive small permutation and stride combinations, 80 larger seeded examples, 4,800 partition bounds, prefix-page arithmetic and synthetic frame extraction. The tiny oracle uses separate augmenting paths and computes expected arc costs by enumeration. [budget.py](budget.py) prices both ordinary and linked cycles with all independent padding.

## Build the optional worker

Use a fresh output directory and Rust 1.100.0. No extra crates are needed. The newly built worker must pass both the Rust tests and the Python cross-check before acquisition.

~~~sh
set -euo pipefail
umask 077
ulimit -c 0
mkdir "$BUILD"
rustc +1.100.0 --edition=2024 -Dwarnings -C overflow-checks=yes -O --test main.rs -o "$BUILD/tests"
"$BUILD/tests" --test-threads=1
rustc +1.100.0 --edition=2024 -Dwarnings -C overflow-checks=yes -O main.rs -o "$BUILD/worker"
python3.12 -IBS -Werror oracle.py "$BUILD/worker" "$BUILD/toy" | cmp - oracle.json
cat "$BUILD/toy/passed.json"
~~~

The binary cross-check validates encoded bytes, page counts and 71 point answers over 25 synthetic lanes **per mode**, including separated pivots across empty summary words. It requires a mutated pointer stream to fail and keeps the negative logs.

## Acquire on the pinned image

Use only a trusted, immutable, **already verified** TLCRS001 generation with `image.coarse` and `verified.json`. This worker relies on the prior full PSO and POS verification. It checks the source SHA-256, length and the corresponding orders and streams commitments. It extracts counts, offsets and I residuals directly from TLCRS001 without consulting a plan or packing ledger. Keep both acquisition outputs distinct. Reserve 220 MiB free per result beyond the input image. Do not use a timing window. Retain failed directories and choose fresh names on retry.

~~~sh
python3.12 -IBS -Werror kit.py "$COARSE_RUN" "$BUILD/worker" weave "$RUN1"
python3.12 -IBS -Werror kit.py "$COARSE_RUN" "$BUILD/worker" adaptive "$RUN2"
python3.12 -IBS -Werror point.py "$COARSE_RUN" "$BUILD/worker" "$RUN2" 1749 0 220000 "$LOG"
~~~

* `weave` runs the fixed stride 14 construction. `adaptive` chooses the smallest fitting separate-cycle stride on each lane before trying the fixed fallback. This minimizes that control's admitted stride locally. It does not predict runtime.
* [kit.py](kit.py) launches separate writer and validation processes. It checks every field's extent, fills a fresh index, then reopens both inputs, verifies the directory and submits every lane to the validator. The Rust validator computes an independent direct inverse by raw scatter and rebuilds the same inverse via segment walks. It checks all positions for equality, disjoint coverage and segment statistics. It also checks canonical index encoding, pivot multiplicities, rotation, selected single-position lookups, integrity of the sidecar across the scan and stable source identity. The index encoder and canonical re-encoding reuse logic. The direct scatter does not need the encoded index.
* Only a completed `verified.json` permits further testing. It binds the worker, package and both numeric files. Keep the image and index immutable. A stale or unauthenticated index must be ignored. Application fallback is the original scan. These tools are for trusted files, not an adversarial filesystem.
* [point.py](point.py) takes zero-based frame, block and local PSO slot and an unused log filename. It rechecks the complete file hashes, queries the worker and confirms the raw field. It returns a local posting position. The ordered histogram step is separate.

### Receipts and binary boundaries

`totals.checked` and `trusted` sum the predicted residual fields across all slot targets independently. `worst` is the maximum checked count. `scan_fields` is the total for a scan stopping at each hit. `residual_pages_*` and `scan_pages_*` sum exact per-start distinct residual page counts for the checked path and first-hit baseline. Add `all_lane_pages_*` and at most two directory pages per start for a conservative point estimate with the header pinned. The worst-case analytical bounds against **whole slabs** in [budget.json](budget.json) answer a different question. `slots_in_residual_page_losing_lanes_*` counts all positions of lanes where aggregate shortcut residual pages exceed the prefix total. The receipt's `checks` and `check_reads` refer to additional deterministic individual probes including any repeated endpoints. No HTTP or embedded query measurements are implied.

`TLSKP001` consists of a 128-byte header, u64 frame bases, u32 absolute lane offsets, zero padding to an eight-byte boundary and independent lane payloads. Both directories include a terminal value. Lane headers hold four u32 values giving marker count, stride, pivot count and first pivot. A lane of size at most 14 has no payload. Streams in order are pivot nibbles and summaries, tile prefix counts, unary high bits, low nibbles and previous-marker ordinals. All fields are least significant bit first with little-endian words. Omit empty streams. [index.rs](index.rs) contains the layout and constant-scratch point operations. The builder and verifier may allocate O(u) scratch for one lane plus O(number of frames and lanes) supervisor metadata. Their peak RSS must be measured separately.

A production integration would need sparse authenticated reads, cancellation and admission bounds, engine correctness tests, cost comparisons against the prefix scan and normal CI. These changes are outside this isolated kit.
