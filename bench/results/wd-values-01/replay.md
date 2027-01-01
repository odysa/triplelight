# Reproduction

The executable and reverse patch below refer to [the measured revision](https://github.com/odysa/triplelight/commit/ef940409cbb61a637f41eccc1d1e26b4c0cc1db7).
Later changes to the executor can invalidate the patch context. Run the
build and replay commands from a checkout of that revision. The archived
measurements can still be checked from the current tree.

```sh
git fetch origin ef940409cbb61a637f41eccc1d1e26b4c0cc1db7
git worktree add --detach /tmp/wd-values-01-source ef940409cbb61a637f41eccc1d1e26b4c0cc1db7
cd /tmp/wd-values-01-source
```

Use the repository root, macOS, a C++20 compiler, Python 3.11+ and the
locked Rust workspace. The pinned HDT is public and must be obtained
separately. Only process this authenticated little-endian layout. The
reader maps the entire file. The extracted files stay outside the checkout.

To verify all archived measurements against the retained independent
answers, run `python3 -B bench/results/wd-values-01/archive.py`.
The ZIP contains the census by predicate (ID, IRI, other, decimal, integer),
coverage totals, independent answers, the first codec patch and all five
process groups. Each CSV records mode, predicate ID, inline count, filter
index, repetition, build µs, query ns and observed count. The four cases
are [lo,hi), (lo,hi), equality to lo and (hi,lo). Arena is ordinary memory,
residual uses the integer snapshot with pushdown, inline uses the signed
snapshot without pushdown, and split uses both. The zero-based repetition
0 is retained separately from warm medians.

To recompute the independent answers and rebuild the audit, set HDT to
the absolute local path. Run these commands from a clean checkout.

```sh
set -eu
d=$PWD/bench/results/wd-values-01
tmp=$(mktemp -d)
export CARGO_TARGET_DIR="$tmp/target"
sha=d50ad102d83d0203e7e1b65998b91a37dbf04fa713db458d68945798bb15751f
printf '%s  %s\n' "$sha" "$HDT" | shasum -a 256 -c -
clang++ -O3 -std=c++20 -Wall -Wextra -Werror "$d/project.cpp" -o "$tmp/project"
(cd "$tmp" && ./project "$HDT" >census.tsv)
python3 -B "$d/verify_source.py" "$HDT" "$tmp"
python3 -B "$d/archive.py" "$tmp/samples.tsv"
cargo build --locked --release -p triplelight-core --example decimal_census
"$CARGO_TARGET_DIR/release/examples/decimal_census" <"$tmp/decimal.tsv"
unzip -q "$d/raw.zip" -d "$tmp/evidence"
cmp "$tmp/census.tsv" "$tmp/evidence/census.tsv"
git worktree add --detach "$tmp/first" HEAD
git -C "$tmp/first" apply "$tmp/evidence/first.patch"
(cd "$tmp/first" && CARGO_TARGET_DIR="$tmp/v1" cargo build --locked --release -p triplelight-storage --example wd_decimal)
cargo build --locked --release -p triplelight-storage --example wd_decimal
for i in 1 2 3 4 5; do
  bin="$tmp/v1/release/examples/wd_decimal"
  if [ "$i" = 3 ] || [ "$i" = 5 ]; then bin="$CARGO_TARGET_DIR/release/examples/wd_decimal"; fi
  if [ "$i" = 2 ] || [ "$i" = 3 ]; then
    set -- split inline residual arena
  else
    set -- arena residual inline split
  fi
  bash "$d/run.sh" "$bin" "$tmp/samples.tsv" "$tmp/run$i" "$@"
  python3 -B "$d/check.py" "$tmp/samples.tsv" "$tmp/run$i"
done
```

The source verifier independently reads HDT front-coded dictionary blocks,
checks 231,270 distinct sampled decimal spellings and all 8,604 predicate
labels, and checks file digests. Subject membership and row selection rely
on the C++ projector. The fixed-point audit separately checks invertibility,
adjacent numerical order and integer cuts on every encodable decimal. It
does not validate the general SPARQL evaluator for unsupported forms.
