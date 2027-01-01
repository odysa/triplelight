# TripleLight research handoff · Embedded grouped joins

**Checkpoint, 1 January 2027.** Optimization is paused. This handoff records the
last verified experiments and a proposed next experiment. The published change
contains [results](../../bench/results/embedded-star-groups-01/README.md) and
an [offline checker](../../bench/vldb/check_embedded_groups.py). The experimental
engine lives on a separate local branch. Production behavior is unchanged.

## What to carry forward

TripleLight aims to reduce the cost of storing several orders of one RDF
relation and the cost of expanding intermediate bindings. This experiment asks
whether the same ordered adjacency lists can also eliminate the need to retain
a whole grouped answer. Start with the embedded Rust consumer so that HTTP
transport and serialization can be evaluated separately later.

On one 1,253,567,798-triple Wikidata snapshot, the ID stream completed five
additional queries and retained all 18 materialized successes. **The main
trade-off is that more queries finish, but fewer finish per second of engine
time.** Several requests that previously failed early on memory now run until
the deadline. Treat this as an experimental operator. Keep the default off.

| 1 MiB tracked budget, 2 s deadline | Completed | Memory failures | Timeouts | Successful queries / engine s | Peak RSS, MiB |
|---|---:|---:|---:|---:|---:|
| Materialized grouped answer | 18/29 | 9 | 2 | 1.994 | 246.06 |
| Stream key IDs and counts | 23/29 | 1 | 5 | 1.376 | 231.16 |
| Stream with batched IRI decoding | 22/29 | 1 | 6 | 1.093 | 302.94 |

The shared 18 took 3,214 ms, 2,704 ms and 3,429 ms respectively. The full
panel has one observation per mode and case. The separate large-output panel
repeated nine cases twice and completed 0, 9 and 8 out of 18 respectively.
The comparison uses 27 WDBench BGPs with changed projections and two alternate
group keys. It gives no full-corpus, cold-cache, competitor, ingestion or
storage-size result. The baseline already contains earlier research changes.

## Recover the evidence

From a checkout containing the results, run the following without a database.

~~~sh
python3 -B bench/vldb/check_embedded_groups.py
(cd bench/results/embedded-star-groups-01 && shasum -a 256 -c SHA256SUMS)
~~~

The [latest TSV](../../bench/results/embedded-star-groups-01/stream1640.tsv)
has 190 requests, including failures. Of these, 120 completed and passed
verification. The earlier [ordered aggregation](../../bench/results/embedded-star-groups-01/groups1638.tsv)
and [capacity and routing](../../bench/results/embedded-star-groups-01/capacity1639.tsv)
records contain 129 and 187 requests. Keep the builds separate. The checker
replays the report and compares the timed stream digests with diagnostic
digests. Independent oracle verification requires the original snapshot.

The diagnostic oracle scans the HDT and compares sorted IRI/count pairs
byte for byte. With small-domain fallback enabled, 25 queries streamed and
four fell back. With that fallback disabled, those four streamed. Together
the verified streams cover 13,879,437 groups. No single 29/29 timed result
was observed. Snapshot IDs cannot be compared across independent dictionaries.

## Recover the research implementation

Use the original development clone. Check the local ref against
[builds.tsv](../../bench/results/embedded-star-groups-01/builds.tsv) before
creating an isolated worktree. The following commands inspect the ref without
changing a checkout.

~~~sh
git rev-parse --verify refs/heads/codex/stream1640
git log --oneline cf38d3635..e527aece4
git diff --stat cf38d3635...e527aece4
~~~

Expected tip is `e527aece4bd513d0027d040a4b6c05e6d86cd9f2`. The research
stack contains 11 commits over `cf38d3635ed2c0e258691b372c29123ea5b34760`,
with 103 changed files. The final commit depends on the earlier stack.
A fresh clone of the published results lacks these local objects.

| Local checkpoint | What changed |
|---|---|
| `d2b21eb85` | Scalar COUNT over compressed bridge ranks and cached prefix degrees |
| `1d559f1f0` | Accumulate groups in center order |
| `3505462b7` | Cap output growth, reverse on a proven singleton and allow small-domain fallback |
| `e527aece4` | Add a visitor with early stop and bounded group state |

If the worktree has expired, check the original machine's research archive
under `$HOME/triplelight-vldb-review/output/analysis/2026-12-30-amplification/stream1640`.
Verify `bundle.sha256` there and follow its `reproduce.md` in a new directory.
It contains `source.tar.gz`, the cumulative `integration.patch`, and the final
incremental `stream.patch`. Preserve the archive and prior output directories.
Use the HDT digest in the results report. The source snapshot, benchmark
graph, answer bindings and engine binaries are outside this publication.

## Operator contract and code map

~~~text
Embedded SELECT
    └─ projection and grouping eligibility
        └─ ordered star intersection → bridge ranks → endpoint degrees
            └─ exact sum of degree products per center
                ├─ materialize ID pairs → whole RDF answer
                └─ group callback → optional batches of 1,024 decoded keys
~~~

In the research tree, start at `ReadSnapshot::query_star_groups` in
`src/embedded.rs`. Under `crates/triplelight-exec/src/`, `lib.rs` supplies
the aggregation callback to `bgp::run_star`. Keep the BGP layer independent
of the aggregate implementation. The reverse dependency created a module
cycle during development.

* `agg/count/degree_count/grouped.rs` checks the terminal single-key,
  non-distinct COUNT(*) shape. It shares one ordered accumulator between
  consumers. Preserve bag multiplicities, projection order for materialized
  answers, and the wide-integer path.
* `bgp/flat/arms/linked.rs` chooses direction and probes bridge endpoints.
  A singleton outer center permits one sorted stream of remote keys.
  Multiple sorted lists require merging or another grouping strategy.
* `bgp/flat/arms/linked/memo.rs` holds bounded query-local entries.
  `bgp/flat/arms/count.rs` maps physical degrees back to logical axes.
  Repeated predicates can contribute several independent factors.
* `bgp/flat/arms/tests.rs` exercises cancellation, storage errors, empty
  answers, projection reversal, early stop and reservation release.

The visitor receives the snapshot key ID and exact decimal count. Only
`Some(Continue(()))` certifies completion. `None` permits fallback before
delivery. An error or break can follow a delivered prefix. Never append
a retry to that prefix. The 28,560-byte reservation for 6,443,894 groups on
151 excludes consumer storage, dictionary caches and other process memory.
That query exceeded the two-second deadline.

## First experiment after an explicit resume

1. Reproduce the pinned ID and decoded baselines. The archived launcher uses
   `TL_LINK_COUNT=memo`, `TL_LINK_MEMO=1024`, `TL_GROUP_SINGLE=1` and
   `TL_GROUP_ROUTE=1`. Use the complete launcher for the other settings.
2. Investigate **168 and 280 together**. A small candidate domain can still
   produce many bridge hits. On 168 the fallback exceeded memory and direct
   streaming timed out. On 280 disabling fallback turned a success into a
   timeout. Measure bridge widths before materializing ranks, stop sampling
   at a bounded work limit, and record the cost of deciding. This is a
   proposal, with no implementation or measured gain yet.
3. Separate repeated endpoint probes from dictionary cost. Record hit, miss
   and eviction counts, bridge ranks read, distinct keys decoded and consumer
   time. Include 126, 144, 151, 253, 357 and 435. Keep the two-second failures
   and compare all three consumer modes under identical resource limits.
4. Validate every success against independent bindings. Include budget errors,
   timeouts, process RSS, spill and partial delivery. Report both shared-case
   time and throughput including failed requests. Broader claims need the
   original workload and independent controls.

Keep both GCP VMs stopped under the current local-only instruction. Follow
[AGENTS.md](../../AGENTS.md), use isolated worktrees, and retain negative
results. The final local research checks passed 45 execution, 23 embedded
and 153 storage tests, with three storage tests skipped. Clippy and
`ci/deslop.sh` passed. Recheck any new candidate and use squash merges only
after green CI and verified correctness.
