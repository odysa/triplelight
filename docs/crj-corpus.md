# Where competitive reachability joins can matter on WDBench

The observer found **10 eligible queries among 2,658** on the 1,253,567,798-triple
snapshot. Nine produced complete answers under the standard limits. Those nine
accounted for 13.90% of successful embedded execution time and 13.12% of
successful HTTP time on the frozen control. Their share falls sharply when the
denominator includes the entire job.

The [completed matrix](crj-corpus-matrix.md) now includes all six
policies on both interfaces, the two frozen controls and the observer.
The [tables](vldb/corpus-tables.md) include all failure classes and
lower bounds on changes outside the eligible set.
[The summary](../bench/results/crj-corpus/summary.json) has no outstanding
sweeps. One pass per arm measures coverage and latency distributions.
It does not estimate a causal speedup.

## Design

```mermaid
flowchart TD
    subgraph Before
        S[Worker samples] --> P[Typed result pack]
        G[Controller log] --> L[Start and finish markers]
        O[Dispatch log] --> R[Eligible batches]
    end
    subgraph After
        I[Gate and full archives] --> V[Check transfer, worker and settings]
        V --> A[Ordered typed outcomes, clocks and worker segments]
        L --> T[Restart inclusive job clocks]
        R --> C[Freeze cohort before candidates]
        A --> B[All attempts on one Linux boot]
        T --> B
        C --> B
        J[Derived Jena and HDT answers] --> M[Check every available typed digest]
        B --> M
        M --> E[Coverage, failures and paired timing by cohort]
    end
```

The [WDBench runner](../bench/vldb/wdbench/README.md) uses the original
five-family order and the `derived-55-v1` mapping. The full manifest starts
`29e281fe`, the store manifest `6dba55f2`. Each worker checks cardinality
before serving its first request. VM hardware was GCP `n2-highmem-4` with
a zonal SSD. Every receipt binds the Linux boot hash, kernel, exact worker
binary, source revision and controls. The baseline is the main snapshot
`8627e703` frozen for this campaign. The embedded observer is `25b1457a`.
The full policy matrix uses `83c9f768`, the same executables as the
[synthetic training experiment](../bench/results/crj-training/campaign.json).
Later changes to main require a fresh comparison.

Each worker has four Rayon threads, a 6,144 MiB cache, a 1,024 MiB query
budget and a 12,288 MiB cgroup v2 limit with no swap. Statistics are off.
The timeout is 60 seconds with a two-second client grace. Requests ask for
the full answer. The checker accepts at most 100,000 rows and 32 MiB.
Controller and checker memory are outside the worker cgroup. A new process
opens its own cache. The kernel page cache persists across processes and jobs.
These coverage sweeps mix first and repeated reads and do not establish
separate cold-cache or steady-state performance.

## Control results

| Measure | Embedded Rust IDs | HTTP |
|---|---:|---:|
| Submitted | 2,658 | 2,658 |
| Typed completions | 1,211 (45.56%) | 1,211 (45.56%) |
| Memory limit | 751 | 752 |
| Row cap | 645 | 116 |
| Byte cap | 1 | 531 |
| Blank nodes outside checker scope | 44 | 44 |
| Timeout | 6 | 4 |
| Worker starts | 1 | 532 |
| Max worker cgroup peak in bytes | 12,884,901,888 | 8,144,588,800 |
| Worker OOM kills | 0 | 0 |
| Successful p50 / p95 / p99 in ms | 2.235 / 669.096 / 5,117.980 | 13.356 / 774.453 / 3,728.806 |
| Successful clock sum in seconds | 330.417 | 353.084 |
| All request wall clocks in seconds | 2,700.084 | 2,710.783 |
| Whole job in seconds | 2,796 | 5,547 |
| Submissions per second over the whole job | 0.950644 | 0.479178 |
| Typed completions per second over the whole job | 0.433119 | 0.218316 |

The two interfaces returned identical typed digests on exactly the same 1,211
queries, covering 8,880,047 rows and 110 empty bags. Cross-interface agreement
can miss a shared bug. The same-variant Jena gate independently matched all
13 jointly typed cases on each tested interface. An independent HDT traversal
matched all nine jointly typed eligible queries and all 22,082 rows on both
interfaces. It produced 709,993 rows for `c2rpqs/143`, which timed out on
both baseline interfaces. Even instantaneous execution of that intact query
would exceed the standard row budget. A later [independent replay](crj-corpus-matrix.md#population) now covers
all 1,211 typed completions in every sweep.

The embedded clock spans parsing, planning, execution and ID visitation.
Typed export follows this clock. HTTP includes the new loopback connection
through the final response byte. Nearest-rank percentiles use only complete
answers. The request wall clock includes the supervisor exchange and
excludes process startup and client checking. Whole-job UTC markers have
one-second precision and include all restarts, client checks and final archive
creation. The 531 HTTP byte overruns each triggered a fresh process. Several
other costs also lie outside request clocks, so the difference between clock
sums cannot isolate the restart cost. An embedded row-cap failure can
report a complete cardinality without exporting the full typed answer.
The 645 such failures total 3,353,813,524 rows. Across modes, 529 embedded
row caps became HTTP byte caps. All failure pairs remain in `ids_vs_http`.

## Opportunity and limits

The [static cohort](../bench/results/crj-reference/static.json) had 17
candidate queries and 11 controls. Seven candidates hit memory limits
without recording an eligible batch. They were `c2rpqs/6`, `/152`, `/217`,
`/273`, `/304`, `paths/152` and `paths/201`. All 10 eligible cases came from
the 539 `c2rpqs` queries. None of the 660 `paths` queries showed an eligible
batch. Failure before the hook can hide a potential dispatch. The cohort
describes one execution plan at one budget.

Ten batches held 27,227,058 candidate rows and 416,443 distinct pairs summed
within batches. One query, `c2rpqs/143`, contributed 413,014 pairs (99.18%).
Four other batches, `c2rpqs/125`, `/129`, `/132` and `/133`, had about 5,966
rows per pair together. This skew motivates measuring both reusable traversal
work and the cost of producing rows that never survive the path filter.

For a baseline time $T$ and selected time $S$, define $f=S/T$. Replacing
only that interval by an $r$-fold faster interval gives

$$
  A(r) = \frac{T}{T-S+S/r}, \qquad A(\infty) = \frac{1}{1-f}.
$$

The calculation holds every other cost and outcome fixed. It removes the
entire selected request, including work outside reachability. It is an
optimistic sensitivity analysis for this narrow intervention. A change in
producer plan, worker lifetime, cap outcome or cache state breaks that
assumption.

| Time removed | Embedded $S/T$ | Embedded ceiling | HTTP $S/T$ | HTTP ceiling |
|---|---:|---:|---:|---:|
| Nine complete eligible clocks over all complete clocks | 45.927 / 330.417 s | 1.1614× | 46.326 / 353.084 s | 1.1510× |
| All ten eligible request wall clocks over entire job | 106.221 / 2,796 s | 1.0395× | 106.395 / 5,547 s | 1.0196× |

The second row includes the timeout, so it keeps the cost of unsuccessful
requests visible. The `sensitivity` fields in each full result reproduce
both calculations. The time model differs from the
[logical event guarantee](crj-theory.md).

## Replay

From the repository root, use Python 3.11 or later. The verifier needs no
store, query checkout or network connection.

```sh
c=bench/vldb/crj
r=bench/results/crj-corpus
python3 -B -m unittest discover -s "$c" -p test_corpus.py
python3 -B "$c/corpus.py" "$r" --verify "$r/summary.json"
python3 -B - "$r/summary.json" <<'PY'
import json, sys
full = json.load(open(sys.argv[1]))["full"]
for mode in ("ids", "http"):
    for scope, row in full[f"full-crjmain-{mode}-base"]["sensitivity"].items():
        total, removed = row["total_ns"], row["removed_ns"]
        print(mode, scope, removed / total, total / (total - removed))
PY
```

Add `--complete` to require all 12 full candidate runs. Add `--jena PACK`
to compare a complete, audited same-variant Jena pack from the same Java
worker and heap as the gate. `--rows TAG` prints all 2,658 cases of a
candidate comparison in TSV format, including every failure, regression
and unpaired outcome. Positive paired deltas mean slower responses.
Latency comparisons only include identical complete typed answers.
The report separates active cases and every other query, with status
transitions for both groups. It checks all available typed digests and
known row counts across arms, even when the baseline failed. A mismatch
makes the command fail after emitting the report.

The gzip files contain allowlisted JSON. The digest in `packs_sha256` covers
the uncompressed bytes. The existing WDBench checker verifies the exact
order, settings, statuses, worker segments and typed evidence. The
[packer](../bench/vldb/crj/corpus_pack.py) additionally checks all members
against the transferred archive, remote digests, worker install record,
timestamps and policy flags. Its input directory holds one extracted
folder per tag, the matching `.tar.gz`, `.log` and `.verified` files plus
`LABEL.install` and `LABEL.installed`. The latter pair binds installed
binary checksums to the source revision and build archive digest. The
publication omits query text, terms, machine identifiers and private paths.
Cross-checking these digests detects accidental substitutions. It cannot
attest to unrecorded work on the machine.

```sh
python3 -B "$c/corpus_pack.py" "$private" "$out" \
  gate-crjmain-both-base full-crjmain-ids-base \
  gate-crjobserve-ids-observe full-crjobserve-ids-observe \
  full-crjmain-http-base gate-crj1-both-meeting gate-crj1-both-paired
python3 -B "$c/corpus.py" "$out" > "$out/summary.json"
```
