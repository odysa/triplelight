# One word for a spill file's count and packed length

The [count-only certificate](runtime-certified.md) cannot distinguish
two future builds with equal row counts and aggregate write volume.
Their individual file lengths identify which one can still grow.
We test whether the existing eight bytes per partition can retain
this information without a second metadata vector or extra filesystem
calls.

The [registered comparison](../bench/results/runtime-accounting/stream/lengths.tsv)
keeps the same join and admission rules. The two new representations
complete 19 of the original 20 suffixes and 14 of the 20 additional
boundaries. The count-only policy completes 19 and 13 respectively.
One more completion is a narrow result. Neither representation has
demonstrated a workload-level speedup.

```text
Before
    writer → u64 count → future index interval from ordinal lower bound

After
    writer → one u64 per file ┬→ exact count and length → known gated size
                              └→ count alone → original interval
    consuming the file → compare measured and expected length → existing gate
```

## Supported inputs and observables

For a packed file let `n` be the number of records and `w≥1` the
number of term slots per record. The ordinal and all terms use one
common lane width from one through eight bytes. Different records
may use different widths. Define `s` as the sum of the lane widths,
so the file length is `(w+1)s`. A file with distinct ordinal positions
has

$$
 A(n)=n+\sum_{k=1}^{7}\max(0,n-2^{8k-3})\ \le s\le 8n.
$$

At most `2^(8k−3)` positions fit in `k` bytes after the framing bits.
As a wire-format statement, every integer in this interval is possible.
Use consecutive positions starting at zero and otherwise narrow codes.
Independently widen one term of any record up to eight bytes. The
sum of integer intervals has no holes. This assumes arbitrary legal
internal term codes. A particular dictionary can restrict them.

The one-word contract decodes each file independently, given the fixed
width and representation. It always preserves the count, including
a count-only fallback through `2^61` records, the number of distinct
positions supported by the framing. It also preserves `s` through
a specified exact-count threshold. This is a coding problem over
format states. Real allocation limits, file sizes and a fixed store
can restrict the reachable states more than this contract does.

## Residual encoding

For `n≤2^31−1` store `n` in the low 31 bits and `s−A(n)` in the upper
33 bits. The maximum excess `8n−A(n)` is nondecreasing. At the count
limit it is 6,981,427,229, below `7×2^30=7,516,192,768`. Hence no
exact word has the top three bits all set. Reserve that region for
positive fallback counts, using `(7<<61)+(n−1)`.

The [writer](../crates/triplelight-exec/src/limits/spill/packed/words.rs)
updates the excess by adding the new record's lane width and subtracting
the width of position `n`. That subtraction equals `A(n+1)−A(n)`.
The arithmetic uses a leading-zero count and shifts. The exact limit
is 2,147,483,647 records per file. On the next append, the counter
retains only the count. The writer needs no extra per-file state.

The 31-bit threshold is maximal **among full binary count widths** for
this contract. Up to `2^32−1` records, consecutive positions fit in
five-byte lanes. Widths five through eight alone admit `3n+1` sums at
count `n`. Summing this over all 32-bit counts already exceeds `2^64`.

## A dense encoding and an exact limit

We can do better than a fixed bit split. Reserve a consecutive block
of labels for each count, with length `8n−A(n)+1`. For a maximum
count `N` let `K(N)` be the number of required labels and `K(−1)=0`.
Writing `d_k=max(0,N−2^(8k−3))` gives

$$
 K(N)=\frac{7N(N+1)}2+N+1-\sum_{k=1}^{7}\frac{d_k(d_k+1)}2.
$$

The exact word is `K(n−1)+s−A(n)`. Larger counts use `K(N)+n−1`,
leaving a distinct fallback label for every positive count. The
[dense implementation](../crates/triplelight-exec/src/limits/spill/packed/words/dense.rs)
uses **N = 3,120,183,087**.

* `K(N)=16,140,901,063,650,194,904`. Including `2^61` fallback labels
  leaves 845,662,760 words unused.
* To support one larger exact count, even allocating fallback labels
  *only* above that new limit needs `K(N+1)+2^61−(N+1)` words.
  This exceeds `2^64` by 5,933,679,705. No lossless one-word code
  satisfying the stated contract can cover that count.
* Without requiring fallback labels the pure exact limit rises to
  3,345,420,655. The distinction matters because counts must remain
  readable even when a file is too large for its length to be retained.

The [independent model](../bench/vldb/spill/lengths_words.py) sums
intervals of constant slope and searches for both thresholds. The
worker instead uses the closed form above. During writing the dense
variant stores a temporary `u32` count beside the buffered writer
and accumulates `s` in the eventual retained word. Only a successful
flush seals that word. Reading an exact word `r>0` finds the greatest
`t` for which `K(t)≤r`, then returns `t+1`. Comparisons against the
four relevant cut labels identify the quadratic segment. Solving it
with an integer square root avoids rounding at block endpoints.

## How the certificate changes

Streaming join writers opt in through `with_spill_length_growth(false)`
for the residual or `with_spill_length_growth(true)` for the dense
representation. The query must also request a packed codec and retained
indexes. Other spill writers keep ordinary counts. No persistent
storage format changes.

During lookahead the [planner](../crates/triplelight-exec/src/join/spilled/stream/ordered/staged/future.rs)
uses `R(n)+min(8wn,(w+1)s)` as both ends of the future table interval
when the exact length is available. The ring charge `R(n)` is
unchanged. Missing lengths, including byte multiplication overflow,
use the previous conservative bounds. The ordinary file-length
measurement still happens at consumption. A mismatch becomes a
storage error before choosing either build layout. Valid framing
and complete reads are still required. A matching length cannot
detect arbitrary same-length corruption.

**Monotonicity.** Under the earlier fixed-budget assumptions and
successful identical writes, narrowing table intervals cannot lose
a completion of the count-only certificate. At the first differing
growth, tighter bounds weakly increase the guaranteed coexistence
capacity `C` and weakly decrease the possible future space `H`.
The proposed capacity `b` therefore cannot decrease. Any prior
coverage test `W(a,b+1)>max(M,H)` still passes for the larger proposal
because `W` is nondecreasing in its second argument. The new capacity
can coexist with every later pair. The old policy cannot exceed it,
since the first such move would start from at least `a` and violate
that same test. This argument applies to a mixture of exact and
fallback files. If temporary writer charges differ enough to prevent
the initial writes, the theorem does not apply.

## The information still missing

The earlier pair with 256 records on each later side wrote 18,192
total bytes in either case. Both new variants complete 515 answers
with the wide build and 529 with the shifted build. Those file counts
alone were insufficient.

A new [counterexample](../crates/triplelight-exec/src/join/spilled/stream/tests/growth/certified/lengths.rs)
keeps *all four file lengths* equal. The first build and probe each
occupy 3,976 bytes. The later probe occupies 1,480, its build 5,920.
The two inputs agree on the first build, the first 512 probe records
and the entire second build. Exactly 512 rows have been emitted.
The first pair leaves 38,086 bytes. The last probe record of this
pair produces either one or two compatible answers, still with the
same record width.

* Two early answers and zero late hits require 514 slots immediately.
  A move from 512 to 514 costs 49,248. Thus capacity must already
  be at least 514 before seeing the last record.
* One early answer and 23 later hits require 536 slots. The first
  pair cannot hold 536. The later pair leaves 50,377 bytes. A move
  from 513 to 536 costs 50,352. From 514 it costs 50,400. The boundary
  capacity must therefore be at most 513. A prior capacity of 512
  cannot even accept the last first-file answer.

In this model the only viable smaller capacity is 513. The measured
ordinary rule selects 514 and completes the first case. A private
one-slot-smaller control selects 513 and completes the second. Each
refuses the other case. No policy with only these observations can
guarantee both when compatible rows must be appended immediately,
the two arrays cannot shrink and the policy cannot inspect future
records. Randomization cannot guarantee more than one half on the
worse of the two fixed cases. A fair mixture of the two observed
policies attains one half. Allowing a deferred output or a different
storage layout changes the model.

A [separate experiment](runtime-contraction.md) permits one
rollback-safe contraction after the ambiguous probe. It recovers
both cases under a byte budget that covers both new arrays before
either original array is released.

## Evidence and limitations

The [86 join predictions](../bench/results/runtime-accounting/stream/lengths-plan.tsv)
and [192 word predictions](../bench/results/runtime-accounting/stream/lengths-words-plan.tsv)
were registered at `eecefbf9383ff0b88893aa4b83d588ea0675cfc5`.
Two of the [initial 86 calls](../bench/results/runtime-accounting/stream/lengths-initial.tsv)
disagreed with the forecast. On the planted 514-row case, the
last probe matched all 513 build rows. An independent nested product
confirmed 1,025 rows and reproduced both refusals. The corrected
fixture changes one low ID on each of the 511 distractors so the
last probe matches only the two intended rows. Widths, predictions,
limits and production code are unchanged. A regression test retains
the erroneous case and replays its six calls separately.

All 86 [corrected calls](../bench/results/runtime-accounting/stream/lengths.tsv)
agree with their fixed predictions. Completed rows match ordered
references, including multiplicity. Both corrected and initial
exact-length fixtures have independent nested-product checks.
Each refused call checks cleanup and then retries the same worker.
The [summary](../bench/results/runtime-accounting/stream/lengths-summary.json)
records all failures and the one gained case. Peak charges on common
successes in both compared panels were unchanged.

The [word receipts](../bench/results/runtime-accounting/stream/lengths-words.tsv)
exercise 32 counts, three attainable sums and both representations.
For large counts the test seeds a representable prefix and performs
the real final update, seal, decode and successor step. The two
thresholds are mathematical capacity limits. **No billion-record
file was written in this test.** A separate stream of 10,000 real
encoded rows checks every prefix under both packed codecs. A
deterministic sample of 65,536 dense labels checks the inverse and
round trip.

The [layout receipt](../bench/results/runtime-accounting/stream/lengths-layout.tsv)
records sizes on this target. Each retained word uses eight bytes.
The temporary count in the dense variant uses four bytes. Its writer,
the residual writer and the plain writer each take 48 bytes here.
The run object occupies 88 bytes.
These are requested object sizes. Allocator rounding, system memory,
cache effects and the stack are distinct from the byte ledger.
The dense variant adds integer square roots on count reads. The
residual variant updates a width difference on each emitted record.
Neither CPU cost has been resolved by this comparison.

The [public query panel](../bench/results/runtime-accounting/stream/lengths-public.tsv)
checks typed answers in Rust under ordinary randomized partitioning.
Each of 12 calls uses two repeated input mappings per key and a
conflict row. The expected 192 output rows include repeated IRIs,
a language-tagged literal and a full-width literal. The panel varies
both summary switches, three file codecs including raw fallback, and
raw versus fully decoded results. It checks cleanup independently of
the routing. Additional tests cover shorter and longer files, writer
cancellation, invalid count transitions and worker reuse. This panel
does not exercise HTTP.

## Reproduction

The measured revision is `83bbe12aa115363dcfb76b8708a2cbaefb00b198`. Use a 64-bit target.
The layout receipt is platform dependent.

```sh
set -eo pipefail
root=bench/results/runtime-accounting/stream
tmp="$(mktemp -d)"
python3 -B -m bench.vldb.spill.lengths | cmp - "$root/lengths-plan.tsv"
python3 -B -m bench.vldb.spill.lengths_words | cmp - "$root/lengths-words-plan.tsv"
python3 -B -m unittest bench.vldb.spill.test_lengths
python3 -B -m bench.vldb.spill.lengths_report | cmp - "$root/lengths-summary.json"
git worktree add --detach "$tmp/worker" 83bbe12aa115363dcfb76b8708a2cbaefb00b198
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
for part in joins words layout initial public; do
    log="$tmp/unit.log"
    if [ "$part" = public ]; then log="$tmp/spill.log"; fi
    suffix="-$part"
    if [ "$part" = joins ]; then suffix=""; fi
    python3 -B -m bench.vldb.spill.lengths_report --source "$part" --extract "$log" |
        cmp - "$root/lengths$suffix.tsv"
done
```
