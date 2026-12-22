# Direct capture of resident compressed frames

The [paid history study](packed-history-evaluation.md) found
51 common policy choices with saved payload exceeding the acquired
byte count. A sensitivity pricing both read and write sides of the
copy and estimated ring traffic eliminated every common success.
Test the mechanics of avoiding that extra user-space copy in a
separate native Rust reader. No changes to production selection,
default feature flags, public formats or existing evidence.

## Frozen native comparison

Stage a benchmark-only child of `disk_index::reader` using the
existing `pos-vectored` feature on 64-bit Darwin or Linux. Generate
a fresh V5 standard three-column index with 256 full frames plus
97 rows. Use one posting with the first two IDs 1 and 2.
For frame `i` and position `j` the final ID is
`1 + (i << 33) + (j << (17i mod 25))`. All bit widths from 8
through 32 occur. Use the native per-frame checksum and packed ID
mask on supported full frames, with the checked ordinary decoder
for the final frame. Compare exact ordered IDs, row counts and
an aggregate over low six bits with an independent model.

| Case | First demand in frames | Retain |
|---|---|---|
| Owner | [13,79) | [13,79) |
| First | [0,257) | [0,1) |
| Prefix | [0,257) | [0,103) |
| Center | [0,257) | [89,131) |
| Straddle | [0,257) | [58,207) |
| Last | [0,257) | [256,257) |
| Suffix | [0,257) | [154,257) |
| Offset | [33,199) | [37,188) |

Cross grouping caps of 6,171 B and 8, 32, 64, 128 and 256 KiB with
four readers using the same caps.

* A scalar direct scan without retention.
* Grouped scalar reads followed by an explicit copy into the slot.
* Scalar reads split at both capture boundaries, writing directly
  into the slot or the ordinary read buffer.
* A positional vector read into up to three slices, with a scalar
  submission for a single slice.

In each of 192 streams perform the opening demand and five reads.
Repeat it, take its central half by removing a floor quarter on
each side, read seven disjoint frames at the opposite end, read
the retained extent, then extend it one frame each way where
possible. Validate every compressed frame anew on replays.
Keep all 1,152 rows. Output the copy counts, bytes delivered to
each destination, descriptor traffic, scalar and vector operation
submissions, requested and actual transfer bytes, partial reads,
interruptions and fallback. Report logical groups separately from
API invocations. Kernel-internal memory traffic, page faults,
device I/O, allocator effects and latency are outside this test.
No microbenchmark ranking from a shared host.

## Fault and boundary controls

Use deterministic short reads ending inside words and exactly on
frame and segment boundaries. Test repeated interruption, unsupported
vector reads after a positive prefix, cancellation, corruption,
truncation, overflow, zero progress and malformed lengths. Ensure
no successful replayable lease can escape after a partial scan.
On an unsupported vector API resume at the exact first unread byte.
Errors outside that class propagate. Run before measurement and
retain any observed failures. Check equal stream digests with
a separate model including grouping and differences due to splits.

Pin this protocol and the staged worker source before collecting.
Use one low-priority release worker, a fresh temporary file and no
private store. Bound native collection at 180 seconds and 8 MiB of
text. Archive only logical evidence and build identity. Keep all
limitations and disclose unavoidable initialization writes to the
buffers. No routing recommendation from this transfer.
