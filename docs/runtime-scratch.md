# Reusing scratch rows in a partitioned join

The [streaming spill path](runtime-stream.md) holds one decoded row and
one candidate during a probe. These are logical capacity bounds. Reusing
those allocations is a separate decision. A rejected candidate is
particularly common when a hash key covers only a subset of the shared
variables. The one-key controls include 12,291 equal-key pairs with just
three compatible mappings.

```text
Before    buffered record → new row → key hit → clone left → conflict drops clone
                                                      └────→ success owns clone

After     buffered record → reusable decoded row → borrow for build or probe
            each key hit → reset candidate from the original left mapping
                           ├─ conflict → keep capacity private
                           └─ success  → move storage to ordered output
```

The two switches in `MemoryBudget::with_streaming_join_scratch(reader, merge)`
enable only the experimental streaming join when an operator already needs
to spill. Both default to false. Neither the server nor an ordinary
`MemoryBudget` opts in. The [wire codec](runtime-packed.md) is independent.

## Lifetime and allocation counts

The [run owner](../crates/triplelight-exec/src/limits/spill.rs) can lend
a decoded row to a callback. The borrow ends before the next decode.
Build insertion copies the IDs into the existing flat table. Probe uses
the borrowed row through its last chain visit, then drops the borrow.
The owning iterator remains available to operators that must retain rows.
A truncated record never reaches the callback.

The [candidate](../crates/triplelight-exec/src/join/spilled/stream.rs)
starts empty. Each exact key hit reserves one row if necessary and
overwrites every slot from the logical left input before running the
usual SPARQL compatibility test. A partial merge can write several
previously unbound slots before encountering a conflict. The next
attempt starts from an untouched input. On success ownership transfers
to the ordered output, and the candidate becomes empty again. Output
growth, reservation checks, sequence order and cooperative cancellation
are unchanged.

For one nonempty partition pair with `l` and `r` rows and positive fixed
width `w`, let `k` count key hits after removing hash collisions and `s`
count compatible pairs. Define `t=1` when at least one attempted pair
follows the last success. If there are no successes, `t=1` exactly when
`k>0`. Otherwise `t=0` when the final attempted pair succeeds.

* The two lending scans require two row allocations instead of `l+r`.
* Each successful pair transfers one distinct allocation to the output.
  All preceding conflicts since the previous success use that allocation.
  At termination there is one outstanding candidate exactly when `t=1`.
  Thus candidate allocation requests drop from `k` to `s+t`.
* The savings add because the borrowed row never aliases the candidate.
  With exact row capacity the combined reduction in requested payload is
  `8w(l+r−2+k−s−t)` bytes. Sum over nonempty file pairs to generalize.

This counts these two classes of allocations. It assumes normal completion
without allocator elision, failure or changed row widths. Existing charged
capacities and output materialization do not decrease. Recopying the left
row still costs CPU on every key hit. The dense control should see no
candidate savings.

## Measurement

The [96 forecasts](../bench/results/runtime-accounting/stream/reuse-plan.tsv)
were frozen at `8b40acd768fd29b3ac04ad61c08e35dbd77640b5`. The
[isolated diagnostic](../examples/spill_alloc/main.rs) executes one
query per process under a 1 MiB logical budget. It forces spilling,
takes an allocation counter snapshot immediately before and after
`query_with` and then checks every ordered RDF term. Raw ID decoding
is outside the measured call. Owned output construction occurs inside.
Each call also checks the returned variant, cleanup, reservations,
spill bytes and number of materialized rows. The schedule repeats in
reverse order. Both schedules cross raw and inline-aware spill records,
raw IDs and owned answers, and all four reuse combinations.

The [counter](../examples/spill_alloc/allocator.rs) forwards the global
allocation API to `System` in this example only. It includes successful
allocations, zeroed allocations and resizes across the whole process
during the call. It counts the full new request size for each resize.
The callee includes SPARQL parsing and ordinary evaluation. These are
allocation requests, distinct from operating-system page allocations,
live heap bytes and elapsed time. Compiler optimization or unrelated
runtime activity can change those observations. The
[report](../bench/vldb/spill/reuse_report.py) checks safety separately
and retains each mismatch to the allocation forecast.

All [192 process calls](../bench/results/runtime-accounting/stream/reuse.tsv)
returned the expected ordered RDF terms and API variant, with identical
logical reservation peaks and materialized rows within each comparison.
Each crossover contributes one control and three comparisons. Of the
[144 measured differences](../bench/results/runtime-accounting/stream/reuse-summary.json),
110 matched the exact forecast for calls, requested bytes and resizes.
The other 34 differ by up to eight calls or 6,760 requested bytes. Twenty
of those 34 differ by exactly one resize of 12 bytes in either direction.
The global counter does not identify the responsible call sites.

| Input | Answers | Predicted combined calls saved | Observed calls saved | Observed requested bytes saved |
|---|---:|---:|---:|---:|
| Large left, wildcard last | 3 | 16,386 | 16,385–16,387 | 262,164–262,188 |
| Large right, wildcard last | 3 | 16,386 | 16,386 | 262,176 |
| Large left, wildcard first | 3 | 16,385 | 16,384–16,386 | 262,148–262,172 |
| Wildcard every 256 rows | 48 | 16,336 | 16,329–16,344 | 254,716–268,136 |
| Three columns, all conflict | 0 | 16,388 | 16,387–16,389 | 393,300–393,324 |
| Dense 48 × 48 | 2,304 | 94 | 93–100 | 1,492–8,152 |

The combined intervention saves many requests even when all candidates
are rejected. The first three shapes place one wildcard among 4,097
rows, with three rows in the opposite input. Moving the wildcard from
last to first leaves one more candidate allocation after the last
success. The measured ranges overlap. The dense candidate-only
ablation predicted zero calls saved and observed zero to six. That
variation is too large to credit a benefit to candidate reuse on dense
inputs. No results were excluded from these ranges.

The [operator tests](../crates/triplelight-exec/src/join/spilled/stream/tests.rs)
also check 1,000 consecutive conflicts on the same allocation, then
its transfer to a successful output without any stray bindings.
They check cancellation in a long conflict chain and refusal during
output growth, with successful reuse of the same budget afterward.

## Reproduction

The original build used Rust 1.100.0 in debug mode on shared ARM64
hardware. No inference about latency or concurrency follows from these
counts. To replay the archived observations and rerun the experiment
from its measured revision, use the following commands from this checkout.

```sh
set -eo pipefail
root=bench/results/runtime-accounting/stream
python3 -B bench/vldb/spill/reuse.py | cmp - "$root/reuse-plan.tsv"
python3 -B -m unittest bench.vldb.spill.test_reuse
python3 -B -m bench.vldb.spill.reuse_report | cmp - "$root/reuse-summary.json"
tmp="$(mktemp -d)"
git worktree add --detach "$tmp/reuse" 8929718b2610707fc27b14cf714309dd99cabca6
(
    cd "$tmp/reuse"
    export CARGO_BUILD_JOBS=1 CARGO_TARGET_DIR="$tmp/target"
    export CARGO_INCREMENTAL=0 CARGO_PROFILE_TEST_DEBUG=0 CARGO_PROFILE_DEV_DEBUG=0
    cargo +1.100.0 test --locked -p triplelight-exec --lib -- limits:: join::spilled::stream
    cargo +1.100.0 build --locked --example spill_alloc
    python3 -B -m bench.vldb.spill.reuse_run "$CARGO_TARGET_DIR/debug/examples/spill_alloc" \
        > "$tmp/reuse.tsv" 2> "$tmp/reuse.log"
)
git worktree remove "$tmp/reuse"
python3 -B -m bench.vldb.spill.reuse_report "$tmp/reuse.tsv"
```
