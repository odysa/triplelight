# Certifying an earlier reservation from future spill counts

A staged result can refuse its next growth even though the final rows
would fit. The [earlier experiment](runtime-staged.md) left three
unsolved cases. On a fresh repeat of those 20 suffixes, the terminal
rule recovered one case and the future-count rule recovered a second.
The third needs more final payload than the limit allows.

There is a cost. Among the 17 pre-existing successes the certified
policy increased the peak reservation in 16, by up to 2,376 bytes.
The remaining case was unchanged. These are synthetic capacity tests,
without timings or a claim that the policy is broadly faster.

```text
Before
    tagged growth → affordable doubling → later growth can strand slots

After
    per-file counts → future index bounds ─┐
    current allowance → reachable limit ──┼→ certified target
    ordinary guarded doubling ─────────────┘       │
                        same sequential reservation and two moves
```

## The final contributing pair

Use the [staged peak](runtime-staged.md) for `n` occupied slots,
`j>n` after replacement, ID payload `d`, larger and smaller header
sizes `L≥S`, and `p=d+L+S`.

$$
W(n,j)=\max\{pn+Lj,\ (d+S)n+(L+S)j,\ pj\}.
$$

At fixed space `M` let `J(n)` be the greatest admissible next capacity,
or `n` if no move fits. A sequence of moves cannot reach a larger
capacity. Its last move starts at some `n′≥n` and `W(n′,j)≥W(n,j)`.
This observation gives the exact optimum for the final pair among
append-only plans using these two arrays and charges, assuming
representable sizes, successful allocations, no concurrent budget
changes and no interruption.

Let `a` be the ordinary feasible doubling, starting at one slot.
If `a<J(n)` and `W(a,J(n))>M`, reserve `J(n)` directly. Otherwise take
`a`. In the latter case either `a=J(n)` or the original bound remains
reachable from `a`. Induction proves that the [terminal
rule](../crates/triplelight-exec/src/join/spilled/stream/ordered/staged/future.rs)
completes every length at most `J(n)`. The policy does not need the
true output length.

For a jump to `J=J(n)>a` we have `W(a,J)>M≥pJ`. Thus for `d>0`

$$
J < a\max\left\{\frac{p}{d+S}, \frac{d+S}{d}\right\}.
$$

On this 64-bit layout `L=S=24` and `d≥8`. Since `a<2(n+1)` the new
capacity is less than eight times the immediate required length.
Three-slot rows tighten this to four. The reserve can still be
unnecessary when the actual result ends soon after a jump.

## Information available before the last pair

Only files with records on both sides contribute. Let `T` be the bytes
available for the output, table and reader together after fixed run
metadata and outer reservations. No future file needs to be opened.
Each pair builds on its smaller side of `m` records. On this target
the ring costs

$$
R(m)=8\,2^{\lceil \log_2 m \rceil}+16m.
$$

A decoded build uses `md` additional bytes. The packed gate accepts
only files no larger than this. Each packed record spans its input
position plus `w` term slots, with a common lane width. Three low bits
of the position carry that width. At most `2^(8k−3)` distinct positions
fit in `k` bytes. The total number of lane bytes for the position words
alone must therefore be at least

$$
A(m)=m+\sum_{k=1}^{7}\max(0,m-2^{8k-3}).
$$

The bound is attained for consecutive positions starting at zero
and one-byte term codes. The table is between `R(m)+min(md,(w+1)A(m))`
and `R(m)+md`. When packed indexing is disabled, both ends use the
decoded payload. These bounds rely on unique source positions in
each input. They apply to the intact files the join itself writes.

For free bytes `F` after table and existing output, the reader costs
`K+clamp(floor(F/8),4096,65536)`, with `K=24w+56`. Its smallest
admissible `F` is

$$
D=K+\operatorname{clamp}(\lfloor (K-1)/7\rfloor,4096,65536).
$$

On the linear segment solve `ceil(7F/8)≥K`. The two constant segments
give the clamped endpoints. Hence `F≥D` is both necessary and
sufficient for admission. Every admitted reader also costs at least
`D` because the charge is nondecreasing and equals `D` there.

Across future pairs let `Ihi` be the greatest table upper bound and
`Ilo` the least lower bound. Both are monotone in `m`, so a scan of
remaining counts suffices. Define

$$
C=\max(0,T-D-I_{\mathrm{hi}}), \qquad
H=\max(0,T-D-I_{\mathrm{lo}}).
$$

An output costing at most `C` can coexist with every later index and
reader, provided a positive such output exists. No later successful
pair can have more than `H` bytes for the output. With at most
128 partitions, the full lookahead considers at most 8,128 later
partition indices across the join. It uses fixed scalar state and
makes no speculative reservation. The terminal-only mode stops at
the first later contributing pair.

## A sufficient condition for preserving completions

In a nonfinal pair the original [staged policy](runtime-staged.md)
retains its truncated protected prefixes. For a full doubling `a` that
would make `J(n)` unreachable, propose

$$
b=\min\{J(n),\lfloor C/p\rfloor\}.
$$

Take `b` only if `b>a` and

$$
W(a,b+1)>\max(M,H).
$$

Consider the first difference from the staged baseline. By the
definition of `J(n)` the proposed move fits now. The coexistence
condition permits every subsequent table and reader under the new
capacity. If the old policy ever exceeded `b`, its first such move
would start at a capacity at least `a` and require at least `W(a,b+1)`.
The inequality rules this out in both the current and later pairs.
Thus every successful old continuation fits inside the new capacity
without another growth. Before the first difference both plans have
the same state. If the first difference occurs in the last pair, the
terminal proof applies instead. This proves preservation of every
baseline completion under the stated accounting assumptions. The
operands, probe order and final restoration of source ordinals are
unchanged.

It would suffice to forbid *any* old growth by testing `W(a,a+1)`,
but that is more restrictive. Conversely, if a final pair may leave
any space in `[pb,H]` and

$$
\max(pb,W(a,b+1))\le H,\qquad
\max(pb,W(a,b+1))< W(b,b+1),
$$

choosing that maximum as the actual space gives a separating
continuation of `b+1` rows. The old capacity can reach it while `b`
cannot. This statement concerns an interval of possible budgets.
Individual file encodings need not realize every integer in it.

The [integer checker](../bench/vldb/spill/certified_oracle.py)
enumerates the graph of every admissible move at four payload/header
ratios. It checks 7,030 terminal states and 1,422,648 candidate
intervals. Of 337,469 certified cases, 247,136 allow some old growth.
It also constructs 738,168 separating interval witnesses. The numbers
count states, without weighting by workload frequency.

## Two actual files with the same counts and aggregate bytes

Both cases below have identical first build and probe records, emitting
513 hits. Each later side has 256 rows. Both calls write 18,192 bytes
in total. The first pair leaves 38,086 output bytes. At the boundary
any policy with these charges must therefore hold between 513 and 528
slots, independent of the earlier doubling schedule.

| Later pair | Build bytes on disk | Probe bytes on disk | Index charge | Output allowance | Total answers |
|---|---:|---:|---:|---:|---:|
| Wide | 8,192 | 2,048 | 12,288 | 47,537 | 515 |
| Shifted | 3,616 | 6,624 | 9,760 | 50,065 | 529 |

The wide build fails the packed gate. The shifted build has 120
three-byte and 136 four-byte records, measured per lane. The probe
misses absorb the 4,576-byte difference. Both readers cost 4,224.

* Wide requires **at least 515** slots at the boundary. Even
  `W(513,515)=49,344` exceeds 47,537.
* Shifted requires **at most 514**. No boundary capacity can already
  hold 529. A growth from 514 costs 50,064, leaving one byte.
  From 515 it costs 50,112 and fails.

A policy observing only current records, row counts and aggregate
spill bytes cannot guarantee both in this append-only model. The
success probabilities of any randomized policy on these fixed cases
sum to at most one. Randomizing equally between the measured 514
and 528 capacities is tight. The restriction excludes consulting
individual future file lengths or per-side totals, inspecting
future records, trimming arrays, reordering files, replaying the
join or spilling output. The two cases deliberately expose an
information limit of count-only planning.

The [file-length experiment](runtime-lengths.md) distinguishes this
pair with the same metadata footprint. It also constructs a new
pair with all file lengths equal.

## Registered controls

The [forecast](../bench/results/runtime-accounting/stream/certified-plan.tsv)
was frozen at `b54d60f8451b8fbb973ae2036ec8790cc4d09d0e`.
The [results](../bench/results/runtime-accounting/stream/certified.tsv)
retain all 220 calls. Every status, row count and accounting
field agreed with the registration. Completed calls returned the
exact ordered typed IDs. Each refusal was checked for cleanup,
and the two new public policies also retried the worker.

| Policy | Earlier 20 | Additional 20 |
|---|---:|---:|
| Guarded staged baseline | 17 | 6 |
| Terminal only | 18 | 7 |
| Terminal plus both certificates | 19 | 13 |
| Eager, neither certificate | — | 9 |
| Coexistence only | — | 11 |
| Coverage only | — | 11 |
| Both using only ring bytes for the lower bound | — | 9 |
| Both forbidding every old growth | — | 11 |

The last five controls are private test variations. The two columns
have different purposes and should remain separate. The additional
20 cases deliberately target failure boundaries. The
[summary](../bench/results/runtime-accounting/stream/certified-summary.json)
keeps each lost and recovered completion.

* At 468 wide build rows a capacity of 514 leaves one byte after
  opening the next reader. Reserving 528 without checking coexistence
  loses the answer.
* At 185 rows the old capacity can reach 535. Reserving 528 without
  checking coverage loses both 529 and 535.
* At 257 and 269 rows the old growth bound is too strict. At 257,
  269, 270 and 354 the ring-only lower bound is too weak. Each
  omitted check or bound has a measured consequence.
* The wide 256-row case remains a lost opportunity for the count-only
  rule. Eager reservation completes it but loses the shifted case
  with 16 late hits. No policy here recovers every failure.

Use `with_certified_spill_growth(false)` to isolate the final pair and
`with_certified_spill_growth(true)` for both certificates. Both require
an independently enabled streaming join. These flags are experimental.
As in [the staged accounting analysis](runtime-staged.md), byte limits
apply to logical payload and overlap reservations. Heap rounding,
stack storage including the new scalar bounds, and process RSS are
outside those charges.

## Reproduction

The initial compilation needed an explicit unsigned type for a
shift in the test fixture. The first measured implementation passed
the 220 checks but failed the structure gate with mutual dependencies
between layout and scheduling. The final layer order is

```text
    ordered output → future policy → pure layout arithmetic
                   → reservation and vector moves
```

The [layout](../crates/triplelight-exec/src/join/spilled/stream/ordered/staged/layout.rs)
now computes the range of legal steps without calling into scheduling.
The policy chooses within that range. All 220 receipts were byte-identical
before and after the repair. The 63 earlier growth controls and all
140 staged controls also replayed unchanged. The structural gate passed
without changing the allowlist.
The measured revision is `3aa0f51d1c0be2bd7ef2d4c533631542cac22ae1`. Use a 64-bit host.

```sh
set -eo pipefail
root=bench/results/runtime-accounting/stream
tmp="$(mktemp -d)"
python3 -B -m bench.vldb.spill.certified | cmp - "$root/certified-plan.tsv"
python3 -B -m unittest bench.vldb.spill.test_certified
python3 -B -m bench.vldb.spill.certified_report | cmp - "$root/certified-summary.json"
git worktree add --detach "$tmp/worker" 3aa0f51d1c0be2bd7ef2d4c533631542cac22ae1
(
    cd "$tmp/worker"
    export CARGO_BUILD_JOBS=1 CARGO_TARGET_DIR="$tmp/target"
    export CARGO_INCREMENTAL=0 CARGO_PROFILE_TEST_DEBUG=0 CARGO_PROFILE_DEV_DEBUG=0
    cargo +1.100.0 test --locked -p triplelight-exec --lib \
        join::spilled::stream -- --nocapture --test-threads 1 \
        > "$tmp/suite.log" 2>&1
)
git worktree remove "$tmp/worker"
python3 -B -m bench.vldb.spill.certified_report --extract "$tmp/suite.log" | cmp - "$root/certified.tsv"
python3 -B -m bench.vldb.spill.staged_report --extract "$tmp/suite.log" | cmp - "$root/staged.tsv"
```
