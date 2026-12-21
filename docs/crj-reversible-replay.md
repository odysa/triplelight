# Reversible row replay for staged reachability

The [ordinal experiment](crj-ordinal-replay.md) avoided a second lookup of
every pair but increased memory on every query. This experiment reuses one
cell in each owned row while the distinct-demand table holds its original
value. No separate row index is needed. The scheduler, choice of proof and
fallback policy stay fixed. All modes here require explicit selection.

On ten WDBench queries each of 20 policies returned the same independently
checked 732,075 rows. Both new layouts saved the entire row bitmap on
all ten queries under five schedules. The largest observed reduction
against `solo4` was 1,900,968 bytes on `c2rpqs/143`, about 0.25% of
tracked peak. At a 729 MiB limit that small difference separated two
completed replays from a capacity refusal followed by a timeout.

## Operator design

```mermaid
flowchart TD
    subgraph Before
        A[Immutable input rows] --> B[Distinct demands]
        A --> C[Per-row ordinal tape]
        B --> D[Staged proofs]
        D --> E[Per-demand verdict bits]
        C --> F[Stable replay]
        E --> F
    end
    subgraph After
        G[Owned rows with two bound endpoints] --> H[Store each pair once]
        H --> I[Lend the source cell to its ordinal]
        I --> J[Unchanged staged proofs]
        J --> K{All verdicts available}
        K -->|direct| L[Validate all entries]
        K -->|mask| M[Build verdict bits]
        L --> N[Stable compaction and restore survivors]
        M --> N
        I -->|refusal| O[Restore pending cells]
        K -->|refusal| O
        M -->|refusal| O
        O --> P[Original fallback]
    end
```

[Loan](../crates/triplelight-exec/src/path/crj/rows/slot.rs) exclusively borrows
the rows and the insertion-ordered table. A successful registration returns
a stable 32-bit ordinal for an immutable endpoint pair. Only then does the
loan replace the source cell and extend the pending range. All 64-bit term
patterns are valid. No bit pattern doubles as a marker. No other operator
can inspect a row during the loan.

**Invariant.** Before commit the pending range is exactly `0..k`. Replacing
each pending cell by the source of its indexed pair reconstructs the
original input without any lookup by key, allocation or new reservation.
An incomplete rehash can invalidate the hash slots but preserves every
previously registered pair in order. Dropping the guard restores all
pending cells on any refusal. All operations that can return a capacity
failure happen before the first compaction move.

At commit the direct variant validates all D verdicts and then reads the
table at each row's ordinal. The bit variant spends `8 ceil(D/64)` bytes
for a compact verdict map. It still needs an original endpoint lookup
for every kept row. `replay_bytes` counts the separate per-row tape, so
it is zero for both. The mask, when present, enters the memory ledger
through the ordinary allocation tracker.

During compaction, after reading i rows, the first k are restored survivors
in original order, followed by i−k rejected rows in ordinal form and the
unread suffix. For a positive row, swap it with the first rejected row
or itself, restore its source and increment k. A negative row needs no
write. This preserves the invariant and neither duplicates nor removes a
surviving witness. After the last row, truncate the remaining negatives.
The guard covers `k..N` until truncation. Cancellation during compaction
aborts the query and leaves no ordinal in a live row. It cannot resume
from the original order after an irreversible move.

The new route needs the existing materialized input, two distinct bound
endpoint columns, and the table for the full batch. It provides no
reduction in the input reservation or in the cost of building the table.
Extra writes during grouping and the cost of rollback can hurt performance.
No runtime gain is inferred from these diagnostics.

## What an immutable replay index must remember

Fix N row positions, a directory of D pairs ordered by first occurrence,
and any public first positions of selected ordinals. Consider an encoder
that stores its state before learning any verdicts. The later decoder
must identify exactly which row positions to keep from that state, the
directory, the public information and the D verdicts. It cannot inspect
the original endpoints or other per-row information. State size includes
any side channel about the row sequence, including the encoded length.
This is a worst-case, exact, fixed-capacity statement in that model.

Every distinct stream of first-occurrence ordinals requires a distinct
state. Two streams differing at a position are separated by accepting its
ordinal in one stream and rejecting its ordinal in the other. Such verdicts
are realizable for a reachability join over disjoint source and target
domains by inserting only the selected direct edges. The argument gives a
family of inputs. It does not assert that arbitrary verdict vectors exist
on the fixed WDBench graph or when demand endpoints constrain each other.

Without additional positions the number of states is the Stirling number
of the second kind S(N,D). Each partition of the row positions gives one
stream when its blocks are labeled in first-occurrence order. If the ordered
multiplicities `m_i` are known instead, and `R_i` rows remain before
label i, the count is exactly

$$
\prod_{i=0}^{D-1} {R_i-1 \choose m_i-1}.
$$

The first unassigned position must start i. Choose its remaining positions
freely among the remaining unassigned rows, remove this block and repeat.

For first positions such as the byte-plane starts measured by the earlier
observer, include `(0,0)` and the end marker `(D,N)`. Between successive
anchors `(a,s)` and `(b,t)`, let `u=a+1`, `k=b−a−1` and `L=t−s−1`.
There are u existing labels and exactly k new labels must appear in L
positions. A repeat can choose any introduced label. An introduction has
one possible label. Thus

$$
F_u(L,k)=(u+k)F_u(L-1,k)+F_u(L-1,k-1)
$$

with `F_u(0,0)=1` and impossible indices zero. Adjacent intervals share
only the already introduced label count. Multiplying their counts gives
the exact state count. A rank among these streams achieves the bound
in principle. Large N makes exact enumeration expensive.

For a scalable bracket, force the k introductions into the earliest
positions for a lower bound. To upper bound, choose any k positions and
allow all b labels at every repeat. With `r=L−k`,

$$
b^r \le F_u(L,k) \le {L \choose k} b^r .
$$

The binomial probability of k successes at probability k/L is at most
one, giving `C(L,k) ≤ L^L / (k^k r^r)` for k,r positive. The
[checker](../bench/vldb/crj/postings/slot_bound.py) rounds log bounds
outward with integer bit lengths of powers of at most 1,024 factors.
It exhausts all 5,295 first-occurrence streams for N from one through
eight, checking every subset of first-position anchors and every ordered
multiplicity vector against direct counts.

For the `/143` shape with measured plane starts, the required fixed
capacity is between 34,304,798 and 34,643,207 bytes. The suffix tape
takes 44,969,610 bytes. The interval describes a class of streams sharing
these starts, **without giving the decoder multiplicities**. Individual streams can require less. The ordinary bitmap algorithm rereads endpoints
after the verdicts are known. Reversible replay uses writable input cells
as state. Both exploit resources excluded by the bound. The counting
identities use standard partition and coding arguments. We claim no new
general lower bound for reachability algorithms.

## Independent checks on the billion-triple store

The frozen input is the same derived-55-v1 graph with 1,253,567,798
triples as in the [prior experiment](crj-ordinal-replay.md). All local
measurements here are embedded Rust diagnostic runs with two Rayon
threads, a 1,024 MiB cache, one fresh worker per arm, and a 60 second
query limit with two seconds of grace. A complete body must fit one
million rows and 512 MiB. The main grid uses a 1,024 MiB query budget.
Cache state and elapsed time remain uncontrolled.

The main grid crosses direct and masked replay with `solo1`, `solo4`,
`sink4`, `bid4-4` and `cycle-priced4`, keeping the original five controls.
The other five arms are `meeting`, `plain1`, `plain4`, `suffix1` and
`suffix4`. This compares replay within each fixed schedule. The scheduler
counters are checked against the independently replayed solo and cycle
ledgers. A typed, sorted bag hash checks the independent HDT result.
Separately, the hash of the entire result body tests stability against
the same worker's `meeting` response, including row order. SPARQL itself
does not require that order in these queries.

| Schedule | Events over ten | Edges over ten | Original peak bytes | Either new peak |
|---|---:|---:|---:|---:|
| solo1 | 561,918 | 339,317 | 765,407,264 | 763,506,296 |
| solo4 | 541,288 | 323,292 | 765,538,400 | 763,637,432 |
| sink4 | 541,232 | 323,232 | 765,538,720 | 763,637,752 |
| bid4-4 | 490,869 | 279,964 | 772,878,944 | 770,977,976 |
| cycle-priced4 | 490,922 | 279,990 | 772,879,104 | 770,978,136 |

Counts stay equal across each row of this table. Summing per-query peak
differences saves 3,403,440 bytes per schedule. Each process ran separately.
The observed reduction is exactly `8 ceil(N/64)` bytes per query
because an earlier allocation peak dominated verdict construction here.
A different graph can move the peak. All peak values are query accounting
high-water marks, excluding process RSS and the separate page cache.

## Capacity crossover

For `c2rpqs/143` we fixed a three-budget grid and added the two integer
MiB budgets bracketing each 1 GiB peak, removing duplicate runs. Every
attempt used a fresh process. A prediction was that the first fitting
budget would be the ceiling of the measured peak in MiB. The 20
[complete attempt records](../bench/results/crj-posting-oracle/slots/pressure.jsonl)
include every refused dispatch and its eventual fallback outcome.

| Replay | 728 MiB | 729 MiB | 731 MiB | Last refusal | First fit |
|---|---|---|---|---:|---:|
| `solo4` | timeout | timeout | ok | 730 | 731 |
| `slot4` | timeout | ok | ok | 728 | 729 |
| `slotbits4` | timeout | ok | ok | 728 | 729 |
| `suffix4` | timeout | timeout | timeout | 771 | 772 |
| `plain4` | timeout | timeout | timeout | 786 | 787 |

All seven completions took 527,154 logical events including 315,267 edges
and returned the same 709,993-row typed bag and byte-order digest. There
were thirteen capacity refusals. Six refused during grouping before any
event. Seven stopped after 436,074 events including 261,220 edges. All
thirteen attempts timed out on fallback and returned no verified answer.
Neither the partial event count nor zero events indicates a faster query.
The boundary experiment is a memory sensitivity analysis selected using
the observed peak. It estimates neither typical incidence nor throughput.

## Broader attempt and independent checks

An initial invocation inherited the 28-query static cohort. It was
stopped when the selection error was discovered. The 16 returned
[records](../bench/results/crj-posting-oracle/slots/stopped.json)
are preserved outside the ten-query matrix. Twelve more have no returned
record. Seven of the sixteen ended in a memory-limit error. Five of the
nine successes overlap the matrix. The others do not exercise the staged
ordinal path. Only the ten explicitly selected cases entered the rerun,
which started over with a fresh worker.

We use the prior independent HDT bags for the five overlapping successes
and the full derived Jena result for `c2rpqs/429`. The three additional
cases use the same pinned HDT, FOQ index and mapped graph. Their expanded
answer limits apply solely to these correctness checks. The original
full-corpus outcomes remain unchanged.

* For `paths/645`, positive self-reachability equals support of closed
  walks of length at least three. Repeat any shorter closed walk to
  establish one direction. Any such long walk gives the reverse. The
  independent two-prefix HDT interpreter counts witnesses, then we
  deduplicate their projected roots. The resulting 204 rows match.
* For `paths/652`, the first HDT check exceeded its two-million-neighbor
  frontier guard. We retained that failure and used Jena over the mapped
  HDT to stream the complete two-link bag. All 644,252 typed rows match.
* For `c2rpqs/222`, the initial IRI-only interpreter refused an output
  value. We retained that failure too. The retry computes the root
  multiplicities of each of four alternative arms, keeping every
  sequence witness. ARQ joins disjoint batches of distinct root IRIs
  against the two common direct links, preserving the typed output.
  Multiplying by the root frequency and concatenating the arm bags
  distributes the join over multiset union. The arms contained 127, 170,
  1,603 and 6,007 root occurrences across 5,764 distinct IRIs. The final
  10,782-row typed bag matches.

## Replay and private recapture

The public replay needs neither the graph nor the queries.

```sh
p=bench.vldb.crj.postings
r=bench/results/crj-posting-oracle/slots
python3 -B -m "$p.slot_dispatch" report | cmp - "$r/report.json"
python3 -B -m "$p.slot_bound" | cmp - "$r/state.json"
python3 -B -m "$p.slot_pressure" report | cmp - "$r/boundaries.json"
python3 -B -m "$p.slot_stopped" report | cmp - "$r/stopped-counts.json"
python3 -B -m unittest "$p.test_slot_dispatch" "$p.test_slot_bound"
python3 -B -m unittest discover -s bench/vldb/crj/reference -p test_ordinal_check.py
cargo test --locked -p triplelight-exec --lib path::crj
```

For a private run, build the `wdbench-ids` executable from revision
`ffe1a1bb36a0ca2181c0b148aa0ce309ccdb3839` using `cargo build --locked
--release --manifest-path bench/vldb/wdbench/Cargo.toml --bin wdbench-ids`.
Use that path for `binary` and the [pinned
artifacts](../bench/vldb/wdbench/README.md) for the input variables.
Use an empty private `work` directory. The final two worker commands
recapture only the 16 returned rows of the interrupted run.

```sh
umask 077
python3 -B -m "$p.slot_dispatch" capture "$source" "$store" "$binary" "$work/main"
python3 -B -m "$p.slot_dispatch" project "$binary" "$work/main/probe" > "$work/runs.jsonl"
python3 -B -m "$p.slot_pressure" --panel "$work/runs.jsonl" capture "$source" "$store" "$binary" "$work/pressure"
python3 -B -m "$p.slot_pressure" --panel "$work/runs.jsonl" project "$binary" "$work/pressure" > "$work/pressure.jsonl"
python3 -B -m "$p.slot_stopped" capture "$source" "$store" "$binary" "$work/first"
python3 -B -m "$p.slot_stopped" project "$binary" "$work/first/probe-solo4.jsonl" --panel "$work/runs.jsonl" > "$work/first.json"
```

For the three independent supplemental checks use JDK 21 with the same
HDT tool and index as the reference runs. Private error streams can
include paths or terms. Keep them private. The public artifacts include
failure classifications and digests only. Run the first command again
with each of the other two case IDs and unique output paths to replay
the two preliminary reference refusals.

```sh
v=bench/vldb/crj/reference
python3 -B "$v/ordinal_check.py" "$hdt" "$work/extra-645.json" --cases paths/645 \
    --tool "$tool" --index "$index" --source "$source" --heap-mb 3072 --timeout 120
for key in paths/652 c2rpqs/222
do
    python3 -B "$v/ordinal_arq.py" "$hdt" "$work/extra-${key#*/}.json" --case "$key" \
        --tool "$tool" --index "$index" --source "$source"
done
```
