# Splitting bounded filter scratch across permutation pools

A selective intersection scans a compressed source and only the
candidate target frames. The nested readers and masks reserve
**1,048,576 bytes** of workspace before the first callback.
A small block cache can divide that much available space among
several immutable orders while giving no single order a large
enough free balance.

`TL_PACKED_BORROW=split` permits a single workspace reservation to
draw from multiple free balances. The option is disabled by default.
Its value is read once per process. It requires the same packed
projection and filter eligibility as before and introduces no file
format or query semantics change.

| Setting | Admission order |
|---|---|
| Unset, `0` or unknown | Owner only |
| `1` | Owner, then the first single peer with enough free space |
| `split` | Same whole-pool checks, then partial debits in owner and index order |

```mermaid
flowchart LR
    subgraph Before
        A[Filter requests workspace] --> B[Try owner or one enabled peer]
        B -->|Whole quota| C[Read frames]
        B -->|Short| D[Decline]
    end
    subgraph After
        E[Same request] --> F[Same whole-pool attempts]
        F -->|Whole quota| G[Read frames]
        F -->|Short and split enabled| H[Take available portions]
        H -->|Sum equals request| G
        H -->|Insufficient| I[Refund all portions]
        I --> J[Decline before emission]
        G --> K[Refund to original counters]
    end
```

## Scope and charging

The [scratch admission module](../crates/triplelight-storage/src/disk_index/packed/scratch.rs)
takes only transient workspace from the packed pools. It leaves
the original pool limits, directories, posting and coverage caps,
decoded cache capacity and query-specific reservations unchanged.
The unary projection, fence, sweep, carry, progressive and multiway
filter paths use this charge. The two-way dense target route can
succeed earlier via its separate posting admission and a
[source lease](packed-target-source.md). Earlier builds, including the
frozen split comparison, omitted that source lease. A rejected
filter may still admit a different established plan.

Each successful portion is at most the outstanding deficit and the
current free balance of the selected pool. Admissions serialize
under that pool's existing lock. Charge drops can only increase its
balance. A fixed array holds at most one refund token per
permutation, with no additional heap or cache directory. The owner
is excluded from the peer sequence. No lock survives a debit or
covers a callback.

The split attempt cannot evict even an unpinned resident. An error,
cancellation or short sum releases all acquired portions by normal
Rust drop. Other requests can temporarily see those debits. There
is no atomic snapshot across orders. Concurrent requests can each
obtain only part of the available space and both decline. Each
attempt makes one finite pass, with no wait for a peer to release a
credit. This design provides bounded charging and leaves fairness
and guaranteed admission under contention open.

## Boundary test

Take gross quotas of 589,824 and 491,520 bytes. Subtract a 640-byte
directory from each. Their free balances are 589,184 and 490,880.
Reserve 31,488 bytes in the smaller pool. The remaining pair exactly
funds one workspace. All three input arities in the gate test emit
the expected 256 sorted IDs. One extra reserved byte makes the
same request decline with zero emitted IDs. The entire attempted
sum returns to its origins. Tests also exercise mixed posting,
scratch and coverage reservations, cold and pinned balances, a
retained peer posting, cancellation, nested acquisition and opposing
concurrent owners.

For diagnostics only, enable `TL_PACKED_TRACE=1`. Whole-pool
success keeps the existing `local` or `borrowed` event. A split
fallback reports gross debits and the amount refunded on refusal.
A successful reservation returns all of its credits at the end of
use. A late storage error can unwind before the diagnostic line.

```text
packed_split requested=1048576 charged=1048576 parts=2 owner=589184 borrowed=459392 rollback=0
packed_scratch source=split requested=1048576
packed_split requested=1048576 charged=1048575 parts=2 owner=589184 borrowed=459391 rollback=1048575
packed_scratch source=declined requested=1048576
```

The observed per-order limits depend on cache grouping, ABI and
directory layout. The fixture uses explicit **net** test limits.
Do not infer the same free space for all deployments. Admission
alone establishes no improvement in elapsed time or bytes read.

## Reproduction

The [filter gate test](../crates/triplelight-storage/src/disk_index/packed/tests/split.rs)
runs each policy in a fresh process with a synthetic V5 index.
The [charge tests](../crates/triplelight-storage/src/disk_index/packed/scratch/tests.rs)
also force a failed reservation after an earlier debit. The isolated
benchmark adapter compiles the private reader sources a second time.

```sh
set -eu
cargo test --locked -p triplelight-storage --lib disk_index::packed
cargo clippy --locked -p triplelight-storage --all-targets -- -D warnings
a=bench/vldb/unified/production/Cargo.toml
cargo clippy --locked --manifest-path "$a" --all-targets -- -D warnings
cargo test --locked --manifest-path "$a" --all-targets
cargo clippy --locked --manifest-path "$a" --features pos-vectored --all-targets -- -D warnings
cargo test --locked --manifest-path "$a" --features pos-vectored --test native
ci/deslop.sh
```
