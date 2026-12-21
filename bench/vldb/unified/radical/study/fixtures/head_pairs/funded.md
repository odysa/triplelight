# Funding one packed lookup before it executes

A completed slice has a known charge. A *pending* packed-column read
already has one. The ordinary reverse image carries the width and the
reader knows the position. Every access in the
[packed reader](../../../packed/permit.rs) costs eight nominal bytes for
the base plus one eight-byte word if the width is positive and one
more if the value crosses a word boundary. This includes repeated
probes, empty searches, shortcuts and navigation. None of these
charges measures CPU, cache misses, physical disk reads or elapsed time.

```text
Before    head stream → execute one slice → retain paid charge on cursor
                                           ↳ service both sides

Funded    head stream → announce next column charge or expose free work
                                    ↓
                       fund both active cursors equally until one can run
                                    ↓
                       execute one permitted read, then test contact
```

The [third policy](../../../reach/ordered/paired/cursor.rs) preserves
the grammar, deterministic per-cursor order and shared endpoint clocks.
It uses the [same restrictions](credit.md#interrupting-a-single-head)
as sliced mode. Unsupported layouts fall back to whole-head credit.
Omission of `funding` in the CLI reports that the exact mode was
inactive. The guarantee below applies only to actual activation.

## Execution

The [cooperative reader](../../../reach/ordered/funded.rs) is a local
Rust future. Manual polling is synchronous. There is no spawned task,
executor, background access, lock or unsafe code. A poll can resume at
one authorized lookup. It pauses before any further lookup, at each
bridge offer and at the end of each head. A suspended lookup holds its
position and charge. The nominal read occurs only after approval. The
reader compares the actual change to the announced price on every
poll. A free transition or head completion has price zero, including
the initial submission of a head. Forward wins simultaneous ties.
Paid but unused amounts stay on their own cursors across partners.
Each resume recomputes the current pair's best saved contact.

An uncompleted head stays at the front with its original depth.
Discovered neighbors retain their parent, distance and bridge ID.
The [shortest stopping rule](../paired.md#why-the-stopping-test-works)
therefore remains sound at a suspension. Complete readers must emit
the same ordered offers, at the same cumulative prices, as the sliced
reader. In particular, a suspension inside a price-paying calculation
does not improve the certificate until an offer or completion. A
sliced step emits at most one offer, after all its reads. If it also
ends a head, the corresponding free completion can be taken for the
same cost. The two tapes have equal offline certificate prices. This
does not imply identical online schedules.

Only visited cursors need a reader. For each, the workspace estimate
includes the pinned future and reference-counted channel, including
two reference counts on the fixed 64-bit Rust layout. Position pages,
queue capacities, earlier superseded vectors and optional witness
chains remain charged as before. The caller's input, output scratch,
stack and allocator overhead are separate. Reception of a price may
require a reader and a position table even if its first charged read
is never consumed. A budget refusal gives no answer. Each poll does
control work even when charging no additional bytes.

## Bound without the previous per-cursor term

Use the same two-coordinate upward certificates and comparison class
as [the credit bound](credit.md#why-reusing-credit-is-safe). Let
$x_i$ be bytes consumed by cursor $i$, $b_i$ its outstanding balance,
$D$ total equal funding on the active pair, $W=\sum_i x_i$.
Start with zeros. After testing existing contacts, let each pending
price be $p_i$ and increase both balances and $D$ by

$$d=\min(p_i-b_i,p_j-b_j).$$

Spend the exact price at one fully funded cursor, decreasing its
balance and increasing its consumed bytes by that amount. Record any
new contact and repeat until terminal. A poll of a free event has
$d=0$. This step always advances a finite deterministic tape.
A tie can leave a fully funded price on the opposite cursor. The next
request involving it can run that lookup for no new funding.

At every prefix of the request order ending at a request boundary,

$$W+\sum_i b_i=2D,\qquad D\le\mathrm{OPT},\qquad
  W\le 2\mathrm{OPT}.$$

The equality follows by conservation. For any feasible offline prefix
vector with costs $y_i$, consider its deficit
$\sum_i (y_i-x_i-b_i)^+$. At a positive funding step both active
cursors must be suspended before charged reads. Free progress and
already-funded operations consume no funding. The unresolved pair has
a monotone certificate predicate. Its feasible offline prefix must
extend strictly farther on at least one active coordinate $i$, hence
include that entire pending read. Thus $y_i\ge x_i+p_i$. The deficit
on this coordinate alone drops by at least $d$. Other terms cannot
increase. The initial deficit is the offline price. Taking the
minimum gives the bound, including when one or both tapes would
eventually certify a negative by exhaustion. A common setup cost
$S$ satisfies $S+W\le 2(S+\mathrm{OPT})-S-\sum_i b_i$.

The argument specializes the weighted simultaneous covering method of
[Koufogiannakis and Young, Algorithm 1](https://www.cs.ucr.edu/~neal/publication/Koufogiannakis13Greedy.pdf#page=8).
The key implementation condition is access to the next mandatory
price *before* performing its actual read. An unpriced atomic operation
does not supply that condition. The bound compares costs of prefixes
of one physical evaluator, with fixed order within each cursor, shared
state, no evictions and unlimited offline workspace. It gives no
guarantee against arbitrary path algorithms, image changes, inferred
contacts, total execution cost or a different physical accounting.

## A tight instance

Take ordinary reverse incidence, maximal subject runs and these rows.

```text
(0,17,8) (1,17,8) (7,18,1) (8,17,9) (8,18,1)
```

The request from 0 to 9 on predicate 17 has its unique shortest path
through 8. The seed heads are 0 and 2. Forward has yet to see the
bridge when it reaches 96 nominal bytes. Reverse sees the source head
at exactly 96. With a forward tie, both have consumed 96 at termination.
The minimum certificate costs 96, attained by reverse alone.
This proves tightness for the stated deterministic schedule on expansion
bytes. Setup charges strictly reduce that ratio. It gives no general
lower bound for all policies or for wall time.

## Independent checks and failure controls

```sh
rustc +1.100.0 --edition=2021 -O -D warnings -C overflow-checks=on \
    --cfg 'feature="footprint"' --test study/paired.rs -o "$OUT/tests"
"$OUT/tests" --test-threads=1 --show-output
rustc +1.100.0 --edition=2021 -O -D warnings -C overflow-checks=on \
    --cfg 'feature="footprint"' study/paired.rs -o "$OUT/paired"
rustc +1.100.0 --edition=2021 -O -D warnings -C overflow-checks=on \
    study/fixtures/registry.rs -o "$OUT/oracle"
(cd study/fixtures/head_pairs && HEAD_EXE="$OUT/paired" HEAD_ORACLE="$OUT/oracle" \
    python3 -B -m unittest test_campaign.py)
```

Use an absolute output directory. Pass `funded` as the schedule
argument to `total`, `cache` or `product` with the ordinary
[worker arguments](../paired.md). The synthetic tests include malformed
funding counters, an inactive layout, overflow and memory refusal,
zero-cost geometry, every width from 0 to 64, partial heads,
exhaustion, disjoint domains, pending credits and positive self-return.
For whole, sliced and funded prefixes the small oracle enumerates all
left cuts and computes the minimum feasible cut per right coordinate.
It discards only a repeated certificate state with no lower cost.
The three-vertex graphs and supplementary predicates follow the
[credit controls](credit.md).

| Granularity | Sum OPT | Sum W | Sum D | Sum pending | Graphs with W > 2 OPT |
|---|---:|---:|---:|---:|---:|
| Complete heads | 191,312 | 526,768 | 13,616 | 0 | 371 / 512 |
| Slices | 176,824 | 353,952 | 130,960 | 0 | 246 / 512 |
| Funded | 176,824 | 339,712 | 171,712 | 3,712 | 0 / 512 |

The first two rows leave residual charges of 499,536 and 92,032
respectively. These are already spent, unlike pending funds.
On the heavy forward example at n = 256, setup is 1,024. The three
expansion charges are 13,224, 472 and 192 against OPT 96 in each case.
On its heavy reverse counterpart, setup is 1,152, the charges are 520,
256 and 160, and OPT is 520, 80 and 80. The new policy can still
double optimal expansion work and polls much more often. This panel
contains no timing result.

The asynchronous and synchronous traversal share one cycle inversion
state machine and one interval visit state machine. The index owns
column reads and the cursor owns pending tree descent. The earlier
campaign pins preserve their original implementations for comparisons.
