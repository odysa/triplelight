# TripleLight: Eliminating Redundancy in RDF Storage and Query Execution

One systems paper asks how much work an RDF database can avoid by sharing
the same ordered relations across construction, joins, aggregation and
traversal. Competitive Reachability Joins (CRJ) are a physical operator
in that system. Their comparator prices traversal events, one part of
end-to-end cost.

* [Grouped output and scan order](group-overlap.md) follows up on the
  cost of result decoding and large fixed adjacency scans.
* [Grouped join follow-up](group-routing.md) covers bounded reverse counting,
  dictionary admission and the remaining timeouts.
* [Embedded grouped joins handoff](embedded-groups-handoff.md) summarizes
  the bounded-output experiments, the throughput trade-off and how to
  recover the local research implementation.
* [The manuscript](paper.md) ties all three components to one
  [worked query](example/weighted.rq). Its [typesetting guide](tex/README.md)
  includes the evidence checks. The [novelty matrix](novelty.md)
  compares the proposed contributions with their closest antecedents.
* [Figure 3 and dispatch](attribution.md) separate file sizes, reads,
  first calls, repeats and whole-job time. Pooling the repeats even
  reverses one comparison that agreed in both starts separately.
  [Figure 4](example/README.md) follows one native SPARQL count
  through both disk layouts. [The mirrored comparison](attribution.md#the-integrated-held-out-comparison)
  covers two held-out synthetic inputs with verified HTTP and
  embedded responses.
* [Hidden posting prices](../../bench/results/crj-price-split-01/README.md)
  compares three information regimes for reachability joins. It gives
  an exact offline comparator, a randomized lower bound under FIFO
  disclosure and a test for how much a common-price audit can miss.
* [The replay analysis](chasing.md) gives a reduction to positive
  body chasing and a separate deterministic rounding argument.
* [The architecture](architecture.md) follows a weighted path count
  through the planned interfaces and records what already executes.
  The [six-order experiment](unified.md) now has three independent
  prototypes for [weighted transposition](../unified-succinct.md),
  [local ownership](../unified-adaptive.md) and
  [shared stars](../unified-radical.md). A fourth approach groups
  [equal neighborhoods](role-classes.md) separately in each direction.
  Its [file audit](role-components.md) follows the same index digest
  through construction and query launch.
* [Ordered prefix transport](role-prefixes.md) and [meeting witnesses](role-masks.md)
  explain which arrivals can be dropped. The [event oracle](role-events.md)
  and [joint partition control](role-refinement.md) price those choices.
  [Alias exposure](role-exposure.md) counts temporary live records.
  [Cursor retirement](role-retirement.md) predicts the peak when each
  finished row or column releases its search.
  [Unserved endpoints](role-support.md), [minimum witnesses](role-reuse.md)
  and [delayed seed insertion](role-seed.md) predict further reductions.
  See [the receipt checks](role-worker.md) and [alias returns](role-seed-alias.md).
  The [one-vector model](role-vector.md) also prices temporary
  memory and the work to move sorted entries.
* [Directory bounds](navigation.md) separate queries answered from a
  fixed summary from queries that decide whether to continue after
  probing the graph. The [finite check](navigation.py) tests both.
  A [general rate bound](directory-rate.md) prices the directory.
  The [joint bound](directory-joint.md) prices the rest of the
  store at this rate and gives the first-order one-bit tradeoff.
  A [finite modal code](directory-modal.md) attains the exact
  payload minimum on a family of ternary blocks. For the 82-column
  example the [fourth code](directory-four.md) cannot save a bit. A
  [packed storage study](directory-shifts.md) counts metadata
  and public tables in finite implementations.
* [The experiment ledger](experiments.md) regenerates the measured
  denominators, the storage frontier and conditional space budgets
  from checked campaign reports. It includes [weighted endpoint products](experiments.md#positive-path-count-replays),
  [grouped Q4 variants](experiments.md#ordered-counts-derived-from-q4)
  and [seven WDBench policies](experiments.md#wdbench-direction-policies).
* The [guide to reader costs on ranked triples](../experimental-evidence.md#reader-costs-on-ranked-triples)
  shows how weighting, request selection and clock boundaries change the result.
  Compare the [batch inversion controls](../../bench/results/batch-inverse-01/README.md)
  and the [matched reader and predicate-body studies](../../bench/results/matched-readers-01/README.md).
* [The roadmap](roadmap.md) registers comparisons, admission rules,
  research targets and open engineering work.
* [The current proofs](../crj-theory.md) give the certificate model,
  the exact offline cut and exhaustive tests. [Bounded replay](../crj-eviction.md)
  changes the comparator to an ordered sequence with a live-event cap.
* [The independent comparison](../perf-vldb-wave75.md) separates
  mapped-graph and original-HDT answers. [The multi-engine study](../perf-vldb-wave50.md)
  includes the failed answer gate as well as the timings.

## What the current evidence supports

The smaller component sum on expanded YAGO is 11.66 bytes per triple.
The compact projection needs 12.30. Both totals include the index,
dictionary and manifest. In a separate experiment, the compressed
reader answered [weighted demands](experiments.md#supplied-endpoint-products)
and releasing completed searches admitted twelve previously refused
reverse configurations. These products begin with supplied weights.
Native SPARQL already computes weights, runs the product and returns
the aggregate on two ordered layouts. Measuring those same steps
with the class reader remains open.

The [four historical WDBench runs](#rescoring-the-four-full-wdbench-runs)
completed 1,211 of 2,658 requests each. An observer identified ten
queries for the first bound-pair operator. In a [later direction study](../experimental-evidence.md#seven-direction-policies)
each of 14 passes returned 1,236 primary matches and 16 further answers
checked separately. Only nine of the earlier ten queries entered the
primary timing set. The later passes had no dispatch logs. Keep the
historical observer and the timed worker separate when attributing
the change in request time.
[Separate diagnostics](../experimental-evidence.md#checking-wdbench-answers-and-traces)
show how recorder and response limits affected those ten queries.
In [seven rotations](../experimental-evidence.md#ten-selected-path-queries)
with higher output limits, throughput covers all ten selected queries.
The primary paired latency comparison covers the nine that every policy answered.

The unified comparison is in progress. Data from earlier prototypes
remain tied to their measured revisions. A control called `main` in
a historical table always names its frozen binary. See the relevant
campaign manifest before making a cross-version comparison.

## Rescoring the four full WDBench runs

Table 4 uses the [original logs](../../bench/results/crj-corpus)
for `8627e703` and `83c9f768` on the same mapped graph. A
[separate check](rescore.py) compares the count and typed multiset
digest of every completed query against independent evaluation. The
denominator is the common set of completed queries in each of the four
logs. Count a query only once across logs and references.

| Independent reference | Completed queries covered | Result rows |
|---|---:|---:|
| [Jena, mapped graph](../perf-vldb-wave75.md) | 1,065 | 8,201,720 |
| [Earlier HDT references](../../bench/vldb/wdbench/owned_protocol.py) | 9 | 22,082 |
| Union, after removing `c2rpqs/234` once | 1,073 | 8,223,793 |
| Additional direct HDT evaluation | 138 | 656,254 |
| All completed queries per log | 1,211 | 8,880,047 |

The supplement targets 126 `c2rpqs`, eight `paths`, three
`multiple_bgps` and one `opts` query. It includes 18 controls with
existing answers and two separate targets, `c2rpqs/464` and
`c2rpqs/526`. None of these 20 count toward the additional 138.
The independent evaluator resolves HDT IDs to typed RDF terms and
sorts projected rows before hashing. The checker requires equal
per-query counts and digests across all four logs. These are new
checks of archived outcomes. They leave timings and the 1,447
incomplete requests in each log unchanged.

The [independent evaluator](../../bench/vldb/crj/reference/tail/)
produced the [answer file](../../bench/results/wdbench-hdt-tail/answers.json)
with SHA-256
`7a6215509cbb3887de9265daed57f51f6e8404694b7792f1efa1f03ee6a5099d`.
Run the checks from the repository root.

```sh
python3 -B bench/vldb/crj/reference/tail/history.py
python3 -B -m docs.vldb.rescore
python3 -B -m docs.vldb.rescore_full
```

The [per-run replay](rescore.md) also checks full timed logs from
both deployments. It keeps additional completions, incomplete
statuses, independently checked row counts and the separate
single-blank reference for `c2rpqs/526` visible for each worker.
