# Delaying source publication until the read has passed validation

The [revocable-source test](packed-source-owners.md) found that a
reader paused inside its decoder can still prevent another query's
grant. A second experimental setting, `TL_PACKED_RETAIN_SOURCE=commit`,
records the discarded bits of a clipped read before requesting any
source credit. **The same 16,723 B peer now fits.** The feature is
disabled by default. The existing `spare` setting and its negative
control remain independently selectable.

```mermaid
flowchart LR
  subgraph Spare
    A[Reserve and pin] --> B[Read one frame] --> C[Publish checked owner]
    C -->|more| B
    C --> D[Drop pin and process targets]
  end
  subgraph Commit
    E[Check prior owners] -->|all known| F[Copy candidates and drop pin]
    E -->|missing| G[Release any pin]
    G --> H[Read into candidates plus edge IDs]
    H --> I{Valid scan and generation?}
    I -->|yes| J[Try reservation and publish]
    I -->|epoch changed| K[Process targets]
    F --> K
    J --> K
    I -->|invalid scan| L[Fail before output]
  end
```

## A tight bound on discarded IDs

Consider a strictly increasing tail. A physical frame holds at most
`K` rows. Prefix boundaries can lie inside the first and last frames.
For a closed interval `[l,h]` inside the tail's endpoint range, read
every prefix row in the frames from the first fence reaching `l` to
the first fence reaching `h`, inclusive.

* With a single selected frame at most `K` IDs are discarded.
* With multiple frames the first has at least one ID at or above `l`.
  It can discard at most `K−1` smaller IDs. Since its last value is
  below `h`, no high IDs can be discarded there. Every interior
  frame lies entirely inside the interval.
* Only the final frame may discard high IDs. It can discard all `K`
  if there is a gap around `h`.

The total is at most **`2K−1`** and mixed boundaries can only reduce
the number of prefix rows available. The bound is tight. For `K=256`
the first frame contains `1…255,512` and the second `1024…1279`. The
conjunction restricts the tail to `[512,513]`. There is one candidate,
255 excluded low IDs and 256 excluded high IDs. The same construction
works for every positive `K` by ending the first frame at `2K` and
starting the next at `4K`.

A separate finite test enumerates 153,570 cases over every nonempty
subset of nine IDs, all alignments and all closed intervals inside
the source extent for `K=1…4`. It checks full reconstruction, bitwise
membership and tight maxima for each size. Native V5 and V6 tests
attain the 511-ID bound and then issue a wider query requiring all 512
original IDs. They also exercise `[513,513]`, where the sole selected
owner contributes no visible candidate and all 256 IDs are excluded.

## Publication protocol

1. Apply the [same clipping, density and single-batch guards](packed-source-owners.md#admission).
   Probe for known owners and record the directory generation. A full
   hit copies the candidates and releases the pin before the next
   cancellation check. A partial hit releases its pin before reading.
2. Keep the original source grant and physical span. Each input word
   contributes its intersection with the closed interval to the existing
   batch. Convert the complementary bits to IDs. A clipped miss can
   reserve **512 IDs × 8 B = 4,096 B** using the existing staging
   allowance. An unclipped miss needs no excluded-ID buffer. If staging
   cannot be obtained, choose the ordinary read before consuming input.
3. Verify all expected frames and the identity
   `popcount(candidates) + excluded = scanned rows`. Preserve the
   decoder's order, integrity and key checks. Poll cancellation before
   requesting a persistent allocation. A failed read or interruption
   at this point has published no new source bits.
4. Require the recorded generation at directory lookup, reservation
   and installation. If a conflicting allocation won or the generation
   changed, keep the validated batch and skip unaffordable or stale
   publication. Reuse an eligible same-generation winner. Before the
   first mutation verify that every reconstructed word fits the full
   prefix. Atomically OR the candidates and excluded bits, then release
   each selected owner flag.
5. Drop staging and the destination pin before invoking any target.
   At this point only the clipped candidates can reach the consumer.

A caller may observe some newly released owner flags before others.
Each such flag is independently sound because all mask writes preceded
every release. A source hit requires all requested flags. The original
frame-staging mode can keep checked early fragments after a later
failure. Deferred publication forfeits that partial work and instead
leaves no incomplete allocation from the failed scan.

## Interference and limits

The two threads use the same channel handshakes, graph and
scratch requests as the earlier test. The source pauses on its first
decoder check. A third request runs during the first output callback.

| Retention | Pinned source bytes during pause | Peer at pause | Peer during output | Outer IDs |
|---|---:|---|---|---:|
| Off | 0 | 32 IDs | 32 IDs | 512 |
| Spare | 256 | Declined | 32 IDs | 512 |
| Commit | 0 | 32 IDs | 32 IDs | 512 |

The declined request emitted nothing. A separate test advances the
generation or consumes all free source credit during the scan. Both
cases preserve all 2,048 IDs with no new retained allocation. Tests
also inject an invalid frame checksum, cancel during the scan and
before publication, and reclaim a completed mask at a replay poll.

The outer temporary allowance and charge for an admitted mask are
unchanged. The new path shortens the overlap between readers and
source credit. It can perform extra work to enumerate discarded IDs,
especially in the 511-ID example. It can still conflict with another
thread during allocation, while copying an existing hit or while
publishing. The test establishes no universal concurrency, throughput,
latency or allocator-peak improvement.

## Reproduction

Use the [spare configuration](packed-source-owners.md#admission)
with `TL_PACKED_RETAIN_SOURCE=commit`. The regression commands set the
three modes themselves in separate processes.

```sh
p=bench/vldb/packed_study
python3 -B -m unittest discover -s "$p" -p test_source_commit.py
cargo +1.100.0 test --locked -p triplelight-storage --lib \
  disk_index::packed::tests::spare -- --nocapture
```

Inspect the three `spare_contender` lines and the 511-ID
`packed_source_commit` record. Untimed traces include publication
status, source rows, visible and excluded counts and staging capacity.
