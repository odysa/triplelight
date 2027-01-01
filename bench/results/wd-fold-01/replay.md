# Recheck the embedded folds

From the workspace root, run `python3 -B bench/results/wd-fold-01/archive.py`
to replay the archive against saved independent answers. Supply the path to
`samples.tsv` as an argument to recompute those answers. Use the
[Wikidata projection procedure](../wd-values-01/replay.md) to produce that
file, then return to this revision for the commands below.

The sample hash is checked before computing reference answers. Python
parses the original spellings as Decimal. It uses integer summation on a
common grid and exact rational division rounded to nearest even at the
greatest scale up to 28 fitting 96 bits. For MIN and MAX the reference
chooses the extreme numeric value and then the earliest or latest subject
in source order. Each winning subject in this sample has only one matching
spelling. The checker verifies that fact. Storage-level tests cover ties on
the same subject against the ordinary evaluator of that snapshot.
The checker requires the returned decimal datatype, exact numeric values,
exact lexical witnesses for extrema and identical RDF terms across layouts.

## Fresh measurements

Use macOS for the RSS records from /usr/bin/time. Set SAMPLE to the absolute
path of the verified projection. The old patch targets only the benchmark
code. Use it in a throwaway checkout for the example build.

```sh
set -eu
d=bench/results/wd-fold-01
tmp=$(mktemp -d)
unzip -q "$d/raw.zip" -d "$tmp/data"
git worktree add --detach "$tmp/first" HEAD
git -C "$tmp/first" apply "$tmp/data/first.patch"
(cd "$tmp/first" && CARGO_TARGET_DIR="$tmp/old" cargo build --locked --release -p triplelight-storage --example wd_decimal)
CARGO_TARGET_DIR="$tmp/latest" cargo build --locked --release -p triplelight-storage --example wd_decimal
bin="$tmp/latest/release/examples/wd_decimal"
bash "$d/run.sh" "$tmp/old/release/examples/wd_decimal" "$SAMPLE" "$tmp/early" split arena inline
bash "$d/run.sh" "$bin" "$SAMPLE" "$tmp/a" arena inline split
bash "$d/run.sh" "$bin" "$SAMPLE" "$tmp/b" split inline arena
for r in early a b; do
  python3 -B "$d/check.py" "$SAMPLE" "$tmp/$r" >"$tmp/$r.txt"
done
python3 "$d/summary.py" "$tmp/early.txt" "$tmp/a.txt" "$tmp/b.txt"
```

Every TSV contains mode, HDT predicate ID, case (0 full, 1 half-open),
operation, repetition, optimized route from warm-up, build microseconds,
query nanoseconds and serialized SPARQL JSON. Run 0 follows an untimed
traced warm-up. All four repetitions are included. The accompanying time
records cover one process each. The archive includes the conservative
tie fallback (first-run), two development passes with a query-context
dependency (test1, test2), two after removing the dependency (final1,
final2), and the published revision with corrected trace start (a, b).
Only a and b are used for final timings. Earlier observations remain
available to inspect regressions. Rebuilding the conservative executor
is supported by first.patch. The four interim binaries are not packaged.
