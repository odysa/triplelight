# When can an ordered search release its state?

The [exposure calculation](role-exposure.md) charges every pending
alias, even the temporary one exposed before a suppression. We
can also predict how many records a retiring reader will need
without running it. A one-way search reaches the smallest possible
peak for its prescribed cursor histories. For a paired search,
one retained trace prices all four combinations of two decisions.

* **Retire** closes the forward cursor after the last demand in
  its row. In a reverse-only scan it closes the reverse cursor
  after its column instead.
* **Defer** asks an existing reverse cursor for a direct answer
  or an exhaustion proof before opening a forward cursor.

On the sampled positive-path products, Defer can avoid many
cursor starts. Once Retire is on, Defer cannot save even one
more peak record. The incident-edge assumption behind this fact
matters.

```mermaid
flowchart LR
  subgraph before["Before · keep every started cursor"]
    A[Open row cursor] --> B[Consult forward state]
    B --> C[Consult reverse state if needed]
    C --> D[Keep row after final demand]
  end
  subgraph after["After · paired search with both options"]
    E[Look up existing reverse decision] -->|yes| H[Answer]
    E -->|no| F[Acquire forward cursor]
    F --> G[Continue the same search]
    G --> H
    H -->|last in row| I[Release forward records]
  end
```

Closing iterator state is standard, as in
[Volcano](https://15799.courses.cs.cmu.edu/spring2025/papers/04-volcano/graefe-icde1994.pdf#page=5).
[Orionet](https://www.cs.ucr.edu/~xdong038/files/papers/2025/ppsp.pdf)
already shares graph traversals across endpoint pairs. The specific
question here concerns exact peaks under this reader's record
accounting, including the alias merge. Neither peak records nor
cursor starts imply a bound on bytes or time.

## Contract

Use the factor and search code at GR launch
`1898c607a1d8c071f74f7e608e65b0dea8234b82` in
`bench/vldb/unified/hybrid/reach/{factors,search,row}.rs`.
Consider successful preparation and arithmetic, an immutable
snapshot, and a fixed ordering, projection and schedule. Price a
complete execution before imposing its query budget. Each record
is a logical unit charged by the query. The image, masks, allocator
capacity and process memory are separate.

A nonempty positive-length product with $m$ distinct source keys
and $n$ distinct target keys pays $2(m+n)$ fixed factor records.
Each distinct key needs an order slot and a weight. Repetitions
add to the weight. The reader accumulates a scalar, so it may
visit the product column by column. For star, the preparation
also records the actual-ID diagonal and may temporarily use more
records. Charge its own peak $P_0$ and keep the final factor
charge fixed. Omit zero-due pairs and entirely skipped rows or
columns in all formulas below. A missing predicate needs only the
preparation. The measured packets all use `+`.

A cursor costs one record plus discovered keys, reached keys,
pending FIFO entries, the open row if present, that row's marks
and pending aliases, and actual meeting IDs if enabled. The seed
starts in both discovery and FIFO, so acquisition costs three.
The active row substitutes for a FIFO entry. Every advance either
returns an ID or finishes a list. At each return include any
[transient exposure](role-exposure.md#exact-dynamic-peak) as
well as the visible state.

## One direction at a time

For each addressed root $v$, let $M_v$ be the maximum when
the root alone runs its prescribed history, including the fixed
factors. The exact optimum over demand orders and interleavings
for the same one-way reader is

$$
                  \max(P_0,\max_v M_v).
$$

*Proof.* Each opposite endpoint requires the first direct arrival
at its key or, in the negative case, exhaustion. After processing
any subset of endpoints the cursor's depth is the maximum of
these thresholds, regardless of their order. Every interleaving
must therefore visit each charged state up to the same final
depth of each cursor. Other live cursors only add records. Traversing
one complete row or column at a time and releasing that cursor
immediately attains the bound. The reverse-only implementation
switches to column order while retaining the original source order within
each column. Thus each cursor sees the same sequence of
demands, attains the same positive hits or ends, and reuses
the same earlier proofs. No relative order of two different
cursor events enters the scalar. ∎

The lower bound excludes state recoding, spilling, sharing
records between cursors and changing the logical proofs. It is
unrelated to the [minimum prefix work](role-refinement.md) over
policies allowed to choose directions.

## Two directions

Keep the pair order fixed, with a fresh forward key per addressed
row. Use Paired, Meeting or Early. In the ordinary run retaining
all cursors, record for row $i$

* $P_i$, the highest global charge during that row,
* $F_i$, the surviving forward records at the row end,
* $z_i$, one if the forward cursor made no advances, zero
  otherwise.

Let $R_i=\sum_{j<i} F_j$ and $Z_i=\sum_{j\le i} z_j$. Take
the maximum of $P_0$ and the indicated row expressions.

| Policy | Charge at row $i$ |
|---|---:|
| Held | $P_i$ |
| Retire | $P_i-R_i$ |
| Defer | $P_i-3Z_i$ |
| Both | $P_i-R_i-3z_i$ |

*Proof.* By the factor order no later demand uses a completed
row's forward cursor. Releasing it does not change any later
proof. Subtract its unchanged final charge at every subsequent
cut, including temporary exposures.

At the start of a row a fresh forward cursor can neither decide
a positive-length request nor meet a reverse literal. If the
existing reverse cursor cannot decide, the ordinary reader must
advance forward at least once. Thus an idle row is exactly one
where reverse preflight can skip every forward acquisition.
Such a row changes no reverse state and its ordinary cursor costs
exactly three. On an active row Defer can skip an initial run of
reverse hits. During this run the ordinary reader changes no
state after its first acquisition, so deferral reaches the same
peak when it acquires just before the first advance. After that,
swapping two direct checks can change which side answers first,
but both answers agree and neither changes state. Literal
meetings and all advances are therefore unchanged. Subtract
three per idle row still counted by the original trace. ∎

**A one-record limit.** The first addressed row is active.
Consider any consecutive idle rows under Retire and the active
row immediately preceding them. Reverse state throughout is
fixed at the latter's ending state. Each idle row opens exactly
three records, then drops them. The preceding active row ends
with at least two forward records, the cursor and its discovered
seed. Consequently Retire can exceed Both by at most one at
the global peak. If each active seed has an outgoing edge for
the tested predicate, its first advance necessarily returns
a hit. It then retains at least one reached entry too. Every
idle row's peak is bounded by the preceding active row's peak,
and **Retire and Both have equal peaks**. The same argument
applies to a transposed product with the directions exchanged.

## Two separations

Use Raw on a positive-length query. Set $c=1$ for Meeting
and $c=0$ otherwise.

**One extra record.** The only edge with predicate $p$ is
$y\to t$. Another term $s$ has just a loop on a different
predicate. Ask first $(s,t)$, then $(y,t)$, with Paired or
Meeting. At the first pivot forward exhausts and reverse reaches
$y$. Its end charge is $14+c$, including six factor records,
two retained forward records and $6+c$ reverse records. The
next row is idle. The four peaks in table order are $17+c$,
$15+c$, $14+c$, $14+c$. This attains the limit.

**Unbounded difference without retirement.** On disjoint stars
$s\to w_i$ and $v_i\to t$ for $1\le i\le k$, ask for sources
$s,v_1,\ldots,v_k$ against $t$. The first negative search reaches

$$
                  B=2k+10+(6+2c)k
$$

after $k$ advances each. This is the maximum of the first row.
Both searches return list ends thereafter. Early omits the very
last reverse end. The row finishes at
$B-2k-2+[\text{Early}]$. All $k$ following rows are idle.
Without either option the peak is
$B+\max(0,k-2+[\text{Early}])$. Either option alone, or both,
reduces it to $B$. All choices retain exactly $k$ positive pairs.

The [native check](role_retire_fixture.py) uses both images,
all four flag combinations, and a budget exactly at the
predicted peak and one record lower. The first example uses
both stated policies. The star example also uses Early and
$k=4,32,256$. All 176 calls agreed on the boundary. Every
admitted case matched answer, event and start counts. Every
smaller budget produced a query refusal without an answer.

## Predictions on the ordered panels

Use the same [thirteen packets](role-refinement.md), two image
types and six projections. Input IDs, weights, positive distances
and first-use order stay fixed. The independently reconstructed
[SPO lists](role_exposure.rs) supply the cursor state. For the
[one-way computation](role_isolated.py) each root stops at the
maximum of its direct deadlines. For the [paired computation](role_retirement.py),
the verified [staircases](role-events.md) prescribe each
interruption. Determine the forward records remaining at a row
end by inspecting the unexamined suffix for pending owners.
This uses neither the physical heap nor any observed peak.

| Frozen receipt | Contents | Count |
|---|---|---:|
| [isolate.json](../../bench/results/role-prefix-panels/isolate.json) | Marks and Stream root peaks | 1,628 |
| [isolate-plain.json](../../bench/results/role-prefix-panels/isolate-plain.json) | Other root peaks | 3,256 |
| [row-prices.json.gz](../../bench/results/role-prefix-panels/row-prices.json.gz) | Triples `[advanced, P, F]` | 7,488 |

The one-way receipts were published on
`codex/vldb-fiber-retire-predictions` at 16:59:08 UTC on
21 December 2026, before launch of that campaign at 16:59:40.
The paired receipt followed at 17:04:48 UTC, before the paired
campaigns. Their tip was `4367f3fd`. The earlier G6 controls
were already available. The measurements below concern peak
**records**. A native query reports the maximum across its
roots, so the 4,884 individual predictions provide 312 testable
maxima. The paired row triples give 468 predictions per option.

On the [G6 controls](role-exposure.md), all 564 applicable
paired peaks agreed with Held and all 492 completed one-way
peaks strictly exceeded the isolated prediction. These counts
include two navigation strategies on the eight YAGO extensions.
The other twelve G6 attempts all refused on reverse-only 10M
queries at 4,194,304 records. Their capped measurements do
not reveal a full peak.

| Predicted 10M reverse peak with Retire | Separate roles | Joint classes |
|---|---:|---:|
| Marks or Stream | 981,998 | 1,104,991 |
| Cells | 981,008 | 1,104,000 |
| Coalesced or Group | 981,009 | 1,104,001 |
| Raw | 1,256,563 | 1,256,563 |

Every one of the 468 paired forecasts gives a strict reduction
from Held to Retire. Defer alone saves 364 starts and lowers
60 peaks. All sampled sources have an incident edge, so
Both must tie Retire. For example, separate-role 10M Marks
predicts $144{,}405 \to 93{,}800$ with Meeting and
$566{,}748 \to 471{,}489$ with Paired.

## Physical outcomes

The [GR audit](../../bench/results/role-prefix-panels/retirement.json)
covers all **1,716** attempts on one binary, SHA-256
`e247dc5751ceaf10b098019811f0cde995e31e2bb08b8b3a8d442e612542893b`.
All used positional scans. The one-way, Retire, Defer and Both
campaigns started respectively at 16:59:40, 17:19:38, 17:23:23
and 17:26:14 UTC on 21 December 2026. They ended at 17:28:47.
All 104 panel directories used the same image and demand hashes
as their G6 controls. The audit checks the mass against a reverse
BFS registry, the [logical counts](role-refinement.md#physical-cross-check)
against the independent staircase replay and each record peak
against the frozen forecasts. Every request completed and all
three checks agreed. No timing comparison is made.

The 312 one-way peaks include all twelve previously refused
configurations. All came in below the unchanged 4,194,304
limit. A single positional run per configuration supplies
the comparison to G6. Only 300 had measured complete peaks
there, plus 192 repetitions using seek navigation.

Each paired option covers 468 configurations, crossing thirteen
packets, two images, three policies and six projections. G6
originally omitted Early for the eight additional YAGO packets.
For these 96 configurations the initial GR audit therefore had
predicted Held peaks only. The
[additional G6 control](../../bench/results/role-prefix-panels/held-early.json)
ran after GR and ended at 17:29:48 UTC. All 96 returned their
expected answer, counters and previously predicted Held peak.
The [separate verifier](role_hold.py) requires the original G6
binary, image and demand pins and checks all three corresponding
GR observations. This completes the 468 distinct matched
configurations. Including 192 G6 seek repetitions gives 660
physical Held checks.

| Held control | Configurations | Retire lowers peak | Defer lowers peak | Forward starts saved by Defer | Both improves on Retire |
|---|---:|---:|---:|---:|---:|
| Original G6 controls | 372 | 372 | 40 | 252 of 5,952 | 0 |
| Later G6 Early controls | 96 | 96 | 20 | 112 of 1,536 | 0 |

In the receipt, `campaigns` lists GR peaks in policy order
Forward and Reverse for one-way and Meeting, Paired and Early
otherwise. Within each policy the order is Marks, Stream, Cells,
Coalesced, Group, Raw. Each `controls` entry lists only completed
peaks in the G6 plan order, omitting its indicated budget slots.
The aggregates do not contain the original launch files.

## Replay

Without input graphs, check the sealed forecasts, schedule and
counterexample formulas.

```sh
python3 -B -m unittest docs.vldb.test_role_retirement
python3 -B -m docs.vldb.role_retire_native
```

With access to the exact graph snapshots, set `SOURCE` to their
parent directory and `OUT` to an empty output directory as in
the [exposure replay](role-exposure.md). The isolated driver
compares every entry to its frozen file. The row driver emits
the uncompressed canonical JSON.

```sh
rustc --edition=2021 -O -D warnings docs/vldb/role_exposure.rs -o "$OUT/exposure"
python3 -B -m docs.vldb.role_isolated "$SOURCE" "$OUT/exposure"
gzip -dc bench/results/role-prefix-panels/row-prices.json.gz >"$OUT/rows.json"
python3 -B -m docs.vldb.role_retirement "$SOURCE" "$OUT/exposure" | cmp - "$OUT/rows.json"
```

The [physical checker](role_retire_native.py) expects the
original GR launch tree with `one`, `retire`, `defer` and `both`
and the separate G6 control tree. Set `HOLD` to the later G6
control directory with sixteen Early panels. Only the small
synthetic checks can run from the GR binary alone.

```sh
python3 -B -m docs.vldb.role_retire_fixture "$GR/launch"
python3 -B -m docs.vldb.role_retire_native "$GR" "$G6" \
  | cmp - bench/results/role-prefix-panels/retirement.json
python3 -B -m docs.vldb.role_hold "$HOLD" \
  | cmp - bench/results/role-prefix-panels/held-early.json
```

### Offline physical replay

Run `python3 -B -m docs.vldb.role_recovery` at repository root.
This reads the [original controls](../../bench/results/role-prefix-panels/captures.json.gz)
and the [recovery archive](../../bench/results/role-prefix-panels/recovery.json.gz).
Every slot retains its request, stdout, stderr, verdict and resource
observation. Each panel retains the original design and binary, packet and
image digests. The verifier checks the schedule and resource limits, then
reconstructs the independent logical forecasts and matches the binary's
flags, answers, counters and exact peaks. The command also checks the later
Early controls separately. A test in CI executes fresh examples at the
forecast cap and one record below it.

The evidence measures records retained during search. Allocator overhead,
process RSS, preprocessing and input mappings are distinct quantities.
Execution times on this shared development machine cannot establish
relative latency. The construction switches used to test byte identity in
`trial/group_panel.py` do not change the serialized relation or reader.
