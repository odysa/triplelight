# Recovering output slots at the final spill boundary

Keeping the [exact sizes](runtime-lengths.md) of all remaining spill
files still leaves two cases indistinguishable. The same prefix
emits 512 rows. The next probe emits either two rows followed by no
later matches or one row followed by 23 more. The old policy had to
choose between capacities of 514 or 513 before that probe. We let it
keep 514 and give it one chance to reduce capacity **after** the probe.

A hidden per-query option `MemoryBudget::with_contracting_spill_growth()`
enables this experiment. It includes the residual file summaries when
requested with the packed retention gate. It requires a streaming
spilled join. Direct-order outputs and other operators are unaffected.

```text
Before
    tagged output and old header capacity
       → open final index and reader → append and reorder

After
    known last build layout, old capacity and occupied rows
       → largest reachable total after each possible contraction
          ├─ no gain or either allocation fails → retain both arrays
          └─ both new arrays ready → move headers and drop old arrays
       → open the same final index and reader → append and reorder
```

## The restricted optimization problem

Work at the boundary immediately before the last contributing pair.
Earlier indexes and readers have been released. There are `m` rows
in two arrays of logical capacity `a`. As in the
[staged model](runtime-staged.md), use `d` bytes for one row's ID
payload, `L≥S` for the two header sizes, `h=L+S` and `p=d+h`. The
old reservation is `pa`, including ID credit for unused slots.

Let `T` be the budget left after persistent and unrelated charges.
The final index costs `I`. The prior file gate has already chosen
its representation. Neither the choice nor the measurement of file
length changes in this experiment. Define `N=T−I`, the fixed
reader cost `K`, and the adaptive buffer

$$
 B(f)=\min\{65536,\max(4096,\lfloor f/8\rfloor)\}.
$$

Consider at most one transactional contraction to `m≤c<a` before
opening the last index. Keep the old reservation and obtain both
new header arrays before moving anything. This needs `pa+hc≤T`.
The old output requires no extra transaction if left in place.

For a chosen capacity `c` the normal reader sees `f=N−pc` bytes.
The pair opens exactly when

$$
 f\ge D=K+\min\{65536,\max(4096,\lfloor(K-1)/7\rfloor)\}.
$$

This follows from the [reader inversion](runtime-certified.md).
Set `R(c)=0` when the pair cannot open. Otherwise let
`M(c)=N−K−B(N−pc)`, capped at the supported allocator size.
All capacities and products below are integers. Define

$$
 F(c)=\left\lfloor M(c)/p\right\rfloor,\quad
 G(c)=\min\left\{
 \left\lfloor\frac{M(c)-pc}{L}\right\rfloor,
 \left\lfloor\frac{M(c)-(d+S)c}{h}\right\rfloor
 \right\}.
$$

Then the greatest reachable final number of rows is

$$
 R(c)=\max\{c,\min\{F(c),G(c)\}\}.
$$

**Proof.** Append freely until capacity `c` fills. A growth to `j>c`
needs at most `M(c)` bytes for each of the staged peaks `pc+Lj`,
`(d+S)c+hj` and `pj`. Inverting those inequalities gives the two
limits. A later growth to the same target from a larger full prefix
only costs more. The [terminal rule](runtime-certified.md) attains
this bound without knowing the remaining number of compatible rows.
Each terminal growth transfers only headers and preserves ID payloads.

**Optimization.** The feasible contracted interval ends at

$$
 u=\min\{a-1,\lfloor (N-D)/p\rfloor,\lfloor (T-pa)/h\rfloor\}.
$$

Ignore an empty interval. `F` is nondecreasing because increasing
`c` shrinks the buffer or keeps it unchanged. Each increment can
return at most `ceil(p/8)` bytes, at most both `p` and `d+S` for
these header sizes. Therefore `G` is nonincreasing. Their minimum
has a maximum at the crossing or its neighbor, or an endpoint if
they do not cross. The `c` term reaches its maximum at `u`.
A binary search and these constant-many comparisons find the optimal
value `r`. To break ties, locate the first `c` with `F(c)≥r`.
If this does not attain `r`, the nonincreasing movement limit
prevents any later gain from a move. Only `u=r` can attain it.

This gives an exact `O(log(a−m+1))` choice in constant scratch
space. Keep the old capacity whenever `R(a)≥r`. A successful
replacement strictly increases the reachable final length. If the
best affordable transition is unhelpful but the ideal one would
help, offer its actual byte request to the ledger. Under a fixed
budget this attempt necessarily fails and the result stays intact.
Every previously completing suffix still fits under the assumptions
of a fixed budget, valid files, representable sizes, successful
subsequent allocations and no interruption. The theorem optimizes
one contraction with the existing reader and append policy. It
does not cover alternative reader sizing, expansion before opening,
multiple moves or spilling output.

## Why partial contraction matters

On a three-column fixture, `d=L=S=24` and `p=72`. There are
`T=64,049` bytes after 40 bytes of metadata. The last build has 185
wide rows and costs `I=9,448`. Thus `N=54,601` and `K=128`.

| Kept slots | Buffer bytes | Output allowance | Reachable rows |
|---:|---:|---:|---:|
| 514 | 4,096 | 50,377 | 535 |
| 513 | 4,096 | 50,377 | 536 |
| 298 | 4,143 | 50,330 | 699 |
| 297 | 4,152 | 50,321 | 698 |
| 258 | 4,503 | 49,970 | 694 |

For the indistinguishable pair the 514 filled slots need no move.
The 513 filled slots permit a replacement costing 24,624 extra bytes.
That choice reaches all 536 outputs.

For another fixture only 258 slots are filled. Three records match
each of 147 later hits, demanding 699 rows. Trimming to the current
length increases the adaptive reader buffer. A replacement with 298
slots instead reaches 699. Keeping 298 slots is the least costly
way to reach that result under the current rule.

## State transfer and accounting

The [implementation](../crates/triplelight-exec/src/join/spilled/stream/ordered/staged/contract.rs)
first calls `try_charge(hc)`. It obtains both new arrays with
`try_reserve_exact` while the old ones remain untouched. A failed
allocation or excess returned capacity drops the temporary vectors
and charge. A successful move drains both arrays in lockstep. It
preserves source positions, row order, duplicate mappings and
addresses of all populated ID arrays. After installation it reduces
the old charge to `pc` and releases the temporary charge.

The standard report distinguishes actual budget refusals from
vector allocation failures. Four optional `spill_replacement_*_bytes`
counters report cumulative header requests, successful installs,
budget denials and allocation failures. Denied bytes also contribute
to the ordinary refusal counters. A query can still finish after an
optional refusal. An interruption during transfer unwinds the entire
private result. For an unsaturated report read after completion, the
difference between requests and the three outcomes captures unfinished
transfers. Cancellation is checked before allocation, every 4,096
moves and after installation. Tests cover interruption at the first
and the 4,097th transfer, cleanup of both run directories and reuse
of the budget.

As before, these bounds concern requested payload and simultaneous
logical reservations. They exclude allocator rounding and metadata,
resident memory, system caches, stack and unrelated objects. Both
replacement arrays must report the requested capacity for commit.
The [allocator envelope](runtime-staged.md#what-these-bytes-bound)
still applies during an unsuccessful attempt. With allocator size
function `A` the two additional header blocks can occupy
`A(cL)+A(cS)` before either old array is freed.

## Fixed experiments

The [210 predictions](../bench/results/runtime-accounting/stream/contraction-plan.tsv)
were committed at `c1458a7472a26c29e0c746c2dbc5b7f4562c9c66`
before the worker. The [independent Python model](../bench/vldb/spill/contraction.py)
enumerates every admissible capacity. Each worker result checks an
independent nested-loop product on the same mapping vectors. Completed
orders must agree exactly, including all duplicates. Refusals must
return no partial rows, remove the runs and permit worker reuse.

All [210 calls](../bench/results/runtime-accounting/stream/contraction.tsv)
matched the registration, including every ordinary and speculative
refusal. The [summary](../bench/results/runtime-accounting/stream/contraction-summary.json)
retains all failures. Each cell below counts completions. The panels
are deliberately selected and have different populations.

| Panel | Calls per arm | Fixed capacity | Trim to length | Optimized |
|---|---:|---:|---:|---:|
| Original suffixes | 20 | 19 | 17 | 19 |
| Additional boundaries | 20 | 14 | 7 | 15 |
| Equal individual lengths | 2 | 1 | 2 | 2 |
| Opening and final limits | 3 | 0 | 2 | 2 |
| Three matches per later hit | 7 | 0 | 2 | 5 |
| Transaction budget | 6 | 2 | 3 | 3 |

A [separate grid](../bench/results/runtime-accounting/stream/contraction-grid.tsv)
compares the logarithmic plan to explicit transitions at six payload
widths and both buffer clamps. Across 54,686 checks it chose 23,147
affordable replacements, including 14,585 above the occupied length.
Another 9,240 states had only unaffordable gains. The Rust check
enumerates capacities and growth orders. The accompanying Python
script independently reconstructs the aggregate counts.

The first local replay of the earlier prefix guard had an obsolete
iteration-specific exclusion in the invoking script. Rechecking all
63 entries with the committed earlier verifier succeeded on that same
log. A separate structural gate reported ownership of the layout
outside the planner. Moving the complete transition price into the
planner preserved all 210 entries and all grid counters exactly.

The prior [residual arm](runtime-lengths.md) keeps its bit-for-bit
accounting on all 42 repeated cases. A naive trim to `m` loses
two of the 19 previous completions on the first panel and eight
of 14 on the second. The optimized rule raises the peak by 61
bytes on one common primary success. It commits twice on the
primary panel despite no additional completion there. Each commit
moves `m` header pairs. Copy cost and allocator overhead remain
unmeasured.

**A denied transaction can coexist with success.** After the first
300-row build, `a=551` and available space is `64,049−72·551=24,377`.
With 507 rows the 24,336-byte request fits by 41 bytes and the result
can reach 675. With 510 rows the 24,480-byte request exceeds available
space by 103 bytes. Keeping the old arrays can still reach 631 rows.
Thus a 630-row demand succeeds after the refusal. Demands of 633 and
672 both fail, with separate entries for the failed optional request
and the unsuccessful ordinary growth.

Of 36 additional fault-control calls, six hit the ledger before
allocation and two needed no replacement. In the remaining 28,
one of the two `try_reserve_exact` calls receives a deliberately
unrepresentable capacity in test builds. The ordinary requested
header bytes of these 28 transactions total 494,400. Both vectors
retain their original contents on failure. Two calls still complete.
All 36 agree with the fixed policy's status and answers. This
tests deterministic fallible-allocation handling without exhausting
system memory.

The [public panel](../bench/results/runtime-accounting/stream/contraction-public.tsv)
includes six raw or fully decoded Rust calls across three codecs under
ordinary partitioning. All require 192 typed answers. The tests do
not infer how often ordinary queries reach this boundary. No latency,
RSS, HTTP throughput or physical allocator claim follows from this panel.

The [bidirectional follow-up](runtime-repacking.md) considers expansion
at the same boundary, including a safe contraction before expanding.

## Reproduction

Measured implementation `59c67570ed3ace515b184441c6e483c38d6c6cee` on a 64-bit target.

```sh
set -eo pipefail
root=bench/results/runtime-accounting/stream
tmp="$(mktemp -d)"
python3 -B -m bench.vldb.spill.contraction | cmp - "$root/contraction-plan.tsv"
python3 -B -m unittest bench.vldb.spill.test_contraction
python3 -B -m bench.vldb.spill.contraction_report | cmp - "$root/contraction-summary.json"
git worktree add --detach "$tmp/worker" 59c67570ed3ace515b184441c6e483c38d6c6cee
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
for part in joins grid public; do
    log="$tmp/unit.log"
    if [ "$part" = public ]; then log="$tmp/spill.log"; fi
    suffix="-$part"
    if [ "$part" = joins ]; then suffix=""; fi
    python3 -B -m bench.vldb.spill.contraction_report --source "$part" --extract "$log" |
        cmp - "$root/contraction$suffix.tsv"
done
```
