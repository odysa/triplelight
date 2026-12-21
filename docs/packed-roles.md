# Charging compressed joins by overlap of active readers

`TL_PACKED_SCRATCH=roles` is an opt-in alternative to the fixed 1 MiB
reservation. The default stays fixed. Either choice permits the same
[split admission](packed-split.md) if enabled. A whole posting keeps its
own build and retained charges. The [dense-target source](packed-target-source.md)
has a separate reservation under both settings.

```mermaid
flowchart LR
    subgraph Before
        A[Unary or selective filter] --> B[Request 1 MiB]
        B --> C[Pool admission]
    end
    subgraph After
        D[Exact source span] --> E[Bound source and read cap]
        F[Serial target readers] --> G[Maximum target workspace]
        H[Mask and carry lifetimes] --> I[Fixed payload allowance]
        E --> J[Sum concurrent components]
        G --> J
        I --> J
        J --> K[Same pool admission]
        K -->|Granted| L[Read under the prepaid cap]
        K -->|Insufficient| M[Fallback before output]
    end
```

## Accounting argument

A charged amount covers requested payloads. Query state and ordinary cache
space, including boundary memo entries, remain separate. The result
does not bound RSS. It assumes at most eight lists and the existing
256-row frames. All numerical maxima below use 64-bit indices.

1. A source scan has no fetch plan. Its ordinary 256 KiB cap includes
   the optional donor-run buffer. For 64 or fewer source blocks clip
   primary capacity to the sum of their encoded lengths. Every grouped
   read fits that sum, including reordered extents. The source uses
   the prepaid cap directly. Add the existing 12 KiB for decoded
   triples, projected lane, repacking and codec buffers, plus 22 KiB
   if this order has OSP donors. This gives `S ≤ 290 KiB`. A unary scan
   requires only S.
2. The source reader may be suspended inside a target callback. Target
   readers run one at a time and return before the next target begins.
   Let `T` be the maximum workspace among them. The ordinary reader
   requires at most 268 KiB locally or 290 KiB with OSP. The grouped
   planner applies only to independent V5. Its disjoint requested ranks
   yield at most `min(prefix blocks, 2048)` frame records of 24 bytes
   apiece. The candidate queue dies before its read buffer is allocated.
   Its maximum 2,048 entries of at most 48 bytes fit in that 256 KiB
   allowance. Thus `T ≤ 316 KiB` even when the planner runs and then
   declines. Work on another order cannot overlap that plan.
3. A batch holds at most 1,024 candidate masks, survivor words and
   target ranges, costing 16 + 8 + 16 = 40 KiB. A carry operator keeps
   one last frame of at most 4 KiB per target. Progressive filtering
   instead stages one 4 KiB frame and at most 1,024 runs of missing ranks.
   To see the run bound, each candidate word covers 64 IDs and thus at
   most two consecutive owner frames of 256 distinct tails. If one
   merged window has k frames from w words then `k ≤ 2w`. Any subset of
   the window has at most `ceil(k/2) ≤ w` disjoint runs. Sum over windows.
   The role-specific path checks the sum before reserving the exact
   missing-run capacity. The survivor array has an explicit maximum
   reservation even on a progressive fallback.

Consequently, with t targets, the payload charge is

```text
S + T + 40 KiB + max(4t KiB, 20 KiB) ≤ 674 KiB
```

The maximum deliberately covers different algorithms with one
admission check. Persistent postings, coverage bitmaps and certificates
are debited independently. The [allocator](../crates/triplelight-storage/src/disk_index/packed/scratch.rs)
retains all credits through emission. Cancellation, storage error and
unwinding drop the same guard. A nested query must pay from the remaining
balance. Neither layout nor order priority is inferred from cache size.

## Validation

The [generated OPTIONAL replay](packed-role-evaluation.md) compares
676 fresh workers, including a separate capacity transfer and failed
split refunds. It reports greater packed payload under some route changes.

The [isolated tests](../crates/triplelight-storage/src/disk_index/packed/tests/roles.rs)
derive expected charges from encoded block lengths. They cover fixed
controls, V5 with a live grouped-fetch plan, V6 shared POS with two-donor
overlap, repeated targets, split admission, exact payment and one byte
short, nested refusal and cancellation. A progressive replay checks that
partial coverage remains separately charged after the reader returns.

```sh
cargo test --locked -p triplelight-storage --lib disk_index::packed
cargo clippy --locked -p triplelight-storage --all-targets -- -D warnings
ci/deslop.sh
```
