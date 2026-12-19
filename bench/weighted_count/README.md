# Reproduce the grouped count experiment

Use a clean checkout of `e5f0b33ae2a8cbd405d75c1bb2b8ab5e77cb5343` with the patch applied. Run from the repository root. The measured environment used Rust 1.100.0, Python 3.12.14, Java 21 and the pinned BSBM tools 0.2. Use a new working directory on each run. The Java generator takes a few GB of disk for its output and build scratch needs additional space.

```bash
set -euo pipefail
cargo build --locked --release --no-default-features --bin triplelight --example weighted_count
work=$(mktemp -d)
echo "$work"
curl -fsSL https://downloads.sourceforge.net/project/bsbmtools/bsbmtools/bsbmtools-0.2/bsbmtools-v0.2.zip -o "$work/bsbm.zip"
(
  cd "$work"
  echo "40f5e59baadec3af0014b7647989d3e0fc0476af25e84a4bc9d7f8cd81520aaa  bsbm.zip" | sha256sum -c -
  unzip -q bsbm.zip
  cd bsbmtools-0.2
  bash generate -fc -pc 28483 -s nt -fn bsbm10 -dir td_data-bsbm10
  mv bsbm10.nt ../bi.nt
)
for case in low sparse fanout; do
  python3 bench/weighted_count/generate.py "$case" "$work/$case.nt"
done
for case in bi low sparse fanout; do
  sha256sum "$work/$case.nt"
  target/release/triplelight build-disk "$work/$case.nt" "$work/$case.db" --build-external
done
RAYON_NUM_THREADS=4 bash bench/weighted_count/run.sh "$work" "$work/report" 5
python3 bench/weighted_count/summarize.py "$work/report"
```

Compare the generated data with the measured inputs.

| Source | SHA-256 |
|---|---|
| bi.nt | 92361a7a71cb20ab4b679a7f6670a0f2e68eabbe157418c23a7562671e66a2f4 |
| low.nt | 2cdf9b88912cc5d48b46393de491fec1dbbd171fdb4064bd7dc4c04aa05a9eb4 |
| sparse.nt | 2b3997961d44cd435737556a8de1210f57c15637f2b08ad9440d9ff135179565 |
| fanout.nt | 9af9d44cef1dfbf3661f4316a3fbdb478e2c9e4b0c2beb27306f87bddb313405 |

The harness uses the existing four BI100 Q3 texts on a smaller generated graph. The other fixtures use the m002 text. The `.trace` files come from untimed warm-ups. The `.csv` files hold microseconds. A baseline answer per text and process is saved as SPARQL JSON after checking byte equality with each arm. The shell driver compares these across blocks and runs both Python oracles on the first block. The [report](../../docs/weighted-count/README.md) describes statistics, controls and scope. For regression tests run `cargo test --locked --test query --test explain --test plan_trace --test spill`.
