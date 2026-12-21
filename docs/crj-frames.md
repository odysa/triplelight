# Competitive reachability on retained adjacency frames

This opt-in experiment changes physical access under eager meeting. It uses the existing
retained permutations, directory and cache. It adds no disk index and changes no file
format. None of these switches is enabled by default.

## Architecture

Before, the traversal issued a general lower-bound seek for each next edge and each
list end. The scheduler tested both arrival tables for direct hits after every round.

~~~mermaid
flowchart LR
  A[Paired round] --> B[Forward and reverse search]
  B --> C[Seek at last plus one]
  C --> D[Directory and decoded block]
  B --> E[Arrival hash tables]
  E --> F[Direct hit or meeting]
~~~

After, the logical scheduler still consumes the same event stream. Each side has
one cursor, even with many suspended roots. The packed variant reserves extra bytes
before creating the larger cursor. A refusal keeps the ordinary probe. The shared
block position validates continuations for either kind of cursor.

~~~mermaid
flowchart LR
  A[Paired round] --> B[Forward and reverse search]
  B --> C{Exact previous row in frame}
  C -->|yes| D[Immediate successor or list end]
  C -->|no| E{Allowed predicate or continuation}
  E -->|yes| F[Checked packed columns]
  E -->|no or unsupported| G[Ordinary cached seek]
  B --> H{First posting still open}
  H -->|yes| I[Consumed prefix and resident membership]
  H -->|no| J[Arrival hash table]
  I -->|cannot certify| J
  B --> K[Direct hit from new arrivals]
~~~

## Scope and independent switches

Set TL_CRJ to meeting and select TL_CRJ_FRAME for one process. Unknown values select
the original access path. The trial runner also tests the unmodified main executable,
the candidate with CRJ disabled and its plain meeting scheduler.

| Selector | Change relative to the explicit control |
| --- | --- |
| control | Same physical operations and instrumentable order |
| advance | Reuse the exact previous row to advance within a checked block |
| direct | After the initial full check, test only the two new direct arrivals |
| range | Test the consumed root prefix using a bound, then resident membership |
| meeting | Combine advance, direct and range |
| packed | Combined policy plus packed access in eligible predicate frames |
| carry | Combined policy plus packed access only across a proven posting continuation |

Every demand, including a duplicate, updates a streaming digest in ordered diagnostics.
Events include direction, round, per-root work, the returned ID or end marker and
exhaustion. The digest also includes each fresh verdict and its proof kind. Timed
processes have no diagnostic log or digest. Each digest is meaningful only under the
same dictionary numbering and input order. An equal digest provides a strong check
on these observations but cannot establish SPARQL semantics independently. The
workload reference checks answers separately.

## Why the substitutions preserve eager paired proofs

**Exact successor.** Each retained order has strictly increasing, unique triples.
A resident next-row result is valid only if the saved position still names the
entire previous triple. Its immediate successor with matching prefix is the least
later neighbor. A different prefix proves the list ended. A displaced position,
missing successor or different posting returns no certificate and permits a seek.
A maximal ID has no successor. Suspending other roots cannot invalidate a checked
successor in an immutable snapshot.

**Direct hit.** The first pivot test probes both full arrival sets. Whenever the
scheduler continues, neither set contains its sought endpoint. One paired round
adds at most one value per direction. Only a new value equal to the sought endpoint
can therefore change the direct predicate. The original forward, reverse, other
certificate, exhaustion and meeting priorities remain unchanged. Another pivot
starts with both full checks again.

**Meeting.** Until a root leaves its first posting, its positive-length arrivals
are exactly the sorted neighbors consumed through its last value. The seed does
not count as an arrival. A real loop does. A larger key is absent, equality with
a bound nonzero ID is present, and a smaller key can be decided by exact membership
inside the resident block if its fences cover the key. Any uncertainty falls
back to the ordinary arrival table. The root is never expanded twice. Star
identity, missing terms, inverse direction, duplicate solution rows and failure
rollback remain with the existing logical engine.

**Induction.** At the start of a paired traversal both implementations have the
same demand and logical cursors. The successor rule returns the same next event,
so delivery has the same state transition. The direct and meeting rules preserve
every decisive test. Inducting over both directions, rounds and demands gives the
same answers, event order and proof kinds whenever the same plan completes.
Budget refusal can change the plan. The fallback discards the speculative result
and recomputes it. It does not inherit the completed-plan work bound.

For a posting whose first edge begins at zero-based block offset u and whose next
k positive events are consecutive edges, a resident cursor needs at most
1 + floor((u + k − 1) / 256) + D general seeks for k at least one. Each interior
block boundary can force one extra seek. D counts disrupted or unsupported
continuations inside blocks. A final end event costs at most one additional seek.
This is a physical operation bound. It gives no wall-time, read-volume or new
competitive guarantee. The forced packed experiment can issue more actual reads
even when it issues fewer general seeks.

## Packed reads and limits

The packed cursor keeps one inline scratch region per direction inside the same
boxed probe that the ordinary plan would create. It charges the extra retained
bytes before allocation. The existing root tables and decoded cache are still
present. Diagnostics have a fixed-size streaming state. Charged query bytes,
process high-water RSS and compressed payload bytes measure different resources.

Only complete 256-row V5 blocks whose adjacent fences share the predicate are
candidates. The predicate column must be constant and the other two widths at
most 32 bits. The loader checks CRC32C, lengths, bases, arithmetic, nonzero IDs,
strict order and the final directory fence before exposing a row. Comparisons
undo any ID tag rotation. Probing reads individual packed positions without
materializing an array of decoded triples. Verification still visits all 256
positions. Unsupported geometry may require a second, ordinary read. Checksum
failure fails the read and never restores a stale view.

The carry arm additionally requires an observed final row and the immediately
following fence to belong to the same posting. These guards rule out most new
and interrupted lists. The forced packed arm can repeatedly bypass the decoded
cache for short probes. Both arms deliberately retain this cost in the record.
Legacy formats, absent physical orders and dirty overlay orders take the ordinary
probe path. All selector settings are process-local and opt-in.

## Synthetic replay

The frozen fixture includes disjoint and overlapping stars, lexically interleaved
neighbors, inverse closure, star identity, mixed direct hits, empty roots, short
ordered and strided lists and interrupted root revisits. Sizes 512, 4,096 and
16,384 yield 36 cases on 177,152 triples. Lexical alternation encourages point
lookups but cannot force a particular physical order. The generator computes
typed answer bags and their orders by an independent one-direction fixed point.

On Linux, copy the driver tree under bench/vldb into an otherwise empty directory.
Supply two directories containing triplelight with the server feature and the
embedded wdbench-ids worker with the spool feature. From that empty directory run

~~~sh
bash bench/vldb/crj/frame_trial.sh ../crj477 ../stride1
~~~

The driver builds one graph, verifies it, and runs 1 and 32 MiB diagnostic
passes on both interfaces. It times only 32 MiB. Two rotations of a mirrored
schedule each use one warmup and three measurements per worker and query.
A fresh worker is a new process. The script does not clear the OS cache. The
matched comparison is between arms of the candidate. The reference build
is historical b1cd6174. The [same-boot GCP results](crj-frames-gcp.md)
include the HTTP tail regression and the matched pressure failures.

## Local controls and negative results

The [ledger](../bench/results/crj-frames/) contains separate runs from a
shared Apple Silicon host. These order checks use an intentionally expensive
digest. Per-attempt nanoseconds and failed attempts are retained. They do
not establish wall-time speedups, tail improvements or a production default.

The four real-graph cases replace the original SELECT * with a global COUNT(*).
A single read-only embedded worker had 1,024 MiB of query memory, 128 MiB
of index cache, one thread, a 60 s timeout and a one-row output limit on the
1,253,567,798-triple graph. These are derived scalars. They do not exercise
the original projected bags or HTTP. Each value is compared with the
cardinality of the [independently computed HDT bag](../bench/results/crj-reference/independent-v1.json).
Across the baseline, two pilots and the final worker, all 68 checks agreed.
All 15 ordered runs for each query agreed on the digest. The two historical
measurements per query predate the digest.

| WDBench source | Count | Input rows | Pairs | Events | In-frame advances | Proven list ends | Packed reads | Carry reads |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| c2rpqs/124 | 0 | 2,717 | 28 | 1,092 | 616 | 354 | 467 | 0 |
| c2rpqs/127 | 10 | 21,252 | 72 | 1,748 | 990 | 567 | 743 | 0 |
| c2rpqs/234 | 9 | 1,230 | 1,176 | 358 | 279 | 72 | 79 | 0 |
| c2rpqs/143 | 709,993 | 15,207,731 | 413,014 | 647,158 | 391,433 | 143,736 | 232,842 | 306 |

An advance can itself prove an end. The final combined policy on c2rpqs/143
replaced 60.5% of general seeks without reducing logical work. Of 37,291
first-posting questions, 18,315 were resolved by the upper bound, 16,483
by resident membership and 2,493 by the ordinary table. The forced packed
policy reread many frames. In the packed pilot it spent 765 ms in probe calls
versus 275 ms with the combined decoded policy. In the final run the
corresponding diagnostics were 855 and 362 ms. The forced policy bypasses
cache reuse and repeats full-frame validation. These read counts measure
requests to the file layer and do not reveal physical device I/O.

Carry limited raw loads to 306 but served only 14,766 advances and 12
point tests from compressed bytes on the large case. Both packed policies
charged 4,560 extra retained bytes on this build. The combined decoded
policy charged the same 1,007,439,464 bytes as its control. The two
cursor policies still maintain every visited vertex in the ordinary tables.

The first two embedded smoke suites used a smaller, 30-case historical
fixture. Their independent answer manifest is preserved. The final
36-case fixture adds alternating ranges because the original long lists
rarely exercised packed point membership. At size 16,384, carry answered
16,128 such checks on the interleaved miss, using 126 raw reads. It issued
none on the short controls. Both the preview and final workers, tested
over both interfaces, completed 360 of 360 attempts per interface with
32 MiB. At 1 MiB they each completed 316 of 360, including eight ordinary
fallback completions. Each retained 44 memory limits. All non-time counters
and results agreed between the two interfaces within each build and cap.
The local smoke controls use different historical workers across interfaces,
so timing comparisons between them would be inappropriate.

For offline replay with no database, run

~~~sh
python3 -B bench/vldb/crj/frame_ledger.py bench/results/crj-frames \
  | cmp - bench/results/crj-frames/review.json
~~~

The replay regenerates the 36-case fixture, checks the historical
30-case manifest, validates the worker logs, and recomputes each scalar
signature. Supply --source with the pinned WDBench checkout to verify
the derived query text as well. To run a new bounded order check with an
existing local store, use an unused result filename and, for example,

~~~sh
python3 -B bench/vldb/crj/reference/frame_probe.py \
  "$store" "$source" "$worker" "$result" --policy carry --verify-order
~~~
