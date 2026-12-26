# Compare four public WDBench answer archives

Use Python 3.10 or newer from the repository root. Supply four
[gap packs](gap_pack.md) in collection order. The report needs no private
query files, result terms, database, engine or network connection.

```sh
python3 -B -m bench.vldb.wdbench.gap_compare \
  A-ids.json.gz P-ids.json.gz P-http.json.gz A-http.json.gz \
  --output answers.json
python3 -B -m bench.vldb.wdbench.gap_compare \
  A-ids.json.gz P-ids.json.gz P-http.json.gz A-http.json.gz \
  --check answers.json --sha256 "$REPORT_SHA256"
python3 -B -m unittest bench.vldb.wdbench.test_gap_compare
```

Keep the printed report SHA-256 separately. The check rebuilds the report,
including the four archive hashes. The new output path must be unused.

### Replay the paired measurements

Pass `--timing` to both commands for an additional `performance` object.
The timed comparison pins P to `--chain paid-pivots --product anchors
--sip auto --anchor frontier --crj meeting` and A to stock settings.
Each pack must preserve every assigned case, the original clocks, and a
positive interface clock on every typed completion. The reader checks
the same graph, importer, boot digest, request order, reference and
resource limits across workers before pairing cases. No private boot ID
or source query is needed. The answer-only report remains available for
other controls.

The [paired estimators](paired_metrics.md) retain the full failure
denominator by family, both success-conditioned native clocks and
all-attempt wall times, deadline sensitivity, worker memory and restart
counts. Look at `equal_verified` for like-for-like timing and at
`matches` for losses or gains outside that intersection. Each
`right_over_1_5x` entry lists the case, A time and P time in nanoseconds.
Only compare clocks within an interface. The two worker revisions and
several plan controls change together. This comparison cannot attribute
an effect to a single operator. A single cold-start sweep cannot measure
per-query cold latency, variation across boots or sustained concurrency.

```text
four independent gap_pack replays
    -> one boot, store, importer, graph, query order, caps and resource settings
    -> 2,658 aligned cases per run
    -> six pairwise joins and one four-way comparison
    -> public answer report
```

The first and last slots use the stock A revision `e7110ab72` with no
experimental controls. The two middle slots use P revision `83eafe424`.
Requested P controls must agree across interfaces. Each cohort must identify
the same pair of binaries, with four distinct workers across the two cohorts.
Run start stamps must increase in the stated order. This checks reported
order and identities. It cannot establish non-overlap or prove the binaries
were built from those revisions.

## Reading the report

* `runs` reports every outcome and a digest of the ordered completed
  fingerprints. A fingerprint comprises the result length, typed multiset
  SHA-256 and normalized blank-node count. The original archives carry
  the individual fingerprints. Replaying their commitments cannot
  recompute the answers from the graph.
* `by_reference` partitions the 2,658 IDs into 1,223 [ordinary V2](gap_bindings.md)
  cases, one isolated V2 addition, 25 [isolated V3](gap_isolated.md)
  additions and 1,409 without a reference. Every shared reference bag must
  agree across generations. These are subsets of a single V3 evaluation.
  `verified_beyond_prior_schedules` lists independently matched IDs absent
  from all ten [earlier schedules](../../../docs/vldb/wd-funnel/README.md).
  Changes in independent evidence or blank handling can account for new
  verification even when execution is unchanged.
* `pairs` compares both modes within each cohort and all four A-to-P
  contrasts. Gains and losses refer to the second run relative to the
  first. A completion requires a full typed answer. A match additionally
  requires agreement with the independent reference. `equal_unverified`
  records consistency only. `equal_row_counts` covers complete answers.
  `all_count_ties` also includes declared counts available on both sides
  when at least one complete answer is missing.
* `completion_masks` and `verified_masks` retain the four slot bits in
  collection order. For example, `0110` means only the two P slots.
  `all_four` counts common completions and agreements. Check
  `conflicting_answers` for all disagreements including equal-sized bags.
  `conflicting_counts` identifies disputes involving an incomplete answer.

Exit 0 indicates a consistent replay. Exit 1 preserves a report with
reference, answer, invalid-result or count conflicts. Exit 2 rejects missing
assignments, invalid evidence, mixed configurations or a stale report.
