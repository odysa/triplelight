# Generated checks for wide product counts

The [single-pattern trial](terminal-product.md) and
[guarded trial](guarded-product.md) have separate generated
fixtures. Each uses its own pinned worker and graph. Run each
twice in new directories. Both repetitions on this host gave
identical receipts, including exposed query reservations and
dispatch decisions. A fresh process still shares the operating
system's file cache. The experiment makes no latency claim.

## Before and after

```mermaid
flowchart LR
  subgraph Before
    A[Independent patterns] --> B[Ordinary product]
    C[Independent stars] --> D[Direct component counts]
  end
  subgraph After
    A --> E[Checked 128-bit product]
    C --> F[Checked 128-bit component product]
    F -->|Unsupported shape| D
    E --> G[Hold overflow until a zero or end]
    F --> G
    G --> H[Check the typed scalar or record an error]
  end
```

## Results per repetition

| Graph and policy | Queries | In-range exact answers | In-range errors | Out-of-range errors | Largest charged query reservation in bytes |
|---|---:|---:|---:|---:|---:|
| 511 triples, ordinary | 13 | 6 | 1 | 6 | 0 |
| 511 triples, wide | 13 | 11 | 0 | 2 | 8 |
| 1,031 triples, direct | 15 | 12 | 0 | 3 | 64 |
| 1,031 triples, guarded | 15 | 14 | 0 | 1 | 72 |

An in-range answer here is a canonical typed integer equal to
the generated graph's exact product. The first two control
policies, ordinary and direct, use 64 bits. The opt-in policies
accept up to 128 bits. Every worker closed cleanly. The charged
bytes cover explicit query reservations and exclude process
memory. A storage error alone leaves its cause unknown.

On the [first graph](../../bench/results/wd-terminal-products/fixture.json),
the ordinary policy returned a storage error on a zero answer.
A known ground triple with no match came after a positive
prefix of size 2¹³⁶. The wide policy visited all 18 patterns
and returned zero. It also handled an absent predicate at the
end, either zero at the beginning, and the 128-bit product
255 × 256¹⁵. Both oversized positive products returned errors.

On the [second graph](../../bench/results/wd-guarded-products/fixture.json),
the guarded policy accepted 13 queries. The one oversized
positive product, 2¹³⁰, had an explicit overflow trace.
A two-leaf star outside the eligible shape used direct
evaluation and supplied the fourteenth exact answer. All
11 pairs completing with the intended two strategies had
equal component, count, seek and descriptor counters. The
direct and guarded strategies agreed on duplicate guards,
a blank node, reversed edges and both lexical spellings
of integer one.

## Reproduction

Run the two generated fixture commands from the linked trial
protocols with their respective pinned workers. Use separate
fresh output directories for each repetition. Compare the
attempt arrays and transcript digests. Executable and store
checksums can depend on the build host. Verify the published
checksums, generated graph, query order, bit widths, typed
comparison results and routes with the following command.

```sh
python3 -B -m unittest docs.vldb.test_product_controls
```
