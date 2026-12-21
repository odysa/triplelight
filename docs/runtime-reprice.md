# Buying a longer prefix without sacrificing fallback progress

[Fixed-price checkpoints](runtime-checkpoint.md) use the cheapest
header sequence that permits a longer result. What can a caller
gain by spending at most `δ` additional header bytes? A useful
answer needs to preserve the ordinary result bound **and** the
progress left by an interrupted sequence of allocations.

```text
Before
    minimum-price plan → fixed overlap limit → checkpoint
        → overflow → install the original capacities

After when explicitly enabled
    same minimum-price plan and trial entry gate
        → derive final score and score after one allocation
        → intersect two candidate intervals with live and price limits
        → checkpoint the largest affordable prefix
        → overflow → replan for that prefix → same transactional installer
```

## Consistent price and fallback

Let `a` be the original number of paid slots, `m>0` the live rows
and `T` the available output budget including its old reservation.
Each slot accounts for `h` header and `d` ID bytes. Let `R(c)` be
the [last-pair reach](runtime-repacking.md) at an initial capacity
of `c`. The old policy is eligible only if both inputs can open at
`a` and the baseline plan offers an affordable improvement. Then
`R(a)≥a`. Clip every score at the original Cartesian ceiling
`q=m+n_b n_p`. Put `M=min(q,2a,opening)`, where `opening` is the
largest initial capacity with room to reopen the reader and index.
Only replacement capacities are capped at `2a`. Subsequent ordinary
growth can exceed this bound.

The baseline plan has one destination or a pivot and a destination.
Let `D` be its final clipped score. Let `J` be its clipped score
after one successful installation. For one installation `J=D`.
For two, `R(a)≤J<D`. Require a competing path to preserve at least
the original score after **each** successful installation. A path
that has already ended keeps its final score. An allocation failure
at step one leaves the old paid arrays. A failure at step two
leaves at least `J`. This is a comparison at the same fault
position. A larger physical request can itself be more likely to
fail. No matching of allocator outcomes is assumed in practice.

Any longer path can be truncated at the original number of steps,
since by then it must already reach `D`. If the baseline needs
two steps, no direct move can reach `D`. A competing pivot `z≥a`
would permit a direct move to the endpoint by monotonicity of
the edge cost, so `z<a`. A pivot that is safe for a later
allocation failure must satisfy `R(z)≥J`. This is stronger than
simply preserving the original `R(a)`.

## Two terminal intervals and one pivot interval

For `c≤opening`, write

$$
R(c)=\max(c,\min(F(c),G(c))).
$$

The available complete-result bound `F` is nondecreasing as the
read buffer shrinks. The movement bound `G` is nonincreasing.
For `c<D` a terminal capacity succeeds exactly when both bounds
are at least `D`. This gives one interval, possibly empty.
For `c≥D` all opening capacities succeed. Intersect these two
intervals with `[m,M]`. Each terminal interval is written `[L,U]`.
For a two-step plan the pivot candidates have `c<a≤J`. Use the
same below-target test with `J` to get a single interval `[P,V]`
inside `[m,a−1]`. Physical upper limits on the first move enter
the overlap calculation below.

Searching each monotone bound takes logarithmic time in `a`.
There is no capacity graph in the runtime implementation. The
discrete graph remains an independent oracle.

## Exact closed form for the best prefix

Charge every replacement's new headers including at the pivot.
The price cap in header slots is
`b=sum(original destinations)+floor(δ/h)`. It does not alter `T`.
Consider a fixed terminal interval. For a retained count `m≤r≤a`
choose the smallest eligible endpoint `max(r,L)` and, if needed,
the smallest eligible pivot `max(r,P)`. Any larger choice is at
least as expensive on every edge and for the total price.

An overlap between two such capacities with lower endpoints `A,B`
costs `h(max(r,A)+max(r,B))+dr`. For the fixed start use `A=a`
since `r≤a`. The sum of maxima equals
`max(A+B,r+max(A,B),2r)`. Thus for `T≥h(A+B)` this edge admits
all retained counts up to

$$
Z(A,B)=\min\left(
\left\lfloor\frac{T-h(A+B)}{d}\right\rfloor,
\left\lfloor\frac{T-h\max(A,B)}{h+d}\right\rfloor,
\left\lfloor\frac{T}{2h+d}\right\rfloor\right).
$$

Omit the first fraction for `d=0`. If `T<h(A+B)`, the edge is
infeasible. The resident endpoints have already passed the opening
test. A direct move requires `L≤b` and yields

$$
r_1=\min(a,U,b,Z(a,L)).
$$

For two moves, `P+L≤b` is necessary. Apply the same maximum
identity to the sum of the two new capacities. The answer is

$$
r_2=\min(a,U,V,Z(a,P),Z(P,L),\lfloor b/2\rfloor,b-\max(P,L)).
$$

Discard values below `m` and take the largest over the nonempty
terminal intervals. The original plan is always a witness at `m`.

**Theorem.** These formulas return the largest retained prefix
within both limits under the stated score guarantees. For this
prefix the original planner, called again after rollback with the
same Cartesian ceiling, installs a cheapest witness.

**Proof.** Truncation reduces the first question to the direct or
two-step case above. The interval tests are necessary and sufficient
for the scores. For any fixed `r` satisfying the capacity endpoints,
the least choices minimize every remaining charge. All inequalities
are necessary for those choices. Conversely the bounds check every
transition peak and total header price, so the least choices work.
This proves maximality.

Retaining more rows can only remove feasible paths. A witness at the
old score remains, so the replanned optimum is still `D`. In the
direct case the existing planner returns the smallest feasible
endpoint attaining it. In the two-step case the original pivot `z₀`
was the smallest directly affordable state protecting `R(a)`. Any
smaller protecting state was already unaffordable or absent.
The interval protecting `J=R(z₀)` starts at `z₀` for the same
reason, since an even smaller capacity would be cheaper on the
first edge. A witness at `r` ensures `max(z₀,r)` is within that
interval. The ordinary planner chooses this least pivot and the
least feasible endpoint reaching `D`. Its header sum therefore
cannot exceed the witness price. The argument keeps the original
demand by removing the `r−m` delivered pairs when recomputing it.

This reasoning assumes fixed quota, immutable input runs and the
[existing staged allocator model](runtime-staged.md#what-these-bytes-bound).
A quota change seen at the rollback barrier invalidates the
checkpoint. The ordinary admission checks remain active. Every
budget constraint here concerns logical payload. Reservation peaks,
cumulative admissions, new replacement headers and record bytes
have different meanings and must be reported separately.

## Boundaries and negative controls

The hidden `MemoryBudget::with_priced_checkpoint_spill_growth(weight,
extra_bytes)` takes a 16-bit byte allowance. It requires streaming
and does not change the entry price. In the 412-record fixture
the run pair costs 16,480 bytes and the minimum new header request
costs 12,384. A weight of one declines the trial even at the
largest allowance. The larger 26,160-byte request conditional on
overflow cannot purchase trial entry.

For `T=64,049`, `a=528`, `m=258`, `h=48`, `d=24`, the 412-record
build gives terminal intervals `[258,272]` and `[545,545]`. The
first permits at most 14 additional rows. The second permits 264.
A cap increase from 13,775 to 13,776 additional bytes opens the
second interval. The **actual** new header bill rises from 13,056
to 26,160 bytes. The one-byte change to the cap admits a larger discrete allocation.

With `a=514` and `m=399` on the 185-record build, the baseline
route is `514→399→699`. It leaves completion bounds 535, 650
and 699. A test-only policy protects only 535 at the pivot.
It can keep 24 extra rows via `423→699`, but the pivot now
reaches just 626. Failure allocating either second array loses
a feasible 648-row result.

The 48-record build shows the opposite effect. A shorter first
pair gives `a=759` slots with `m=258` prior rows. The original
route `759→258→797` reaches 779 at the pivot. An extra 4,800
header bytes allow `759→358→797`, reaching 791 at the pivot.
A second allocation failure can now leave enough room for all
786 results. The retained 100 extra matches cover eight whole
12-partner records and four compatible partners of the next.

## Independent checks

The [frozen oracle](../bench/vldb/spill/reprice.py) at
`64810b525079a6ba994f6b5e87d9e57edf29e6e7` generates
[150 attempts](../bench/results/runtime-accounting/stream/reprice-plan.tsv)
before implementation. It derives the reference path using
the earlier discrete graph search, enumerates every alternative
of that length and tries every protected count under the actual
overlap charges. It calculates probe offsets from the generated
records. The negative control is never a public mode.

A [finite verifier](../bench/vldb/spill/reprice_bound.py) checks
all one- or two-step interval systems in its stated small domain,
including arbitrary bands with no corresponding physical reader.
It compares 569,784 budgets over 46,086 systems with literal
capacity and prefix enumeration. There are 337,525 feasible
budgets and 239 adjacent positive steps increasing by more than
one retained row. The separate Rust grid tries physical reader
and width boundaries, including zero-width output, both buffer
clamps and exact allowance cutoffs.

The [full receipts](../bench/results/runtime-accounting/stream/reprice.tsv)
match every frozen field. All 150 attempts have a verified status.
Every success agrees with an independent nested-loop product in
order and multiplicity. The [summary](../bench/results/runtime-accounting/stream/reprice-summary.json)
retains all 56 budget failures, including failed continuations
after deliberately injected faults. Of 150 attempts, 28 inject
an allocation failure and two further calls run the weakened
policy without a fault. The other 120 cross the 19 ordinary jobs
with their registered allowances.

| Ordinary arm | Completed | Protected new rows | Replacement headers | Cumulative admissions | Replay record bytes | Replay fetched bytes |
|---|---:|---:|---:|---:|---:|---:|
| Fixed price | 13 / 19 | 238 | 437,328 | 2,829,895 | 127,156 | 130,016 |
| 0 extra bytes | 13 / 19 | 238 | 437,328 | 2,829,895 | 127,156 | 130,016 |
| 48 extra bytes | 13 / 19 | 254 | 438,096 | 2,829,805 | 127,132 | 129,992 |
| 65,535 extra bytes | 13 / 19 | 1,844 | 517,728 | 2,848,112 | 119,268 | 122,128 |

All four arms rewind 18 times. Zero allowance reproduces the
fixed-price ledger byte for byte. The largest allowance saves
7,888 record bytes at an additional 80,400 header bytes and
18,217 cumulative reservation bytes. Five peaks rise by seven
bytes each. Five fall by 14 to 23 bytes. Prices for new headers
can rise while peak or cumulative reservations fall because the
new capacities also affect the read buffer and subsequent growth.

In the 287-answer suffix of the 412-record case, crossing the
13,776-byte allowance threshold saves 2,000 more replay bytes
and reduces reservation increments by 552 bytes. In each
48-record case the extra 4,800 header bytes save only 64
record bytes while admissions rise by 6,648. Each 256-record
compressed case pays 2,448 header bytes for 136 fewer replay
bytes. The two 185-record guard cases cannot safely use the
additional allowance and keep their original behavior. Both
the 786-row recovery and the 648-row regression above occur
for each of the two injected array faults.

Supplemental tests cover 10,970 physical allowance checks,
including 6,514 choices with a higher selected price, plus
[18 public SPARQL calls](../bench/results/runtime-accounting/stream/reprice-public.tsv).
All public calls return the expected 192-row bag through raw
IDs or owned terms. They exercise interface composition without
requiring a particular last-file path.

**Decision.** Keep the fixed-price strategy as the default
comparison arm for future experiments. Maximizing the retained
row count alone performs poorly as a proxy for saved encoded
bytes on dense probes. No arm is enabled by default in the
engine. These are controlled logical charges on a shared host.
The experiment provides no allocator, RSS, device I/O or latency
claim.

The [observed policy](runtime-observed.md) uses those same intervals
to price actual probe offsets. Its unit-price savings on the added
fixtures depend entirely on the placement of internal gaps.

## Reproduction

Measured worker `b8d044fb114ad5022676f27b01a8c44caf88b00f` on the 64-bit host. Run the Python
checks from the evidence commit.

```sh
set -eo pipefail
root=bench/results/runtime-accounting/stream
tmp="$(mktemp -d)"
python3 -B -m bench.vldb.spill.reprice | cmp - "$root/reprice-plan.tsv"
python3 -B -m unittest bench.vldb.spill.test_reprice
python3 -B -m bench.vldb.spill.reprice_report | cmp - "$root/reprice-summary.json"
git worktree add --detach "$tmp/worker" b8d044fb114ad5022676f27b01a8c44caf88b00f
(
    cd "$tmp/worker"
    export CARGO_BUILD_JOBS=1 CARGO_TARGET_DIR="$tmp/target"
    export CARGO_INCREMENTAL=0 CARGO_PROFILE_TEST_DEBUG=0 CARGO_PROFILE_DEV_DEBUG=0
    cargo +1.100.0 test --locked -p triplelight-exec --lib \
        -- --nocapture reprice --test-threads 1 > "$tmp/unit.log" 2>&1
    cargo +1.100.0 test --locked --test spill \
        -- --nocapture --test-threads 1 > "$tmp/spill.log" 2>&1
)
git worktree remove "$tmp/worker"
python3 -B -m bench.vldb.spill.reprice_report --extract "$tmp/unit.log" |
    cmp - "$root/reprice.tsv"
python3 -B -m bench.vldb.spill.reprice_report --source public --extract "$tmp/spill.log" |
    cmp - "$root/reprice-public.tsv"
```
