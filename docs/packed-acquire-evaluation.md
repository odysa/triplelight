# Direct acquisition into a retained compressed interval

**The staged reader eliminated 2,455,032 B of explicit acquisition
copies without increasing the 1,028 positional read submissions.**
Splitting the same transfers into scalar calls also eliminated the
copies but needed 1,087 submissions. All 1,152 native phase receipts
matched an independent Python V5 serializer and answer model.

This [registered experiment](packed-acquire-protocol.md) isolates
how a lease receives its initial compressed bytes. It uses a
generated, single-key V5 file, explicit whole-frame demands and
fixed grants. The worker is a private test child of the production
reader, with no change to the shipped reader, allocator or default.
Positional scatter reads are an existing operating-system mechanism.
The result here concerns their use with charged, reusable intervals.

## A two-cut bound

A scan partitions a contiguous frame span into read groups at its
funded cap. A lease contains one contiguous interval of complete
frames inside the initial scan. Each group intersects the lease in
a single range, possibly empty. The only places where a return
buffer must change are the two boundaries of that range.

If a group is wholly inside or wholly outside, one scalar read is
enough. If it crosses a boundary, a vector with two or three slices
maps bytes in physical order into temporary prefix, held interval
and temporary suffix. Every complete frame therefore lives in a
single slice. The decoder sees ordinary contiguous frame bytes.
No concatenation is needed. Two groups can each need two slices,
or one can need three. The disjoint group interiors imply **at most
four submitted vector descriptors per successful acquisition**
under full returns. A scalar direct reader that respects the same
group cuts needs at most two extra submissions. Both bounds are
attained when two different groups each contain one boundary.

```mermaid
flowchart LR
    subgraph Copy
        A[One grouped scalar read] --> B[Temporary span]
        B --> C[Copy selected frames]
        C --> D[Lease]
    end
    subgraph Direct
        E[One positional vector read] --> F[Temporary prefix]
        E --> G[Held interval]
        E --> H[Temporary suffix]
        F --> I[Verify full V5 frames in order]
        G --> I
        H --> I
        I --> J[Publish lease on complete success]
    end
```

The native probe stages the lease privately. Only a complete scan
and final cancellation check can return the lease and its answer.
Replay is tied to the same borrowed immutable index. It validates
the overlapping retained bytes again and reads both residual
spans separately. Every full frame goes through CRC validation and
the production packed tail-word iterator. The COUNT filter tests
whether an ID has one of the five lowest residues modulo 64 using
a mask and a population count. A separate ordered ID digest still
enumerates matches for verification. The partial final frame uses
the checked ordinary decoder.

A short return advances the file position and slice list by exactly
the number of bytes delivered. An interruption advances neither.
An unavailable vector API switches to scalar submissions for the
remaining suffix, preserving any committed prefix. Other errors
abort the unpublished scan. The full-return bound on submission
counts excludes interruptions, short returns and unsupported
platforms.

## What the native reader did

The fixture has 65,633 sorted triples, 256 full V5 frames at widths
8 through 32 and one 97-row tail. The 170,345 B of payload exclude
the header, directory and checksum footer. Across eight geometries,
six group caps, four arms and six phases the independent check matched
the exact file digest, each frame length, all ordered tail-ID digests,
counts, mask aggregates and transfer counters.

| Arm | Scalar submissions | Vector submissions | Kernel to user B | Directly into lease B | Extra explicit copy B |
|---|---:|---:|---:|---:|---:|
| Off | 1,543 | 0 | 22,843,200 | 0 | 0 |
| Group then copy | 1,028 | 0 | 14,010,522 | 0 | 2,455,032 |
| Split scalar | 1,087 | 0 | 14,010,522 | 2,455,032 | 0 |
| Direct vector | 974 | 54 | 14,010,522 | 2,455,032 | 0 |

All four arms deliver 8,799,468 decoded or masked rows and
7,036,476 filtered matches apiece. Each uses the compressed masks
on 34,332 frames and the ordinary decoder on 108 final frames.
The retention arms save 8,832,678 B versus never retaining.
Their opening reads alone transfer exactly 7,067,220 B each.
The vector openings use 398 scalar and 54 vector submissions with
113 vector descriptors totaling 1,808 B. In the scalar split control,
seven acquisitions require no extra submission, 23 need one more
and 18 need two more.

| Group cap B | Off calls | Copy calls | Split calls | Direct calls | Of which vector |
|---:|---:|---:|---:|---:|---:|
| 6,171 | 694 | 437 | 447 | 437 | 10 |
| 8,192 | 502 | 323 | 332 | 323 | 9 |
| 32,768 | 151 | 106 | 116 | 106 | 10 |
| 65,536 | 88 | 66 | 76 | 66 | 10 |
| 131,072 | 60 | 52 | 62 | 52 | 8 |
| 262,144 | 48 | 44 | 54 | 44 | 7 |

**Replay can cost extra calls.** Versus no retention, the vector
arm takes fewer submissions on 120 of 240 later phases, matches
103 and incurs more on **17**. For the Owner interval extended
one frame each way at 64 KiB, reusing the middle reduces transfer
from 45,580 B to 1,270 B while splitting one call into two. At
256 KiB the split arm even exceeds the total no-retention count.

### Accounting limits

The test counts each scalar `FileExt::read_at` or `nix::preadv`
submission including retries. All registered native requests
completed without retry, interruption, fallback or short return.
Returned lengths give the kernel-to-user transfer volume including
the destination split. No kernel tracing was performed. These are
counts at the positional API boundary, without independent evidence
of lower-level syscalls, internal kernel copies, device bytes or page
faults. The file has just been generated. The opening and repeated
phases are different lease states with uncontrolled OS residency.

Every reader requests zero-initialized scratch totaling 11,099,426 B
over the phases. Each retaining reader additionally requests
2,455,032 B of zero-initialized lease space. This probe deliberately
keeps the original scratch capacity, even on a complete hit.
One explicit copy of 2,455,032 B corresponds to 4,910,064 B of
logical source reads and destination writes. Removing this copy
does not remove zero initialization, destination delivery, the
cost of reading compressed data for verification or descriptor
processing. No actual memory-bus traffic, latency or RSS reduction
is claimed. This test has no concurrent owner or eviction pressure.

## Conditional transfer to the paid-history comparison

The [earlier history receipts](packed-history-evaluation.md) keep
all acquisitions in both orders. The following is a post hoc
accounting transfer only. Charge those choices for the history,
one initialization byte per acquired payload byte, two additional
user-space bytes for explicit copies and up to four descriptors
per direct opening. Assume full returns, unchanged group caps,
a supported vector interface and successful private publication.
Count a success only when calls decrease and the resulting priced
balance stays positive in both orders.

| Acquisition | Descriptor price B | Choices qualifying in both orders | Largest minimum margin B |
|---|---:|---:|---:|
| Explicit copy | 0 | 0 | — |
| Direct | 0 | 44 | 38,682 |
| Direct | 16 | 44 | 38,554 |
| Direct | 32 | 44 | 38,426 |
| Direct | 64 | 44 | 38,170 |

Descriptor price is a sensitivity parameter, charged even to a
group that might not cross a boundary. This is a conservative
descriptor debit under the two-cut bound. Entry management, actual
processor time, cache interactions and the cost of deciding to fill
are outside that balance. The history traces were never replayed as
live WDBench requests through this test worker.

## Validation and reproduction

The source was frozen at
`4c1764b14de93f62360d4b7d80215b6e7733e8f0` before the native
transfer. Rust 1.100.0 on shared arm64 Darwin ran one low-priority
release worker. Five Rust checks include 27,540 small cut/return
cases, all 1,996 positive first returns through a four-frame span,
interruptions, unsupported vector service after partial success,
unrepresentable offsets, invalid lengths, zero progress, cancelled
scans, truncated files and corrupt stored or retained frames.
No native mismatch or cancelled registered phase occurred.

To replay the [anonymous capture](../bench/results/vldb-packed-acquire/native.json.gz)
and the separate history sensitivity with no store, run from the
repository root.

```sh
p=bench/vldb/packed_study
python3 -B "$p/acquire_release.py" > acquire-report.json
python3 -B bench/vldb/wdbench/history_replay.py > history-report.json
python3 -B "$p/acquire_transfer.py" history-report.json > transfer-report.json
shasum -a 256 bench/results/vldb-packed-acquire/native.json.gz acquire-report.json transfer-report.json
python3 -B -m unittest discover -s "$p" -p 'test_acquire*.py'
```

* Archive `f82cf25646bf80ba20dd0ad7973a2d5018ce14db72c3600f963175d58686db32`
* Report `939cce0b6a3d8de28813004c812083962cf12128668b18ad2cb2cd66d2ea5ea7`
* Transfer `59f2e447a297bca5eb86c48e24e5ae5202c611c03eeaf09ab2cda444bd074662`
* Darwin binary `e1e7dc401daa3a14e64eb9cbc7f2f23e2d4d0e4e479843d44128862c84a7dfad`

For recollection, check out the worker revision above in a fresh
tree with the Rust 1.100.0 toolchain and locked dependencies on
64-bit macOS or Linux. Use a new temporary directory. The test
module is installed only into that source copy. Binary identities
can vary by host. The independent verifier checks the registered
full-return behavior. A different platform's fallback or short
return remains in its own raw capture for diagnosis.

```sh
p=bench/vldb/packed_study
t=$(mktemp -d)
bash "$p/acquire_stage.sh" "$t/work"
export CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0 RUST_TEST_THREADS=1 RAYON_NUM_THREADS=1
nice -n 19 cargo +1.100.0 test --manifest-path "$t/work/Cargo.toml" \
    --locked --release -p triplelight-storage --features pos-vectored \
    --lib --no-run --message-format=json-render-diagnostics > "$t/build"
worker=$(python3 -B - "$t/build" <<'PY'
import json,sys
items = [json.loads(row) for row in open(sys.argv[1]) if row.startswith("{")]
path, = [r["executable"] for r in items if r.get("target",{}).get("name") == "triplelight_storage"
         and r.get("executable")]
print(path)
PY
)
nice -n 19 "$worker" --test-threads=1 disk_index::reader::acquire_probe::faults
nice -n 19 python3 -B "$p/acquire_collect.py" "$worker" "$(git rev-parse HEAD)" "$t/run"
python3 -B "$p/acquire_release.py" "$t/run/acquire.json.gz" > "$t/replay.json"
```
