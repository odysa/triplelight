# Fresh workers and same-process repeats on Linux

This timing-only diagnostic accepts the registered `crj`, `bindings` and
`anchors-forced` panels. W3 also accepts the [POSTHOC ids-tail panel](paired_subset.md#posthoc-w3-ids-tail)
with the isolated V3 reference. It retains the subset identity and query hashes.
A complete series comprises one initial attempt and three repeats by default.
Each case and mode gets its own process under a 12 GiB memory limit with swap
disabled. No plan trace or dispatch log is enabled.

```text
Subset timing       one worker → case A → case B → …
Thermal timing      six-file observation → startup and graph check → case A × 4 → reap
                    six-file observation → startup and graph check → case B × 4 → reap
```

## Collect

Use a dedicated, idle Linux store with exactly six single-link files owned
by the caller. The collector requests eviction only on these files. Avoid
concurrent readers. Keep output and worker scratch outside the store. Use a
[delegated cgroup parent](cgroup.md). The worker checkout needs the existing
subset and residency dependencies plus `paired_thermal.py`. Only the offline
commands need the evidence and reference replay modules.

```sh
TMPDIR="$SCRATCH" bash bench/vldb/wdbench/delegated.sh thermal "$SOURCE" "$STORE" "$OUT" \
  --case-list crj --crj paired --ids "$IDS" --isolated-bnodes --reference "$REF" \
  --cgroup-memory-mb 12288 --repeats 3
```

Use absolute paths. For an existing delegated parent, substitute
`python3 -B bench/vldb/wdbench/paired_thermal.py --cgroup-parent "$PARENT"`
for the shell wrapper and its `thermal` argument.

Use `--http "$HTTP"` alone or together with `--ids`. With both, HTTP goes
first, followed by IDs. Each mode repeats the same registration. A pinned
panel file also works as `--case-list`. Optional anchor, CRJ, disjoint,
chain, product and SIP settings record the requested policy. No runtime
dispatch inference follows from them.

## Recheck from the repository root

Use the [gap pack import and worker evidence](gap_pack.md) for the measured
arm, plus the matching frozen reference. Preserve the printed archive SHA
separately. Archive replay requires the public repository only.

```sh
python3 -B -m bench.vldb.wdbench.paired_thermal_replay pack "$OUT" "$ARCHIVE" \
  --reference "$REF" --evidence "$EVIDENCE"
python3 -B -m bench.vldb.wdbench.paired_thermal_replay audit "$ARCHIVE" \
  --sha256 "$SHA" --summary "$SUMMARY"
python3 -B -m unittest bench.vldb.wdbench.test_paired_thermal
```

* `receipt.json` identifies the source, registered panel, caps, reference,
  binaries and MANIFEST. Boot SHA-256 covers the procfile bytes including
  the newline and matches the residency records directly. `end.json` binds
  the ledgers after an identity recheck. Raw UUIDs, queries, and RDF terms
  stay out of these files.
* `series.jsonl` retains six-file observations before launch and after
  shutdown. An observed cold start means zero resident pages in every file
  at the pre-launch observation. Any residual pages flag the case and keep
  it in the denominator. Startup includes the graph cardinality check,
  which can load pages before the initial query. The post-run observation
  reads MANIFEST to verify its identity. Neither sample characterizes
  per-query, CPU, or device cache state.
* `samples.jsonl` retains measured wall and interface clocks separately.
  Startup plus first wall time is the sum of those two intervals, excluding
  the driver's typed comparator. A warm attempt reuses a process whose
  earlier calls all returned complete typed bags. Correctness and agreement
  are scored separately. A nonterminal failure labels subsequent attempts
  `repeat_after_failure`. An abort or exit blocks the remaining slots.
  A startup failure blocks the entire case. No automatic restart is allowed.
* `cgroups.jsonl` links each per-mode launch number to startup and final
  counters. Request deltas and per-worker peaks are distinct. Replay
  verifies the controls, process sequence, page and time bounds, and
  ordered attempts. It rescores typed bags against the pinned reference
  and checks agreement across repeats and modes. Truncated campaigns fail
  validation. A valid archive may contain refusals, timeouts or mismatches.
  Pack and audit exit with status 1 on a typed disagreement.

## Agreement after a refusal

Replay groups every complete answer for each case across all interfaces
and repeat indices. It requires equality of row count, typed bag digest
and distinct blank-node count. A failed first request and misaligned
successes across interfaces therefore cannot conceal a disagreement.
`vs_initial` and `cross_mode` remain the initial and aligned comparisons.
The `consistency` summary counts cases with zero, one or multiple complete
answers. Only cases with at least two can establish repeatability.
For a conflict, each group lists the mode and zero-based repeat indices
that returned the same fingerprint. This check reads existing archives
without changing any collected receipt, failure status or warm label.

`reference_cases` counts distinct panel IDs covered by the selected
reference. Isolated V3 covers ten of ten `crj` cases, three of three
`bindings` cases and zero of ten `anchors-forced` cases. A repeatable
answer without an independent reference remains unverified.
