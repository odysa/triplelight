# Consecutive POS references as one OSP read

This opt-in experiment measures the price of reconstructing POS from a
shared OSP relation. A memory win can increase the bytes and calls needed
for each probe. We separate two mechanisms. A [checked subject
lane](packed-donor-carry.md) avoids repeating a donor decode. A group of
adjacent references can also use one physical read. Both techniques have
precedents in buffering and coalescing. The experiment tests their
composition with RDF order conversion, integrity checks and a fixed read
budget. It establishes no general performance or novelty claim.

## Protocol and data flow

The first two columns of the requested POS prefix are constant. Only a
complete logical block inside the selected span may use the projected
subject lane. File formats and ingestion are unchanged. Set
`TL_PACKED_TAIL=stream`, `TL_PACKED_LAYOUT=adaptive` and
`TL_PACKED_SOURCE=all` on a query process. The three arms are as follows.

| `TL_PACKED_DONOR` | Reads | Reused state |
|---|---|---|
| unset | One request per reference | None |
| `carry` | One per reference | A certified suffix |
| `run` | One per bounded group | A certified suffix and adjacent raw bytes |

Before grouping, the verified continuation could save a donor while still
issuing a positional read for the remaining bytes at each rank.

```mermaid
flowchart LR
    P[POS span] --> R[One reference]
    R --> C[Optional verified suffix]
    C --> O[OSP positional read]
    O --> V[Check both input and output]
    V --> R
```

After grouping, the POS reader supplies only complete, consecutive,
CRC-checked descriptors in the current selection and physical POS read.
The series owns the file, encoding, key and both forms of reuse.

```mermaid
flowchart LR
    P[Selected POS span] --> D[Bounded logical lookahead]
    D --> S[Series]
    S --> G[Plan contiguous OSP interval]
    G --> B[Bounded raw bytes]
    S --> T[Optional proven lane]
    B --> V[Authenticate required bytes per rank]
    V --> O[Validate order and logical fences]
    T --> O
    O --> E[Emit checked IDs]
    O --> T
    V --> M[Mixed lane]
    M --> F[Ordinary checked decoder]
    E --> W[Work counters]
    F --> W
```

The wire reader accepts adjacent full two-donor references with matching
skip, logical prefix, physical overlap, lengths and CRCs. A group ends at
a selection boundary, new POS read, nonreference, broken seam, 16 logical
ranks or 12,342 actual OSP bytes. Planning cannot authorize a lane. Each
rank authenticates both complete compressed donors before decoding or
uses the earlier certificate for the first one. A mixed donor invalidates
the projected result and the ordinary reader validates and decodes both
inputs again. A checksum or ordering error fails the operation. Unchecked
lookahead never emits rows. On failure callers must discard buffered and
partial output. Cancellation checks remain at the original logical ranks.
A cancelled operation can have read ahead within the current bound.

The raw payload borrows at most 12,342 bytes from the existing 256 KiB
coalescing budget. Full posting scratch remains at most 290 KiB on a
shared index. A short span can reserve 12,342 more bytes than it previously
did. Each request records that difference separately. Repeated scratch
reservations sum to a traffic measure, never a peak. Standalone probes and
path cursors do not allocate the run buffer.

## A conditional optimum

Fix one successful span, its physical POS read boundaries and the
sequence of ranks eligible for grouping. Let a consecutive chain have
first and second donor lengths $a_i,b_i$ with $a_{i+1}=b_i$. Let $c_i=1$
if the preceding validated output proves rank $i$ can omit the first
donor. The proof depends on the immutable bytes, prefix, codec and
previous successful projection and is independent of how the raw reads
are partitioned. A group from rank $i$ through $j$ needs exactly

$$
L(i,j) = (1-c_i)a_i + \sum_{k=i}^j b_k.
$$

The later first donors are already inside that interval even if their
lane has to be checked afresh. Extending the interval adds positive
bytes. Removing its first rank cannot increase the required length since
$(1-c_{i+1})a_{i+1} \le b_i$. Consequently every suffix of a feasible
group is feasible. Greedily taking the longest legal prefix minimizes the
number of grouped reads. Indeed, replace an optimal solution's first group
by this prefix. Delete all groups it covers and keep the remaining suffix
of the group in which it ends. This cannot add a group. Repeating the
exchange proves the claim by induction. A single reference always fits.

This argument fixes the selection, ordering, lane proofs and read
boundaries. It excludes reordering, overlapping a hole, carrying raw
bytes between groups, OS page faults and cache-aware alternative plans.
It concerns the number of positional requests. It gives no bound on
latency, decoded CPU work or the best partition for byte cost.

The `packed_donor` line counts omitted first lanes. `packed_run` counts
avoided positional calls and additional bytes saved by raw overlap when
the prior lane was unusable. These byte savings are disjoint.
`packed_access` includes speculative projection and ordinary fallback.
The serial replay compares both predictions to independently sampled
process-wide OSP read deltas. Short system reads could split a positional
request into multiple kernel calls and would fail this strict audit.

## Evidence from a shared Darwin development host

The [compressed archive](../bench/results/packed-donors-darwin/manifest.json)
contains anonymized raw receipts. OS pages were uncontrolled and other
jobs were active. The observations below concern correctness and
instrumented requests. They support no latency, throughput or cold-cache
claim. A positional byte counter measures userspace requests, including
OS cache hits. It cannot establish device traffic. The fixture is far
smaller than Wikidata.

The synthetic 1,402,467-triple run used ten builds, 23 arms, 552 workers,
4,416 answer-checked calls and 432 separate probes. All 432 comparisons
against the no-carry or unfused arm reconciled. Over six first requests
the initial 2,055 OSP calls fell to 139 for both V5 and V6. V5 donor
bytes fell from 1,294,650 to 653,219 and V6 from 378,120 to 190,940.
The carry arm saved all those bytes and left the number of calls
unchanged. The group arm removed the 1,916 extra calls. The archive also
retains the earlier 17-arm carry campaign with 3,264 calls and 288 probes.

### SP² prefix coverage

The private 1M input had 1,000,206 triples. Both four-order stores used
identical term IDs, dictionary and non-POS files. The adaptive independent
store A occupied 17,788,846 bytes. The shared AS store occupied 17,716,215
bytes. This saved 72,631 bytes or about 0.073 bytes/triple. AS contained
1,232 borrowed logical blocks. Reading every reference once independently
would request 198,675 OSP bytes. There were 371 mixed-key POS blocks.
The 855 complete direct projections belonged to only 23 keys.

An independent Python reader checked every POS row in A and AS and
regenerated each answer from the A SPO order. A serial Rust worker then
checked all 3,808 donor-touched keys twice on each applicable arm using
sorted scans, exact counts and little-endian ordered ID streams. All
76,160 probes matched, including 325,136 IDs in a complete pass.
The oracle checks actual frame boundaries, both descriptor signatures,
the 16-rank and byte caps, full-lane eligibility and mixed retries.

| First stream pass | Calls across POS and OSP | Bytes across POS and OSP |
|---|---:|---:|
| A cursor | 1,277 | 111,625 |
| AS cursor | 2,509 | 237,669 |
| A stream | 4,202 | 562,542 |
| AS stream | 9,591 | 1,221,921 |
| AS carry | 9,591 | 1,166,865 |
| AS grouped | 8,799 | 1,166,580 |

Across all keys the engine processed 5,006 logical borrows and six
speculative retries. The model and counters agreed on 833 lane carries,
55,056 saved lane bytes, 792 omitted calls and 285 further bytes from raw
overlap. Among the 23 keys with a direct frame, AS stream read 163,046
bytes in 937 calls and grouping read 107,705 bytes in 145 calls.
The other 3,785 keys alone caused 1,058,875 bytes in 8,654 calls.
Repeating the cursor pass required zero new positional requests in this
cache. These are strong reasons to keep both switches disabled by default.

### SP² query-level crossover

Use all unordered pairs with replacement of the 23 keys with a direct
frame. Each query counts subjects satisfying two constant predicate/object
constraints. This selection favors the mechanism. It is a diagnostic
suite and has no claim to represent the full SP² or WDBench workloads.
All 276 typed counts matched direct set intersection of the SPO-derived
subject lists. They include 202 zeros, 74 nonzero counts and 23 diagonal
cases. The ten-arm design executed 22,080 ordinary HTTP and Rust ID calls,
then 2,760 untimed HTTP probes on fresh serial servers. The following totals
include every reported index and dictionary slot in the diagnostic pass.

| Arm | Calls | Requested bytes |
|---|---:|---:|
| A cursor | 913 | 75,745 |
| AS cursor | 1,783 | 154,135 |
| A stream | 1,194 | 946,513 |
| AS stream | 8,661 | 1,734,067 |
| AS stream with carry | 8,661 | 1,263,064 |
| AS stream with grouping | 2,999 | 1,258,564 |
| A retained | 757 | 170,191 |
| AS retained | 2,255 | 314,118 |
| AS retained with carry | 2,255 | 258,057 |
| AS retained with grouping | 1,549 | 257,562 |

Grouping activated on 259 streaming and 54 retained requests. Each
retained arm built 23 postings and hit them 437 times. Retention and
grouping together reduced calls below the AS cursor but still requested
more bytes. The largest improvement came from reuse between requests.
All controls used the same worker order and frozen inputs. The verifier
retains per-query regressions and reports changes in non-OSP traffic.
The ordinary ID clock excludes serialization. Wall time minus that clock
includes serialization, pipe transfers and client overhead. Hardware
instructions per cycle were unavailable.

## Reproduction

Run the complete offline audit from the repository root with a fresh
details directory. The audit needs Python 3.10 or newer and its standard
compression modules. It checks hashes, generated synthetic answers,
build identities, typed outputs, physical counters and control schedules.

```sh
study=bench/vldb/packed_study
python3 -B "$study/check_donor_archive.py" bench/results/packed-donors-darwin --details "$details"
python3 -B -m unittest discover -s "$study"
cargo test --locked -p triplelight-storage --lib -- donor seam access::tests --nocapture
TL_PACKED_TAIL=full TL_PACKED_LAYOUT=adaptive TL_PACKED_SOURCE=all \
  TL_PACKED_DONOR=run TL_PACKED_GAPS=words TL_PACKED_TRACE=1 \
  cargo test --locked -p triplelight-storage --lib packed -- --nocapture
```

Use the release revisions recorded in the manifest for a new run. Build
the candidate with `cargo build --locked --release --features server --bin
triplelight` and the two workers with `cargo build --locked --release
--manifest-path bench/vldb/wdbench/Cargo.toml --bin wdbench-ids --bin
packed-donors`. The release directory contains those three executables
and a `revision` file holding the full source commit. The historical
control needs only the first two executables. This development control
does not replace a fresh same-boot main comparison.

```sh
RAYON_NUM_THREADS=4 python3 -B "$study/donor_runs.py" --no-evict \
  "$control" "$candidate" "$work" "$result" "$control_sha" "$candidate_sha"
python3 -B "$study/check_runs.py" "$result"
```

To rebuild the SP² stores, use the separately identified ingestion
release with a privately generated matching N-Triples file. Check its
SHA-256 and all output files against `sp2/build.jsonl`. Start from an
environment free of TripleLight overrides. No generated graph,
dictionary, query text or third-party generator source is included.
The pair and prefix scripts expect four-order A and AS with identical
non-POS files. The oracle deliberately rejects partial donors, unsupported
wire layouts and spans exceeding the stated local read bound.

```sh
RAYON_NUM_THREADS=1 TL_ADAPTIVE=all "$builder" build-disk "$graph" "$A" \
  --build-external --orders=4 --parallel-load=1 --build-memory-mb=128
RAYON_NUM_THREADS=1 TL_ADAPTIVE=all TL_SHARED_POS=share TL_POS_CALL_BYTES=64 \
  "$builder" build-disk "$graph" "$AS" --build-external --orders=4 \
  --parallel-load=1 --build-memory-mb=128
python3 -B "$study/donor_prefixes.py" "$candidate" "$A" "$AS" "$prefixes"
python3 -B "$study/check_prefixes.py" "$prefixes"
python3 -B "$study/donor_pairs.py" "$candidate" "$A" "$AS" "$pairs"
python3 -B "$study/check_pairs.py" "$pairs"
```

The latest pair protocol adds retention to two earlier six-arm runs.
The first six-arm replay sampled only OSP. The next captured all slots.
The archive preserves both and checks their answers independently. Treat
these as related development trials when interpreting the evidence.
The original boot identifier was replaced consistently by a random UUID.
The archive retains unsuccessful lint gates and the interrupted build
preflight separately from query outcomes.
