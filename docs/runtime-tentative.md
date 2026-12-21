# When is a second spill read cheaper than a replacement?

The [two-move planner](runtime-repacking.md) maximizes the number of
answers it can finish under a fixed reservation limit. It must
choose before seeing the final probe. On the original 20 synthetic
suffixes it installed 260,208 new header bytes. Most of those moves
put space aside for rows that never arrived.

This follow-up keeps the two completed runs available during a
tentative final pass. It appends only to slots already paid for.
On the first compatible overflow it discards that private suffix,
releases both the index and the reader, and retries with the ordinary
two-move rule. A successful first pass avoids all replacement headers.

```text
Before
    measure index → choose capacity → install replacements
                  → open index and reader → append → reorder

After
    measure index → price path before charging index
        ├─ cannot trial or weighted read too large → same ordinary path
        └─ pin both finalized files → append in paid slots
             ├─ complete → validate both → reorder
             └─ first compatible overflow
                    → drop table and reader → undo private suffix
                    → check interruption and inputs → reprice and install
                    → one full restart → validate both → reorder
```

## Eligibility and guarantees

A hidden `MemoryBudget::with_tentative_spill_growth(weight)` needs a
streaming spilled join. It uses the credited two-move policy with its
original twofold capacity cap. It leaves codec choice, retention,
scratch reuse and spilling independently controlled.

Only a nonempty tagged result at its final contributing partition
can start a trial. The existing capacity `a` must leave room for
the full index and reader. There must be a strictly improving path
whose first move fits. Otherwise the original path runs immediately,
including any expected reservation refusal. The last gate compares
the weighted combined length of both files with the sum of the new
headers in the proposed path. Zero weight permits every eligible
trial. No switch here is enabled by default.

Consider `m≤a` rows at the boundary. The trial can emit at most
`a−m` additional compatible pairs. Conflicts do not trigger a
restart even at a full array. The first extra compatible mapping is
still the reader's one charged transient candidate. If no overflow
occurs, the trial is exactly an ordinary probe in the same order,
including duplicate matches. On overflow it stops at that record,
even in the middle of a chain. Both tagged vectors return to their
old lengths before any new allocation. Since a trial never grows
them, both capacities, all earlier row payloads and their reservation
are unchanged.

On an overflow the next pass is the prior algorithm from the same
state. It reads the entire build again and starts the probe at record
zero. No tentative row is returned twice. Both passes use the
[existing ring order](runtime-retained.md), filter hash collisions
and check every shared variable. A single final sort of sequence tags
restores input order, including when the smaller build was on the
left. There is no externally visible submission of tentative rows.

**Completion.** Assume stable available memory, immutable readable
files, no interruption and successful required allocations. If the
trial fits, the final size is at most `a`, which the planned
replacement can also finish by its original score guarantee. If it
overflows, both policies reach exactly the same continuation.
Consequently these policies have identical completion sets under
those assumptions. The implementation replans after a rollback to
respect any change in available memory. A concurrent charge may
still force a refusal. A failed replacement allocation keeps both
previous arrays as in the original installer.

## Ownership, cancellation and charges

The streaming join writes both runs once and closes every writer.
Each directory stays locked and owned by its run. The
[replay reader](../crates/triplelight-exec/src/limits/spill/replay.rs)
pins two read-only descriptors while the tentative path is active.
A renamed path cannot redirect a repeat. File size and modification
time are checked around the passes. A missing timestamp facility
disables the trial. A detected change stops the query. This assumes
the engine controls its scratch files. A malicious external writer
able to preserve both size and timestamp is outside this contract.
There is no assertion of cryptographic integrity.

The first structure check found a dependency cycle between a
general spill owner and the optional join reader. The next check
identified descriptor and ledger details leaking across this
boundary. Scans now belong to the join reader. The spill owner
knows nothing about replay. Each pin verifies its source and seeks
on reader activation, and the replay owner attributes reads to the
current phase. No baseline finding was added.

The [pair executor](../crates/triplelight-exec/src/join/spilled/stream/pair.rs)
owns a fresh ring, the full retained payload or decoded ID vector,
one read buffer, raw record, decoded scratch and merged candidate
in each pass. The output, both file summaries and the files themselves
remain live throughout. The same reader reservation covers the
sequential build and probe scans. Between attempts only the output
and metadata reservations survive. The two descriptor values are
stack objects. Filesystem cache, kernel descriptor state, allocator
rounding and process RSS are outside the [requested-byte model](runtime-staged.md#what-these-bytes-bound).

A rewind does not create a new run or count the old file as
aborted. Unwinding the whole query marks all live runs aborted
under the [query ledger](runtime-accounting.md) convention. A
cancelled or failed join never returns a partial answer. The count
of rewinds advances after dropping the tentative rows and before
the cancellation check at the barrier. It can exceed the number
of actual restarted scans.

The optional `MemoryReport` adds separate trial and restart records,
consumed bytes and fetched bytes. A record counts after a complete
decode and before delivery to the visitor, even if output growth then
fails. Consumed bytes include partial records on an I/O failure.
Fetched bytes count bytes returned by file reads to userspace,
including buffer lookahead. Neither measures physical media traffic.
A second retained build is charged and counted again. Its reservation
overlaps the entire output, never the first pass's table. On a
successful join or terminal budget refusal, the extra read relative
to the control is the **first** pass on jobs that rewind. The actual
second pass would have occurred anyway.

## A sharp decision bound

This extension was derived **after** registering the main jobs.
It is a decision result for a restricted streaming model, with
explicit units and information. No timing model is implied.

Fix an eligible boundary. Let `C` be the sum of proposed new
header bytes and `L` the two final file lengths together. Compare
immediate replacement with a fixed-capacity trial. Price one byte
of repeated input at `β` units of new header bytes. Both strategies
pay for the necessary ordinary file scan, so subtract it. Charge
only replacement arrays and repeated input. This metric excludes
ordinary output growth, memory allocation time, decoding, CPU work
and cache effects.

If the suffix fits the trial, the immediate policy pays `C` and
the trial pays zero. Otherwise the trial pays `C` plus at most
`βL` for repeating the first read. The gate **trial iff `βL≤C`**
therefore incurs regret at most

$$
\min(C,\beta L)
$$

against an oracle choosing the better of these two policies after
seeing the suffix. The bound assumes a completed pair of readable
runs, stable reservations and allocation success. It also holds
when the common continuation refuses for lack of budget, since
the extra first pass still reads at most `L` bytes.

**An instance forcing the full charge.** The two inputs have 513
existing rows in 528 slots. Their final runs each contain 256
records. Both builds are identical. The first 255 probe records
are identical misses. The last record is either another miss or
matches 36 build records. The inputs have the same counts and
byte lengths. In particular `L=8,192+2,048=10,240`.

After run metadata, `T=64,049` bytes remain. The later decoded
table costs 12,288 bytes and leaves `N=51,761` before the reader.
At every possible opening capacity `c≥513` the reader is at its
4,224-byte floor. This leaves 47,537 bytes for movement. Even
growing 513 to 514 would exceed that limit under the staged
two-array peak, and this peak is monotone in both capacities.
Thus no opening capacity below 549 can finish 549 rows. Any
successful sequence on the high input must install at least
`C=549×48=26,352` new header bytes. A direct move to 549 has a
joint peak of 64,008, while 550 needs 64,056 and is unaffordable.

**Information model.** The controller knows the prefix, counts,
file lengths, memory prices and validity conditions. It may inspect
the final records only by a forward build scan followed by a
forward probe scan with no lookahead. It can choose any legal
replacement sequence before the last probe, including after a
partial tentative scan. Changing capacity by such a replacement
discards tentative work and restarts **both** files. Ordinary
staged appends are still permitted under their existing overlap
charge. All strategies must finish both inputs. A separate join
algorithm that retains checkpoints, examines the last record first
or evicts the table before a terminal append changes this model.

**Lower bound.** Fix the random seed. Immediately before first
inspecting the last record, either the current capacity can finish
549 rows or it cannot. The choice is the same on both inputs.
In the first case the policy already paid at least `C` and
therefore has regret at least `C` on the small input. In the second
case the large input requires a new replacement and another full
pass. That policy pays at least `C` plus `βL`, giving regret at
least `βL` on the large input. Both offline costs are attainable.
The two simple policies thus attain the best deterministic worst
regret even among adaptive prefix choices in this model.

If the second case occurs with probability `p`, worst expected
regret is at least

$$
 \max((1-p)C,p\beta L).
$$

Choose a whole-file trial with probability `C/(C+βL)` and the
immediate move otherwise. This equalizes both terms and attains
`CβL/(C+βL)`. Equivalently an adversary selecting the large input
with the same probability forces this expectation. The
[arithmetic verifier](../bench/vldb/spill/tentative_bound.py)
checks all 377 resident capacities and 256 supported integer
weights. Randomization is a theoretical comparison only. The
implemented gate is deterministic.

## Evidence and regressions

The [registered 424 attempts](../bench/results/runtime-accounting/stream/tentative-plan.tsv)
were frozen at `a6d50d21785e465113c4f2b5e20f1c6508c14575`.
The [simulator](../bench/vldb/spill/tentative.py) uses the earlier
unrestricted capacity search and generates each record width,
first overflowing record, predicted reader fills and repeated
reservations. Every [observed field](../bench/results/runtime-accounting/stream/tentative.tsv)
matched. The 84 earlier cases also reproduce their two-move control
exactly. The 15 additional cases place compatible mappings at the
front or back of the probe. There are four ordinary strategies on
those 99 cases and 28 further allocation fault attempts.

The [summary](../bench/results/runtime-accounting/stream/tentative-summary.json)
separates the cohorts. All four strategies complete the same 80
jobs and hit the same 19 memory limits. Totals include those
refusals. They describe a planted set of boundary cases and must
not be extrapolated to corpus frequencies.

| Policy | Trials | Rewinds | Replacement headers | Extra consumed | Extra fetched | Change in cumulative admissions |
|---|---:|---:|---:|---:|---:|---:|
| Always install when planned | 0 | 0 | 2,647,200 | 0 | 0 | 0 |
| Trial at weight 0 | 76 | 49 | 1,809,600 | 332,504 | 389,264 | −124,496 |
| Trial at weight 1 | 72 | 47 | 1,834,368 | 301,800 | 356,304 | −141,624 |
| Trial at weight 4 | 35 | 29 | 2,334,000 | 158,912 | 191,864 | +54,632 |

All amounts are bytes. Weight zero eliminates all 260,208
replacement header bytes on the original 20 cases, keeps 19
completions and needs no restart there. In contrast, on the 44
older non-primary cases outside the second boundary panel it
rewinds 33 times and adds 326,104 cumulative reservation bytes.
Across all 99 it discards 3,645 tentative rows, repeats 13,133
record decodes and charges 14,464 more retained bytes over time.
No reservation peak rises on these cases. Twenty-six fall by up
to 1,061 bytes. The biggest cumulative increase on one job is
24,800 bytes on an unsuccessful 288-answer suffix.

In the 399-row prefix with 117 later answers the overflow record
can be first reached after 39 of 185 probes or after all 185.
The first trial consumes 6,232 or 7,400 bytes respectively across
build and probe. Both read 7,400 bytes into userspace. On restart,
both read the entire 7,400 again. The [last-record adversary](../bench/results/runtime-accounting/stream/tentative-last.tsv)
separately confirms the 10,240-byte lower-bound instance at weights
zero, one and four with its immediate control.

Of 28 attempted faults, four never reach an allocation because a
zero-hit trial completes. Four of the twelve actual first-move
faults and six of the twelve second-move faults still complete.
The remaining failures return no rows. Tests also exercise a
flipped build with both scratch choices, a shortened file, changed
modification times before and during replay, and on Unix, a path
replaced after rollback.

The [five cancellation receipts](../bench/results/runtime-accounting/stream/tentative-interrupt.tsv)
record 50,720 bytes unwound during the trial, 37,048 after rollback,
53,440 during replacement, 64,040 during replay and 50,368 just
before returning a completed replay. The barrier case has no
replacement request and no replay reads. Every interruption records
the entire 15,352 spill bytes aborted, cleans both directories and
reuses the budget for a fresh successful join.

The [public queries](../bench/results/runtime-accounting/stream/tentative-public.tsv)
exercise all three weights, three codecs and both raw and owned Rust
answers. Each must produce the expected 192 typed rows in order.
These calls use randomized partitioning. The private trials impose
a deterministic partition order to reach the boundary and compare
all successful ordered bags with a nested product. These are
structural measurements on a shared host. They establish neither
a time saving nor the probability that a real query starts a trial.

A [separate checkpoint experiment](runtime-checkpoint.md) relaxes
the full-reset assumption. It preserves a paid prefix while the
build restarts, seeks to an exact probe record and verifies the
first missing partner. The regret bounds above apply to full
resets only.

## Reproduction

Measured worker `3c5639d02f3e86f7bbe0571dd9196ab0a35b0965`, 64-bit build.

```sh
set -eo pipefail
root=bench/results/runtime-accounting/stream
tmp="$(mktemp -d)"
python3 -B -m bench.vldb.spill.tentative | cmp - "$root/tentative-plan.tsv"
python3 -B -m unittest bench.vldb.spill.test_tentative
python3 -B -m bench.vldb.spill.tentative_report | cmp - "$root/tentative-summary.json"
git worktree add --detach "$tmp/worker" 3c5639d02f3e86f7bbe0571dd9196ab0a35b0965
(
    cd "$tmp/worker"
    export CARGO_BUILD_JOBS=1 CARGO_TARGET_DIR="$tmp/target"
    export CARGO_INCREMENTAL=0 CARGO_PROFILE_TEST_DEBUG=0 CARGO_PROFILE_DEV_DEBUG=0
    cargo +1.100.0 test --locked -p triplelight-exec --lib \
        -- --nocapture limits:: join::spilled::stream --test-threads 1 \
        > "$tmp/unit.log" 2>&1
    cargo +1.100.0 test --locked --test spill \
        -- --nocapture --test-threads 1 > "$tmp/spill.log" 2>&1
)
git worktree remove "$tmp/worker"
for part in joins last interrupt public; do
    log="$tmp/unit.log"
    if [ "$part" = public ]; then log="$tmp/spill.log"; fi
    suffix="-$part"
    if [ "$part" = joins ]; then suffix=""; fi
    python3 -B -m bench.vldb.spill.tentative_report --source "$part" --extract "$log" |
        cmp - "$root/tentative$suffix.tsv"
done
```
