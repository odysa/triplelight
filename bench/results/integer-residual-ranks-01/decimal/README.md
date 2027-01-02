# Exact integer cuts on decimal residuals

An integer-bound range count cannot distinguish 1.2 from 1.8. An RDF
term lookup can. The snapshot keeps the original terms and indexes only
what these filters observe. This extends the [integer-only experiment](../README.md).
Use the opt-in rank builder and numeric range pushdown. The ordinary
runtime and disk format have no new default path.

## The rank invariant

Let x be an exactly supported decimal or integer. Its key is twice its
floor plus one if x is fractional. For negative x this is equivalent to
negating the key of its absolute value. For example −1.2 maps to −3,
−1 to −2 and −0.2 to −1. A strict prefix before 2d counts x < d.
A strict prefix before 2d + 1 counts x ≤ d. Thus any conjunction of
the supported integer comparisons, including equality, takes two ranks.
An empty or reversed interval contributes zero. The executor combines
these counts with its existing two inline intervals. Lexical retrieval,
DISTINCT, decimal constants, arithmetic and extrema do not use this
equivalence.

The finite bounds lie in [−2⁵⁹, 2⁵⁹). Clamping keys to ±2⁶¹ cannot
change their relation to any finite cut. Unbounded endpoints use the
minimum and maximum i64. Blank nodes never satisfy these numeric
comparisons, including equality. Assign them the maximum key so even
the strict upper prefix at positive infinity excludes them. The index
is not used for unfiltered counts. A missing or unsupported endpoint
declines. Predicate admission requires every residual term to be covered.

The conservative decimal parser requires an optional sign, whole digits
and optionally a decimal point followed by digits. Remove trailing
fractional zeros, require scale ≤ 28 and coefficient < 2⁹⁶. This subset
is representable by the engine's exact decimal evaluator. A larger
precision, an unsupported lexical form or a different literal datatype
falls back for the whole predicate. Integer residuals must fit i64.
The budget still charges the smaller of one key per triple and one
cumulative weight per lexical run, plus directory entries.

## Evidence and limits

We selected three predicates after inspecting exception frequencies.
The pinned HDT was scanned in full. Selection kept **all** 678,125 rows
of these predicates, including the 12 non-decimals of P2046. A second
dictionary traversal verified that all 12 are distinct blank nodes.
The projection replaces subject and predicate identifiers by source-code
IRIs and blank node labels by source object codes. It preserves equality
for this query shape and keeps decimal spellings. Nine generated queries
per predicate exercise negative and positive intervals, strict bounds,
equality, an empty interval and an unbounded endpoint. These are targeted
embedded SPARQL queries, not original WDBench requests.

| Predicate | Rows | Decimal exceptions | Split µs | Rank µs |
|---|---:|---:|---:|---:|
| P2046 (950) | 542,706 | 7,567 | 2,829.458 | 8.209 |
| P2547 (1452) | 51,029 | 1,139 | 314.208 | 7.084 |
| P1096 (93) | 84,390 | 288 | 110.125 | 6.834 |

On the local M1 Max, four process pairs alternated starting order ABBA.
Each cell is the pooled median of 9 filters × 8 warm executions × 4
processes, including parsing and excluding serialization. First runs
are retained in raw.zip. The rank payload and directory cost 72,144 B
under a 100,000 B cap. Build medians including triple construction rose
from 329.64 to 339.25 ms. Peak process RSS medians were 192.50 and
192.32 MB. The difference is too small for a memory claim. The first
general execution is a correctness control, with no warm passes.
The [report](report.txt) lists per-filter oracle counts, then median
build ms, process RSS B and query µs for each predicate. Each of the
1,971 executions agreed with an independent Python Decimal count.
The comparison isolates repeated range filters over selected columns.
It cannot establish gains for unrelated predicates, cold storage,
whole graph builds, joins, HTTP or the full corpus.

## Reproduce

From here in Bash on macOS arm64 with BSD time, run the archive check.
To regenerate the answers and process logs, supply the absolute path
of the same HDT in HDT. The projection generator reuses the pinned
[HDT traversal](../../wd-values-01/project.cpp). The data are not bundled.

~~~sh
set -eo pipefail
python3 -B -W error check.py | diff -u report.txt -
here=$PWD
root=$(git rev-parse --show-toplevel)
work=$(mktemp -d)
export CARGO_TARGET_DIR=$work/target RAYON_NUM_THREADS=1
(cd "$root" && cargo +1.100.0 build --locked --release -p triplelight-storage --example decimal_cuts)
cd "$work"
echo "d50ad102d83d0203e7e1b65998b91a37dbf04fa713db458d68945798bb15751f  $HDT" | shasum -a 256 -c -
sourcefile=$here/../../wd-values-01/project.cpp
python3 -B "$here/select.py" "$sourcefile"
clang++ -O3 -std=c++20 select.cpp -o select
./select "$HDT" >census.tsv
unzip -p "$here/../../wd-values-01/raw.zip" census.tsv | cmp - census.tsv
python3 -B "$here/select.py" "$sourcefile"
clang++ -O3 -std=c++20 names.cpp -o names
./names "$HDT" >names.txt
python3 -B "$here/check.py" --source
for pair in 0 1 2 3 4; do
  case "$pair" in
    0) modes=(general) ;;
    1|4) modes=(split rank) ;;
    *) modes=(rank split) ;;
  esac
  for arm in "${modes[@]}"; do
    /usr/bin/time -l "$CARGO_TARGET_DIR/release/examples/decimal_cuts" "$arm" <samples.tsv >"$pair-$arm.csv" 2>"$pair-$arm.log"
  done
done
python3 -B "$here/check.py" --source --live
~~~
