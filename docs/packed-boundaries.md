# Reusing checked prefix boundaries

`TL_PACKED_BOUNDARY=partial` is an opt-in change to the compressed
tail reader. On a shared POS index a single clipped endpoint can
otherwise re-read the descriptor and two OSP donors. The
[previous experiment](packed-donor-runs.md) exposed that cost on
prefixes whose rows occupy part of a borrowed block. This experiment
tests the reuse policy separately and with the existing donor controls.
The [access proof and prior art](packed-access-proof.md) describe the
narrower bound on the remaining complete references.

## Before and after

Before, finding the exact row interval loaded and checked its endpoints.
The packed scan read the same clipped frames again.

```mermaid
flowchart LR
    D[Directory] --> L[Locate exact prefix]
    L --> M[Thread block memo]
    L --> W[Selected windows]
    W --> B[Read all selected bytes]
    B --> O[Check local or OSP frame]
    O --> S[Ordered masks and IDs]
```

After, a window can use already checked boundary rows. The local and
shared decoders still handle all misses.

```mermaid
flowchart LR
    D[Directory] --> L[Locate exact prefix]
    L --> M[Existing thread block memo]
    L --> W[Selected windows]
    W --> P{Clipped endpoint}
    P -->|Yes| E{Instance, epoch and rank hit}
    M --> E
    E -->|Yes| V[Check length and prefix]
    P -->|No| R[Read surviving interval]
    E -->|No| R
    V --> F[Emit ordered subject lane]
    R --> H[Validate local or OSP frames]
    H --> F
    F --> S[Intersect, visit or count]
```

For a sorted index and exact row interval $[l,h)$ at most two blocks
are clipped. A window containing just one clipped block must visit it
once. The memo stores the ordinary reader's immutable, validated rows.
A hit must match the index instance, epoch and rank. The output consists
of exactly the rows in the intersection of the block and the prefix
interval, in original order. Every copied row must match the prefix.
Each input block is checked for cancellation at the same logical point.
The implementation releases the memo borrow and drops the cloned block
handle before invoking the consumer. Nested queries are permitted.
A prospective trailing hit is checked again after the interior scan.
If it has been evicted or the cache cleared, the normal read runs.
No allocation is added for cached data. The subject lane uses existing
scratch. The posting reservation remains conservative.

A hit on a clipped reference skips one checked descriptor and the
whole donor request for that rank. No speculative projection would
have run on a clipped frame. With the same selection and ordinary
grouping, removing an endpoint can also save a POS request. When the
block was already part of a longer contiguous read, the POS byte count
can fall without saving a call. Grouped fetches that deliberately
include unselected V5 data bypass this optimization.

The `packed_boundary` diagnostic reports logical hits, original payload
lengths, matched and full rows, and reference count. `packed_access`
covers the actual packed reads. The independent audit reconciles their
sum with logical work, checks the original bound lookups separately
and compares the physical index and dictionary counters. Checksums
detect accidental corruption on reads. As with the existing memo,
a hit assumes immutable store files.

## Evidence and limitations

The [archive](../bench/results/packed-boundaries-darwin/manifest.json)
was collected on a shared Darwin development host. The first pass uses
a newly started process. OS page residency was uncontrolled. Request
counts and bytes measure instrumented positional reads and can include
page-cache hits. No storage-device, latency, throughput, scale or
general speed claim follows from these trials. The raw clocks are
retained for audit. The default remains unchanged.

### Every SP² prefix touching a reference

An independent reader compared full POS content, reconstructed ordered
IDs from the separate SPO order and modeled each clipped block from its
exact row multiplicities. All 137,088 Rust probes agreed across 3,808
keys, two passes and 18 count, stream or cursor arms. Each complete
pass covers 325,136 answer IDs. The same adaptive four-order stores as
the previous experiment were used. A stores all POS rows independently.
AS saves 72,631 bytes by sharing selected rows with OSP. No store is
rebuilt or modified by enabling this reader.

| Stream or cursor | First requests | First bytes | Repeat requests | Repeat bytes |
|---|---:|---:|---:|---:|
| A cursor | 1,277 | 111,625 | 0 | 0 |
| A stream | 4,202 | 562,542 | 3,808 | 511,942 |
| A stream + endpoints | 419 | 111,625 | 25 | 61,025 |
| AS cursor | 2,509 | 237,669 | 0 | 0 |
| AS stream | 9,591 | 1,221,921 | 8,826 | 1,122,803 |
| AS stream + endpoints | 1,657 | 238,841 | 892 | 139,723 |
| AS carry + endpoints | 1,657 | 183,785 | 892 | 84,667 |
| AS grouped | 8,799 | 1,166,580 | 8,034 | 1,067,462 |
| AS grouped + endpoints | 865 | 183,500 | 100 | 84,382 |

Each pass reused 4,181 clipped frames containing 99,088 matching rows.
In AS these included 4,145 references. The endpoint intervention
saved 103,929 local bytes plus 879,151 donor bytes over the grouped
reader. The remaining complete-reference traffic includes six ordinary
retries after failed projections. Their 1,172 bytes explain the excess
of AS stream with endpoints over the AS cursor on the first pass.
Grouping plus endpoints improves both first-pass counters relative
to that cursor. The warm cursor still wins, and A still uses fewer bytes.

### SP² paired counts

The 23 keys containing a direct projected frame yield 276 unordered
pairs with replacement. This deliberate selection favors long runs.
The same 202 zero counts, 74 nonzero counts and 23 diagonal cases
were checked with SPO-derived set intersection. The 18 arms produced
39,744 correct HTTP and embedded ID results plus 4,968 serial HTTP
diagnostics. All 5,520 diagnostic contrasts reconciled. The following
totals include every reported cache slot. Each retained arm built 23
postings and hit them 437 times.

| Reader | Calls | Bytes | Calls with endpoints | Bytes with endpoints |
|---|---:|---:|---:|---:|
| A cursor | 913 | 75,745 | — | — |
| AS cursor | 1,783 | 154,135 | — | — |
| A stream | 1,194 | 946,513 | 1,137 | 655,265 |
| AS stream | 8,661 | 1,734,067 | 8,205 | 1,406,093 |
| AS carry | 8,661 | 1,263,064 | 8,205 | 935,090 |
| AS grouped | 2,999 | 1,258,564 | 2,543 | 930,590 |
| A retained | 757 | 170,191 | 706 | 125,096 |
| AS retained | 2,255 | 314,118 | 2,126 | 262,022 |
| AS retained + carry | 2,255 | 258,057 | 2,126 | 205,961 |
| AS retained + grouped | 1,549 | 257,562 | 1,420 | 205,466 |

Enabling endpoints for grouped AS reduced bytes on 271 cases and tied
five. With retention it reduced bytes on 63 and tied 213. Compared with
the AS cursor, the retained grouped endpoint arm requested fewer bytes
on 76, more on 59 and the same on 141. It issued fewer calls on 93,
more on 44 and the same on 139. All query-level deltas remain available
in the `pointwise` report. Storage sharing still carries a significant
cost on these workloads.

### Synthetic controls

The 1,402,467-triple study ran ten builds, 41 arms, 984 workers, 7,872
ordinary typed requests and 864 diagnostics. All 1,296 comparisons
reconciled. Among the 216 paired physical endpoint interventions, bytes
fell on 192 and tied on 24. Calls fell on 144 and tied on 72. The effect
was modest on long synthetic lists. The six first requests against V6
shared grouped streaming used 1,976,735 bytes with the change and
1,982,491 without. V5 shared streaming with the same grouping used
3,501,725 and 3,519,725 bytes respectively.

## Reproduction

Run the complete offline audit with Python 3.10 or newer. The details
directory must be fresh. The audit checks the two exact partition
objectives, frozen receipts, typed answers, observed traffic, schedules,
negative cases and failed preliminary gates.

```sh
study=bench/vldb/packed_study
python3 -B "$study/check_boundary_archive.py" bench/results/packed-boundaries-darwin \
  --details "$details"
python3 -B -m unittest discover -s "$study"
cargo test --locked -p triplelight-storage --lib -- donor seam access::tests --nocapture
TL_PACKED_BOUNDARY=partial TL_PACKED_DONOR=run TL_PACKED_TAIL=full \
  TL_PACKED_LAYOUT=adaptive TL_PACKED_SOURCE=all TL_PACKED_GAPS=words \
  cargo test --locked -p triplelight-storage --lib packed -- --nocapture
```

Follow [the previous build instructions](packed-donor-runs.md#reproduction)
using the control, reader and ingest revisions in this archive. The
protocol revision pins the input selection and worker drivers. Use the
current checkers for the additional post-run partition and pointwise
analyses. Supply the matching private A and AS stores. Neither RDF data
nor query text from the private graph is distributed.

```sh
RAYON_NUM_THREADS=4 python3 -B "$study/edge_runs.py" --no-evict \
  "$control" "$candidate" "$work" "$runs" "$control_sha" "$reader_sha"
python3 -B "$study/check_runs.py" --boundaries "$runs"
python3 -B "$study/donor_prefixes.py" --boundaries "$candidate" "$A" "$AS" "$prefixes"
python3 -B "$study/check_prefixes.py" "$prefixes"
python3 -B "$study/donor_pairs.py" --boundaries "$candidate" "$A" "$AS" "$pairs"
python3 -B "$study/check_pairs.py" "$pairs"
python3 -B "$study/donor_theorem.py" "$AS" "$chains"
```

`package_boundaries.py` takes the synthetic directory, build receipt,
chain receipt, compressed prefix and pair captures, reviewed check logs
and a new archive directory. It verifies the common boot, replaces it
with a random UUID, compresses the counters and replays the archive.
The original unsuccessful test fixture, disk preflights and historical
replay error are preserved separately from query outcomes.
