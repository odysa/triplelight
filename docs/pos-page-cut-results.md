# What simultaneous page pricing adds

On 30 distinct placements from six development journals,
the [registered experiment](pos-page-cut-protocol.md) raises the
aggregate certified minimum from 679 to **713 paired writes**.
The same feasible schedules take 774 pairs. The gap falls from 95
to 61. Of the 34 additional certified pairs, 28 come from varying
the prices by event even with unrounded widths. The six gains from
charging exact pages are confined to one synthetic V5 input.

These are bounds on a constrained forward emitter. The experiment
does not change a file, enable a writer or demonstrate faster
ingestion. The Linux holdout remains outside this comparison.

## Physical controls and ablations

The [proof](pos-page-cut-proof.md) defines the exact instantaneous
charges. Each row adds one count per distinct placement, grouping
only identical sets of descriptor ranks on the same journal.
The [certificate](../bench/results/vldb-pos-page-cut-v1/certificate.json)
retains all 42 arm labels, including vetoed proposals and repeated
placements. Direct and staged terminal pricing give the **same
integer result on each placement and arm** in this panel. We
therefore show one table for both.

| Input | Distinct | Prior | Coupled cap | Fractional | Pages | Joint | Feasible |
|---|---:|---:|---:|---:|---:|---:|---:|
| Synthetic V5 | 6 | 150 | 150 | 159 | 165 | 165 | 186 |
| Synthetic V6 | 3 | 33 | 33 | 45 | 45 | 45 | 47 |
| SP² V6 | 6 | 287 | 287 | 293 | 293 | 293 | 326 |
| Citations V6 | 6 | 15 | 15 | 15 | 15 | 15 | 15 |
| Ontology V6 | 4 | 20 | 20 | 20 | 20 | 20 | 20 |
| Compact V6 | 5 | 174 | 174 | 175 | 175 | 175 | 180 |
| Total | 30 | 679 | 679 | 707 | 713 | 713 | 774 |

Eleven placements now meet the feasible witness exactly. The newly
closed case is unpriced synthetic V6 with 15 pairs. The earlier ten
are from citations and ontology. The largest residual gap by input
is SP², with 33 pairs between lower and upper sums.

**Negative findings.** Enforcing separate page capacity inside
the earlier vacancy objective leaves every selected numerator
unchanged. Adding an adjustable vacancy dimension to exact time
prices never raises a rounded count. The joint search actually
finishes below page-only pricing before rounding in eight direct
and nine staged cases. Pages finish below fractional pricing before
rounding in eight cases under each rule. This can happen because
the finite searches explore different price vectors. A pointwise
dominance result at a fixed vector gives no guarantee about the
best point found in 40 iterations.

## Independent checks

The [archived records](../bench/results/vldb-pos-page-cut-v1)
contain the selected sparse price vectors, all attempted objective
values, iteration counts, minimizing partition sizes, objective
evaluation counts, host metadata and input and binary hashes. The
upper bounds come from the original staged pool on each placement.
The direct model can replay those intervals by releasing the
terminal immediately without its staged append.

| Check | Direct | Staged |
|---|---:|---:|
| Selected price vectors | 120 | 120 |
| Trial points | 2,399 | 2,399 |
| Interval evaluations over all trials | 154,640,250 | 154,402,368 |
| Independent intervals at selected points | 127,170,872 | 127,126,760 |
| Highest worker RSS, bytes | 8,175,616 | 6,782,976 |

The two evaluation counts measure different work. The first covers
all four optimization trajectories, counting every ordered-search
comparison but omitting the final redundant winner replay. The
second enumerates all legal intervals once per selected price
vector. All 240 minima agree exactly. The shared Darwin arm64 host
was running other work. We draw no performance comparison from the
timings. The cap of 8,192 records is specific to these small offline
controls.

## Reproduction

The worker and original driver were frozen at
`ce88e4f6df159488c477fe2612c922803865e7f8`. The following commands
run the residue and monotonicity tests, 15,360 small simultaneous
cases, article checks and full independent verification.

```sh
set -eu
p=bench/vldb/packed_study
a=bench/results/vldb-pos-page-cut-v1
t=$(mktemp -d)
rustc +1.100.0 --edition 2024 -D warnings -C overflow-checks=yes \
  -O --test "$p/page_cut.rs" -o "$t/tests"
"$t/tests" --test-threads 1
python3 -B -m unittest discover -s "$p" -p 'test_page_cut*.py'
python3 -B "$p/page_cut_run.py" "$a" --verify
```

For a fresh search and comparison, keep the new measurements in a
new directory. Full Python verification scans over 254 million
candidate intervals.

```sh
rustc +1.100.0 --edition 2024 -D warnings -C overflow-checks=yes \
  -O "$p/page_cut.rs" -o "$t/worker"
python3 -B "$p/page_cut_run.py" "$t/fresh" --record "$t/worker"
python3 -B "$p/page_cut_run.py" "$t/fresh" --seal
cmp "$a/certificate.json" "$t/fresh/certificate.json"
```
