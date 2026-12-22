# Proposed 100M axial campaign

This is a local protocol proposal. No 100M worker has been launched
under it. Keep the existing [scale campaign](../../../trial/scale.md)
and its receipts unchanged. This new question concerns the known
failure cases on exactly those packets, after observing those failures.
The low-bit widths use known range information. This is a targeted
retest on a systematic projection, outside any claim of unseen-input
generalization or full-store throughput.

```text
Earlier     one systematic SPO sample → original layouts → archived attempts

Proposed    identical SPO and original packets, all pinned before dispatch
                     ↓
             fresh process for each axial build, exact image identity
                     ↓
             697 targeted requests → 58 broad requests on the same image
                     ↓                         ↓
             complete proof then two page treatments for each packet
                     ↓
             full receipt audit + separate prefix and work checks
```

## Fixed input and deliverables

The [binding tool](axial_scale.py) reads the archived JSON inputs
offline and emits [the proposal](../../results/axial/proposal.json).
Its SHA-256 is
`8582d5cb9ff2300fb4276296e6350be6afd3a25acece8c6605323a5b7c72b47a`.
It fixes all eight receipt or packet digests, the 2,400,000,000-byte
SPO projection, index revision, arm order, ceilings and phase limits.
If any file differs, stop this registration. No regenerated or reduced
packet substitutes for the bound packet. The executable, driver hashes,
host, boot and fresh receipt directory still need a separate binding
before any measurement.

Use a dedicated driver with the original trial primitives at
`05865cd66de22414bc57fb435c221f701b1b152b`. Compile once for all
arms from the same tree. Preserve the trial allocator, dispatch,
query consumer, timers, flags, page checks and proof code. Bind the
release hash, the exact source or source patch and compiler version.
The isolated module and matching validator are at
`eb7c0abff55192e4e0f967a8fbcdae5b07be26ea`. No private dictionary
is constructed. IDs are the existing opaque u64 values.

The minimal integration in `trial/main.rs` is

```rust
#[path = "../radical/grammar/axial/mod.rs"]
pub mod axial;
```

Inside `recipes::launch`, import `crate::axial::{Policy as Axis, Relation as Axial}`
and add the following match arms.

```rust
"F-axial" => generic!(Axial::build),
"F-axial-single" => generic!(|rows| Axial::construct(rows, Axis::Single).0),
"F-axial-posting" => generic!(|rows| Axial::construct(rows, Axis::Posting).0),
```

All three have a common reader and the name `axial`. The new driver's
process-local audit mapping must include these three exact arm names
with that engine. Verify that `matrix.engine(arm) == arm` and
`matrix.options(arm) == {}`. Check the recipe source and logged argv,
since the engine string alone cannot distinguish constructions. Run
the common validator, the seven [worker tests](axial.md#reproduction)
and a deterministic small smoke case for every recipe before freezing
the release. Build a fresh image per start. Reuse only that start's
validated image for the attached broad packet. Preserve its byte count,
sections and SHA-256 before and after each packet. Different hashes
across starts of the same recipe require investigation. Different
recipes can legitimately produce identical bytes.

## Schedule and acceptance

* Mirror the three recipes. Start zero runs universal, single, posting.
  Start one runs posting, single, universal. Keep the targeted packet
  unchanged. Use broad packet 0 then 1, reversing the entire order.
  Six builds, twelve packet proofs and twenty-four timed launches
  are planned, with prerequisite failures retained. A complete
  campaign verifies **4,530** proof slots plus **9,060** timed slots.
* Use Linux x86-64, 4,096-byte pages and the same boot throughout.
  Restrict process address space to 24 GiB and disable core dumps.
  Use the clean-environment one-worker resource launcher. Keep input
  page state distinct from any CPU or storage-cache assumption.
  Build after verifying zero resident SPO pages. Each proof has
  unknown initial image residency. Run each subsequent timed packet
  once after verified zero image pages and once after verified full
  image residency. Reopen the image in every launch.
* Call `matrix.trial` for the targeted packet using 360 s **per process**,
  including its build. Audit using `scale_audit.summarize` with the
  proposal's settings and cache policy. Preserve failed attempts.
  When its build has a validated receipt and hash, use
  `matrix.trial(..., reuse=(image, build))` on the broad packet with
  **180 s per process** and `summarize(..., prepared=build)`.
  A targeted timeout does not exclude a verified broad input.
  Keep unverified builds and their dependent refusals in the ledger.
  Do not call the historical layout schedule, or incorporate these
  starts into its denominator.
* Use the original `matrix.validate` and full phase audit on every
  completed output. Require the exact slot, row count, scalar, fold
  and ordered digest for all proof operations. Time uses the same
  consumer without hashing. A failed proof cancels timing for its
  packet. A failed or refused cold timing remains visible even if
  the warm timing succeeds. No repeat replaces a primary launch.
  Preserve stdout, stderr, exit, timeouts, page checks, resource
  receipts, input and image hashes and each partial prefix.
* Record constructor and persistence costs, total build wall time,
  sampled temporary disk, image bytes by section and peak RSS.
  Separate opening, in-process operation sums and whole-process
  latency. Report every launch and per-order charges. A timing
  comparison uses matched successful starts only and gives their
  original denominator. Historical failures are motivation, not
  fresh timing controls. No other layouts' provenance is inferred.

The primary question is whether universal passes all targeted and
broad launches within the original limits while meeting the bounds
below. Single isolates page-local axis selection. Posting isolates
grouping by S along POS pages. All policies share the same table,
page boundaries and grouped traversal. Record the complete results
for each even if an earlier policy fails. Report any static-bound
violation separately from an answer mismatch.

## Bounds to test

These are deductions from the archived census and role ranges,
conditional on the sampled rows being a subset of the stated ID
domains. Verify those premises on the designated feed if in doubt.
The full S and P spans are 92,519,210 and 8,603. A span d intersects
at most 1+ceil(d/2ᵏ) high groups for k low bits. Thus Hₛ≤178
and Hₚ≤69. Applying an exact floor difference to the three nonempty
global lane intervals after shifting by 20 gives 101+1+248=350
possible O groups. This overcounts any non-O bands. Hence
T≤4,298,700 and every high-pair product is at most 62,300.
The dense variant is guaranteed under these premises because the
thresholds are N/2 and 2¹⁸ for N=100,000,000.

Each nonempty tile contributes one page plus at most floor(n/256)
extra pages. For multipage tiles the total number M of their pages
is at most 2 floor(N/256), by summing the bound per tile. Charging
six bytes per point, one mode byte per nonempty tile or fifteen
bytes per multipage page, including all directory fields and copies,
gives the following sufficient image ceiling.

    48 + 8(178+69+350+1) + 17T + 6N + 30 floor(N/256)
        ≤ 684,801,482 bytes

Keeping all six images therefore costs at most 4,108,808,892 image
bytes under those same assumptions, before file-system overhead,
inputs and logs. The loaded rows and packed scatter alone require
3,200,000,000 bytes at build. Including the reserved body, high
catalogs, T counts and offsets gives at most 3,884,801,434 requested
bytes for these large arrays before allocation slack. The optimizer
adds page-local state. At 256 points a dense crossing recut has at
most 2×255 terminal arcs and 255² conflict arcs, each with a reverse
arc. At 32 bytes per residual arc that is up to 4,194,240 bytes
before capacity slack, other vectors and reallocation. Opening reads
the exact file and copies the resident columns. A dense full traversal can hold two eight-byte
scratch vectors sized for a high-A stripe, up to 1.6 GB of values
if all N rows share a stripe, before growth slack. Under geometric
doubling, allowing up to 2N words for each vector plus N words of
transient previous allocation during one growth gives 4 GB of
scratch. This conditional estimate is not an allocator guarantee. These are component
charges. The address-space guard and observed peak still apply.

A complete ordered traversal reads no more than six bytes per
payload point, 16 bytes per emitted point for the two secondary
high IDs, and one byte per page. It consults eight bytes per
multipage endpoint offset and no endpoint copy on a full range.
Charge 24 bytes of count and offsets plus eight bytes of high C
per tile, including empty cells. Outer high A,B access needs at
most 8(350+62,300) bytes. Six initial binary searches cost at
most 16(8+7+9)=384 bytes. Thus every full traversal must satisfy

    read_bytes ≤ 22N + 33T + 18 floor(N/256) + 8(350+62,300) + 384
               ≤ 2,349,389,934

All N triples must be expanded. At most two grouping passes per
low key and an initial append give `sorted ≤ 4N` and `buffered ≤ 5N`.
These counters do not include actual scratch traffic or cost per
radix pass. No inference about the 180 s deadline follows.

For the direct reverse demand and its scan aliases at targeted slots
430, 478, 540 and 612, P and O are fixed. The traversal visits at
most K=178 high S tiles. In each, the matching low POS interval
is contiguous before the page-local reordering. Binary search
finds its first possible page. There can be 255 extraneous
values before and 256 after, the latter when the final match lies
on a page boundary strictly below the upper fence. Even with
m=0 matches, at most one empty-result page is necessary. For m
matches, at most floor(m/256)+2 pages are touched. With
w=2,975,397 matching subjects, charge every field on those pages,
15 bytes per page including fences and mode, 40 bytes per tile
for high S, count, both offsets and previous-page end, plus 19
fence probes, the two outer high IDs and six binary searches.

    read_bytes ≤ 6(w+511K) + 15(floor(w/256)+2K) + (40+114)K + 400
               ≤ 18,605,612

Each of those four slots must have exactly w decoded triples,
zero buffered and zero sorted. This cap excludes the separate
intersections at 532, 533, 613 and 614, which can buffer a
posting. Record those slots too. Broad packet 0 contains the
six full ranges at 51–56 and the wildcard at 57. Packet 1 contains
the wildcard at 0 and the ranges at 1–6 in reverse order. Keep all
other slots, including negative operations and the one-bound scans.

## Offline diagnostics

From `bench/vldb/unified/radical`, use the old receipt directory
containing `feeds.json`, `packet`, `scans` and `runs`. The new runs
directory should use `00-F-axial` and analogous names, each containing
the targeted receipt and phase folders, with broad receipts in its
`scans` child. These commands do not access any remote machine or
read the 100M SPO file.

```sh
python3 -B study/fixtures/test_axial_scale.py
python3 -B study/fixtures/axial_scale.py "$ARCHIVE" | cmp - results/axial/proposal.json
python3 -B study/fixtures/axial_scale.py "$ARCHIVE" --history
python3 -B study/fixtures/axial_scale.py "$ARCHIVE" --runs "$NEW_RUNS"
```

The separate checker verifies each complete newline-terminated output
record, even on failure. It distinguishes absent headers, incomplete
tails, a first missing slot, work alerts and a complete stream with
a non-success status. Use it alongside the full resource and receipt
audit. Missing or invalid entries are explicit. It is not a substitute
for launch identity, cache verification or the timed phase rules.

Historical offline replay verified all flushed fields in the completed
phases and 612 interrupted targeted proof records. It also verified
53 and 3 interrupted broad records, respectively. The two interrupted
runs-reverse broad proofs had no complete header. No missing slot
was treated as a correct result, and an absent header alone cannot
distinguish the cause of a timeout.
