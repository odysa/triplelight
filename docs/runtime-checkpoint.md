# Keeping a paid spill prefix through a restart

A [tentative final probe](runtime-tentative.md) that overflows
normally drops every tentative row. It then reads both files from
byte zero. Here the build still restarts at zero. The probe restarts
at the first missing output instead, identified by a byte position,
a record ordinal, the number of earlier compatible partners within
that record and the original sequence pair.

```text
Before
    trial overflows → discard all new rows → replace → scan both files again

After
    original replacement path → price the maximum surviving prefix
        → append in paid slots and remember first unprotected match
        ├─ no overflow → ordinary completion
        └─ overflow → release table and reader
              → truncate to protected prefix → replace on the same path
              → rebuild from zero → seek within probe
              → skip delivered partners → verify first missing sequence pair
              → continue the original bag → restore order once
```

## Maximum retention at the original header price

Use the [two-move model](runtime-repacking.md). There are `m>0`
materialized rows in `a` paid slots, `h>0` bytes of headers and
`d≥0` bytes of IDs per slot. The joint limit before reopening
the files is `T`. Let `P` be the baseline planner's affordable path
of one or two moves, with `x₀=a`. It increases the attainable
result size and preserves the old completion score after the
first move if a second allocation fails.

Suppose `r` rows remain live after a trial overflow, with
`m≤r≤a`. The resident charges at both endpoints of every move
are unchanged. Each new capacity must hold `r`. During replacement
the two header arrays overlap and `dr` bytes of IDs remain live.
Thus the largest retainable count is exactly

$$
r_*=\min\left(a,\min_{(x,y)\in P}
\left\{y,\left\lfloor\frac{T-h(x+y)}d\right\rfloor\right\}\right).
$$

Omit the fraction when `d=0`. A feasible original path ensures
nonnegative numerators and `r_*≥m`. Every listed inequality is
necessary. They suffice because, just as in the original installer,
both old and new resident charges already fit. This takes constant
time beyond the existing logarithmic planning work. It needs no
index over the output.

**Theorem.** Among all sequences of replacements with the original
capacity cap, safety set, attainable score and no larger sum of new
header bytes, this fixed path already maximizes prefix retention.

**Proof.** First fix the initial `m`. Reaching the target with a
single direct move to `v` means that the planner chose the least
such `v`. A smaller successful endpoint would be directly affordable
by monotonicity in the destination. Any competing sequence therefore
pays at least `hv`. Every additional move has positive price.

If a direct move cannot reach the target, let `z` be the smallest
safe, directly affordable intermediate capacity chosen by the planner.
Every successful path visits a smaller capacity than `a`. Otherwise
its last edge could be replaced by a direct one. Its least visited
capacity can be reached directly by monotonicity. It must be an
intermediate state, since the destination is unreachable directly.
Consequently every preterminal state is at least `z`. The last
edge would also fit from `z`. The chosen final capacity `v` is
the least one reaching the score from `z`. Every competing sequence
pays at least `h(z+v)`, with equality only for `z,v`.

The original cheapest path is unique in either case. Increasing
the retained count can only raise overlap charges and remove
capacities too small to hold it. It cannot introduce any new path
at the same price. The formula therefore gives the maximum for
all allowed paths, regardless of their length.

The result keeps the number of input pairs already processed in
the original demand bound. In particular, retaining `r−m` rows
must not increase a bound of `m+n_b n_p` to `r+n_b n_p`. A
truncation or failure of either replacement still leaves the
corresponding original capacity and reach. This guarantee assumes
stable available memory, unchanged files and the same allocation
outcomes. It protects the original second-move fallback as well
as the pre-replacement continuation.

## Additional admission cost

Retaining more rows costs no new header bytes, but it can increase
the reservation needed while old and new arrays overlap. For any
fixed edge that increase is at most `d(r−m)`, since its joint
charge is the maximum of two fixed resident charges and an affine
overlap charge of slope `d`. The reservation returns to the same
resident value after either installation or a failed allocation.
For a path of length `k≤2`, the additional cumulative increments
are therefore at most `kd(r−m)`. The increase in the maximum
reservation is at most `d(r−m)`. Both statements concern logical
payload, under the [existing allocator model](runtime-staged.md#what-these-bytes-bound).

The cumulative bound is tight. Consider a planner input with
`T=64,049`, `m=198`, `a=415`, `h=48`, `d=24`, a decoded
two-row build costing 96 bytes and a 316-record probe. The
planner's path is `415→397→829`, with completion scores of
825, 825 and 829. It may retain 216 rows. The joint charges
rise from 43,728 and 63,600 to 44,160 and 64,032. These increments
of 432 each add exactly 864 bytes. A 217th retained row would
require 64,056 bytes on the second move. This is a finite
planning witness, separate from the end-to-end fixture panels.

## Resuming without double publication

Use `MemoryBudget::with_checkpoint_spill_growth(weight, retain)`
with a streaming join. The [existing gate](runtime-tentative.md)
still prices both complete files before starting a trial. In this
experiment `retain=false` seeks past an initial prefix of misses.
With `retain=true` we first apply the maximum retention formula.
Both choices remain optional. A successful trial publishes once
through the same final ordering step.

At trial time the next record starts at the bytes fetched into
userspace minus the unread bytes still in the reader. Its record
ordinal, unlike its byte offset, always increases by one. The
[checkpoint](../crates/triplelight-exec/src/limits/spill/replay/checkpoint.rs)
remembers the first compatible result that would follow the
protected rows. For that result it saves the probe's exact start
offset and ordinal, the rank among compatible build records from the
same probe and both source sequence numbers. This is constant
stack state. A fixed-width multiplication would be wrong for the
mixed-width packed runs. Using bytes fetched alone would often
seek past the next record.

An overflow does not publish the trial. The reader and table drop
before the output is truncated. The protected rows and sequence
tags survive together. The build reopens and reserves the entire
index from scratch. The probe seeks on its original pinned descriptor,
starting its loop at the saved ordinal. This preserves both the
remaining record count and the final packed framing check. The
restart skips exactly the saved number of compatible partners from
the first resumed probe. It must then rediscover the saved sequence
pair before the next probe or EOF. A mismatch is a storage failure.

**Why this preserves a bag.** Each run has unique source positions,
including for duplicate terms. A rebuilt ring can contain different
hash collisions, but records with the same complete join key retain
their original relative order. Compatibility is deterministic. By
construction every output from a skipped probe belongs to the
surviving prefix. Earlier partners from the checkpointed probe also
belong to that prefix. The remaining ordered pairs are exactly the
suffix starting at the saved position. No output is duplicated or
lost. The final order restoration handles a transposed build as
before. The restart rechecks compatibility for skipped partners
within a record. It does not get their CPU cost for free.

A quota change observed at the rollback barrier discards any
remaining tentative rows and both saved positions. The worker then
restarts both files from zero and replans against the new quota.
A change after this check is handled by the ordinary charged
installer and reader. Interrupted output remains private. A shortened
or visibly modified input still terminates the query. The original
[ownership and timestamp assumptions](runtime-tentative.md#ownership-cancellation-and-charges)
apply throughout.

## Evaluation protocol

The [registration](../bench/results/runtime-accounting/stream/checkpoint-plan.tsv)
at `611a90444725abf0afca6059403ea97e7ac40132` includes 371
attempts. The [independent oracle](../bench/vldb/spill/checkpoint.py)
tries every prefix length against the sequence of charged overlaps.
It enumerates all records and their compatibility counts to locate
the first missing match. The earlier 99 jobs use the same no-seek
control. Twenty-two new jobs add variable record lengths, distinct
partners, hits in the middle of the probe and cases where every
tentative row survives. Three ordinary arms on 121 jobs plus eight
forced allocation faults give the registered total.

The [graph check](../bench/vldb/spill/checkpoint_bound.py) enumerates
all 350 coordinate-monotone binary transition matrices of sizes one
through five. Each capacity may be excluded, safe, or a target.
For all 87,532 choices of a safe nontarget start with at least one
target, it compares every simple first-hit path. Of 59,800 reachable
instances, 6,807 need two moves and 17,918 have multiple paths of
minimum length. Every instance has exactly one cheapest successful
path by header bytes.

## Results and limits

All [371 registered receipts](../bench/results/runtime-accounting/stream/checkpoint.tsv)
matched the frozen predictions. Every successful ordered bag
matched a direct nested product of the input rows. The
[summary](../bench/results/runtime-accounting/stream/checkpoint-summary.json)
retains every failure. All three ordinary arms finished the same
96 of 121 jobs, rewound 70 times and installed 2,184,528 header
bytes each. The 25 ordinary failures per arm remain budget failures.

| Arm over 121 jobs | Protected new rows | Dropped rows | Probe records skipped | Replay record bytes | Replay bytes fetched | Extra reservation increments |
|---|---:|---:|---:|---:|---:|---:|
| Restart both | 0 | 7,849 | 0 | 591,744 | 604,516 | 0 |
| Seek past misses | 0 | 7,849 | 4,209 | 527,404 | 540,176 | 0 |
| Also keep paid rows | 1,523 | 6,326 | 5,383 | 518,012 | 530,784 | 36,552 |

The byte columns count the build and the probe on the second
pass only. All arms read the same tentative prefixes. Relative to
immediate replacement the three arms still consume an additional
523,076, 458,736 and 449,344 record bytes respectively. The
corresponding additional buffered reads cost 597,124, 532,784
and 523,392 bytes. The last arm raises 12 high-water marks,
each by at most 24 bytes. Its 10 partial probes skip 11 previously
delivered partners after compatibility checks.

**Sensitivity.** In the original 99 jobs, seeking alone saves
21,056 replay bytes and retention saves only another 504.
Retention adds 4,128 cumulative reservation bytes there. The new
cases were selected to exercise path boundaries. Pooling them
with the earlier cases exaggerates the marginal benefit for the
earlier population. For an initial controlled trial, keep seek-only
as a separate candidate.

Three selected cases illustrate where the remaining work goes.

* With all 36 matches in the last probe, the first pass consumes
  all 10,240 record bytes. The restart skips 255 records, yet
  still needs the 8,192-byte build and the final 8-byte probe.
* The compressed case with 296 previous answers and 219 new ones
  skips 183 mixed-width probes totaling 4,756 bytes. It keeps
  one compatible partner of the next probe. The remaining pass
  consumes 4,200 bytes including the entire 3,616-byte build.
* In the 440-record case with 270 previous and 259 new answers
  all 258 trial results survive. Only the last probe is reread.
  The restarted pass still consumes 14,088 bytes.

Forcing failure of either row or tag allocation at the first step
of the compressed 258+258 case preserves completion. The other
six injected failures end at the budget limit, including both
second-step faults on the 399+300 case. No failed allocation
transfers an incomplete result.

### Supplemental checks

These panels sit outside the 371 registered attempts.

* [Two interruptions](../bench/results/runtime-accounting/stream/checkpoint-interrupt.tsv)
  unwind 38,056 and 64,048 reserved bytes. Before restart there
  are no replay reads. After seeking past 439 records only the
  build has been read. Both abort 25,552 temporary bytes and
  release every reservation and file.
* [Two competing charges](../bench/results/runtime-accounting/stream/checkpoint-quota.tsv)
  of one and 500 bytes both invalidate all 258 tentative rows.
  The former finishes. The latter aborts 25,552 file bytes and
  unwinds 63,544 bytes of join reservations.
* The [demand test](../bench/results/runtime-accounting/stream/checkpoint-clip.tsv)
  keeps 24 new rows and still buys exactly 70 slots, as required
  by the original 40 prior rows and 27×27 pair ceiling.
* The [three codecs and two retention gates](../bench/results/runtime-accounting/stream/checkpoint-codec.tsv)
  all produce the same ordered 529 answers. Reversing the build
  side on a distinct-partner input also matches the nested product.
* [Three synthetic planning points](../bench/results/runtime-accounting/stream/checkpoint-credit.tsv)
  check the sharp two-step charge. The [18 public SPARQL calls](../bench/results/runtime-accounting/stream/checkpoint-public.tsv)
  cover three codecs, two result representations and three policies.
  All return the same 192 expected answers. They test the interface,
  without asserting that every plan activates a checkpoint.

The counters describe query reservations, encoded record bytes and
userspace reader fills on a shared host. Physical device reads,
kernel caching, seek latency, page residency, allocator overhead,
branch costs and CPU time remain unmeasured. This panel alone
cannot justify enabling either optimization by default.

A [separate allowance experiment](runtime-reprice.md) asks how
many more rows survive at a higher header price while preserving
the original score even after the first installation.

## Reproduction

Measured worker `9627142d009345933e92cc6fe0852f7395494def` on a 64-bit build.

```sh
set -eo pipefail
root=bench/results/runtime-accounting/stream
tmp="$(mktemp -d)"
python3 -B -m bench.vldb.spill.checkpoint | cmp - "$root/checkpoint-plan.tsv"
python3 -B -m unittest bench.vldb.spill.test_checkpoint
python3 -B -m bench.vldb.spill.checkpoint_report | cmp - "$root/checkpoint-summary.json"
git worktree add --detach "$tmp/worker" 9627142d009345933e92cc6fe0852f7395494def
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
for part in joins interrupt credit clip quota codec public; do
    log="$tmp/unit.log"
    if [ "$part" = public ]; then log="$tmp/spill.log"; fi
    suffix="-$part"
    if [ "$part" = joins ]; then suffix=""; fi
    python3 -B -m bench.vldb.spill.checkpoint_report --source "$part" --extract "$log" |
        cmp - "$root/checkpoint$suffix.tsv"
done
```
