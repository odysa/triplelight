# Diagnostic replay for the ten registered CRJ requests

This check reuses the [historical exact prefix optima](../../../../docs/crj-prefix-inspection.md)
only for byte-identical event transcripts on the registered snapshot.
The [collector](../../wdbench/paired_subset.py) adds one optional switch to
the existing [subset package](../../wdbench/paired_subset.md). It requires
the ten-query `crj` panel, the IDs interface and `paired` or `meeting`.
It rejects `--timing`. Use separate workers and fresh directories after
timed work finishes.

```sh
bash bench/vldb/wdbench/delegated.sh subset "$SOURCE" "$STORE" "$OUT" \
  --case-list crj --ids "$IDS" --crj paired --crj-tape --cgroup-memory-mb 12288
```

Run meeting separately. The standard limits are 100,000 rows and 32 MiB.
A separate extended pass uses `--max-rows 1000000 --max-bytes 536870912`.
These limits govern the returned answer. The v1 recorder in revision
`83eafe424` drops a transcript past 4,096 pairs or 65,536 events.
Query 143 exceeded both historically. Its historical exact certificate
used a separate build with 524,288 pairs and 1,048,576 events. Raising
only the result cap cannot extend that recorder.

To opt into those larger limits, build a separate untimed worker. Use
its path as `$IDS` in the same collection commands.

```sh
cargo build --release --locked --manifest-path bench/vldb/wdbench/Cargo.toml \
  --bin wdbench-ids --features crj-expanded-trace --target-dir "$TRACE_TARGET"
IDS="$TRACE_TARGET/release/wdbench-ids"
```

The feature requires a private `TL_CRJ_TRACE` path, set by `--crj-tape`.
It applies to plain paired and meeting runs without a strip control.
The default build retains the smaller limits. Use a separate owner-only
file for the private stream. Each append holds a file lock and restores
the prior length on a write error or query interruption. A process kill
can still leave a partial record. Check the collector's range receipts.
Trace vector growth and the buffered write compete for the ordinary
query budget. If the write buffer cannot fit, the answer can still
succeed with an omitted trace.

The sibling directory `$OUT.private` contains raw graph IDs. Keep it
private. Its event bytes are hashed separately for each serialized request.
Only the usual output directory is needed to check the collector's digests
from a full repository checkout. To verify the raw bytes again where they
are available, include the optional last argument.

```sh
python3 -B -m bench.vldb.crj.prefixes.subset "$OUT" --private "$OUT.private/events.trace"
python3 -B -m unittest bench.vldb.crj.prefixes.test_subset
(cd bench/vldb/wdbench && python3 -B -m unittest test_crj_tape test_paired_subset)
```

The checker validates the pinned query order, store manifest digest and
historical cut receipts. It assumes the same immutable store and trusted
collection. A v1 transcript includes the ordered distinct pairs, flags,
zero decisions, individual neighbor and list-end events and final decisions.
Its digest must equal the historically verified digest for that specific
query and strategy. A trace omission, mismatch or fallback receives no
optimum. Counters alone never establish identity. This joins existing
cut evidence without computing a new flow or inspecting the graph.

`identical_batches` covers matching operator transcripts even when the
result later exceeded a cap. `identical_with_verified_answer` additionally
requires a complete result matching the independent typed bag.
`all_eligible` sums the instrumented dispatch counters including declines.
An edge is a returned neighbor. Event count minus edge count measures
list ends. Seeks and counts are separate storage calls. The engine records
`scheduler_ns` as metered elapsed time minus `probe_ns`, floored at zero.
These diagnostics include instrumentation and give neither CPU time nor
untraced end-to-end latency. The prefix objective prices each role-root
separately. The shared posting-cell objective has a different optimum.

An expanded recorder adds `trace_profile=expanded-v1` and `trace_status`
to its dispatch. The collector preserves them in each request's
`crj_tape.batches` and counts them in `crj_tape_statuses` in the summary.
Only `complete` permits one transcript. A decline, omission, event or pair
limit, incomplete batch or write failure sets `trace_omitted`. Partial
bytes also mark the diagnostic malformed. Older receipts carry neither
field and still require the complete event digest.

## Separate product diagnostics

Use another output directory and the IDs worker with product support.
Keep `--crj`, `--crj-tape` and `--timing` off for this pass. The
`anchors-forced` registration selects ten previously stopped reverse
stars. Their single closure differs from the product operator's two to
four independent components. The optional `bindings` panel includes
`c2rpqs/176` with two fixed stars. Neither registration guarantees an
activation. Count the observed markers and retain every request.

```sh
bash bench/vldb/wdbench/delegated.sh subset "$SOURCE" "$STORE" "$PRODUCT_OUT" \
  --case-list anchors-forced --ids "$IDS" --product anchors --cgroup-memory-mb 12288
python3 -B -m bench.vldb.crj.prefixes.subset "$PRODUCT_OUT"

bash bench/vldb/wdbench/delegated.sh subset "$SOURCE" "$STORE" "$BINDINGS_OUT" \
  --case-list bindings --ids "$IDS" --product anchors --cgroup-memory-mb 12288
python3 -B -m bench.vldb.crj.prefixes.subset "$BINDINGS_OUT"
```

For an isolated-blank-node reference, add `--isolated-bnodes --reference "$REF"`
to each collection command. The product report counts returned typed
frames and separately reports ID row counts when available, including
cap refusals. It does not independently certify product answers. A missing
marker is `no_product_marker`. A refusal can have charged work even when
`out` is zero. A missing count under a positive marker fails replay.

The product operates on complete component frontiers. It counts or
enumerates witnesses and may replay leaf IDs to write projected cells.
An accepted SELECT requires one counting pass and a second pass for
nonempty output. Its cell count equals output rows times projected width.
These stages have no corresponding ordered set of CRJ role-root demands.
The report leaves the product objective and ratio null. This applies
even if a query also ran a CRJ batch or attempted an anchor handoff.

## Interpreting the prefix report

For each CRJ batch, `rows` counts input demands, `pairs` deduplicates
them, and `positive_pairs` counts successful distinct decisions. The
returned bag can expand or contract after this stage. The report keeps
answer rows apart from those demand counts. The numerator is neighbors
plus list ends, equal to twice the rounds. The denominator is the exact
closed prefix cut for the same policy and transcript. A panel ratio is
the ratio of sums only when all ten transcripts qualify. For a partial
match, use the stated denominator in `identical_batches` or
`identical_with_verified_answer`. A changed transcript requires a
separate private graph replay to establish any new price.

The checker binds the sanitized diagnostic fields to the collector's SHA-256
digest, validates path flags and the exact number of expanded records,
and checks the historical cuts against pinned receipts. This is a
consistency check within a trusted collection. The offline tests cover
stale signatures, changed path flags, wrong or open cuts, duplicate
completions, mixed or missing anchor events, partial product refusals,
and the distinction between a capped answer and an omitted transcript.
For a private cut call `stages.require_prefix_only(sample)` with the full
diagnostic row before using the transcript.
