# WDBench acquisition and verification

## Population and machine

One x86-64 Linux server ran the entire comparison on one boot. The two
GCP machines stayed stopped. The derived-55-v1 graph is a mapped subset
of Wikidata. Its six immutable files total 26,451,598,094 logical bytes
(21.10 bytes per triple). This figure describes the input to the query
study. It excludes temporary files, the original dump and the cost of
building the store. This run provides no ingestion measurement.

Three stages reused the same query identities. Within each stage the
order was M–S–N for Rust IDs, followed by N–S–M for loopback HTTP. The
full roster uses the original manifest order. Each API used a fresh
process at the start of a sweep and after an abort. No query from the
two preliminary stages contributes a second observation to the timing
tables.

| Stage | Per arm and API | V3 available | Verified | Complete without V3 | Incomplete | Assignments |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Gate | 30 | 14 | 13 | 0 | 17 | 180 |
| Diagnostic | 82 | 49 | 37 | 7 | 38 | 492 |
| Full | 2,658 | 1,249 | 1,236 | 16 | 1,406 | 15,948 |

A sweep began with zero measured resident pages in the six store files.
Startup checks, earlier queries and worker restarts could warm them.
Device caches were uncontrolled. Cold-start measurements refer only to
that boundary. A steady-state warm sweep would need a separate protocol.

One client, four Rayon threads, disk mode and disabled statistics were
fixed across all runs. The cache allowance was 6,144 MiB. The query
budget was 1,024 MiB. Each worker's 12 GiB cgroup included file pages
with swap disabled. Startup had a 300 s allowance. Requests had a 60 s
timeout, 2 s grace, 100,000-row limit and 32 MiB response cap. See
[SERVICE.md](SERVICE.md) for restarts, missing observations and memory.

## What the clocks measure

The embedded IDs clock runs from parsing through result visits.
The HTTP clock covers the request through the capped response read.
Wall clocks are request intervals recorded by the driver. Driver time
includes gaps between requests. The outer bracket encloses the driver.
Both services use the same number of verified answers in their throughput
numerators. None of these clocks isolates scheduler time.

Each comparison uses the sum of native clocks on the intersection of
strict matches. Pairwise, within-API and six-way intersections coincide
here. A ratio above one favors the second arm. The p50, p95 and p99
columns give sorted observations at ranks 618, 1,175 and 1,224 for
the 1,236 matches. Each threshold uses exact integer nanoseconds before
rounding. Ties and strict 1.5× losses and gains remain explicit.
An absent duration is never filled with the timeout or zero.

The score retains every single omission. A slot outside the intersection
leaves the matched score unchanged. The registered contiguous check
removes the interval of at most ten original positions with the largest
sum of signed nanoseconds saved. This objective can differ from minimizing
the remaining ratio. The historical four are noncontiguous. The service
decomposition by outcome transition is exploratory.

## What the answer evidence establishes

The V3 primary reference compares row counts and typed multiset
commitments, preserving duplicates. The isolated-v1 convention limits
blank-bearing comparisons to at most one distinct blank label per row.
These checks cannot certify general blank-node isomorphism. Private
replay checked comparable exact counts, repeated typed commitments,
blank counts and every available reference. No comparable disagreement
was observed. Each full sweep returned 9,338,171 registered rows.
Another 336,802 rows per sweep have only the
[secondary check](secondary/NOTE.md).

Two primary references exceed the cap at 709,993 and 1,193,507 rows.
All eleven other missing primary answers hit the query memory limit
in all six sweeps. Thus 1,247 primary answers could fit the row cap.
Blank support, byte caps and memory can narrow that set further.

A separate reviewer reopened the 133 indexed files. It recomputed
45 agreement tables, 216 panel comparisons, 14,832 single omissions
and 12 interval checks. These are overlapping analyses of the same
observations. The campaign kept commitments in place of full answer
bodies. Neither replay can recover a discarded answer.

## Public replay boundary

The release excludes raw queries, answers, answer signatures, host
identifiers, binary traces and worker logs. The acquisition, residency
checks and equality of full typed commitments are private attestations.
The public run validates their projection and recomputes the score.
It cannot establish those attestations independently.

- `cases.tsv` fixes the manifest order, eligibility screens, earlier
  panels, primary coverage and historical outcomes. The earlier W4 X
  columns never supply timing observations.
- `sweeps.json.gz` holds a canonical JSON object. Each session has a
  name, a window and ordered samples. Window entries give driver,
  outer and region nanoseconds, segment count and peak bytes.
  Full sessions also include worker-event and segment summaries.
- Every sample starts with the one-based roster position, outcome,
  reference verdict, completed row count or null, and blank count.
  Gate and full records append native and wall nanoseconds, byte
  count and observed rows. Null means unavailable. Diagnostic samples
  append pairs of batch reason and posting event count.
- The public score represents a privately established equality class
  with the pair `[count, position]`. Equality within a class is an
  input. The replay checks count consistency but cannot infer typed
  equality from counts. Acquisition completion, empty dispute lists,
  zero worker stderr and the absence of paid-chain activity also come
  from the original review. The `with_event` field refers to paid
  chains. CRJ work appears in `dispatched_work`.
- `disclosure.py` lists the allowed fields, source and executable
  digests, measurement limits and label sets. `project.py` permits
  custodians of the restricted inputs to rerun the projection. It pins
  the original registration, inventory, primary reference and score,
  checks the raw commitments and requires an identical score before
  writing a new archive. Compression output may vary by zlib version.
- The public check verifies the compressed file and reconstructs the
  original score with SHA-256
  `8eb9f7153b78e9e6ef25943dc7edb7bf792fa5fd77ebc3556b97f2ff4e6765dd`.
  The score contains all strata, thresholds, omitted positions,
  transitions and service statistics.
