# Replaying the representation controls

## Check the archive without any engine

Use Python 3.10 or later. From this directory choose a fresh scratch directory and run the commands below. If your platform uses GNU coreutils, `sha256sum -c SHA256SUMS` also checks the file manifest.

```sh
set -eu
umask 077
ROOT="$PWD"
WORK=$(mktemp -d)
shasum -a 256 -c SHA256SUMS
python3 -IB verify.py "$WORK/review" > "$WORK/summary.json"
cmp "$WORK/summary.json" summary.json
for file in cases.tsv logical.tsv contrasts.tsv
do
  cmp "$WORK/review/$file" "$file"
done
python3 -IB check_controls.py > "$WORK/controls.txt"
cmp "$WORK/controls.txt" controls.txt
```

The original and inverted directories contain the registered plans, CLI recipes and model, native index, sanitized admission report, packed POS bytes encoded as hex, and an answer receipt. `bindings.json` maps SHA-256 of each original byte sequence to its gzip-compressed base64 payload. Repeated bodies share one entry. The verifier checks exact bytes against the retained native index, recomputes expected requests, compares typed JSON and reconstructs directory prices. It compares all projected columns, binding presence, URI identity, integer datatype and lexical value. Inventories use ordered sequences. Other answers use bags, preserving duplicates.

The archived `admit.py` and `oracle.py` from each fixture had one extra newline at EOF. This tree omits that blank line. The offline checker restores exactly that byte when it verifies each of the four historical source digests. Fresh captures record the bytes of the current scripts. The original registration, answers and receipts remain unchanged.

The native index also commits to files deliberately omitted here, including complete process logs, operator trees and other image files. The distributed replay verifies the retained subset. Admission summaries preserve only structured information. Full native replay with fresh process output is below. Neither content hashes nor an offline replay independently establish compilation lineage or runtime provenance. The original policy controls include deliberately unrecognized names.

## Strict Jena replay

Supply the local JDK 21.0.1 launcher in `JAVA_BIN` and a one-line platform-separated absolute classpath file in `JENA_CP_FILE`. The launcher and all 39 jars are pinned by hash, with the ordered filenames in [jars.json](jars.json). These commands fetch nothing. Use fresh destinations and retain any failures.

```sh
export JAVA_BIN JENA_CP_FILE
python3 -IB run_arq.py original "$WORK/arq-original"
python3 -IB run_arq.py inverted "$WORK/arq-inverted"
```

Each invocation starts one in-memory JVM with SPARQL 1.1 grammar, strict mode, optimizer and value extensions disabled, and one active processor. The harness reads local N-Triples only. It checks all queries against the arithmetic reference. The archived original Java source is included under `original/`. The original ledger retains hashes for private acquisition helpers. The portable runner reproduces the same settings and input bytes. The shared launcher also accepts the add-on batch length of 15, with the same execution logic.

## Source and optional isolated harness

Use a local TripleLight checkout containing revision #752. Set `REPO` to its absolute path. The following creates isolated source copies in the scratch directory. The uncompressed candidate overlay SHA-256 is `96a1f5b3c03b3e8e0225d777cacd69183afd0af33d974d2a14e1fd71cef481c2`.

```sh
REV=b034a321791328c1872c5d1307038f3c7e1ab5b2
mkdir "$WORK/base" "$WORK/candidate"
git -C "$REPO" archive "$REV" | tar -xf - -C "$WORK/base"
git -C "$REPO" archive "$REV" | tar -xf - -C "$WORK/candidate"
gzip -dc profiles/repr136.patch.gz > "$WORK/repr136.patch"
patch -d "$WORK/candidate" -F 0 -p1 < "$WORK/repr136.patch"
python3 -IB original/admit.py sources "$WORK/base"
python3 -IB original/admit.py sources "$WORK/candidate" --candidate-tree
python3 -IB profiles/stage.py "$WORK/base" "$WORK/candidate" "$WORK/harness"
RUSTC="$(rustup which --toolchain 1.100.0 rustc)" python3 -IB "$WORK/harness/verify.py" > "$WORK/harness.log"
cmp "$WORK/harness.log" profiles/harness.txt
```

The isolated verifier extracts planner, trace, count and admission functions and compiles Rust tests with a deterministic reader. A different compiler version string can change the first line. The retained harness predated the full native run. The five source inputs on each side match the selected #752 and candidate source hashes.

## Fresh CLI acquisition

The original builds used debug assertions and overflow checks, optimization level zero, no debug information, default features plus server and async. Use a matching toolchain and offline dependency cache. A build recipe for these settings follows. Rebuilds may have different binary digests. Record fresh digests separately and preserve the archival ones.

```sh
for role in base candidate
do
  CARGO_TARGET_DIR="$WORK/target-$role" CARGO_PROFILE_DEV_DEBUG=0 \
    cargo +1.100.0 build --offline --locked --manifest-path "$WORK/$role/Cargo.toml" \
      --jobs 1 -p triplelight --bin triplelight --features server,async
done
BASE="$WORK/target-base/debug/triplelight"
TEST="$WORK/target-candidate/debug/triplelight"
B=$(shasum -a 256 "$BASE" | cut -d ' ' -f 1)
T=$(shasum -a 256 "$TEST" | cut -d ' ' -f 1)
for fixture in original inverted
do
  dir="$WORK/native-$fixture"
  python3 -IB "$fixture/admit.py" run "$dir" --base "$BASE" --candidate "$TEST" \
      --base-sha "$B" --candidate-sha "$T" > "$dir.report" 2> "$dir.err"
  index=$(awk 'NR==1 && $1=="INDEX" {print $2}' "$dir.report")
  python3 -IB "$fixture/admit.py" replay "$dir" --base-sha "$B" --candidate-sha "$T" \
      --index "$index" > "$dir.checked"
  tail -n +2 "$dir.report" | cmp - "$dir.checked"
done
```

The runner uses separate fresh processes, one Rayon worker, a 90-second watchdog and per-call cache controls in each plan. It builds a baseline four-order V5 image and opens it with both binaries. Retain the receipt index outside its run directory. A nonzero status or discrepancy invalidates that run. Keep the failed directory for review. A new directory is required for any retry. Performance fields in fresh CLI diagnostic output are incidental.

The registered baseline binary SHA-256 is `831ba9e6108341c496710fc8aa7367536ecd054a0431b7291ac52287e9fd687f`. The registered candidate binary SHA-256 is `d106f1bd0b10e0d6dc7c70be15dbdff2f026883749f6048cf63cf5a80a406df2`.
