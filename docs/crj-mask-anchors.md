# What a free weight can cost

A [chunk replay](crj-sign-chunks.md) pass stores the sign of each
reachability verdict while preserving the input's occurrence chains.
A completed word reveals one multiplicity for free. Here we obtain
another multiplicity from a mandatory row-mask clear. This strictly
improves a worst-case bound, but on some inputs **revealing more
weights makes the certified rule perform more work**. We give an
adversary showing why a policy that improves the worst case must
sometimes lose substantially. We also test a cost cap that protects
part of the old inspection order.

## Reuse a required read

```text
Before
    save signs at chunk end → weigh → clear masks → mark → retain
    high word of 32c         count      count    0

After
    clear mask at first sign → save signs at chunk end → weigh
         │                              │                 │
         └── observe first count         └── last count    │
                                     mark ← clear any remaining masks
```

A target cell contains a 32-bit occurrence head and its multiplicity.
Replacing the high word must preserve the head. At the start of
every complete or partial sign chunk, the first label's weight is
therefore available when clearing the row mask. Clear that mask
while processing the corresponding sign, before the weighing pass.
The existing sign word occupies the high half of the last label of
each complete chunk. Weigh only interior labels and the uncovered
tail of a final partial group. Clear the other row masks immediately
before marking. Every mask is still cleared exactly once. In
particular, a single remaining label yields a first weight and no
sign-word write. The mapping of row slots to sign words and row
masks is unchanged. All endpoint pairs remain restorable until the
normal replay commit.

Write `N` for input rows and `D` for distinct pairs. Put
`W=floor(D/32)` and `C=ceil(N/32)`. For sign `s` let `J_s` count
labels, `M_s` count occurrences, and `S_s=J_s+3M_s`. Selecting
positive chains on ties, the cheaper of the two fixed scans costs

$$
B=D+2C+\min(S_+,S_-).
$$

As in the chunk study, costs are logical operand accesses through
marking. A decision probe is an extra multiplicity load. This
comparison excludes grouping, graph traversal, retention, metadata
arithmetic and allocator behavior. It does not predict elapsed time.

## Certify a sign before seeing all signs

The sum of both scores is always `T=D+3N`. Let `L_s` include the
known mass of sign `s` plus one for each observed label of that sign
whose weight is still unknown. Write `j_s` for its observed label
count and `l_s=j_s+3L_s` for the resulting lower score.

While any sign remains unseen, **both** score extremes are feasible.
Give every missing label and all spare mass to either sign. Therefore
we can mark positive chains if `2l₋≥T` and negative chains if
`2l₊>T`. If both tests fail, the two completions demand different
decisions. When every sign is known the same test still applies if
both classes have unknown weights. Once a class has been fully
weighed, the other mass follows by subtraction.

We test after observing 31 signs of each group, the last opportunity
to avoid another word write. The lower scores cannot decrease.
Checking after every observed label cannot save more complete
words. A successful test leaves the last 31 bits in a scalar.
Mark the indexed part and then read each remaining verdict once,
checking it before marking. A missing proof anywhere still forces
rollback. Every complete replay validates all `D` verdicts.

## Two tighter bounds

Let `U` be the smaller number of unmeasured labels of either sign
after the sign scan. Both ends of each complete word are already
known, so `2U≤D−2W`. The new complete and certified algorithms
read at most `U` additional weights and at most `W` words during
weighing. The overhead is at most `U+4W`.

First, `B≥D+2C+4U` and `C≥D/32`. For fixed `D,W` the ratio

$$
\frac{U+4W}{17D/16+4U}
$$

increases with `U` since `17D/16>16W` on nonempty inputs.
Insert `U=(D−2W)/2` and then `W=D/32`. The numerator increases
and the denominator decreases with `W` after the first substitution.
This gives **`A≤(113/94)B`** for the complete pass.

If a certificate is available before any weight probes the overhead
is at most `3W`. Otherwise, for either side of size `J`, assigning
all excess above singleton weights to it must still allow it to
become at least as costly as its opponent. Thus
`4J+3(N−D)≥4(D−J)`. As in the first chunk proof,

$$
B\ge 55D/48+23U/6.
$$

The same substitutions apply because `55D/48>(23/6)4W`.
Consequently the certified cost is **`A≤(679/565)B`**.
Empty input costs zero.

For tightness take `m` groups of 32 labels. The first and last
labels and the interior positions 16 through 30 are negative.
Positions 1 through 15 are positive. With unit weights, both
hidden classes have `15m` labels. The full pass probes positives.
The comparator costs `94m` and the additional work is `19m`.

Now give an interior negative label `floor(8m/3)+1` excess
occurrences. Either decision remains possible until the last
positive singleton is inspected. The surcharge remains `19m` and
`B/m` tends to `565/6`, approaching the second bound.

## A necessary loss on some inputs

All comparisons below fix the same signs, weights and tie rule.
First count only additional single-label weight probes. An adaptive
deterministic algorithm knows all signs, both endpoint weights per
group, and the total mass. The hidden weights are positive integers
with that total. It must always return the cheaper sign. No probe
can return more than one previously unknown multiplicity.

Take a positive **even** `m` and `D=32m`. The two endpoint labels
in each group are negative with unit weights. Give the first half
of groups 16 positive interior labels and the rest 15 each. The
positive labels come first within each interior. This leaves

$$
P=31m/2,\qquad Q=29m/2
$$

hidden positive and negative labels. All weights are one except
for `E=floor(4m/3)+1` additional occurrences placed on a hidden
label. Giving those occurrences to either sign changes the winner,
since `3E>4m`. The one-anchor control sees only the last negative
of each chunk. Its two pending counts tie at `P`, so it probes
positives in order and stops immediately if it finds all the excess.

Consider the transcript that returns one to each probe. Until one
class is exhausted the adversary can still place the entire excess
on either sign. Any policy guaranteeing strictly fewer than `P`
probes must therefore exhaust all `Q` negatives first. Let `i` be
the one-based index of the earliest unprobed positive in the
incumbent's order at this instant. Place all excess there. This
is consistent with the transcript. The new rule spent at least
`Q+i−1` probes and the incumbent spends `i`. Thus on some input
the extra probes are at least

$$
Q-1=29D/64-1.
$$

The bound is sharp for probe counts on this information state.
Reading just the smaller class takes at most `Q` probes and the old
order needs at least one. More generally let a cap `h` satisfy
`Q≤h<P`. At most `h−Q` prescribed positive probes can be
guaranteed before exhausting negatives on this transcript.
Trying the first `h−Q` positives then all negatives attains the
largest such protected prefix. If the old order decides during
that prefix, so does the new rule. Otherwise its regret is at most
`h−(h−Q+1)=Q−1`. This statement charges probes only.

### Consequence for the replay work model

Assume additionally that the complete index costs `3W` to create
and mark, each complete chunk touched during weighing costs at least
one sign-word read, and probing and marking are paid separately.
Any algorithm in this post-index model with a uniform worst-case
ratio strictly below `1387/1153` must also exhaust negatives first
for all sufficiently large even `m` on the transcript. Otherwise
put the excess on a still-hidden negative label. The comparator
selects positives, with `B/m` tending to `1153/12`. The extra
cost is at least `P+4m=39m/2`, forcing a limiting ratio of at
least `1387/1153`.

When negatives are exhausted, the new algorithm has touched every
word. The incumbent uses at most `m` words to reach positive
label `i`. The other costs are identical on the chosen input.
Hence the same additive lower bound `29D/64−1` applies to the
full logical work difference in this model.

The latter argument requires the charged word reads. It does not
cover arbitrary representations, a device that can query a set's
mass as one operand, or an algorithm that reuses probe loads as
marking loads. A prefix shortcut cannot resolve this family before
all signs are known because both winners remain possible even
with all signs and anchor weights available.

## Protecting the previous order under a cost cap

The optional budget rule checks the previous sign choice before
switching. When weighing remains necessary, both lower scores are
available. The known lower bound

$$
B_0 = D+2C+\min(l_+, l_-)
$$

also satisfies `B₀≥55D/48+23U/6` because both candidate label
counts satisfy the necessary excess condition above. Set

$$
K = \left\lfloor 114B_0/565\right\rfloor -4W.
$$

The proof gives `K≥U`. If the original sign has at most `K`
remaining probes, keep that order, skipping any already known
weights. Otherwise reserve `U+W` for a full scan of the smaller
class and spend at most `K−U` accesses on the old order, charging
each word and each probe separately. Both passes share the lower
scores. Even if the entire trial fails and sign words must be read
again, the extra work is at most `K+4W≤114B/565`.

This rule preserves the worst-case bound. It cannot remove the
linear obstruction. The trial may also waste work when only the
other sign contains a decisive heavy label. The probe-only
optimality result above does not imply optimality for a trial
that also has to pay for rereading words.

## Exact worst regret with charged sign words

For the one-heavy family we can do better than spending speculative
credit on an independent trial. Preserve the mandatory charge of
`3m` for storing and marking the sign index. As above, a weighing
pass pays one per inspected weight plus at least one per complete
group touched. The old order reads a word once when first visiting
the group. Define

$$
B_{\rm low}=D+2C+4P,\qquad
K=\lfloor114B_{\rm low}/565\rfloor-4m .
$$

A hidden negative excess gives this comparator cost. A hidden
positive excess instead selects negatives, giving the larger
`D+2C+4(D−P)`. Consider the nontrivial case `Q≤K<P`.
Put `s=K−Q` and let `g(i)` be the one-based group of the
`i`-th positive in the incumbent order.

Any exact policy obeying `A≤(679/565)B` on **every** placement
must exhaust negatives first on the all-unit transcript. Otherwise
the adversary can put the excess on a still-unknown negative and
force `P>K` probes plus a word per group. At negative exhaustion,
suppose `r` positives have already been probed. Putting the excess
on the last negative inspected does not change the work through
that probe. It follows that `Q+r≤K`, so `r≤s`.

The earliest unprobed positive now has rank `i≤r+1≤s+1`. Put
the excess there instead. The policy pays at least `Q+r+m`
after indexing. The old order finds the excess in `i+g(i)`
accesses. Subtracting yields the stronger lower bound

$$
\max_{\text{excess location}}(A-A_{\rm old})
  \ \ge\ Q-1+m-g(s+1).
$$

To attain it, scan the groups in order. In each group first
probe any of its positives that belong to the first `s` positives
globally. Then probe all its negatives. Stop whenever the
certificate succeeds. Use the same sign word for both operations.
The worst total is `Q+s+m` accesses after indexing, within the
cap even for `B_low`.

* If the excess is on one of those `s` positives, the only extra
  probes are earlier groups' negatives. There are at most `Q−1`.
* If the excess is negative, the incumbent exhausts all `P`
  positives. The new rule cannot cost more because `Q+s<P`.
* Otherwise the old order pays at least `s+1+g(s+1)`. Subtracting
  this from the new upper bound attains exactly the lower bound
  at rank `s+1`.

This is a minimax result for **additive regret at a fixed worst
ratio on the specified family**. The protected positive probes
and any mandatory negative probes in preceding groups share one
scan. The theorem does not say that the interleaved rule always
wins. For `K≥P`, retaining the old order is feasible and attains
zero maximum regret. The positive at rank one prevents a negative
maximum.

The [game checker](../bench/vldb/crj/postings/mask_game.py)
independently explores every probe of any unresolved positive and
a representative of the interchangeable negatives in 312 small
probe-only games. Of these, 120 are infeasible. It also moves the
single excess through every interior position for 2, 4, 6 and
8 groups and through selected positions through 256 groups, testing
the charged bound and its equality witness against the [replay
model](../bench/vldb/crj/postings/mask_model.py). At 32 groups,
`P=496`, `Q=464` and `K=492`. Rank 29 is in group 2.
The minimax loss is still **493 accesses**. Moving the excess to
that rank produces 3,824 accesses against 3,331 for the incumbent.
The [game results](../bench/results/crj-posting-oracle/sign-masks/game.json)
include all tested sizes.

## Paying for positive probes while signs arrive

On the prior [WDBench diagnostic](crj-sign-chunks.md), rereading
complete sign words outweighed the saved probes. We therefore
compute a second, deliberately conservative budget **before**
any verdict is read. Let

$$
H=D-W-\lceil D/32\rceil,\qquad
K_0=\lfloor114(D+2C)/565\rfloor-4W.
$$

There are `H` non-anchor labels. If we eagerly observe `e` of
them during the sign scan, at most `floor((H−e)/2)` probes
remain necessary. The total worst number of probes is therefore
`floor((H+e)/2)`. Choose the largest permitted allowance,

$$
e_{\max}=\min(H,\max(0,2K_0+1-H)).
$$

When this allowance is zero the baseline certified proof applies.
Otherwise even the worst split of the remaining unobserved labels
fits `K₀` for every `0≤e≤e_max`. The charge for word operations
is at most `4W`, so the same `679/565` bound holds. An earlier
prefix certificate can only reduce this upper bound.

Read the first `e_max` non-anchor **positive** weights. This
choice preserves the sign convention of the earlier bitmap arm.
A scalar high-water mark is sufficient to skip already inspected
positives when resuming. If all positive weights have been revealed,
the negative mass follows by subtraction. A data-dependent policy
near this conservative boundary could do better. On an all-positive
bag the eager policy can also pay for unnecessary probes.

## Generated evidence

The [paired fixture](../bench/vldb/crj/postings/mask_capture.py)
includes duplicate bags of several sizes, concentrated signs, cases
that defeat early stopping, and placements on both sides of a
speculative probe boundary. These are deliberately selected cases.
The [raw public projection](../bench/results/crj-posting-oracle/sign-masks/runs.jsonl)
has 3,150 verified requests. One ordered audit for each of 15
shapes and ten policies is followed by 20 rotations and mirrors
per cell. Generated typed bags, serialized answer order, traversal
work and measured reservation peaks agree across policies. The
logged demand, event and proof digest agrees on every order audit.

The [summary](../bench/results/crj-posting-oracle/sign-masks/report.json)
weights each shape once. `R` counts extra weight loads, including
eager probes. `Y` counts sign words read during weighing, including
rereads on a failed trial. The two fixed scans reconstruct the
comparator independently for each shape. The policy names are the
middle part of `TL_CRJ=minority-<name>4` except for the two fixed
scans.

| Name | Distinguishing operation | R | Y | Logical accesses |
|---|---|---:|---:|---:|
| `linked4` | Always mark positives | 0 | 0 | 114,207 |
| `linked-negative4` | Always mark negatives | 0 | 0 | 124,600 |
| `bitmap` | Full positive scan | 8,461 | 0 | 82,267 |
| `certified` | Previous single-anchor control | 1,285 | 127 | 75,218 |
| `mask-price` | Both anchors, full smaller class | 3,066 | 572 | 77,444 |
| `mask-certified` | Stop weighing once determined | 2,136 | 153 | 76,095 |
| `mask-prefix` | Also stop accumulating signs | 2,136 | 153 | 75,513 |
| `mask-budget` | Try the earlier order first | 1,750 | 128 | 75,102 |
| `mask-interleave` | Share the word across orders | 1,293 | 92 | 74,609 |
| `mask-eager` | Observe positives during indexing | 2,165 | 144 | 75,533 |
| Better direct scan per shape | Free sign selection | 0 | 0 | 72,090 |

The [model checks](../bench/results/crj-posting-oracle/sign-masks/model.json)
cover 59,048 signed compositions through ten rows and 5,724
additional boundary cases. The second anchor alone changes
performance in both directions. It reduces logical work on
22,443 small compositions and increases it on 527. For weights
`(1,1,1,−3,−1)` the earlier control probes the first negative.
Learning a positive count for free creates a tie in the pending
counts. Inspecting positives now takes two probes. The protected
trial and interleaved rule avoid all 527 regressions in the
small enumeration. This property does not persist at larger sizes.

On `trial-miss` the limited trial spends 26 positive probes
and two word reads, missing a decisive positive at rank 27. It
then spends 464 negative probes and 32 more word reads. The
interleaved rule needs 41 probes and two words on this same input.
On `regret-bound` the excess is just past the protected prefix.
Interleaving costs 3,824, the unprotected rule costs 3,796 and
the original order costs 3,331.

Eager probes avoid eight word loads on `sparse-positives` and
one on `eager-resume`. On `eager-loss` they waste 29 weight
probes because every label has the same sign. In the small
enumeration they increase logical work on 667 compositions.

### Shared-host diagnostic clocks

The median retention stage exceeds the median replay stage in
134 of 150 cells. The interleaved pass has a lower combined median
than the separate trial on nine of 15 shapes. Eager probing has a
higher combined median than bitmap on 12 of 15 shapes despite
its lower aggregate access count. The combined median is taken
over each request's replay plus retention time. The report keeps
every increase by shape. These observations identify failures of
the logical model to rank elapsed time. We make no controlled
latency claim from this shared host. All six additions remain
opt-in.

### Every location of one excess

The [location forecast](../bench/results/crj-posting-oracle/sign-masks/location-forecast.json)
was frozen at `5f0a26d2c19eed907f54870c9b415ec3039a271c` before
the exhaustive worker run. It uses closed-form ranks of positive
and negative labels within the fixed groups. This check does
not enumerate alternative completions or call the earlier
certificate estimator. For example, for positive rank `i` the
old pass reads `i` weights and `g(i)` words. The trial can pay
for at most the largest rank `t` such that `t+g(t)≤s`. A miss
pays that prefix cost before scanning negatives. Interleaving
can inspect `s` positives because it reads the mandatory words
only once.

We placed all excess at each interior position of 4 and 32
groups, covering 120 and 960 locations respectively. Each of four
workers evaluated the same sequence of 1,080 generated SPARQL
queries. The [counter projection](../bench/results/crj-posting-oracle/sign-masks/locations.jsonl)
retains common fields once per location after exact equality
across arms. It keeps the four probe counts separately. All
4,320 typed answers, replay counts and ordered comparisons match.
The [aggregate](../bench/results/crj-posting-oracle/sign-masks/location-report.json)
uses each possible location once. Each row compares the given
policy to the old certified order. The difference is new minus
old, measured in logical accesses.

| D | Policy | Lower | Equal | Higher | Sum of differences | Maximum regret |
|---:|---|---:|---:|---:|---:|---:|
| 128 | Smaller class | 62 | 1 | 57 | −232 | 60 |
| 128 | Separate trial | 59 | 3 | 58 | +3 | 61 |
| 128 | Interleaved | 59 | 4 | 57 | −58 | 60 |
| 1,024 | Smaller class | 494 | 1 | 465 | −14,624 | 494 |
| 1,024 | Separate trial | 468 | 27 | 465 | −981 | 495 |
| 1,024 | Interleaved | 468 | 17 | 475 | −1,970 | 493 |

The measured worst regrets agree with the sharp bounds. At
1,024 labels, attaining the minimax value improves the worst
case by just one access over the smaller class. It increases
work on 475 placements relative to the incumbent and gives up
12,654 aggregate savings relative to the smaller class. A policy
selected using the placement average could favor the opposite
choice from one selected using the minimax objective.

The [complete-group follow-up](crj-group-probes.md) keeps the same
worst regret while reducing the mean in a fixed word order. It
retains both control measurements on all these placements.

## Registered WD2 prediction

The [registration](../bench/results/crj-posting-oracle/sign-masks/wdbench-plan.json)
freezes the five worker modes, order, workload and acceptance checks.
The [envelope](../bench/results/crj-posting-oracle/sign-masks/envelope.json)
was computed from the previous receipt **before** executing these
workers. These ten queries were already used to investigate the prior
worker, limiting any generalization. The stride control is held to the end of this acquisition.
Its historical results were already known.

Let `F` and `G` be the positive and negative label counts in a
previously verified ordered batch. If `F≤e_max`, all positive
weights become available without a second scan. Alternatively each
observed sign already contributes at least four units to its
lower score. By the time we have inspected

$$
t=\min(F+\lceil T/8\rceil,\ G+\lfloor T/8\rfloor+1)
$$

labels, a decision is certain if `t≤D`. The last possible
observed prefix length under the actual polling rule is therefore
`k=min(D,32·floor(t/32)+31)`. Every one of the ten cases satisfies
at least one of the two conditions. For each the cost is bounded by

$$
 B+3\lfloor k/32\rfloor+\min(F,e_{\max}).
$$

Summed once per input this gives **4,307,973** logical accesses.
The previous one-anchor control also recorded the smaller number
`U` of remaining hidden labels. The positive count after those
terminal weights are removed must be either `U` or `D−W−U`.
Keeping only feasible choices tightens the aggregate bound to
**4,307,688**. Both are below the prior bitmap total of 4,308,031.
The [envelope calculation](../bench/vldb/crj/postings/mask_envelope.py)
fails if it cannot rule out a second scan. These are modeled
bounds for these inputs only.

## WD2 results

The [registration](../bench/results/crj-posting-oracle/sign-masks/wdbench-plan.json)
was committed in `880b90dc151138e4d6df93f31a4b58459e66b376`.
The [receipt](../bench/results/crj-posting-oracle/sign-masks/wdbench.jsonl)
preserves the plan digest, binary digest and all 55 requests.
We used the same 1,253,567,798-triple store, the embedded Rust ID
worker and the [independent HDT answer references](crj-linked-replay.md).
Each worker ran the ten queries in order, then repeated `c2rpqs/234`.
All requests completed. Every typed bag, serialized answer digest,
ordered traversal digest, traversal counter and reservation matched
the previous stride control. The held-back stride worker also
reproduced every earlier replay counter. No workers restarted.

### Logical work

Only the first ten requests per worker contribute to the
[work totals](../bench/results/crj-posting-oracle/sign-masks/wdbench-report.json).
In each arm the inputs comprise 27,227,058 rows with 416,443
distinct labels. All arms perform 541,288 seeks, record 323,292
edge visits and mark 710,935 occurrences on 9,005 chains. The
better fixed scan on each input costs 4,259,957 in aggregate.
Here `Y` counts only the additional word reads used to weigh labels.
Marking still reads the index.

| Policy | Indexed labels | Index words | R | Y | Logical accesses | Change vs stride |
|---|---:|---:|---:|---:|---:|---:|
| Mask certified | 416,443 | 13,009 | 8,437 | 12,973 | 4,320,394 | +12,363 |
| Mask prefix | 415,906 | 12,992 | 8,437 | 12,973 | 4,320,343 | +12,312 |
| Mask interleaved | 415,906 | 12,992 | 8,437 | 12,973 | 4,320,343 | +12,312 |
| Mask eager | 415,897 | 12,991 | 8,470 | 0 | 4,307,400 | −631 |
| Stride | 416,443 | 13,009 | 9,047 | 0 | 4,308,031 | 0 |

The eager pass satisfied both preregistered upper bounds on
each individual input. It saved 577 weight loads and 18 complete
index words relative to stride. Seven inputs cost less and three
tied. Of the 631 accesses saved, 542 came from `c2rpqs/143`.
The aggregate saving is just **0.0146%**. Prefix and interleaved
each cost more than stride on seven inputs, tied on one, and
cost less on two. Eager also loses to prefix on `c2rpqs/126`
by 28 accesses. No speedup is established by these counts.

### Query reservations and process costs

Across each set of ten primary requests the query ledger
records 2,437,069,924 bytes admitted cumulatively. A separate
operator counter observes 29,474,240 materialized rows with an
estimated 1,536,356,648 header and term bytes. Rows can count
again at later boundaries. Peak simultaneous reservations are 763,637,432 bytes in every
arm. No worker reports refusals, unwound reservations, spill
or aborted spill. The 1,024 MiB query limit and 1,024 MiB storage
cache setting are separate.

For each arm a fresh driver reaped exactly one worker. It read
`getrusage(RUSAGE_CHILDREN)` before launch and after exit and
rejected nonzero initial usage or unexpected child processes.
These Darwin counters include store opening, the repeated request
and shutdown. Worker RSS includes memory outside the query ledger.
The operating system reported zero major faults and zero block
input and output operations for all five workers. These zero
counters do not establish absence of physical I/O.

| Worker in launch order | Maximum RSS in bytes | Minor faults | Voluntary switches | Involuntary switches |
|---|---:|---:|---:|---:|
| Mask certified | 3,736,207,360 | 399,951 | 24,826 | 35,347 |
| Mask prefix | 4,091,052,032 | 380,235 | 3,469 | 26,141 |
| Mask interleaved | 4,074,799,104 | 380,374 | 2,384 | 6,551 |
| Mask eager | 4,127,047,680 | 382,786 | 2,385 | 12,627 |
| Stride | 4,092,657,664 | 389,337 | 2,702 | 9,600 |

Eager had the highest observed RSS, 34,390,016 bytes above
stride. Each policy ran once in a fixed order on a shared host.
Cache state and competing activity were uncontrolled. The
process figures document the acquisition and do not identify
a causal effect of choosing a policy. The WD2 receipt includes
no latency measurements.

## Interpretation and related methods

Buying enough information to establish an answer is a longstanding
problem. Charikar et al. define a competitive benchmark using
the least expensive sufficient information on each assignment in
[Query Strategies for Priced Information](https://web.cs.ucla.edu/~sahai/work/web/2002%20Publications/J.CompSysSci2002.pdf).
Cicalese and Laber study optimal competitive evaluation for
threshold trees with known costs in
[On the Competitive Ratio of Evaluating Priced Functions](https://iris.univr.it/handle/11562/931654).
The ordinary threshold test and inference by subtraction are
standard ideas. Here the scores include known class sizes, unknown
positive integer counts with a fixed total, and reads made
available by overwriting specific row words. The benchmark charges
the better fixed marking scan. The regret comparator uses the
particular earlier probe order. Neither comparator assumes the
least costly proof over arbitrary query operations.

This additive regret is also distinct from the project's
[deferred traversal analysis](crj-deferred-theory.md) and its
[choice of a scheduling balance](crj-corpus-balance.md). Every
replay mode completes the same reachability schedule and changes
how its established answers are applied to the bag. The minimax
statement relies on explicit information, order and charging
assumptions. It does not establish priority over all decision-tree
or database algorithms.

## Reproduction

Use the pinned source below for the binaries. Run the scripts from
a checkout containing the paired receipts. All experimental
settings are opt-in. Clear inherited `TL_` and `TRIPLELIGHT_`
controls, and keep the output directory private.

```sh
revision=7c748e13417dc9c9bb5f5ef7ee89fe6f7448c598
tmp="$(mktemp -d)"
git worktree add --detach "$tmp/src" "$revision"
export CARGO_TARGET_DIR="$tmp/target" CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0
export CARGO_BUILD_JOBS=1 RAYON_NUM_THREADS=2 RUST_TEST_THREADS=2
cargo +1.100.0 build --locked --features server,async --bin triplelight \
    --manifest-path "$tmp/src/Cargo.toml"
cargo +1.100.0 build --locked --release --features runtime-probe --bin wdbench-ids \
    --manifest-path "$tmp/src/bench/vldb/wdbench/Cargo.toml"
ids="$tmp/target/release/wdbench-ids"
python3 -B -m bench.vldb.crj.postings.mask_capture \
    "$tmp/target/debug/triplelight" "$ids" "$tmp/planted" \
    --host shared-host --revision "$revision"
python3 -B -m bench.vldb.crj.postings.mask_report "$tmp/planted/runs.jsonl"
python3 -B -m bench.vldb.crj.postings.mask_locations capture \
    "$tmp/target/debug/triplelight" "$ids" "$tmp/locations" --revision "$revision"
python3 -B -m bench.vldb.crj.postings.mask_locations project \
    "$ids" "$tmp/locations" > "$tmp/locations.jsonl"
python3 -B -m bench.vldb.crj.postings.mask_locations report "$tmp/locations.jsonl"
```

Use the same manifest-pinned store and original source as the
[linked controls](crj-linked-replay.md). Each WD2 mode gets a
separate driver and a single worker. Verify the registration
before starting.

```sh
root=bench/results/crj-posting-oracle/sign-masks
python3 -B -m bench.vldb.crj.postings.mask_dispatch plan | cmp - "$root/wdbench-plan.json"
python3 -B -m bench.vldb.crj.postings.mask_dispatch capture \
    "$WDBENCH_SOURCE" "$WDBENCH_STORE" "$ids" "$tmp/wd" --revision "$revision"
python3 -B -m bench.vldb.crj.postings.mask_dispatch project \
    "$ids" "$tmp/wd" > "$tmp/wdbench.jsonl"
python3 -B -m bench.vldb.crj.postings.mask_wdreport "$tmp/wdbench.jsonl"
```

The proof checks and preregistration can run without a store.

```sh
python3 -B -m bench.vldb.crj.postings.mask_model | cmp - "$root/model.json"
python3 -B -m bench.vldb.crj.postings.mask_game | cmp - "$root/game.json"
python3 -B -m bench.vldb.crj.postings.mask_envelope | cmp - "$root/envelope.json"
python3 -B -m bench.vldb.crj.postings.mask_report | cmp - "$root/report.json"
python3 -B -m bench.vldb.crj.postings.mask_locations forecast | cmp - "$root/location-forecast.json"
python3 -B -m bench.vldb.crj.postings.mask_locations report | cmp - "$root/location-report.json"
python3 -B -m bench.vldb.crj.postings.mask_wdreport | cmp - "$root/wdbench-report.json"
python3 -B -m unittest bench.vldb.crj.postings.test_mask_model
python3 -B -m unittest bench.vldb.crj.postings.test_mask_report
```
