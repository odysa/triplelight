# Grouped ordered comparisons

These eight derived workloads replace the distinct pair projection in
SP²Bench Q4 with grouped counts. Each operand of the string comparison
serves as the grouping column in turn. One projection counts matching
solution mappings, one counts distinct partners, one counts distinct
journals, and one requests all three. Keep their measurements separate
from upstream Q4.

[Replay the 4,192 recorded calls](ordered/README.md) to compare both Rust
interfaces with the HTTP service on the same derived queries. The timings
predate the forced-spill and empty-prefix checks. Running the generator
alone prints the expected reference digests. Actual answers need a
separate `--check` for each recorded folder.

## Query semantics

For journal j and name x let L(j,x) count witnesses in the first arm.
Define R(j,y) for the opposite arm and let S(j,x) be the set of y with
positive R(j,y) and x < y. Reverse the comparison when grouping the other
operand. For journals with L(j,x) positive the three contributions are

* sum of L(j,x) times the sum of R(j,y) over S(j,x),
* cardinality of the **union** of S(j,x) over those journals,
* number of those journals with S(j,x) nonempty.

Exclude groups whose first count is zero. A repeated author name can
contribute several times to a bag. A partner appearing in several journals
contributes once to the second count. The verifier enumerates ordered
pairs inside each journal independently of the engine. It checks every
name, multiplicity, datatype and integer spelling. The graph reader only
accepts two pinned expansions from [the generator](prepare.py).

## Execution

The experimental operator requires a terminal projection over one grouped
mandatory basic graph pattern with a strict comparison of two bound
xsd:string variables. Cutting one variable must separate the arm
populations. A distinct journal count pins the cut to that variable.
The recognizer accepts only the built-in comparison, supported counts
and direct aliases. Non-string labels, unresolved constants, additional joins across
the cut, outer modifiers, unsupported counts and complex graph patterns
leave execution to the regular evaluator.

Before materializing an arm, the operator checks the fixed positions
of every mandatory triple pattern. A known RDF term can still have no
matches in a required position, or no matches together with another
constant. In either case the ordinary evaluator handles the empty input.
Nonempty prefixes do not guarantee a nonempty join.

An explicit forced-spill threshold with a scratch directory also selects
the ordinary evaluator because the input size is unknown at dispatch.
A scratch directory by itself leaves the optimization eligible.

Set `TL_LT_GROUP` per process. Leave it unset for the regular evaluator.

| Setting | Treatment when counting distinct partners |
| --- | --- |
| `direct` | Retain all contributing signatures and partner postings |
| `dense` | Use degree sums to certify complete suffixes before sparse correction |
| `sparse` | Correct overlap through postings with repeated incidence |
| `replay` | Prove both arms equal under renaming, read once, rank twice |
| `mirror` | Use one ranked list and retain postings needed for corrections |

Replay and mirror require a proved bijection between the arms. They
decline projections without a partner count. The other three use a
simpler sweep for those projections. For activation checks enable
`TRIPLELIGHT_TRACE_PLAN=1` and inspect the `ordered-count-*` strategy for
each invocation. Disable tracing before timing. Arms can still contain
many duplicate witnesses. No worst-case bound on their materialized
sizes follows from the number of distinct names.

## Check the work counts

The mixed projection gives the following reproducible counts on the
pinned graphs. Each journal contributes an ordered pair once to the
local count for each distinct pair of names. Pairs repeated in different
journals account for the correction. Bag witnesses include all article and
author multiplicities.

| Triples | Groups by low / high | Bag witnesses | Local pairs | Duplicate pairs | Distinct pairs |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 100,019 | 8,007 / 8,006 | 223,607 | 219,989 | 8,445 | 211,544 |
| 1,000,206 | 78,350 / 78,344 | 2,638,475 | 2,634,857 | 51,832 | 2,583,025 |

For the larger graph grouped by the low name, the direct trace retains
81,760 partner incidences in the correction step. Sparse retains 6,824
and visits 177 distinct repeated signatures. Mirror reads 83,228 witness
rows once and ranks 83,228 occurrences. Replay ranks 166,456 occurrences
after the same single read. Both return 78,350 groups. The dense degree
test certifies zero groups in either direction at either scale. These
counts describe this workload only. A small correction list alone does
not establish a faster query or a smaller peak working set.

## Reproduce a correctness check

Use the pinned SP²Bench archive and Python dependency described in the
[replay](README.md). Run from the repository root with a fresh scratch
directory. Set `archive` to the downloaded tarball. The two sizes emit
100,019 and 1,000,206 triples respectively.

```sh
set -eu
work=$(mktemp -d)
suite=bench/vldb/sp2
python3 "$suite/prepare.py" "$archive" "$work/source" 100000 1000000
n=100000
python3 "$suite/group_counts.py" "$work/source" "$n" --emit "$work/q"
cargo +1.100.0 build --release --locked --features server --bin triplelight --example embedded_bench
mkdir "$work/db"
target/release/triplelight build-disk "$work/source/$n/graph.nt" "$work/db/base-0" \
  --build-external --orders=4 --parallel-load=1 --build-memory-mb=128
printf 'base-0\n' > "$work/db/CURRENT"
set --
for g in name1 name2
do
  for v in mixed bag partners keys
  do
    set -- "$@" "$work/q/$g-$v.rq"
  done
done
TL_LT_GROUP=sparse TRIPLELIGHT_TRACE_PLAN=1 RAYON_NUM_THREADS=4 BENCH_CACHE_MIB=128 \
  target/release/examples/embedded_bench "$work/db" ids passes "$work/out" "$@" \
  > "$work/times" 2> "$work/trace"
for sweep in 0 1
do
  i=0
  mkdir "$work/check$sweep"
  for f in "$@"
  do
    cp "$work/out/$i-$sweep.json" "$work/check$sweep/$(basename "$f" .rq).json"
    i=$((i+1))
  done
done
python3 "$suite/group_counts.py" "$work/source" "$n" \
  --check "$work/check0" --check "$work/check1"
```

Repeat with `owned` in a new output directory to include owned-term
conversion. For HTTP use a fresh copy of the flat base image with
`triplelight serve BASE PORT --disk --cache-mb=128`, POST each query body
to `/sparql` with media type `application/sparql-query` and request
`application/sparql-results+json`. Save each successful body as
`name1-mixed.json`, etc. in a separate directory per sweep. Reject a
failed HTTP status before running the same checker. Embedded query timers
exclude serialization and destruction. HTTP measurements include receiving
the complete body. First and second sweeps inside one process share the
host page cache.

The additional `*.arq.rq` files wrap the two connected arms in separate
subqueries for an independent Jena check. Their shared variable is the
journal. No projection removes duplicates, and each omitted variable is
local to one arm. The join therefore multiplies exactly the original bag
weights. The comparison and aggregate projection remain outside. Report
any original query timeout separately even if this equivalent control
succeeds. When a loader scopes blank-node identifiers to independent
input fragments, repeated authors can lose links while the total triple
count stays unchanged. Check the actual answer bags after loading.
