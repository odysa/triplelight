# WD2 answer-size audit

A row count can help diagnose a query that exceeded the answer
budget. It cannot verify the bindings. The [ledger](../../../bench/results/wd-cardinality/)
preserves the original status of every attempt and scores these
observations separately from ordinary typed completions.

```mermaid
flowchart TB
    subgraph Existing full replay
      F[Verified full archives] --> A[2,658 attempts per worker]
      A --> T[Typed completion]
      A --> W[Complete embedded size on rejection]
      A --> U[Other failures]
    end
    subgraph Additional checks
      F --> B[Bind raw samples to the same archive]
      B --> L[HTTP oversized_rows array length]
      U --> S[Other statuses stay incomplete]
      T --> R[Ordinary typed references]
      W --> C[Independent sizes]
      L --> C
      W --> D[Cross-interface count diagnostic]
      L --> D
      J[Mapped Jena blank-node sizes] --> C
      H[Independent mapped HDT references] --> C
      P[Observer log] --> Q[Separate eligibility strata]
    end
```

## Evidence boundary

[The capture code](capture.py) reuses the
[full archive verifier](../full_logs.py), which checks membership,
hashes, worker identity, settings, ordered query SHA-256 values and
clocks against the private transfers. It rechecks the archive digest
on reading the sample bytes. The public projection stores a slot for
every case in the original schedule. A slot has the recorded status,
a worker count or null, a typed digest or null, and a separate HTTP
array length or null. Jobs with byte-identical slot arrays may point
to one shared hash. They remain distinct observations with their own
binary, sample, archive and boot identities.

[The original body verifier](../../../bench/vldb/wdbench/run.py)
parses a complete HTTP JSON object, checks the projected variables
and binding array, then compares the length to 100,000. It returns
`oversized_rows` **before** validating individual bindings. We admit
that array length only on a completed, non-aborted, at-most-32-MiB
body with an HTTP clock. It is not a typed bag or a certification
of binding validity. HTTP byte overruns abandon the body, and their
slot has no size. Never transfer an embedded count into the HTTP
column. This preserves the conservative treatment of the original
[full rescorer](../rescore.md) and exposes only a separate diagnostic.

The embedded workers finish counting ID rows before exporting
terms. They can report complete counts on a row or byte refusal,
and on rejection of a complete blank-node answer. Counts from
interrupted workers do not qualify. The ledger reports agreement
between HTTP array lengths and ID counts separately by policy and
revision. Both interfaces use the same engine and can share errors.

[Independent scoring](report.py) applies the ordinary reference set
to complete typed answers, preserving row multiplicity. It adds the
unique-blank HDT challenge only as a size check. The
[mapped Jena sidecar](../../../bench/results/vldb-wave75/derived-counts.json)
supplies complete sizes on 28 blank-node refusals. The corresponding
[Jena driver](../../../bench/vldb/wdbench/jena/HdtReference.java)
raises a row refusal only after observing another solution at the
limit. A row refusal therefore supplies a strict lower threshold
of 100,000, never the exact cardinality. A Jena byte refusal
supplies neither a complete size nor that threshold.

We classify a query as eligible when the historical observer
recorded at least one eligible batch. An ineligible observation
requires one or more recorded batches, none eligible. No hook
means no recorded batch. Failure before dispatch can produce
the last category. These labels stratify the archived schedule.
They do not assert what every strategy executed.

## Replay

Use Python 3.11 or later from the repository root. The public
projection suffices to recompute the report. Public CRJ packs
overlapping the roster must agree on identity, ordinary outcomes,
embedded counts and observer classes. Those packs omitted the
HTTP lengths. Only the raw transfer can authenticate their extraction.

```sh
r=bench/results/wd-cardinality
python3 -B -m unittest docs.vldb.cardinality.test_counts
python3 -B -m docs.vldb.cardinality.report | cmp - "$r/initial.json"
shasum -a 256 -c "$r/SHA256SUMS"
```

Given the corresponding deployment receipts, immutable transfers
and extracted files, regenerate the entire historical roster into
a fresh private file. The `--match` option requires equality of
every uncompressed record, regardless of gzip implementation.

```sh
python3 -B -m docs.vldb.cardinality.capture "$LARGE/crj" \
    "$SCRATCH/regenerated.json.gz" --match "$r/observations.json.gz"
```

Omitting `--match` includes all verified full CRJ jobs available
at invocation. Use a separate destination for every new roster.
A mixed boot, wrong sample, invalid count or relabeled worker
fails validation. Typed disagreements and conflicting complete
sizes remain in the report and cause a nonzero exit.
