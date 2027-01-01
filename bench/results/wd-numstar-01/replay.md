# Reproduce the embedded star measurements

From the repository root, Python 3.11+ can check the archive without the graph.

```sh
d=bench/results/wd-numstar-01
python3 -B "$d/archive.py"
```

To regenerate the independent oracle, follow the extraction portion of the
[signed-decimal replay](../wd-values-01/replay.md) through samples.tsv.
The script checks the SHA-256 before enumerating the Cartesian products
with Python Decimal. Rounding AVG uses an exact rational at the largest
scale up to 28 with a representable 96-bit coefficient. The oracle checks
numeric value and datatype. The Rust modes additionally agree on the exact
RDF term. The archive includes all timed answers, including the pilot.

Use a clean checkout of the
[measured source](https://github.com/odysa/triplelight/commit/d3d9f7c38bd19e3785665f4e74466ac3ada3f006)
for timing, retaining the current results directory as an absolute path.
Run with Bash on macOS for /usr/bin/time -l. Set SAMPLE to the absolute samples.tsv
path. Keep all output outside the checkout.

```sh
set -eu
d="$PWD/bench/results/wd-numstar-01"
python3 -B "$d/archive.py" "$SAMPLE"
out=$(mktemp -d)
unzip -q "$d/raw.zip" '*.patch' -d "$out"
rev=d3d9f7c38bd19e3785665f4e74466ac3ada3f006
git fetch origin "$rev"
git worktree add --detach "$out/src" "$rev"
cd "$out/src"
export CARGO_TARGET_DIR="$out/target"
cargo test --locked -p triplelight-storage --lib memory::integers
for name in final no-seek first special
do
  if test "$name" != final; then git apply "$out/$name.patch"; fi
  cargo build --locked --release -p triplelight-storage --example wd_decimal
  cp "$CARGO_TARGET_DIR/release/examples/wd_decimal" "$out/$name"
  if test "$name" != final; then git apply -R "$out/$name.patch"; fi
done
bash "$d/run.sh" "$out/first" "$SAMPLE" "$out/run1" arena inline split
bash "$d/run.sh" "$out/final" "$SAMPLE" "$out/final1" arena inline residual split
for n in 1 2
do
  bash "$d/run.sh" "$out/no-seek" "$SAMPLE" "$out/merge$n" split
done
bash "$d/run.sh" "$out/final" "$SAMPLE" "$out/final2" split residual inline arena
for i in 1 2 3 4 5 6
do
  if test $((i%2)) = 1; then set -- v3 merge; else set -- merge v3; fi
  for name in "$@"
  do
    bin=final
    if test "$name" = merge; then bin=no-seek; fi
    bash "$d/run.sh" "$out/$bin" "$SAMPLE" "$out/pair-$i-$name" split
  done
done
n=0
for order in 'special v3 merge' 'merge v3 special' 'v3 merge special' \
             'special merge v3' 'merge special v3' 'v3 special merge'
do
  n=$((n+1))
  for name in $order
  do
    case "$name" in
      merge) bin=no-seek ;;
      special) bin=special ;;
      v3) bin=final ;;
    esac
    bash "$d/run.sh" "$out/$bin" "$SAMPLE" "$out/trio-$n-$name" split
  done
done
PYTHONPATH="$d" python3 -B -c 'from archive import *; replay(Path(sys.argv[1]), answers(Path(sys.argv[2])))' "$out" "$SAMPLE"
```

The first patch restores an obsolete executor for the pilot alone. Do not
deploy it. The second (no-seek) disables POS candidate selection only. All
timings include parsing and planning, excluding serialization. TSV fields
are mode, query key, zero-based round, warmup route, warmup peak reserved
bytes, build microseconds, elapsed nanoseconds and SPARQL results JSON.
Build starts after reading all TSV lines and includes constructing RDF
terms and the snapshot. Process RSS includes input, build and queries.
