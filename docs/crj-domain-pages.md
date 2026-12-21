# Two-sided bitmap rank for endpoint domains

This experiment changes the temporary subject-to-label column of
[the endpoint-domain producer](crj-endpoint-domains.md). It leaves the
on-disk permutations, the greedy-order eligibility checks and the CRJ
scheduler unchanged. All new modes are opt-in.

```mermaid
flowchart LR
  subgraph Before
    P[Label scan] --> H[Hash occupied 256-ID pages]
    H --> C[16-bit label code]
    C --> M[Label mask]
  end
  subgraph After
    E[Bounded PSO seeks] --> D{Exact span fits?}
    D -->|yes| S[512-ID pages with shared boundaries]
    D -->|no| A[Original sparse pages]
    L[Label scan] --> S
    L --> A
    S --> R[Subject ordinal]
    A --> R
    R --> V{Width and charge permit?}
    V -->|yes| B[Guarded byte and exception rank]
    V -->|no| W[16-bit label code]
    B --> Y[Label mask]
    W --> Y
  end
  M --> Q[First-use CRJ tests and witness replay]
  Y --> Q
```

Set `TL_CRJ=meeting TL_CRJ_FACTOR=1` and choose a single
`TL_CRJ_DOMAIN` in a fresh process. All four modes use the same
first-use decision masks.

| Mode | Subject directory | Endpoint code |
|---|---|---|
| `bits` | Hashed | 16-bit |
| `span` | Adaptive span | 16-bit |
| `byte` | Hashed | Adaptive byte |
| `packed` | Adaptive span | Adaptive byte |

## Ordinal invariants

For a sorted stream of distinct labeled subjects, partition raw IDs
into aligned pages of 512. Include RDF kind bits. Let the directory
budget be the byte charge of the original hashed layout. If the span
of all keys cannot fit, retain the hashed representation. A seek at
the first excluded page proves this case before allocation. Otherwise
binary search for the highest occupied page. A successful lower-bound
probe jumps to the returned key's page. A miss lowers the exclusive
upper limit. When the limit exceeds the largest representable page,
use a conceptual past-the-end bound without forming an overflowing ID.
The proof needs the snapshot's ordered seek contract and makes no
assumption about the assignment of term IDs.

The dense charge for a span of `p` pages, including holes, is
`64p + 4(p + 1)` bytes. A nonempty page shares its end offset with
the start of the adjacent page. For a present key at bit `b`, its
zero-based ordinal is both

* the page start plus the number of set bits strictly before `b`, and
* the exclusive page end minus the number of set bits at or after `b`.

Both expressions follow by partitioning the set bits at `b`. The
forward expression handles the lower half, the reverse expression
handles the upper half. At most four words need population counts.
Empty pages fail the membership test before their offsets can affect a
result. The offset limit follows from the planner's 32-bit row bound.

At most 127 distinct labels allow a byte with seven payload bits and
a guard bit. Singleton ranks run from 0 to 126. Payload 127 selects a
complete 128-bit exception mask. Every 64 codes, store the count of
earlier exceptions in a 16-bit checkpoint. The exception ordinal is
this checkpoint plus the count of earlier escapes within that block.
Mask off guard bits before counting escapes. At most 32,640 masks are
allowed in either layout. Any refusal discards the entire stage and
returns control to the existing evaluator. The worst-case byte charge
for `n` label edges is `n + 2 ceil(n/64)` plus the unchanged mask
allowance. A 128-label palette or insufficient savings keeps wide codes.

## Resource ablation on WDBench

The [local ledger](../bench/results/crj-domain-pages/) covers the
original `c2rpqs/133`, `132` and `129` requests on the verified
1,253,567,798-triple store. They were selected because each reached
the same endpoint operator in [the earlier run](crj-endpoint-domains.md).
The engine commit is `d1be4deae7ac13b1e9ff682b98824f8d367d9a57`.
These embedded Rust ID and loopback HTTP diagnostics used one thread,
a 128 MiB cache, a 30 s timeout, at most 512 output rows and 1 MiB
of answer bytes on a shared Apple Silicon host. This is a study of
correctness, work and reservation limits. It excludes timing claims.

| Mode | Directory B | Codes and checkpoints B | Total producer request B | 128 MiB | 16 MiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| `bits` | 28,866,832 | 6,165,050 | 36,078,522 | 3/3 | 0/3 |
| `span` | 12,285,496 | 6,165,050 | 19,497,186 | 3/3 | 0/3 |
| `byte` | 28,866,832 | 3,178,855 | 33,092,327 | 3/3 | 0/3 |
| `packed` | 12,285,496 | 3,178,855 | 16,510,991 | 3/3 | 3/3 |

Completion counts hold separately for both interfaces. The directory
asks for storage for 514,011 pages plus 1,048,576 hash slots on the
original plan. Twenty lower-bound seeks identify a span of 180,669
larger pages. The label scan sees 3,082,525 edges for 3,082,430
subjects with a palette of 114 labels. Ninety subjects need exception
masks. Every producer also reserves 1,046,640 bytes for mask capacity,
a group buffer and two rows. The two substitutions save 16,581,336
and 2,986,195 bytes independently, or 54.24% together. The table
measures precharged capacity. It does not measure process RSS,
on-disk storage, or the whole query.

| WDBench ID | Witness rows examined | Distinct pivots | Output rows |
| --- | ---: | ---: | ---: |
| 133 | 3,090,498 | 532 | 234 |
| 132 | 2,969,038 | 494 | 198 |
| 129 | 2,903,812 | 483 | 189 |

All 30 completed responses agreed with the independent
[HDT answers](../bench/results/crj-reference/independent-v1.json)
including duplicates. The replay also checks ordered output and the
non-time execution counters between interfaces. At 128 MiB all
four policies matched the order of demanded pairs and the full
traversal trace. Each receipt retains the digests only. With tracing
enabled the largest separate CRJ charge was 383,488 bytes.

At 16 MiB the trace was disabled to isolate memory pressure. Only
the joint layout fit, with a separate CRJ peak of 95,744 bytes.
The other 18 attempts refused the producer reservation before
starting a search. The ordinary fallback then reached its own
memory limit. Elapsed time cannot compare arms with different
completion sets. These three related cases do not establish corpus
coverage or automatic admission.

## Synthetic and interrupted controls

A separate generated graph tests ten families at sizes 16, 129 and
512. Seven policies include ordinary execution, the older binary
running `bits`, the candidate's `scalar` mode and its four directory
and code variants. Both interfaces used one thread, 32 MiB of cache
and a 10 s timeout. At 32 MiB of query memory, 420 of 420 attempts
agreed with the independent closure. At 1 MiB, 414 of 420 agreed.
Only ordinary execution reached the limit on `multi-512`,
`inverse-512` and `empty-512` in each interface. Both interfaces
matched in result status and operator work. Repetition of the same
fixture does not constitute independent evidence of coverage.

The first synthetic HTTP launch lacked the server feature on the
candidate. The archive retains both completed 30-case controls,
the interrupted manifest, the startup diagnostic and the failed
binary's hash. The complete replacement run used a build with
`--features server` and a new output directory.

## Replay

~~~sh
p=bench/vldb/crj
r=bench/results/crj-domain-pages
python3 -B "$p/domain_page_ledger.py" "$r" | cmp - "$r/review.json"
python3 -B -m unittest discover -s "$p" -p test_domain_pages.py
TL_CRJ=meeting TL_CRJ_FACTOR=1 TL_CRJ_DOMAIN=packed \
  cargo test --locked --features server,async --test query reachability::endpoint_sets
~~~

For fresh private receipts on the pinned store, supply its directory
as `store`, the WDBench checkout as `source` and a fresh directory as
`out`. Build the HTTP worker with `--features server` and the ID worker
from `bench/vldb/wdbench` with the `spool` feature. Run serially.

~~~sh
for cap in 128 16; do
  for mode in ids http; do
    if test "$mode" = http; then binary="$http"; else binary="$ids"; fi
    python3 -B "$p/domain_pages.py" "$out/$mode-$cap.json" \
      --store "$store" --wd "$source" --binary "$binary" \
      --mode "$mode" --memory-mb "$cap"
  done
done
~~~
