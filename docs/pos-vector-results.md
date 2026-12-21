# Positional vectors remove POS page exchange traffic

On the [six development snapshots](pos-buffer-results.md), returning
the retiring pages in link order and writing coalesced vectors reduced
total logical copies from 59.58 MB to 20.32 MB compared with gathering
each span. The cost was 215 more writer submissions. Compared with the
earlier equal-slot selector the totals fell on both measures, with
three request-count regressions on citations. No defaults changed.
The study measures the isolated writer, with no end-to-end ingestion
or query speed claim.

```mermaid
flowchart TB
    subgraph Before
      A[Retire span] --> B[Choose contiguous destination]
      B --> C[In-place page exchanges]
      C --> D[Scalar positional write]
    end
    subgraph After
      E[Retire span] --> F{Explicit vector mode}
      F -->|Disabled| B
      F -->|Enabled| G[At most 64 disjoint memory views]
      G --> H[Positioned writev]
      H -->|Accepted prefix| I[Advance offset and remaining views]
      I -->|More| H
      H -->|Unsupported| J[Scalar writes of remaining suffix]
      I -->|Done| K[Release page chain]
      J --> K
    end
```

## Measured costs

The [predeclared comparison](pos-vector-protocol.md) used one
feature-enabled executable. It retained
[all 120 worker records](../bench/results/vldb-pos-vector-v1/events.jsonl.gz).
The 105 files match the prior SHA-256 and length controls. All 15 heavy
pricing vetoes left empty output directories. Every arm emitted
20,381,604 bytes, including 56 bytes of header and footer per file.
Physical inputs and the executable had unchanged digests after replay.

| Arm | Total requests | Vector views | Vector submissions | Logical copy bytes | Max worker RSS bytes | Wins / ties / losses vs equal slots |
|---|---:|---:|---:|---:|---:|---:|
| Equal slots | 2,112 | — | — | 22,366,630 | 5,718,016 | 0 / 21 / 0 |
| Gathered pool | 1,084 | — | — | 59,576,142 | 5,472,256 | 17 / 3 / 1 |
| Pages | 1,467 | 40,141 | 1,281 | 20,321,102 | 5,652,480 | 17 / 0 / 4 |
| Adjacent | 1,347 | 32,602 | 1,161 | 20,321,102 | 5,783,552 | 17 / 1 / 3 |
| Preserve | 1,299 | 28,983 | 1,113 | 20,321,102 | 5,439,488 | 17 / 1 / 3 |

All pooled arms took exactly 521 paired logical runs, including
72 direct runs. `pos_writes` counts logical payload and directory
requests. To recover actual application submissions, replace the 898
buffered span requests with `pos_vector` submissions and scalar fallback
requests. Add the 144 direct requests and 42 header and footer requests.
None of these vector runs encountered a short write, interruption or
scalar fallback. The counts exclude any internal retries by the standard
library's scalar write helper.

All three vector arms used the same 40,141 page grants. The 8,136-byte
metadata accounting includes the 2,016-byte controller, writer and
handle, and 1,024 bytes of vector view scratch. With 496 pages this
leaves 56 bytes of the 256 KiB output budget unused. This charge for
application buffers excludes ordinary stack frames, allocator overhead,
the input plan and operating-system memory. Each worker ran in a new
process. Despite a lower maximum, preserve observed higher worker RSS
than equal slots in 11 of 21 admitted comparisons. No vector arm moves
any payload or directory page after insertion. See
[copy definitions](pos-pool-results.md) for exclusions.

### Negative results

All preserve request regressions against equal slots are in citations.
Inline took 13 submissions instead of 8, light sharing 7 instead of 6,
and heavy sharing 11 instead of 8. Full sharing tied at 4. A nearly
uninterrupted chain gives the equal-slot selector long contiguous
writes. The pool uses fewer data bytes and must split a fragmented
span after 64 views. Its logical pair objective does not price these
splits. In synthetic V5 light sharing, preserving return order also
increased view count from 2,854 to 2,857, with no change to the
84 submissions. The original selector remains unchanged. These
isolated controls are insufficient to choose a deployment policy.

## Correctness and portability

The writer constructs borrowed ranges in chain order. It merges
neighbors only when their physical end and start offsets agree. The
ranges therefore concatenate to the exact original byte stream. The
committed prefix plus remaining views is invariant across a short
write. An interrupted call consumes nothing. Unsupported calls
(`EINVAL`, `ENOSYS` or `EOPNOTSUPP`) write only the uncommitted suffix
through the old scalar primitive. Zero progress, a count longer than
the remaining input, offset overflow and hard errors abort the write.
Page labels are returned only after that span succeeds.

[Injected Rust tests](../crates/triplelight-storage/src/disk_index/transpose/stream/schedule/pool/pages/vector/tests.rs)
exercise every split of a four-piece stream, one-byte progress,
fallback and hard failures, and actual writes across three batches.
The [independent replay](../bench/vldb/packed_study/check_vector.py)
uses ordinary page-number lists. It validates the per-case
[certificate](../bench/results/vldb-pos-vector-v1/certificate.json)
and predicts every segment and batch. Another 6,480 interleaved tests
compare page occupancy and pressure decisions to gathered output.

The feature is restricted to 64-bit Linux and macOS. The portable
default has no new dependency. The optional dependency is
[`nix::sys::uio::pwritev`](https://github.com/nix-rust/nix/blob/e9cde51b62589b375c4db3d2c706d2bcb0147472/src/sys/uio.rs#L57)
because
[`FileExt::write_vectored_at`](https://doc.rust-lang.org/std/os/unix/fs/trait.FileExt.html#method.write_vectored_at)
is unstable on the pinned Rust toolchain. Use macOS 11 or later for
this feature. A binary's dynamic symbol requirements still apply before
any runtime fallback. The local trial ran on Darwin ARM64. Linux
dependency resolution was checked separately. No Linux physical
campaign is included. Timings are preserved in one fixed-order trial
on a shared host without cache control.

## Reproduction

Use the same six immutable input stores as in the
[buffer replay](pos-buffer-results.md#reproduction). Build from
[0e133bcf](https://github.com/odysa/triplelight/commit/0e133bcf391f165958ee90e0fb6301ec2190df79).

```sh
mkdir "$RELEASE"
git rev-parse HEAD > "$RELEASE/revision"
cargo +1.100.0 test --locked --release -p triplelight-storage \
  --features pos-vectored --lib --no-run --message-format=json \
  | python3 -Bc 'import json,shutil,sys
artifacts = (json.loads(line) for line in sys.stdin)
exe, = (r["executable"] for r in artifacts if r.get("executable")
        and r["target"]["name"] == "triplelight_storage")
shutil.copy2(exe, sys.argv[1])' "$RELEASE/pos_buffer_test"
```

Run the driver from
[9d516ca8](https://github.com/odysa/triplelight/commit/9d516ca8cda4e5fa247b53b255ed613f4be048ee).
Use the evidence revision for checks. Scratch, output and details
must be fresh paths.

```sh
P=bench/vldb/packed_study
python3 -B "$P/vector_trial.py" "$RELEASE" "$STORES" "$SCRATCH" "$OUTPUT"
python3 -B "$P/check_vector.py" "$OUTPUT" --details "$DETAILS"
python3 -B "$P/check_vector.py" bench/results/vldb-pos-vector-v1/events.jsonl.gz
python3 -B -m unittest discover -s "$P" -p test_vector.py
```

A feature-enabled external build additionally needs
`TL_POS_OUTPUT=stream`, `TL_SHARED_POS=share` or `transpose`,
`TL_POS_BUFFERS=pool` or `mixed`, and
`TL_POS_VECTOR=pages`, `adjacent` or `preserve`. In mixed mode the
vectors are used only when the pool wins the logical-pair forecast.
Set `TL_POS_OUTPUT_TRACE=1` and `TL_POS_COPY_TRACE=1` for diagnostics.
With the feature omitted, unavailable for the target, or no matching
vector mode, the existing scalar implementation handles the span.
