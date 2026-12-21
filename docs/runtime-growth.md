# Preventing lost completions after reducing a join index

A [retained compressed build file](runtime-retained.md) never occupies
more charged index bytes than the alternative flat ID array. That local
comparison does not guarantee query completion. The smaller index can
leave room for an output vector to reserve extra slots, and those slots
survive while the next index is loaded.

The counterexample below loses a completion despite a lower peak charge.
An opt-in packed join now preserves the flat path's output capacity
decisions whenever another file pair follows and the flat path can
still append. This is a guarantee about a particular reservation model.
It does not imply lower RSS, fewer CPU cycles or higher throughput.

```text
Before
    smaller index → spend current free bytes on output
                  → enlarged output + next index → possible refusal

After
    smaller index → compute charged savings after reader adjustment
                  → reproduce a feasible flat growth if another pair follows
                  → release the margin on a required append the flat plan cannot admit
    final pair    → use the full available space
```

## A measured inversion

The [test](../crates/triplelight-exec/src/join/spilled/stream/tests/growth.rs)
controls the two file numbers directly, then calls the same partition
probe as an ordinary streaming join. This isolates both possible orders
and the case where both keys hash to the same file, independently of
hash seeding. It uses internal mappings of term IDs, outside SPARQL
parsing. Each input has 1,179 three-slot rows, so each separately passes
the 64,089-byte row-size limit. All calls write 34,592 packed bytes.

The first key has 513 rows per input and 257 compatible pairs in the
critical case. The flat table needs 28,712 bytes. The retained table uses
3,976 bytes of archive in place of 12,312 ID bytes and therefore needs
20,376. The second key has 666 rows on each side and no compatible pairs.
Its full-width build file exceeds the retention threshold. Both paths
therefore need a 34,832-byte second table.

After 40 bytes of run metadata and the first table, the flat and retained
plans have 35,337 and 43,673 bytes free. Their reader charges are 4,545
and 5,587. This leaves 30,792 and 38,086 for output. Each output slot
costs 72 bytes including 48 bytes of headers. When the 257th output
arrives, the old 256 headers cost 12,288 bytes during replacement. The
largest affordable next capacities are

$$
\left\lfloor(30{,}792-12{,}288)/72\right\rfloor=257,
\qquad
\left\lfloor(38{,}086-12{,}288)/72\right\rfloor=358.
$$

The second reader needs 4,224 bytes. The next table and the 358 slots
already hold 60,648 including metadata. Only 3,441 remain. The flat
plan completes, while the unguarded packed plan refuses. The guarded
plan holds 257 slots and completes. All three behave identically on
the SPARQL compatibility relation.

| Narrow file first, 257 outputs | Capacity leaving file one | Peak reserved | Outcome |
|---|---:|---:|---|
| Decode the build | 257 | 64,089 | complete |
| Retain without a guard | 358 | 64,067 | next reader refused |
| Retain with the guard | 257 | 57,600 | complete |

## Rule and proof

Compare the two joins on the same input files, in the same order, with
the same build orientations and readable, immutable contents. Assume
the budget has no concurrent changes from other operators, allocations
succeed, sizes are representable and no interrupt occurs. All claims
refer to the implementation's byte charges.

For one pair let `s≥0` be the reduction in table bytes. Let `a` be free
space just after charging the compressed table, and write
`B(x)=clamp(floor(x/8),4096,65536)` for the reader's variable part.
A feasible flat continuation requires `a≥s`. The [retained
probe](../crates/triplelight-exec/src/join/spilled/stream/retained.rs)
computes the margin

$$
D=s-(B(a)-B(a-s)).
$$

The reader function rises by at most one per additional byte, so
`0≤D≤s`. The margin is exactly the extra room after both opening charges.
It is arithmetic only. It neither reserves dummy space nor records a
speculative refusal.

In a nonfinal contributing pair, output is tagged. Suppose `n` slots
are full, each costing `p` with `h` header bytes. After reserving `nh`
for possible header overlap the compressed plan has `F` free bytes.
If `F−D≥p`, limit growth to the same number of slots that the flat path
would request, using `floor((F−D)/p)` as the available increment. Otherwise
use ordinary growth with `floor(F/p)`. The latter case only matters
after a mandatory append the flat path could not have admitted.
The [output owner](../crates/triplelight-exec/src/join/spilled/stream/ordered.rs)
never spends more than the real budget.

**Claim.** Subject to the assumptions above, if the flat streaming join
completes under its reservation checks, the guarded retained join also
completes and emits the same ordered mappings.

* For every contributing pair before the last, induction preserves the
  same entering capacity as the flat path. The cheaper table and reader
  together fit if the flat pair fits. Before each capacity change the
  live output sizes agree, and the packed path has exactly `D` additional
  bytes. If the flat path can append, the overlap fits and `F−D≥p`.
  The request is therefore identical. At the partition boundary the
  two index and reader charges disappear, leaving equal capacities.
* The final pair has no later index charge to protect. With fixed space
  `M` for the output, ordinary growth doubles the current capacity or
  truncates it at `floor((M−nh)/p)`. At zero capacity the initial target
  is one. A truncated growth to `j` cannot be followed by another append
  past `j`, since `(j+1)p+jh≥(j+1)p+nh>M`. Consequently additional space
  cannot lower the maximum reachable length. Up to the first truncation
  both paths make the same doublings, and the larger budget can take at
  least the truncated size.
* Direct order occurs only when one contributing pair exists. If its
  Cartesian cap fits, the [earlier growth guarantee](runtime-stream.md)
  covers every possible output. Otherwise the ordinary truncation
  argument applies. Exact folded-code equality and restoration of both
  source ordinals give the same ordered result.

A corresponding limitation holds in an online model with no trimming
and unknown future pair requirements. If a policy leaves a larger
capacity `c′>c` than a still-feasible flat plan, a later pair can leave
exactly `cp` bytes for output while emitting nothing. The flat plan can
keep its vector, but `c′p` does not fit. This is a limitation of that
model. A policy with additional information or a different output layout
may behave differently.

## Verification and limits

The [initial 42 attempts](../bench/results/runtime-accounting/stream/guarded-before.tsv)
and [final 63 attempts](../bench/results/runtime-accounting/stream/guarded.tsv)
cover all three routings at seven planted answer sizes. Every control
row agrees between revisions. The unguarded version completed eight of
21, gaining three cases while losing the one above. The guard completed
nine of 21 and preserved all six flat successes. For the wide file first,
the three additional successful sizes were 258, 357 and 358. All three
layouts still failed to open the reader when the keys shared one file.

The original [forecast](../bench/results/runtime-accounting/stream/guarded-plan.tsv)
at `8f66c498f3de9903b1b78da1b227774dbbfcc207` omitted the zero
unwind field on successful rows. The first comparison therefore failed
on 14 of 42 controls. The [normalizer](../bench/vldb/spill/guarded_plan.py)
inserts that zero only. It retains every other value and the original
file. The [completed forecast](../bench/results/runtime-accounting/stream/guarded-complete.tsv)
was committed after observing the two controls and before running the
guard. All 63 rows match the completed schema. This is a corrected
registration.

A separate [integer enumeration](../bench/vldb/spill/guarded_report.py)
checks 388,350 single-growth sequences at three payload-to-header ratios.
All 198,025 cases where flat completes reproduce its capacity with the
guard. Unguarded growth takes more slots in 35,115 of these states.
The guard admits another 21,690 cases where flat would stop. It also
loses 11,728 cases to unguarded growth when the flat plan fails. This
counts abstract states, including hypothetical initial capacities,
without assigning workload probabilities. It highlights a real cost
of protecting later partitions.

## Reproduction

These are logical accounting and result checks on a shared development
host. The files contain neither workload timings nor private queries.

```sh
set -eo pipefail
root=bench/results/runtime-accounting/stream
python3 -B bench/vldb/spill/guarded.py | cmp - "$root/guarded-plan.tsv"
python3 -B -m bench.vldb.spill.guarded_plan | cmp - "$root/guarded-complete.tsv"
python3 -B -m unittest bench.vldb.spill.test_guarded
python3 -B -m bench.vldb.spill.guarded_report | cmp - "$root/guarded-summary.json"
tmp="$(mktemp -d)"
for name in guarded-before guarded; do
    sha=97e2371de021df4315a0483913ee768d043d2b9a
    if [ "$name" = guarded ]; then sha=5b8e6eacdf92ffa3f908b9a77171ad6413e1a6ba; fi
    git worktree add --detach "$tmp/$name" "$sha"
    (
        cd "$tmp/$name"
        export CARGO_BUILD_JOBS=1 CARGO_TARGET_DIR="$tmp/target-$name"
        export CARGO_INCREMENTAL=0 CARGO_PROFILE_TEST_DEBUG=0 CARGO_PROFILE_DEV_DEBUG=0
        cargo +1.100.0 test --locked -p triplelight-exec --lib \
            join::spilled::stream::tests::growth -- --nocapture --test-threads 1 \
            > "$tmp/$name.log" 2>&1
    )
    git worktree remove "$tmp/$name"
    python3 -B -m bench.vldb.spill.guarded_report --extract "$tmp/$name.log" | cmp - "$root/$name.tsv"
done
```

The next [controlled experiment](runtime-staged.md) isolates sequential
header moves and a pair of incompatible suffixes at the same growth point.
