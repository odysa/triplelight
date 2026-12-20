# Offline WDBench answer audit

Compare complete typed SELECT bags without redistributing queries, answers
or host details. Start from [campaigns](README.md) using the pinned original
HDT or the [55-object mapping](variant.json). The two graphs remain distinct.
A match between Jena and TripleLight on the mapped graph is a same-graph
check. An original-HDT comparison is supplementary even if the
[anchored analysis](../../../docs/perf-vldb-wave64.md) covers the pattern.

```mermaid
flowchart LR
  subgraph Before
    A[Private campaign files] --> B[In-run reference comparisons]
  end
  subgraph After
    P[Private campaign files] --> V[Check complete attempt ledger and resource accounting]
    V --> R[Public allowlisted pack per campaign]
    R --> J[Join complete typed fingerprints by frozen ID]
    S[Pinned scope labels and projection widths] --> J
    J --> G[Grouped coverage, incomplete pairs and mismatch IDs]
  end
```

## Reproduce a comparison offline

Use Python 3.10+ with the standard library and a checkout containing the
[anchored support receipt](../../results/vldb-wave64/support.json). Given the
published packs and scope, the comparison needs no private data or network.
Use a fresh output filename for every command.

```sh
w=bench/vldb/wdbench
python3 "$w/test_audit.py" -v
python3 "$w/audit.py" compare "$public/derived.json" "$public/candidate.json" \
    "$work/same-graph.json" --scope "$public/scope.json"
python3 "$w/audit.py" compare "$public/original.json" "$public/candidate.json" \
    "$work/cross-graph.json" --scope "$public/scope.json"
python3 "$w/audit.py" compare "$public/original.json" "$public/derived.json" \
    "$work/mapping-control.json" --scope "$public/scope.json"
```

A candidate pack can contain `http`, `ids` or both. Passing the same
two-mode pack twice compares HTTP to IDs. For separate single-mode campaigns,
pass one pack per side. Different packs compare every left mode with every
right mode. Each pair is a separate comparison. Summing them counts a
query more than once.

Both full packs select 2,658 queries. Any gate selects the same 30 frozen
IDs on both sides. A gate/full join sets `gate_overlap_only`. It is a
repeat check on a subset of the full campaign. Never add it to the full
denominator. `same_budget` compares recorded budgets for two campaigns of
the same engine. It is null between engines.

The exit status is 0 for no mismatches among comparable pairs, 1 for any
mismatch after saving its evidence, or 2 for unusable input or output.
Zero may include **no comparable pairs**. For each group, `match`,
`mismatch`, `left_only`, `right_only` and `neither` sum to `selected`.
The last three categories include all incomplete pairs and have a joint
status histogram. `match_rows` sums matching bag sizes. `match_empty`
counts matching empty bags. Check `cross_graph` before interpreting a
mismatch. Even a complete comparison tests only those specific answers.

## Produce the public inputs

Keep the raw campaign directories private. Supply the directories
containing `reference.json` for each Jena run and `receipt.json` for
TripleLight. Reproduce the [anchored diagnostic](../../../docs/perf-vldb-wave64.md)
first to obtain `cases.json`. The `scope` subcommand verifies its digest
and independently derives SELECT widths from the pinned pattern checkout.
It needs no running engine.

```sh
mkdir "$public"
python3 "$w/audit.py" scope "$src" "$anchored/cases.json" "$public/scope.json"
python3 "$w/audit.py" pack "$original" "$public/original.json"
python3 "$w/audit.py" pack "$derived" "$public/derived.json"
python3 "$w/audit.py" pack "$candidate" "$public/candidate.json"
```

If `run.py` used `--reference`, add `--reference "$public/original.json"`
or `--reference "$public/derived.json"` to the candidate packing command.
Pass the pack for the **exact** raw reference used, including when it came
from a smaller gate. The raw reference digest and graph label must agree.
Packing checks the in-run comparison labels. The offline join compares
outcomes independently, regardless of the reference supplied in-run.

The scope contains 1,582 positive and 991 additional anchored patterns
whose answers are insensitive to the specified object replacements under
the analysis assumptions. All 30 gate patterns are in this group. The
other 85 full-suite patterns have unknown sensitivity. No case gains a
complete answer from a static label. Omitting `--scope` retains the full
denominator and family groups but omits mapping and width groups.

## Evidence boundary

* The primary profile fixes a 60 s deadline, 2 s grace, 100,000 rows and
  32 MiB per answer. Blank-node diagnostics use a separate protocol.
  `unsupported_bnode`, truncation, timeout, transport failure, resource
  refusal and every other non-`ok` status carry no fingerprint.
* Packing checks the ordered, hash-pinned query manifest and one attempt
  per case and mode. Any duplicate key, missing attempt, inconsistent
  reported row count, malformed fingerprint, unexpected restart, partial
  claim, coverage drift or contradictory in-run comparison fails closed.
  Closed JSONL records end with a newline. The public schema is checked
  again on input to `compare`.
* For Jena, `base_sha256` identifies the pinned FOQ index. The worker
  digest covers the sorted artifact name and digest map serialized with
  Python `json.dumps(..., sort_keys=True)`. The mapped driver must record
  55 replacements and 56 affected triples. `heap_mib` limits Java heap,
  excluding mapped files and native allocations.
* For TripleLight, `base_sha256` identifies the imported store's
  `MANIFEST`. The profile requires stats off, cardinality checks and
  [cgroup v2](cgroup.md) receipts. Binary digests, cache and per-query
  limits in MiB, Rayon thread count and cgroup controls are retained.
  Each segment ends at `last`, inclusive, in frozen attempt order. Peak
  charged bytes, memory limit events, OOMs, OOM kills, major faults and
  read bytes cover that worker's lifetime including startup. Unavailable
  counters stay null. Multiple process kills can correspond to a single
  `worker_oom` attempt. `memory_limit` is a separate query-level refusal.
* A pack retains SHA-256 digests of private input files and an allowlist
  of evidence. It drops timestamps, durations, host details, messages,
  server output and arbitrary metadata. Publish only the resulting packs,
  scope and comparison reports. Preserve their bytes and key order. The
  comparison receipt hashes each input byte stream.
* A complete outcome is `[row_count, sha256]` from the existing
  [typed bag canonicalizer](../run_queries.py). It covers variable names,
  RDF term fields, unbound cells and multiplicity, independent of row
  order. An offline receipt check cannot authenticate a producer, recover
  the original body, or establish dataset identity from cardinality.
  Keep independent source, loader, verification and binary provenance.
  This method makes no timing or cross-release equivalence claim.

## Generate cross-run tables

The [Markdown renderer](report.py) uses the same checked packs, frozen
scope and pairwise comparison as the JSON audit. It reads only public
artifacts. Supply one suite per invocation. The following example accepts
separate candidate packs for HTTP and IDs under one label.

```sh
python3 "$w/report.py" "$work/full.md" --scope "$public/scope.json" \
    --original "$public/original.json" --derived "$public/derived.json" \
    --candidate prior "$public/prior-ids.json" --baseline prior \
    --candidate current "$public/http.json" --candidate current "$public/ids.json"
```

Pass a two-mode candidate pack once. For the smaller gate, use the
corresponding gate packs in a separate report. Leave out unavailable
references or the optional `--baseline`. Use short, public labels of
lowercase letters, digits and hyphens beginning with a letter.

```mermaid
flowchart LR
  subgraph Before
    P[Checked packs] --> J[One JSON comparison per pair]
  end
  subgraph After
    R[Checked packs and scope] --> D[Classify attempt outcomes]
    R --> S[Same graph, including HTTP vs IDs]
    R --> C[Cross graph, original Jena vs mapped runs]
    D --> T[Markdown tables]
    S --> T
    C --> T
    T --> M[Flag any mismatches and retain IDs]
  end
```

The first table partitions submissions by terminal status. It also shows
typed rows, empty bags and the minimum number of materialized embedded
results. In [the ID worker](src/main.rs), both size checks and blank-node
checking follow successful ID materialization. Never count those exclusions
as verified answers. [Jena](jena/HdtReference.java) and
[HTTP](worker.py) can stop while draining an oversized result. Query
budget refusals lack an execution phase. A zero syntax count alone
cannot establish that every query reached evaluation.

Each candidate label with both modes gets an HTTP versus ID comparison.
Mapped Jena is compared independently to every candidate mode. The original
HDT comparisons are shown separately. A baseline adds comparisons against
later runs of the same mode. The transition table follows previously
budget-limited, OOM and timed-out IDs, including those that now hit
answer caps. Moving a case to a size cap may improve execution coverage
without adding a typed match.

A disagreement in **any** displayed pair writes the mismatch IDs and
mapping scope at the top of the report, emits a diagnostic and exits 1.
Malformed, duplicated or mixed-suite inputs fail before producing a
report. Retain the packs with the table for complete hashes and outcomes.

## Optional count and worker-peak evidence

The [count sidecar](counts.py) asks a narrower question. How many results
have a known final size, even if a later check prevented a typed digest?
It does not change any outcome or pair classification. Equal counts can
hide different terms or multiplicities.

```mermaid
flowchart LR
  subgraph Before
    P[Public pack] --> A[Typed agreement only on complete checked bags]
  end
  subgraph After
    R[Private samples and worker leaves] --> V[Bind to checked pack hashes]
    P --> V
    V --> K[Known result sizes or null]
    V --> M[Cumulative worker peaks by disposition]
    P --> A
  end
```

| Mode | Known totals | Cases omitted from the counts |
| --- | --- | --- |
| Embedded IDs | `ok`, `unsupported_bnode`, `oversized_rows`, `oversized_bytes` | Query failures, interrupted transfers and invalid answers |
| Jena | `ok`, `unsupported_bnode` | Both size caps can interrupt iteration. All other failures are also unknown. |
| HTTP | `ok` | No independent engine total is recorded. The sidecar omits all incomplete outcomes. |

The [embedded worker](src/main.rs) obtains the complete ID table before
checking its size and serializing terms. [Jena](jena/HdtReference.java)
sets its total only after draining the iterator. For either pipe worker,
the [body checker](run.py) parses the complete JSON and checks its binding
array length against the worker count before rejecting a blank node.
A failed or capped Jena stream supplies no independent total. The size
of an HTTP prefix cannot establish the final number of rows.

```sh
python3 "$w/test_counts.py" -v
python3 "$w/counts.py" extract "$public/candidate.json" "$candidate" "$public/candidate-counts.json"
python3 "$w/counts.py" check "$public/candidate.json" "$public/candidate-counts.json"
```

Use the same commands with a Jena pack and the corresponding raw campaign
directory. `extract` checks the private sample and cgroup ledger digests,
attempt order, worker segmentation and agreement with the primary pack.
`check` needs only public files. It verifies the pack digest, every
known-count boundary, agreement with typed counts, worker peak history and
recomputed summaries. To corroborate the extra sizes against their source,
repeat `extract` privately and compare the output bytes.

Each `row_counts` entry follows the exact mode outcome order in the pack.
An unknown total is null. A genuine empty result has count zero.
`known_rows` sums the known sizes and remains null if none are known.
`median_low_known_rows` uses the lower middle value for an even sample.
The typed columns include only primary `ok` cases. They measure digest
availability, which still requires a second engine for an independent check.

For each candidate mode the sidecar retains the budgets, one ready peak per
worker start, and a `memory.peak` sample per attempt in bytes.
`max_sampled_worker_peak_bytes` is the largest cumulative value seen for
that status. `raised_worker_peak` counts samples above the previous reading
on the same worker, starting from its ready reading.
`max_raised_worker_peak_bytes` takes the maximum over those increases, or
null if there were none. Earlier queries can account for an inherited
peak. None of these values measures memory attributable to one query. See
the [worker accounting notes](cgroup.md) for final post-reap measurements.
