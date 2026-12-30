# Removing the extra serialized predicate from the writer

The [segmented baseline](../incidence-segments-01/README.md) keeps one predicate active during a PSO conversion. At the point of writing it still has the packed columns and their complete serialized copy. This variant sends those columns to the existing file buffer in little-endian blocks. It also offers an allocation control in the same executable.

```mermaid
flowchart TD
  A[Packed columns for one predicate] --> B[Check exact frame size and remaining file budget]
  B --> C[Same serializer for both modes]
  C --> D[Buffered control stages all frame bytes]
  C --> E[Direct mode writes at most 4096 bytes per call]
  D --> F[File buffer and private stage]
  E --> F
  F --> G[Publish after directory, footer and sync]
```

## Recover the experiment

Use a POSIX shell, `shasum`, `patch`, Rust 1.100 and Python 3.12 or 3.14. Run in the packet directory. Set `SOURCE` to the absolute path of the **reconstructed segmented baseline**, such as its build directory's `src` subdirectory. Set `WORK` to a new output path.

```sh
set -eu
export RUSTUP_TOOLCHAIN=1.100.0 PYTHON=python3.12
sh build.sh "$SOURCE" "$WORK"
```

The build checks the original and patched sources, compiles the previous binary, tests the new binary and replays all three writers. For a temporary replay, `sh verify.sh` also works without setting `SOURCE` when the [history kit](../incidence-history-01/README.md) and baseline are present alongside this directory.

## Matched comparisons

All arms consume exactly the same immutable, strictly increasing PSO triples. Callers must independently check the producer and consumer, total bytes and physical order of the feed. The baseline documents the frame and file limits and the need to quarantine partial runs.

| Arm | Executable | Command after optional limits | Difference |
|---|---|---|---|
| Original | `previous` | `segment build ROWS TARGET` | Original buffered scalar serialization |
| Staged | `rect` | `segment buffered ROWS TARGET` | New block serializer, whole frame staged in memory |
| Direct | `rect` | `segment build ROWS TARGET` | New block serializer, direct to the existing file buffer |

Both new arms use one preflight and one formatter. The `buffered` arm reports `"command":"buffered"` in its stderr receipt. The optional trailing file byte cap and leading `--limits` arguments are unchanged. Other segment commands retain their baseline semantics. The ordinary in-memory encoding operation now uses the same formatter but still returns the complete encoded image.

Compare staged and direct to study removal of the extra allocation and copy. Compare original and staged to see other serializer changes. Keep all three on a single boot, preserve failures, rotate the order, record producer costs and verify every completed image. Record file bytes and peak RSS separately.

## Space bound

Given an admitted frame with B bytes of serialized content, the staged implementation reserves B bytes before formatting. The direct implementation sends fixed-size headers and chunks of at most 512 words, each converted into little-endian bytes in a 4 KiB scratch array. It checks the remaining byte allowance before every write and requires exact exhaustion at completion. The direct serializer therefore needs constant additional payload space, independent of B. It still retains packed columns, the predicate directory, input and output buffers, and builder scratch where applicable.

This change removes one temporary allocation at the writing stage. Peak RSS for the entire build can remain unchanged when sorting, rank assignment or allocator retention dominates. This experiment does not change the reader's transient frame allocation, the graph's size on disk or the amount of work needed to generate its input.

## Checks

[Expected results](expected.json) commit the independent physical streams and their segmented and ordinary encodings. [The replay](verify.py) covers an empty graph, all three-by-three relations and a full-width fixture crossing the adaptive radix threshold. All three writers must produce identical bytes, identical directory reports and exact PSO and POS rows. Each fixture also requires nine refusals for insufficient byte budget, excess input and truncated input.

The Rust suite checks both serialization modes on every small relation and individual payload lengths around 512 words. One sink deliberately accepts only thirteen bytes at a time. The test checks the largest requested write, exact reconstruction and failure at multiple truncation points. These are logical counts and byte comparisons. They do not establish elapsed time or measured peak memory.
