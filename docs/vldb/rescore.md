# Independent checks for every full WDBench run

The [Table 4 comparison](README.md#rescoring-the-four-full-wdbench-runs)
freezes four historical runs and their common completed cases. The
[full replay](rescore_full.py) checks each eligible run separately, so
a new binary can finish a different set of queries. No trial is
rerun. A reference added later can increase the number of verified
answers without changing a completion, failure or latency.

## Run it

From the repository root, use the supplement named in the
[reference ledger](README.md#rescoring-the-four-full-wdbench-runs).
Omit `--answers` once `bench/results/wdbench-hdt-tail/answers.json`
is installed. The tests need no new artifacts.

```sh
python3 -B -m unittest docs.vldb.test_rescore_full
python3 -B -m docs.vldb.rescore_full --answers /path/to/answers.json
python3 -B -m docs.vldb.rescore_full --answers /path/to/answers.json --large /path/to/large
```

By default the script reads the [published CRJ
packs](../../bench/results/crj-corpus). Use `--published DIR` to read
another directory of public packs, or `--large DIR` for private,
verified transfers. Each invocation emits JSON on standard output.
A disagreement, an invalid answer or a rejected input causes a nonzero
exit. Disagreements appear in the report. A broken archive fails before
the script prints any comparison.

```mermaid
flowchart TB
  subgraph earlier["Table 4"]
    Four[Four archived logs] --> T[Assert identical completed keys]
    T --> Old[Check the fixed common set]
  end
  subgraph replay["Independent replay per full job"]
    CRJ[IDs and HTTP] --> C[CRJ archive audit]
    WD[Owned, IDs and HTTP] --> D[Result interface audit]
    C --> A[2,658 ordered attempts with wall clocks]
    D --> A
    A --> B[Typed completion with result clock]
    A --> I[Incomplete status]
    B --> M[Compare count and typed multiset digest]
    I --> N[Compare a known size separately]
    I --> U[Keep unknown size]
  end
  J[Mapped Jena and HDT references] --> Old
  J --> M
  J --> N
  K[Single blank reference for /526] --> N
```

## What enters the denominator

Each entry uses the [same frozen full
schedule](../../bench/vldb/wdbench/owned_protocol.py), one request per
case in the original order. Every attempt has a positive wall clock.
Every complete typed answer has a positive result clock no greater than
its wall clock. Keep all 2,658 attempts including failures. The
[reader](full_logs.py) accepts these layouts.

| Raw location under `--large` | Protocol | Identity checks |
|---|---|---|
| `crj/full-crj*.verified` | [CRJ](../../bench/vldb/crj/corpus_pack.py) | Installed package, binary, query manifest, boot and time window |
| `wd1/full-crj*.verified` and `wd1/full-fresh1-*.verified` | CRJ | Local install record, installer and both workers in the pinned build package |
| `wd1/owned1-full-*.verified` | [Three interfaces](../../bench/vldb/wdbench/owned_audit.py) | Driver, installed worker and frozen one-arm schedule |
| `wd1/wdrel-*/full-*.verified` | [Release panel](../../bench/vldb/wdbench/owned_releases.py) | Deployment binding, settings, release map and worker for the scheduled arm |

Raw inputs need the matching archive, extracted files and build or
deployment receipts. For the local CRJ install the parent of `large`
also supplies `wd1-install`, `LABEL.ready` and `LABEL.tar.gz`. The
reader checks transferred bytes against the extracted records.
Unverified directories, gates, label studies, timing subsets, calibration
runs and shared-worker mirrors do not enter. Public packs use the
same job names with `.json.gz` in place of `.verified`. Keep
`wdrel-<24 hex digits>` as an enclosing directory and preserve
`owned1-` for a standard three-interface job. Public replay checks
the projected evidence and cannot authenticate a missing private
transfer independently.

The result identifies the worker revision, binary hash, boot hash,
interface, policy and recorded settings. Use the boot hash only within
the same protocol. The CRJ receipt hashes the boot UUID without the
file's trailing newline. The three-interface driver hashes the file
including the newline. The observer job has `diagnostic=true`. Its
instrumented measurements remain separate from ordinary jobs.

## How to read a result

Read one job at a time. Never sum rows across interfaces, policies,
nodes or retries. Draw no inference about the unverified requests from
a match, or about the rest of the corpus from the cases with timings.

* `attempts` is the sum of `typed.queries` and the status counts in
  `incomplete`. No incomplete case enters either latency distribution.
  `assigned_wall_ns` sums the attempt walls including failures. It
  excludes worker startup and other time between attempts.
* `typed.queries` includes matches, disagreements and completions
  lacking an ordinary reference. `matched` requires both the exact
  row count and a digest over the sorted typed multiset, retaining
  every repeated row. Empty answers contribute one query and zero
  rows. `matched_by_source` partitions the matched queries and rows.
  `cases_sha256` hashes each ordered case list using
  [the ledger encoding](../../bench/vldb/wdbench/audit_pack.py).
* `clock_ns` gives nearest-rank p50, p95 and p99 for that entry's
  own cases. IDs, owned results and HTTP measure different work.
  Same-sized sets can have different members. Match the ordered case
  hashes before comparing quantiles, and retain the failure table.
* `count_only` is a subset of incomplete attempts. It records complete
  embedded counts reported on a row or byte cap or a rejected blank
  node. Truncated HTTP bodies and aborted workers supply no count.
  A count agreement earns no credit for a typed answer.

### Independent references and overlap

Jena on the mapped graph supplies 1,065 ordinary references. The
earlier HDT set has 16, including `c2rpqs/234` already covered by
Jena. Confirm that the two answers agree and credit Jena once. The
supplement has 158 entries. Its 18 controls must reproduce previously
known answers. Its new cases comprise 138 previously uncovered
completions and two additional challenges. Selection used prior
completion and reference availability. The 138 are a retrospective
correctness check.

| Exclusive source | Available ordinary references | Matched per Table 4 job | Matched rows per job |
|---|---:|---:|---:|
| Mapped Jena | 1,065 | 1,065 | 8,201,720 |
| Earlier HDT after removing the overlap | 15 | 8 | 22,073 |
| Additional HDT cases | 138 | 138 | 656,254 |
| `c2rpqs/464` | 1 | 0 | 0 |
| Total | 1,219 | 1,211 | 8,880,047 |

`c2rpqs/464` has an independent 15,953-row answer. The four archived
jobs hit the memory limit. A later run gets credit only on matching
the entire typed bag.

`c2rpqs/526` is separate. Its independent evaluator found 1,193,507
rows, one distinct blank node and one occurrence in a result cell.
The unique renaming of that blank to `b0` permits a separate
normalized digest. This argument establishes no general blank-node
comparison procedure. The full protocol caps answers at 100,000
rows and 32 MiB and rejects blank-node terms. The archived ID jobs
reported the correct size before rejecting the result. The HTTP jobs
crossed the byte cap and have no accepted size. The 44 cases per job
reported as `unsupported_bnode` are separate from `/526`, which
stopped at a cap. A comparison that raises limits and normalizes
blanks would be a different experiment.
