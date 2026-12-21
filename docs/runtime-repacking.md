# How many spill output replacements are useful?

At a final partition boundary, a shorter array frees room for an
index. A longer array can take advantage of the time between dropping
the preceding index and allocating the last one. There is also a
third possibility. **Shrink now and expand before opening the last
index.** A failed second allocation must still leave an adequate
first result.

The [single-contraction rule](runtime-contraction.md) solves one
direction. This experiment allows movements in both directions. We
give an exact two-move bound for any number of transactions under
the stated model and an example where both moves are needed. A
separate experiment pays part of the transaction from credits for
unoccupied ID slots.

```text
Before
    old output → optional contraction → final index and reader

After
    final index size and row counts → reachable result at each capacity
       → compare direct transitions and paths via smallest safe capacity
          ├─ already optimal → keep both arrays
          ├─ one move → install both new arrays or keep the old pair
          └─ two moves → safe pair → try the second move
                              └─ second allocation fails → keep the safe pair
       → same final index and reader → same append and order restoration
```

## Model and prices

There are `m>0` occupied rows in two header arrays of logical capacity
`a≥m`. As before, `h` is the combined header size, `d` is the ID
payload per row, `p=h+d` and `T` is the budget available to the
output plus the last index and reader. The resident reservation at
capacity `x` is `px`. Existing ID arrays stay in place. No query row
is emitted or removed while replacing headers.

Both header arrays must be acquired before either source is changed.
A failed allocation or capacity mismatch keeps the source arrays
and restores their exact charge. Once both destinations are ready
the transfer needs no further allocation. Cancellation unwinds the
whole private result, including its runs. These are requested-byte
bounds under the [same allocator model](runtime-staged.md#what-these-bytes-bound).

We compare two independently selected joint charges from `x` to `y`.

$$
 Q_0(x,y)=\max\{px+hy,py\},\qquad
 Q_1(x,y)=\max\{px,h(x+y)+dm,py\}.
$$

The first keeps every old ID credit live in addition to the new
headers. The second counts only the `m` populated ID arrays during
overlap. It still reserves at least `px` so a failed transfer can
fall back without reacquiring anything. Both require at least
`py` before committing. With the second policy a single reservation
is enlarged to the joint price and then reduced to the new or
original capacity. At no point can another worker take the credits
needed to roll back the current transition.

A feasible edge satisfies `Q(x,y)≤T`. Both prices are nondecreasing
in both arguments. The implementation constrains **each** new capacity
to at most `2a`, relative to the original array. The bound never
compounds across moves. It also caps the target by
`q=m+n_b n_p` for final build and probe counts `n_b,n_p`. This
prevents a theoretical capacity gain from triggering an allocation
when even the complete Cartesian product would already fit.

Let `R(c)` be the [exact terminal reach](runtime-contraction.md)
from capacity `c` under the unmodified adaptive reader and staged
append rule. It is zero if the pair cannot open. Score a capacity by
`S(c)=min(q,R(c))`. We require `S(c)≥S(a)` at every committed
capacity in case the next allocation fails. This protects the
original fixed-capacity continuation. It cannot guarantee an
unrealized gain if a future allocation fails or another operator
changes the available budget.

## Two moves suffice

**Theorem.** Take a fixed set of admissible capacities, fixed score
for each, and any transition price nondecreasing in both endpoints.
Require every committed capacity to stay in the admissible set.
For a fixed budget a reachable destination is reachable in at most
two transactions. This remains true when the set excludes every
capacity with a score below the starting one.

**Proof.** Consider a path `a=x₀,x₁,…,xₖ=y` and the least visited
capacity `z`. Monotonicity gives

$$
 Q(a,z)\le Q(a,x_1)\le T,\qquad
 Q(z,y)\le Q(x_{k-1},y)\le T.
$$

Every retained state was on the original path and remains admissible.
Remove trivial steps at either endpoint. No bound on the original
path length was used.

For the best score, compare all direct destinations and those
reachable from the least directly reachable safe capacity `z<a`.
Any useful path with more than one step must visit a smaller capacity
than `a`. Otherwise the direct edge to its destination costs no more
than its last edge. The least safe choice for `z` can only reduce
the second transition price relative to any larger intermediate
state. Thus this comparison suffices.

Prefer zero moves on a tie, then a single move. Among equal scores
and move counts take the smallest possible capacities. This also
minimizes the sum of requested header bytes. A smaller direct
destination with optimal score would itself be directly affordable.
When two moves are necessary, every optimal path must pay for some
intermediate capacity at least `z`. Its final capacity is at least
the least optimal choice reachable from `z`. These two payments
bound the total from below. Cumulative reservation increments
are a separate quantity because they include or reuse ID credits.

**Algorithm.** Directly affordable candidates lie in a prefix
because the edge price is monotone in its second argument. Intersect
that prefix with the fixed cap and the reader opening limit. The
[previous crossing search](runtime-contraction.md) maximizes
`R(c)=max(c,min(F(c),G(c)))` there. The full capacity bound `F`
is nondecreasing and the movement bound `G` is nonincreasing. Cap
the best value at `q` before finding the first maximizer.

If `S(a)=q` no move can help. When `0<S(a)<q`, any `z<a` satisfies
`z<S(a)` because `R(a)≥a` whenever the pair opens. A safe
intermediate point therefore requires both `F(z)≥S(a)` and
`G(z)≥S(a)`. Find the first sufficient `F` by binary search and
check `G` there. Any later point has no more movement room. When
`S(a)=0` the smallest candidate is `m` if affordable. This
requires a constant number of binary searches over at most `2a`
capacities, hence `O(log(a+1))` arithmetic and constant auxiliary
space before any allocation.

The [planner](../crates/triplelight-exec/src/join/spilled/stream/ordered/staged/contract/plan.rs)
leaves the [installer](../crates/triplelight-exec/src/join/spilled/stream/ordered/staged/contract.rs)
responsible for ownership and polling. The new hidden
`with_repacking_spill_growth(two_moves, credit)` option needs a
streaming spilled join. Its two Boolean arguments independently
select the intermediate step and the credit policy. No persistent
record format, server default or ordinary join changes.

## Tightness and negative cases

All examples below use `T=64,049` bytes after metadata, `p=72`,
`d=24` and `h=48`.

**A second transaction is necessary.** With 399 rows in 514 slots
and a final wide build of 185 records, the original capacity reaches
535 rows. The best single move keeps 399 slots and reaches 650.
With credit the direct capacity ceiling is 620, below the maximum
699 that the last pair can hold. The path `514→399→699` costs
53,400 and 62,280 bytes at its two peaks. The intermediate score is
at least the original 535. A suffix with 300 more answers separates
these choices. If the second allocation fails, the 249-answer suffix
still completes from 399 slots.

**A one-step saving need not be a two-step saving.** With the same
files and 500 occupied slots, a direct replacement can reach 563
rows under the first charge and 570 using credits. Two transactions
reach 584 under either charge. The first destination is exactly 500,
leaving no empty ID slots to reuse on the second move.

**An actual budget refusal.** With 510 rows in 551 slots, a
replacement to 510 requires 24,480 header bytes. Only 24,377 bytes
are available. Reusing `41×24=984` previously reserved ID bytes
reduces the increment to 23,496. The 64-row later file can then
produce a total of 672 results. A competing reservation of 882
bytes makes this request one byte too large. The test checks that
both header pointers, the 551-slot charge and every input survive.
The ordinary refusal counter reports the actual increment. The
replacement counters report the two proposed header arrays.

In the complete worker panel, every permissible capacity starts at
510 or higher. None fits under `Q₀`. When all improving paths are
unaffordable, the planner records a refusal for the best destination
without that constraint, 788 slots or 37,824 header bytes. The first
version of the Python test expected this counter to reflect the
least possible request, 24,480. That expectation was wrong. Both
the registered forecast and actual worker reported 37,824. Only
the assertion changed.

**Dropping the guard loses completions.** With 513 rows in 528
slots and 256 records in the last build, the current score is 528.
The credited direct limit is 549. Every smaller capacity from 513
through 527 has score equal to itself. No safe pivot exists. A
private rule that ignores this condition can reach 564 via 513.
After a forced failure of the second allocation, even an answer
of length 514 is lost.

**Bounded speculation loses opportunities.** An unrestricted rule
can replace two slots by 298 to recover more reader space. The
ordinary cap allows at most four. The unrestricted controller
requests the same 14,304 extra header bytes even when the second
file adds zero answers. This arm is private. The cap is a policy
choice. The two-move theorem allows any fixed cap.

## Price of guaranteeing progress on hidden continuations

This theoretical extension was developed **after** registering the
405 calls. It uses the same `via` fixture. The first 513 probe
records, both build files, all counts and every file length are
identical across the four continuations below. Every probe term fits
one folded byte. The final 185 probe ordinals all require two bytes
per lane, so the last probe file is always 1,480 bytes. It can add
zero, 249, 252 or 300 answers. The controller knows the earlier
output count but cannot inspect that probe before deciding.

Let `H(t)` be the least cumulative cost of **new header arrays** on
a safe path whose terminal reach is at least `t`. This price excludes
the later ordinary appends. It is distinct from both the joint
reservation peak and cumulative ledger increments. An independent
[shortest-path computation](../bench/vldb/spill/repacking_curve.py)
optimizes the sum of header bytes directly. The
[worker check](../bench/results/runtime-accounting/stream/repacking-curve.tsv)
evaluates the planner at each clipped demand and compares it with
unrestricted graph traversal. These clipped targets are verification
inputs. The ordinary worker does not know the actual suffix.

| Required total `t` | Capacities after the initial 514 | Attainable total | `H(t)` in bytes |
|---:|---|---:|---:|
| 399 | Keep 514 | 535 | 0 |
| 648 | 399 | 650 | 19,152 |
| 651 | 399 then 651 | 651 | 50,400 |
| 699 | 399 then 699 | 699 | 52,704 |

Every replacement needs at least 399 slots. Up through 650 slots,
the movement bound at 399 is already 650 and can only decrease,
so no smaller final capacity attains 651. Both larger demands need
two transactions because a direct replacement cannot exceed 620
slots. The listed paths attain all of these lower bounds.

**Exact probability tradeoff.** Suppose a randomized controller must
finish the three nontrivial continuations with probabilities at least
`p₁≥p₂≥p₃` respectively. Its expected header cost, even on the
zero-hit suffix, is at least

$$
 19{,}152p_1 + 31{,}248p_2 + 2{,}304p_3.
$$

Condition on a random seed. The same decisions are made before any
of these continuations is observed. If the resulting path attains
a demand `t_i` it must pay at least `H(t_i)`. For each seed the
indicators of reaching the successive targets form a prefix.
Summing successive price differences over that prefix gives a
pointwise lower bound on the cost. Taking expectations proves the
displayed bound. Choose the four listed plans with respective
probabilities `1−p₁`, `p₁−p₂`, `p₂−p₃` and `p₃`. This achieves
equality and always completes the zero-hit case. For example,
probabilities `1, 1/2, 1/4` require exactly 35,352 expected bytes.
The checker verifies all 969 ordered triples on the sixteenth grid.

The argument extends immediately to any finite ordered set of
demands by replacing the coefficients with the successive differences
of its minimum-price function. If one minimum-cost path already
meets several thresholds, a mixture may overdeliver some requested
probabilities at no extra cost. Reading or sampling the future probe
first changes the information model. All guarantees here assume
valid files, predictable reader and index charges, no interruption or
competing reservation, and successful required allocations.

## Evidence

The [405 call plan](../bench/results/runtime-accounting/stream/repacking-plan.tsv)
was frozen at `73d13abaccc1c392e36a6a28558554ac418e8b31`.
The [Python oracle](../bench/vldb/spill/repacking.py) searches the
capacity graph without assuming two moves suffice. Each predecessor
admits an initial segment of the remaining capacities. The first
predecessor to discover a destination has the least distance label
because all incoming edges add the same move count and destination
header cost. The [finite check](../bench/vldb/spill/repacking_graph.py)
compares that optimization and the two-move theorem with independent
edge relaxation on every coordinate-monotone matrix through size five,
including arbitrary safe sets.

All [405 receipts](../bench/results/runtime-accounting/stream/repacking.tsv)
agree with the registration. The graph checker visits 350 matrices
and 22,666 starts. Among 49,342 reachable ordered endpoint pairs,
4,710 need two moves. A separate [worker grid](../bench/results/runtime-accounting/stream/repacking-grid.tsv)
checks 3,784 clipped plans against explicit graph walks at six
payload widths. The worker replays all 210 earlier contraction
attempts as a control.

The [summary](../bench/results/runtime-accounting/stream/repacking-summary.json)
lists every failure and gained completion. Each table entry counts
completions. `Q₀` retains every ID credit and `Q₁` reuses idle ones.
The last two columns permit the safe intermediate move.

| Panel | Cases | Contraction | One `Q₀` | One `Q₁` | Two `Q₀` | Two `Q₁` |
|---|---:|---:|---:|---:|---:|---:|
| Original suffixes | 20 | 19 | 19 | 19 | 19 | 19 |
| Additional boundaries | 20 | 15 | 16 | 16 | 16 | 16 |
| Equal lengths | 2 | 2 | 2 | 2 | 2 | 2 |
| Opening and final limits | 3 | 2 | 2 | 2 | 2 | 2 |
| Three matches per hit | 7 | 5 | 5 | 5 | 5 | 5 |
| Tight transaction | 6 | 3 | 3 | 5 | 3 | 5 |
| 399 occupied slots | 5 | 2 | 2 | 2 | 4 | 4 |
| 500 occupied slots | 6 | 0 | 1 | 3 | 5 | 5 |
| Unsafe pivot control inputs | 9 | 2 | 4 | 6 | 4 | 6 |
| Two occupied slots | 5 | 2 | 2 | 2 | 2 | 2 |
| Single later record | 1 | 1 | 1 | 1 | 1 | 1 |

These are planted boundary workloads. On the primary panel the
two-move credited policy installs 260,208 header bytes across
11 transactions. The contraction control installs 24,768 bytes
across two transactions. Neither gains a completion over the
other. Nine common primary successes have higher reservation peaks,
by at most 61 bytes. In the equal-length pair one peak increases by
1,061 bytes. The 399-row zero-hit case increases cumulative admitted
bytes from 118,105 to 148,897 and the peak from 63,011 to 64,040.
The ability to reserve more room has measurable costs even when
the extra slots are never used.

Private failure controls force either vector allocation to fail on
either step via an unrepresentable size. Both second-step faults
still finish the 648-row case from the committed 399 slots. The
unguarded 513-slot pivot loses the 514- and 528-row cases after
second-step failure. The uncapped control recovers two extra small
prefix cases. It also raises the zero-hit reservation peak from
26,147 to 35,215. These policies stay disabled by default.

The [public panel](../bench/results/runtime-accounting/stream/repacking-public.tsv)
covers four switches, three codecs and raw versus owned Rust answers.
Each call must return the same 192 typed rows under randomized
partitioning. The private experiments use a fixed two-file order
and independently evaluate nested products, including multiplicity
and exact order. No end-to-end timing or HTTP claim follows.

The [tentative follow-up](runtime-tentative.md) uses private output
slots before committing to a replacement. It prices a possible
second scan and verifies a matching last-record lower bound.

## Reproduction

Measured worker `8acaecccfa46043a05f61646a86264b6b8a1440b` on a 64-bit target.

```sh
set -eo pipefail
root=bench/results/runtime-accounting/stream
tmp="$(mktemp -d)"
python3 -B -m bench.vldb.spill.repacking | cmp - "$root/repacking-plan.tsv"
python3 -B -m bench.vldb.spill.repacking_graph
python3 -B -m bench.vldb.spill.repacking_curve | cmp - "$root/repacking-curve.tsv"
python3 -B -m unittest bench.vldb.spill.test_repacking
python3 -B -m bench.vldb.spill.repacking_report | cmp - "$root/repacking-summary.json"
git worktree add --detach "$tmp/worker" 8acaecccfa46043a05f61646a86264b6b8a1440b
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
for part in joins grid curve public; do
    log="$tmp/unit.log"
    if [ "$part" = public ]; then log="$tmp/spill.log"; fi
    suffix="-$part"
    if [ "$part" = joins ]; then suffix=""; fi
    python3 -B -m bench.vldb.spill.repacking_report --source "$part" --extract "$log" |
        cmp - "$root/repacking$suffix.tsv"
done
```
