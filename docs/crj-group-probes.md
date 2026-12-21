# Preserving worst regret while reducing mean cost

The [interleaved rule](crj-mask-anchors.md) spends its whole allowance
on the first `s` incumbent labels. On the one-heavy family it attains
the exact minimax regret under the charged ratio cap. The
[measured locations](../bench/results/crj-posting-oracle/sign-masks/location-report.json)
show that preserving the entire prefix can be expensive. We now break
ties by minimizing **average work over the uniform excess placement**.
The placements motivated this analysis, so any predictions for them
are retrospective.

## In-place implementation

`TL_CRJ=minority-mask-groups4` is an opt-in variant of
`minority-mask-interleave4`. Width one and the staged schedules
also accept the layout. The reachability traversals, verdicts,
row order, restoration checks and query budget are unchanged.

```text
Before
    current word → protect a partial prefix → probe mandatory sign → next word
                         ↑ remaining allowance

After
    current word → count available bits → whole group fits?
                                         yes → probe all incumbent bits ─┐
                                          no → end optional probes ─────┤
                                  next word ← probe mandatory sign ←────┘
```

The [implementation](../crates/triplelight-exec/src/path/crj/rows/slot/weights.rs)
reads each sign word once during weighing and never allocates an
extra list of protected labels. One population count suffices to
check whether a complete set fits. Both policies now take every
available bit directly when the whole set fits. Only the previous
partial-prefix policy needs to extract a strict subset. This
shared implementation change preserves the old probe sequence.
The ceiling on additional accesses is unchanged.

## Which positive probes are necessary?

Keep the same information model, including the post-index charge
for reading a sign word before probing any label in that group.
Let `P=31m/2` and `Q=29m/2` be the numbers of hidden positive and
negative labels on the family with `m` complete groups and
`M=P+Q=30m` possible placements. The minimax regret against the
previous one-anchor order equals

$$
R^*=Q-1+m-g(s+1),
$$

where `s=K−Q`, `Q≤K<P`, and `g(i)` is the group containing
the `i`-th positive. In particular `0≤s<m`. In the all-unit probe
transcript define `r` to be the number of **distinct** positive
probes through negative exhaustion, and let `i` be the earliest
unprobed positive in incumbent order. The cap implies `r≤s`.
The regret lower bound for an excess placed at `i` is

$$
Q+r+m-i-g(i)
=R^*+(r+1-i)+(g(s+1)-g(i)).
$$

Both parenthesized terms are nonnegative. Thus any minimax policy
must probe exactly the first `r` positives among its positive
probes, with `g(r+1)=g(s+1)`. No repeated probe or word read is
possible on this transcript, as it would strictly raise the bound.
This statement concerns the weighing pass after building the index.
It permits separate accesses when marking.

Set `u=g(s+1)−1`. Each of the first `m/2` groups contains 16
hidden positives and 14 hidden negatives, then the remaining
groups have 15 of each. Since `s<m` we obtain

$$
u=\lfloor s/16\rfloor,\qquad r\ge r_0=16u .
$$

Keeping **only complete groups of incumbent probes** suffices
for the same worst regret. Interleave the first `r₀` positives
with the mandatory negatives. When the next group's entire
positive set no longer fits, stop speculative probes permanently.
The excess at `r₀+1` witnesses the same lower bound because
`g(r₀+1)=g(s+1)`. On any other input stopping this speculation
early also respects the charged ratio because it only discards
optional probes.

## Minimizing average cost

For a fixed number `r` of protected labels, every deterministic
policy has to follow the all-unit order until the excess is
found or all negatives have been inspected. Put `t=Q+r`. Sum
weight probes over the `M` possible locations. The first `t`
distinct positions in this order require at least `1,2,…,t`
probes respectively. The other `M−t` cases each require at
least `t` probes. Thus

$$
f(t)=t(t+1)/2+(M-t)t
$$

is a lower bound, attained by stopping on discovery or exhaustion.
Let `c_j` denote the number of required labels in the `j`-th
group visited. Every negative is required and the required
positive set is fixed by `r`. Discovery in that group requires
at least `j` word reads. The other `M−t` cases require all
`m` words. Consequently the minimum sum for words is

$$
h(t)=\sum_{j=1}^{m} j c_j+(M-t)m ,
$$

with `c` in index order if fixed, otherwise in nonincreasing
order by an exchange of adjacent groups. Each bound is attained
by exhaustively probing the required labels in each group before
moving to the next.

Adding a positive to the required set increases `f` by `M−t`.
It decreases `h` by at most `m−1`, even when the group order
is free. Indeed, use the new optimal order for the smaller set.
The removed label's word contribution changes from at least
one to `m`, and no other contribution changes. Since
`M−t≥P−s>m`, the minimum sum `f+h` strictly increases with
`r`. Thus every policy optimizing the mean subject to minimax
worst regret must choose exactly `r₀` such probes.

For fixed group order, probing all `30` interior positions of
each of the first `u` groups and only negatives thereafter
attains both optima. If order is free, first visit the same `u`
complete groups, then visit the remaining groups in reverse
index order. That visits all groups with 15 negatives before
the remaining groups with 14. Protected positives remain in
incumbent order in either case, so each incurs at most `Q−1`
extra probes. Negative-heavy placements finish no later than
the incumbent's complete scan. Every unprotected positive
has rank at least `r₀+1` and therefore incurs regret at most
`R*`, with equality at `r₀+1`.

The free-order statement uses the known distribution of signs
across groups. On a general instance a preliminary scan or
directory to discover the best permutation would incur extra
costs. The fixed-order tie-break needs only the currently loaded
sign word, the remaining allowance and a population count.

## Repeated words, sparse groups and unequal charges

The same game has a closed form in a larger model. Let every
group have `b` hidden labels, each group have at least one
mandatory negative, and `a` groups contain at least one positive.
The incumbent reads words in index order and inspects positives
within each. On finding the excess it stops immediately. If
the excess is negative, it stops at the last positive. Charge
one unit per hidden weight and `β>0` per word read. Permit
rereading words and any number of resident words, including just
one. A sign word must be loaded before a constituent probe.
Assume the cap on extra work **after indexing** is `K+βm` for integer `K`, where

$$
Q\le K,\qquad P+\beta a>K+\beta m.
$$

The strict condition forces negative exhaustion on the all-unit
transcript. Set `s=K−Q` as before and `h=g(s+1)`. The number
of mandatory negatives proves `Q≥m`. The exact minimax regret is

$$
R^*=Q-1+\beta(m-h).
$$

The lower bound follows by the same adversary. Put the excess on
the earliest unprobed positive at negative exhaustion. Each
repeated word is paid at rate `β`, whether or not it reveals a
new weight. In particular any reread of a word before
negative exhaustion raises the bound strictly. So a minimizer
must probe exactly a prefix of `r` positives where
`r₀≤r≤s` and `r₀` is the number of positives in groups before `h`.
All these prefixes are possible. Probe complete groups before
`h` first, in index order. Then probe negatives throughout the
remaining groups, also probing the first `r−r₀` positives of
group `h` before its negatives.

For the average objective, define `f` and the word sum as
above, replacing `30` by `b`. The uniform sum is

$$
F(r)=f(Q+r)+\beta h_{\rm words}(Q+r).
$$

In fixed group order the word sum is affine in `r` since
only group `h` gains probes as `r` increases. With arbitrary
word order, it is the pointwise minimum over those affine
functions, hence concave. Sorting required counts in descending
order attains that minimum. Place the complete groups first in
original order. Even if group `h` moves to the last position,
a protected positive in that group incurs at most `Q−1` earlier
negative probes and `m−h` additional words. Every negative
placement costs less than the incumbent's `P+βg(P)` by the
strict condition. All unprotected positives incur at most
`R*` regret by the first missing positive argument. Thus the
ordering attains both the word lower bound and the minimax
regret with one resident word.

The probe sum is strictly concave in `r`. Hence `F` is strictly
concave and a minimum occurs at `r=r₀` or `r=s`. At unit word
cost, the earlier difference argument applies since `P−s>Q≥m`.
For fixed order, writing `z=s−r₀` gives the exact switching rule

$$
F(s)-F(r_0)
=z\big(P-r_0-(z-1)/2-\beta(m-h)\big).
$$

High word cost can therefore favor the full allowance. This is
a sensitivity model for operand prices. We make no assumption
about the corresponding cost on a particular host. For the
charged denominator used in the replay experiments, `β=1`. The generalized result takes
`K` as an external cap and makes no claim that the earlier bound
on the ratio survives a different charge model.

## Exact checking

The [oracle](../bench/vldb/crj/postings/group_game.py) uses a
bit mask of unprobed labels, a resident word set and the cumulative
charge. It may inspect any unknown label that the selected word
order permits, independently of which prefixes the foregoing
argument predicts. Discovery ends the game. Otherwise one more
unit weight is known. When every remaining possibility has the
same sign the charge is final on all these placements. Negative
labels within one word are interchangeable because they have
equal incumbent cost and identical successor states up to a
permutation.

The first dynamic program minimizes the worst regret. The second
fixes that optimum as a global constraint and minimizes summed
work. This second pass matters because a branch with a worse
local maximum can still improve the overall mean under a binding
earlier maximum. Every word change with a single resident word
incurs a fresh read. An unlimited-resident run pays only for
the first visit to each word. Intermediate capacities are
sandwiched between these two models.

The [results](../bench/results/crj-posting-oracle/sign-groups/game.json)
cover 784 constrained games with two through four groups,
word prices 1, 2 and 5, both fixed and unrestricted order, and
both cache extremes. Sixteen games have sparse incumbent support.
The exact regret and minimum total agree with the two-endpoint
calculation in every game. Complete groups yield the smaller
total in 336, the full allowance wins in 38, and 410 tie.

For example, take three groups containing two positives and one
negative each, with `s=1`. The complete-group rule spends 24 probes
and 24 word reads over all nine placements. The full allowance
spends 30 probes and 22 words. At price one the totals are 48
and 52. At price five they become 144 and 140, both with worst
regret 12. A hand-entered test initially expected 78 for the
first total. The independent solver and direct summation both
gave 48. We corrected the test before the SPARQL runs.

## From the game to SPARQL

The [forecast](../bench/results/crj-posting-oracle/sign-groups/location-forecast.json)
was committed in `9baa9ac79d27adfa5c0d08d541cd2f6bce73e6a7` before
the new acquisitions. The worker was built from
`7e78d975d01a1de028ce0aa3955cc364ba2afb90`. Each of three policies
runs every interior excess placement in each of four designs.
The prior two sign distributions have already informed this
tie-break. We added two other distributions, both fixed before
running their workers.

| Groups | Incumbent probe sign | Hidden counts by group | P | Q | Excess | s | Complete allowance |
|---:|---|---|---:|---:|---:|---:|---:|
| 4 | Positive | 16 twice, 15 twice | 62 | 58 | 6 | 3 | 0 |
| 32 | Positive | 16 sixteen times, 15 sixteen times | 496 | 464 | 43 | 28 | 16 |
| 24 | Positive | 0, then 17 twenty times, 16 twice, 0 | 372 | 348 | 33 | 21 | 17 |
| 28 | Negative | 16 thirteen times, 15 fifteen times | 433 | 407 | 41 | 23 | 16 |

In the 24-group test, old positives never occur in the first
or last group. The incumbent finds all positives after 23 words
on a negative placement. In the 28-group test, the old probe
sign switches to negative because the other sign has strictly
more unresolved labels after the original word writes. The
interior signs alternate except for an additional negative
in each of the first 13 groups. In the table `P` denotes the
number of hidden labels of the **incumbent** sign in both
orientations. All anchors have unit weight and the opposite
sign. We set the excess to `floor(4(D−2P)/3)+1`, so learning
its sign is necessary.

We use independent closed-form ranks for the two existing arms
and the candidate. A positive placement in the original
orientation at one-based positive rank `i≤r` and group `g` costs
`i` plus the number of negatives in preceding groups, plus `g`
word loads. An unprotected one costs `Q+r+m`. A negative at rank
`j` costs `j` plus all protected positives through its group,
plus the words visited. Reversing the incumbent sign exchanges
the roles. The earlier Python completion models agreed with all
5,280 control predictions.

### Outcomes and losses

The [counter receipt](../bench/results/crj-posting-oracle/sign-groups/locations.jsonl)
contains 2,640 placements and three policies per placement.
All **7,920 requests** agreed with the generated typed bags, the
other policies' serialized answer and traversal digests, reservation
peaks and the forecasts for labels, weights and word reads. The
two control policies also reproduced the old records on all
1,080 overlapping placements. The [comparison](../bench/results/crj-posting-oracle/sign-groups/effects.json)
checks the exact minimax value and total on each design. In the
table only cost during weighing counts. The first three cost
columns sum actual weight probes and sign-word reads over all
placements. The unrestricted-order column is calculated only.

| Groups | Incumbent | Full allowance | Complete groups | Unrestricted order | Worst regret of either capped rule |
|---:|---:|---:|---:|---:|---:|
| 4 | 5,934 | 5,876 | 5,702 | 5,698 | 60 |
| 32 | 376,304 | 374,334 | 369,000 | 368,760 | 493 |
| 24 | 211,468 | 210,624 | 209,294 | 208,901 | 368 |
| 28 | 287,769 | 286,474 | 283,758 | 283,578 | 432 |

The full allowance used 877,308 accesses. Complete groups used
867,754. Changing the tie-break saved work on 2,494 placements
and cost more on 26, leaving 120 ties. The losses can be large.
In the 32-group case, an excess at zero-based label 33 is found
after 33 accesses by the full allowance. Protecting only the
first word misses that decisive label and spends 512 accesses.
The [complete placement summary](../bench/results/crj-posting-oracle/sign-groups/location-report.json)
also retains losses against the original incumbent. In the sparse
design complete groups cost more on 365 of 720 placements against
that comparator.

An instance distribution that often puts excess immediately
after a full group may therefore prefer a partial trial. These
synthetic counts do not show that either policy improves latency
or the cost of graph traversal. The result concerns a constrained
post-index game and one tie-break within it. The mode remains
disabled by default.

The [randomized follow-up](crj-randomized-replay.md) studies the
same cap against an oblivious choice of one or multiple occupied
labels. The adaptive ordered case has a separate lower bound.

## Reproduction

Use the generated inputs. No WDBench store or private queries
are needed. The earlier debug builder creates the same tiny
graph as before. Build the new ID worker separately and run
the checks from the checkout containing these receipts. Clear
inherited `TL_` and `TRIPLELIGHT_` controls first.

```sh
root=bench/results/crj-posting-oracle/sign-groups
revision=7e78d975d01a1de028ce0aa3955cc364ba2afb90
previous=7c748e13417dc9c9bb5f5ef7ee89fe6f7448c598
tmp="$(mktemp -d)"
git worktree add --detach "$tmp/previous" "$previous"
git worktree add --detach "$tmp/src" "$revision"
export CARGO_TARGET_DIR="$tmp/target" CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0
export CARGO_BUILD_JOBS=1 RAYON_NUM_THREADS=2 RUST_TEST_THREADS=2
cargo +1.100.0 build --locked --features server,async --bin triplelight \
    --manifest-path "$tmp/previous/Cargo.toml"
cargo +1.100.0 build --locked --release --features runtime-probe --bin wdbench-ids \
    --manifest-path "$tmp/src/bench/vldb/wdbench/Cargo.toml"

python3 -B -m bench.vldb.crj.postings.group_locations forecast | cmp - "$root/location-forecast.json"
ids="$tmp/target/release/wdbench-ids"
python3 -B -m bench.vldb.crj.postings.group_locations capture \
    "$tmp/target/debug/triplelight" "$ids" "$tmp/placements" --revision "$revision"
python3 -B -m bench.vldb.crj.postings.group_locations project \
    "$ids" "$tmp/placements" > "$tmp/locations.jsonl"
python3 -B -m bench.vldb.crj.postings.group_locations report "$tmp/locations.jsonl" \
    | cmp - "$root/location-report.json"
```

The exact game, registered projections, paired effects and
tests run without compiling the worker.

```sh
python3 -B -m bench.vldb.crj.postings.group_game | cmp - "$root/game.json"
python3 -B -m bench.vldb.crj.postings.group_locations report | cmp - "$root/location-report.json"
python3 -B -m bench.vldb.crj.postings.group_effect | cmp - "$root/effects.json"
python3 -B -m unittest bench.vldb.crj.postings.test_group_game
```
