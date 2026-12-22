# Streaming the 100 million row projection

The page journal reconstructed the **same grammar image** as both
primary F-runs-reverse builds. Construction peaked at 2.11 GiB RSS
here, down from 10.90 and 10.91 GiB. That reduction came with
435,275,336 bytes of surviving scratch. The bounded SPO check declined
after 666 seconds. Its separate fallback took another 1,401 seconds.

The four strip builders fit in 48,500,736 bytes of process RSS or less,
including their in-process SPO checks. All 24 ordered scans and 480
sample answers matched the independent raw sort's counts and 64-bit
folds. Smaller images did not predict cheaper lookups. Within each pair
of constructors given the same input length information, the smaller
image required more application bytes on the 120 sample reads.

These are five **single, fixed-order starts** on the retained input of
[the primary 100M matrix](../unified-scale-01/README.md). None ran
the primary query suite. Keep its broad proof timeouts and frontier
unchanged. Times below describe this run only.

```mermaid
flowchart LR
  subgraph Primary
    P[Retained SPO] --> T[Common sorting harness] --> B[Two starts per layout]
  end
  subgraph Supplement
    P --> R[Raw tuple sorts] --> A[Count and fold checks]
    P --> G[Grammar journal] --> D[Sweep declined] --> V[Full SPO fallback]
    P --> S[Four strip builders] --> C[Direct SPO comparisons]
    S --> W[24 scans and 480 samples] --> A
  end
  B --> M[Compare image digests]
  G --> M
```

## Scope and evidence

The driver consumed the primary systematic projection of 100,000,000
triples in 2,400,000,000 bytes. It retained the source's opaque 64-bit
IDs. The SHA-256 of these input bytes was
`722baf6b505e0d254ddd8a7bb37527e0cc46cc83adea6928734679b9511b381c`.
All image sizes exclude the external dictionary. The work is relation
construction and ordered ID access only.

The [registered procedure](../../vldb/unified/trial/field.md) and
[frozen Python driver](https://github.com/odysa/triplelight/blob/19fcc07dda04c7ce68752d0a5dfb8db0d4e92e72/bench/vldb/unified/trial/field.py)
ran on
the primary Linux x86-64 boot with four logical CPUs, one Rayon thread
and a 24 GiB process address-space ceiling. Each child had 1,800 seconds,
except the fallback with 3,600 seconds. From 03:56:23 to 05:03:11 UTC,
22 December 2026, the wrapper used 4,008 seconds at one-second clock
resolution. The 36 separate child clocks sum to 3,962.161 seconds,
including the failed attempt. The remainder includes wrapper work,
cache preparation and file verification. The driver required 10 GiB
available before each arm. The filesystem receipts show 15,281,258,496
bytes free before the run and 10,008,723,456 afterward. They do not
record the intermediate checks individually. The retained five images
and five scratch files account for 5,271,493,425 logical bytes. Free
space fell by 5,272,535,040 bytes over the run. Those numbers include
different overheads and need not be identical.

For each of the 35 named cold starts, the verifier checks page count
from file length and zero resident pages. It checks the 585,938 input
pages before each build, and the image pages before each complete scan,
the two grammar checks and each of four sample batches. The raw sort's
page state is unknown. Within each batch only the first request begins
at a verified cold file. Device and CPU caches remain uncontrolled.
The [report](report.json) preserves child wall and CPU times, RSS,
faults, I/O blocks, temporary space observations and exit codes. The
monitor took 383,774 temporary space samples at a nominal 10 ms
interval and included a final allocated-extent check in each peak. Shorter files may
escape sampling.

## Four strip layouts

All use a 256-row window and a 65,536-byte input buffer. Auto and
Monge know the input length. Online and Rolling choose boundaries as
input arrives. [Source](https://github.com/odysa/triplelight/blob/c3f2c7695dc0356112540527e99b0a22976bf1c7/bench/vldb/unified/adaptive/diagnostics/source.rs#L50-L149)
shows which clocks include writing, reopening and block verification.
Wall includes the complete row-by-row SPO comparison to the original
file. The worker flushes its sink before checking. No separate durability
barrier is timed. All four retained scratch files have length zero,
and all four sampled temporary peaks are zero.

| Builder | Index bytes | Build and write s | SPO check s | Process wall s | Peak RSS MiB |
|---|---:|---:|---:|---:|---:|
| Auto | 722,977,892 | 34.462 | 50.177 | 84.645 | 45.66 |
| Monge | 682,439,268 | 34.681 | 51.140 | 85.825 | 46.25 |
| Online | 765,719,756 | 35.799 | 44.520 | 80.324 | 27.71 |
| Rolling | 746,855,584 | 36.061 | 43.824 | 79.888 | 27.83 |

### Complete scans

Each image served 100 million rows in each of SPO, SOP, PSO, POS, OSP
and OPS order. Each pass opened 390,625 windows and made 6,204 directory
reads. In every pass the measured file reads and seeks both numbered
396,829. The directory and window bytes sum to one image, with no
reopened windows or repeated bytes. Linux storage counters match the
image size rounded up to 4,096-byte pages on each cold scan. The six
passes on one image read six times its length at the application layer.
Across all layouts the 24 scans returned 2,400,000,000 rows and read
17,507,955,000 application bytes.

| Builder | Sum of six process wall times s | Max queued rows | Max queue capacity bytes | Max scan RSS MiB |
|---|---:|---:|---:|---:|
| Auto | 335.015 | 1,587,774 | 42,217,472 | 44.73 |
| Monge | 335.035 | 1,581,452 | 64,423,936 | 49.77 |
| Online | 349.912 | 1,370,245 | 64,546,816 | 59.47 |
| Rolling | 364.091 | 1,137,699 | 76,060,672 | 71.71 |

The queue reports maxima over time separately for occupied rows and
[capacity of the heap and pending vectors](https://github.com/odysa/triplelight/blob/c3f2c7695dc0356112540527e99b0a22976bf1c7/bench/vldb/unified/adaptive/paged/read/merge.rs#L60-L75).
Reserved capacity can exceed resident memory. Rolling has the fewest
pending rows and the largest capacity in these maxima. These are
high-water marks, which need not coincide within a process or occur
in the same order. All six per-order clocks are in the report.

### Selective reads

For each of six orders, the first four registered ranks gave one
[query each](https://github.com/odysa/triplelight/blob/c3f2c7695dc0356112540527e99b0a22976bf1c7/bench/vldb/unified/adaptive/diagnostics/prefix.rs#L19-L49)
for exact membership, negative membership, a two-field prefix, that
prefix restricted to one final ID, and first match at a lower bound on
the second field. Negatives flip object bit 62. The 120 responses per
image contain 5,968,526 rows. Two prefix requests alone account for
5,950,794, the same 2,975,397 subjects in POS and OPS order.
These are access counts on four draws with substantial duplication.

| Builder | Application read bytes | Read calls | Decoded rows | Largest request bytes |
|---|---:|---:|---:|---:|
| Auto | 34,265,136 | 30,166 | 6,001,013 | 9,918,596 |
| Monge | 38,454,352 | 31,492 | 6,003,399 | 10,052,440 |
| Online | 49,155,520 | 34,018 | 5,994,560 | 11,856,608 |
| Rolling | 52,232,504 | 34,918 | 5,998,877 | 12,111,696 |

With known input length, Monge saves 5.61% of Auto's image bytes and
reads 12.23% more sample bytes. Without that information, Rolling saves
2.46% of Online's image and reads 6.26% more sample bytes. Both image
reductions come with higher maximum queue capacity. The six-scan wall
sums for Auto and Monge differ by only 0.021 seconds across more than
335 seconds. A single fixed order cannot identify a timing advantage.

## One identical image and a failed sweep

The grammar builder used 65,536-row blocks. Its 1,918,225,589-byte
image and both F-runs-reverse controls have the same four section sizes
and SHA-256, `cb81545e1606be1fce06c4a2316c858b530a9518c7586b8a4e74fd9bda2fab33`.
The new build recorded 189 runs, 435,275,336 bytes of scratch at exit
and a sampled peak of 435,281,920 allocated bytes. The difference
between allocated blocks and file length does not establish a transient
spill of that size.

| Child | Wall s | Peak RSS MiB | Outcome |
|---|---:|---:|---|
| Primary F-runs-reverse start 0 build | 96.234 | 11,166.05 | Image persisted |
| Primary F-runs-reverse start 1 build | 92.422 | 11,168.92 | Image persisted |
| Journal build | 109.068 | 2,163.31 | Identical image |
| Smaller sweep | 666.223 | 4,666.27 | Declined before row delivery |
| Point fallback | 1,400.776 | 4,666.30 | 100,000,000 distinct SPO rows verified |

The smaller sweep used a [256 MiB vector budget](https://github.com/odysa/triplelight/blob/e3fb10a31ad8f49b02e28e2bc20e8ffab5a00be9/bench/vldb/unified/radical/study/ingest.rs#L185-L231).
Its [admission check](https://github.com/odysa/triplelight/blob/e3fb10a31ad8f49b02e28e2bc20e8ffab5a00be9/bench/vldb/unified/radical/incidence/scan/mod.rs#L132-L177)
excludes the image and allocator slack. It exited with code 1 and the
specific message `SPO sweep declined`. The trace supplies no unique
reason for this refusal. The failed process remains in every verification
total. A wrong answer, crash or timeout would invalidate the registered
fallback. Here `verify-spo` visited the entire SPO relation in order,
compared each row and checked source exhaustion. Its internal logical
read counter was 293,310,493,464 bytes. Input file residency was
checked for the image, with no second cold requirement for the source
used in the comparison.

Both checks consumed 2,067.000 seconds together, taking overall child
wall time for the journal to 2,176.067 seconds. The separate raw sort for
the strip trials cost 64.584 seconds and peaked at 4,580.36 MiB. That
one-time reference charge sits outside all five construction clocks.

## What carries over from the primary matrix

The journal reproduces both primary F-runs-reverse images with lower
measured construction RSS and higher construction wall time. This tests
the combined builder and input path. It cannot isolate the contribution
of eliminating the common harness's sort.

The strip images are different layouts. Even the largest, Online, uses
28.01% fewer bytes than the primary E-anchors-fold image of 1,063,658,912
bytes. The smallest, Monge, remains larger than D-span at 591,775,560
bytes and G-build-ranked at 522,182,424 bytes. A and B measured
2,075,879,068 and 3,187,699,082 bytes. Their operation mixes and proof
requirements differ from this supplement.

The earlier ordinary proof timeout on F-runs-reverse start 1 and
all sixteen broad proof timeouts stay on the [primary ledger](../unified-scale-01/README.md).
Only A, B and C completed both proofs on both starts. A and B remain
on the primary frontier. No supplemental pass rescues an earlier proof.
This study does not evaluate SPARQL, a complete RDF store or a
100-million-row deployment of any revised strip policy.

## Independent replay

The portable [receipt map](CAPTURE.md) includes all 36 process outcomes.
The [auditor](../../vldb/unified/stream_audit/audit.py) reads only these
bytes and the pinned primary receipts. Neither the driver nor the native
programs are imported or run. From the repository root with Python 3.11
or newer and no third-party packages, run

```sh
python3 -B -m bench.vldb.unified.stream_audit | cmp - bench/results/unified-stream-01/report.json
python3 -B -m unittest discover -s bench/vldb/unified/stream_audit -t .
```

The data checks have three distinct scopes.

* The [raw reference](https://github.com/odysa/triplelight/blob/c3f2c7695dc0356112540527e99b0a22976bf1c7/bench/vldb/unified/adaptive/diagnostics/scan.rs#L53-L76)
  ran in a separate process. It sorted original triples by each of the six
  permutations, independently of the strip readers. It shared their
  digest code. The receipts retain every expected count and ordered
  64-bit fold. Each disk scan also checked strict order as it ran. The
  auditor compares all 24 complete results and all 480 selective
  responses with their corresponding sort results.
* The [independent Python check](../../vldb/unified/stream_audit/reference.py)
  recovers the first four sample ranks from seed 21764, matches their
  triples and all 24 prefix lengths to the primary packet and validates
  the negative transform. It reproduces 108 of 120 expected sample folds
  from those anchors alone, feeding SPO words in answer order and
  appending zero and the row count. Six multirow prefixes and six seeks
  on them require the recorded sort. Swapping the two fixed prefix fields
  must preserve those answers and their order.
* The capture omits the large source, images and scratch payloads.
  Replaying it checks the recorded image digest before and after reading,
  the length of each section, the final inventory and the complete
  process evidence. It does not independently read or re-sort those
  payloads. A 64-bit fold can collide. The primary study's separate
  SHA-256 checks apply only to its own proofs.

A separate check verifies every displayed numerical table row against
the report. The adversarial tests change each scan and each selective response
individually. They also exercise altered clocks, duplicate counters,
incomplete or incorrect references, host and input drift, image and
scratch identities, page residency, changed exit status and a false
fallback. No failed child is silently replaced.
