# Reproduce the ordered page experiment

A reachability search can deliver a set of matching roots as one 128-bit word per goal. Can the ordering operator use those words to return a page without expanding all endpoint hits? The experiment separates the cost of transferring words from the cost of mapping them into ordered positions.

Run commands from this directory. The Python tools use CPython 3.12 and its standard library. The only sibling dependency is the public [ordered dependency reviews](../../ordered-groups-01/README.md). Use a full Git clone for the optional source check. Keep the fresh scratch directory and all failures.

```sh
set -eu
umask 077
repo=$(git rev-parse --show-toplevel)
run=$(mktemp -d)
printf '%s\n' "$run"
whole=../../ordered-groups-01
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror tests.py
python3.12 -IBS -Werror verify.py --repository "$repo"
```

Without `--repository`, verification still checks all patches, workload bytes, selection rules for random and deep, and answer commitments. It also compares `measurements/answers.tsv` when installed alongside this directory. Use `--results DIR` if `ordered-groups-01` lives under a different results directory.

## Verify the answers from the graph

Set `LOCKS` to a directory containing the 24 public Cargo lockfiles named `00.lock` through `23.lock` in [the pinned order](../../ordered-groups-01/source/locks.tsv). See the [input recipe](../../ordered-groups-01/source/README.md) for exact versions and retrieval.

```sh
python3.12 -IBS -Werror "$whole/source/generate.py" build "$LOCKS" "$run/review"
graph="$run/review/inputs/work.nt"
python3.12 -IBS -Werror verify.py --graph "$graph" --output "$run/words"
```

`graph.py` traverses the 258,028-triple graph with the independent whole-answer reference. It checks each ordered whole result, computes all stress starts and remap counts, then reconstructs all 640 pages. Each expected response has 32 rows of four IRIs in projection order. `answers.tsv` commits to the compact JSON bytes and to ordered ASCII IRI values separated by tabs, with LF per row and no header. Repeated events retain their individual positions. Each exported panel contains `queries/`, `requests.tsv`, `expected-status.tsv` and `plan.json`.

`selection.tsv` uses zero-based actions in whole-answer order. The dense request ordinal is `160 × half + 4 × action + form`, with forms `t i r s` numbered from zero. The random panel uses two deterministic offsets per action sampled without replacement. Deep takes the final full page. Stress takes the earliest maximum of a prefix-scan model over all full pages. Each branching prefix that intersects the window contributes twice its distinct endpoint pairs, plus a fixed 32 per page. This model selects difficult positions for a particular algorithm. It does not predict elapsed time. Analyze panels separately.

## Rebuild the experimental binary

The public base is the squash merge of #778. The combined patch includes both the operator and the embedded framing changes. The separate instrumentation patch is for inspection only. `patch.py` validates the 22 file changes in memory and reconstructs the entire measured tree. A new build may produce different executable bytes.

```sh
git clone --local --no-checkout "$repo" "$run/tree"
git -C "$run/tree" checkout --detach 64575873e452cc7e86314b8fc1c01f542131d944
gzip -dc combined.patch.gz > "$run/combined.patch"
git -C "$run/tree" apply --index "$run/combined.patch"
test "$(git -C "$run/tree" write-tree)" = 1755c390127a9e3cce1c6ab0a18359b7cb763d7a
(cd "$run/tree" && CARGO_TARGET_DIR="$run/tree/target" cargo build --locked --release \
    --features server --bin triplelight --example embedded_bench)
bin="$run/bin"
store="$run/store"
mkdir "$bin"
cp "$run/tree/target/release/triplelight" "$bin/"
cp "$run/tree/target/release/examples/embedded_bench" "$bin/"
"$bin/triplelight" build-disk "$graph" "$store" --build-external --orders=4 --parallel-load=1
"$bin/triplelight" verify "$store"
gzip -dc differential.py.gz > "$run/differential.py"
python3.12 -IBS -Werror "$run/differential.py" "$bin" "$run/generated"
```

The differential check uses generated graphs, positive transitive closure and exact ordered witnesses. Its eight main modes cover 20,480 calls and 339,520 rows. A separate legacy pass checks framing compatibility. These counts exclude the benchmark.

## Collect fresh observations

Use an isolated Darwin or Linux host, a single boot, at least 8 GB free throughout collection and an absolute Unix deadline in `UNTIL`. Keep the six store files immutable. The driver checks their [observed hashes](../../ordered-groups-01/source/observed-store.sha256), the executable hashes, Python version, graph, kit and schedule. A storage mismatch stops collection. Choose a new trial directory for every attempt. The fresh local log includes raw bodies, boot commitments and process diagnostics. Keep it private.

```sh
for panel in random stress deep
do
    trial="$run/$panel"
    python3.12 -IBS -Werror driver.py register "$trial" --panel "$panel" \
        --graph "$graph" --bin "$bin" --store "$store"
    python3.12 -IBS -Werror driver.py diagnose "$trial" --bin "$bin" --store "$store" --until "$UNTIL"
    python3.12 -IBS -Werror driver.py timed "$trial" --bin "$bin" --store "$store" --until "$UNTIL"
    python3.12 -IBS -Werror driver.py replay "$trial" --output "$run/$panel-report"
done
```

Read [the protocol](PROTOCOL.md) for arm definitions, clock boundaries, limitations, the separate Jena check and provenance. The driver targets new runs. The parent result package replays the historical measurements.
