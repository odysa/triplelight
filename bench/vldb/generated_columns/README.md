# Grouped counts on generated graphs

These are **handwritten stress queries** on the unmodified graphs produced by
[the evaluation generators](../../eval/datasets.sh). Report them separately
from the [LUBM](../../lubm/README.md) and [WatDiv](../../watdiv/README.md)
query suites. They measure repeated predicate use across different queries
with and without a multiplicity-producing join. All results use explicit
triples on the default graph without inference.

## Reproduce

Use Python 3.10+ with SQLite on Unix. Build comparable release servers using
[the same flags](../README.md). The two files below come from
`bench/eval/datasets.sh lubm:100 watdiv:100`. Retain the generator receipts.
From the checkout root, with A and B pointing to the baseline and candidate
server binaries, run the following commands.

~~~sh
python3 -m unittest discover -s bench/vldb/generated_columns
export RAYON_NUM_THREADS=4
D="$HOME/evaluation/datasets"
M=bench/vldb/generated_columns/measure.py
python3 "$M" lubm "$D/lubm100.nt" lubm-counts.json \
    --binary "$A" --candidate "$B" --trials 4 --require-pair
python3 "$M" watdiv "$D/watdiv-sf100.nt" watdiv-counts.json \
    --binary "$A" --candidate "$B" --trials 4 --require-pair
~~~

Omit `--candidate` for a single server. A builds a disposable external-sort
disk base by default. Use `--store /path/to/base` to supply an existing,
compatible base with a MANIFEST. The report records both input and manifest
hashes. Verify the base's provenance separately when reusing it. Use
`TMPDIR` on a volume with space for the temporary SQLite tables and any
new base. The oracle keeps a dictionary of selected IRIs in process memory.

For an independent check of query generation and expected digests, use
`--oracle-only` without any server options.

~~~sh
python3 "$M" watdiv "$D/watdiv-sf100.nt" watdiv-reference.json --oracle-only
python3 "$M" lubm "$D/lubm100.nt" lubm-rare-first.json \
    --binary "$A" --candidate "$B" --selective-first --trials 4
python3 "$M" watdiv "$D/watdiv-sf100.nt" watdiv-control.json \
    --binary "$B" --cache-mib 1 --require-no-pair
~~~

## Interleaved demand

Use `--interleave N` to study whether a rare revisit keeps the first pair
resident under sustained demand for the second. This optional pressure test
cycles the original query texts independently for each pair. It starts with
16 requests for the first pair, then schedules N requests for the second
before each revisit to the first. The mix always stops after 84 requests,
possibly partway through a cycle. N can range from 1 to 83. The default
workload uses each query text once.

For example, run balanced demand (42 requests per pair in the mix) and
skewed demand (80 for advising, 4 for enrollment) with the same budget.

~~~sh
for N in 1 20
do
    python3 "$M" lubm "$D/lubm100.nt" "lubm-mix-$N.json" \
        --binary "$A" --candidate "$B" --trials 4 --interleave "$N" --cache-mib 1400
done
~~~

Check the traced payloads before interpreting a run as contention. The
example budget allows either UBA pair but leaves too little room for all
three projections on the registered LUBM100 base. Different bases or
versions can have different sizes. Count admissions and evictions as well
as requests receiving both projections. A change in coverage need not
translate into a latency win when the two joins have different costs.

Each `queries` entry has a `stage` of `prime` or `mix` and a one-based
`step` within its pair. Trial `overall` includes all 100 requests. Trial
`mix` restarts the cumulative comparison at request 17. Each phase's
comparison follows its own subsequence including any priming requests.

## Query selection and reference answers

Each query groups by the object of a key edge. A second edge with the same
subject reaches a target with a required label. The weighted variant adds
one ordinary triple pattern with a fresh variable. Each matching witness
contributes another binding. There is no DISTINCT, and a missing witness
removes the binding in this variant.

| Phase | Group key | Link to target | Label | Extra witness |
|---|---|---|---|---|
| UBA enrollment | memberOf | takesCourse | course type | another takesCourse edge into that course, including self |
| UBA advising | memberOf | advisor | advisor type | course taught by the advisor |
| WatDiv likes | nationality | likes | product type | genre of that product |
| WatDiv offers | eligibleRegion | includes | product genre | topic tag of that product |

The enrollment and advising phases share the memberOf predicate. The two
WatDiv phases use different pairs. Only the first request of a process
starts with an entirely fresh column cache.

The oracle ranks each label by its binding count after joining the first
three patterns, highest first with ties broken by ASCII IRI. It takes up to
`--levels` evenly spaced ranks per phase (default four, including both ends)
and alternates high and low support. `--selective-first` starts at the low
end. Each label appears once in each variant. The first pass alternates
basic and weighted queries, and the second pass inverts that choice for
each label. A label's selectivity is its basic count divided by the number
of joined key and target pairs. A target may have several labels.

The Python oracle accepts the generators' whitespace-separated N-Triples
subset, including WatDiv tabs. It requires simple absolute ASCII IRIs for
predicates and for both ends of every selected edge. It rejects unsupported
forms such as escaped selected IRIs, blank nodes and selected literals.
Objects of unrelated predicates are ignored. Input order is immaterial.
A SQLite primary key deduplicates physical triples. The SQL join materializes
every key and target pair, preserving duplicates across subjects. It counts
those pairs per group and sums the number of incident witness edges for
the weighted query. Both results become typed IRI and xsd:integer bindings
checked with the [shared bag digest](../run_queries.py). Every measured
and traced response must match.

## Reading the report

* `domains` includes edge counts before and after deduplication, domain sizes,
  multivalued subjects and maximum degree. `phases` records subject overlap
  and missing sides. These graph statistics do not imply physical ID density.
* `queries` contains the exact SPARQL, support ranks, pre-group binding
  counts and expected typed digests. `trials` samples follow this order.
  Each trial starts fresh servers, alternating AB and BA across trials.
  Statistics finish before the first request. The timer covers loopback
  HTTP POST through the final response byte. It excludes preparation,
  memory sampling and correctness checks. No request is discarded. The
  operating system's filesystem cache may remain warm.
* Each paired trial records cumulative A minus B milliseconds overall and
  from the start of each phase. The [break-even rule](../admission/README.md)
  requires strictly positive savings through the last subsequent request.
  A null crossing or one near the end warrants reporting the full curve.
  Phase boundaries do not reset cache state.
* `traces` comes from separate, untimed replays. A `factorized-tree` plan
  can use ordinary indexes. `pair_available` requires that plan and two
  distinct predicate projections reported ready or hit on the same request.
  `coverage` lists the one-based steps for each phase and binary.
* By default the harness retains correct results regardless of admission.
  `--require-pair` requires at least one supplied pair in every phase on B
  (on A in single-server mode). `--require-no-pair` requires no supplied pair
  and evidence of a declined projection after probing both predicates in
  each phase. Both checks write the report before failing. Small-cache
  controls also affect other cache consumers, so an identical-budget
  binary comparison is preferable for isolating the effect of admission.
