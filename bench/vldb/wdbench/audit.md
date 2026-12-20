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
