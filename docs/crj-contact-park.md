# One unresolved cell in a weighted reachability column

[Mixed coverage](crj-contact-mixed.md) can settle a column with
several different positive proofs. A single missing source still
forces the scheduler to keep the column active. On a sparse family
below, the first row resolves every cell except the last row and
the scheduler still makes quadratically many explicit calls.

`TL_CRJ=meeting TL_CRJ_FACTOR=contact-park` tests suspending that
last obligation. `TL_CRJ_FACTOR=contact-mixed` is the within-binary
control. Both are opt-in. They use private resumable search, fixed
ordered inputs and the same deterministic paired payments. The
scope is weighted global COUNT over one positive-length link.
Nullable paths retain the existing fallback.

## From a complete certificate to a deadline

```mermaid
flowchart LR
  subgraph Before
    A[Grouped positive test] --> B{Any miss}
    B -->|Yes| C[Keep active]
    B -->|No| D[Prepay and release]
  end
  subgraph Park
    E[Ordered active rows] --> F[Retest provisional miss]
    F --> G{Unresolved rows}
    G -->|Zero| H[Prepay and release]
    G -->|Two or more| I[Retain scan and one miss]
    G -->|One plus a proved partner| J[Unlink column and retain reverse tape]
    J --> K[Prepay proved partners]
    J --> L[Deadline queue]
    L --> M[Withdraw due cell and merge by original order]
    M --> N[Resume or use exact exhausted row]
    N --> O[Release reverse tape]
  end
```

Let $i$ be a completed pivot in column $j$ with target $t$.
Among the later rows with a live first edge, a source $s$ with
first arrival $f_s$ has a positive certificate if

$$
s\in R_t \quad\text{or}\quad f_s=t \quad\text{or}\quad f_s\in R_t.
$$

$R_t$ contains positive reverse discoveries, excluding a free
zero-length self hit. The first test is a reverse proof. The
others concatenate the frozen first forward event with zero or
more reverse edges. These tests stay true as a search advances.
An unopened row or an empty first tape already has a separate
opening rule.

The cursor traverses the previous descending first-label groups.
Save the first failed row $h$ and stop at the next failure. At
each subsequent explicit visit, retest $h$ if still due and
continue at the saved cursor. A new proof releases $h$. Moving
past its original row expires it. If neither happens, the next
failure still blocks suspension. All crossed positions outside $h$
are either proved or expired. The cursor therefore distinguishes
zero, one, and at least two missing proofs without reconstructing
the suffix. With one unresolved position and at least one other
active future row, remove this column from the ordinary roster and
retain its reverse state. It can create exactly one job
$(h,g,j)$, with $g$ the original first-appearance ordinal of the
column's reverse group. With only the unresolved position left,
there is no saved work and the column stays active.

### Exact ordering and duplicate prevention

Consider the sorted lexicographic order of group ordinal and
column ordinal within each row. The hole could not have been
bulk-covered when selected. If its group label were $s$ or $f_s$,
the first reverse event would have proved the hole. If $t=f_s$,
the direct test would have proved it. Those first labels are
immutable. Thus the due cell belongs at a definite, explicit
position even if all other columns in that group retire.

At row entry, extract the due jobs in that order. Before each
ordinary visit, process all earlier due jobs, and drain the tail
after the last surviving position. A due reverse tape may have
no more work to do if the forward row made progress. The normal
verdict routine makes this decision. Exhaustion on the row side
supplies the entire row from its forward discoveries. Cancel
unvisited jobs due **on this row** and release their tapes.
Future rows keep their own jobs.

Induct over the original row and bucket order. Each omitted cell
was proved at a previous pivot on this column, so would have taken
no event. Every due cell that is reached keeps the original
relative order, both private search prefixes and all prior
commitments. Hence it makes the same decision and the same
paired advances. The only other way to skip a due cell is the
same earlier row exhaustion that stops the baseline. This proves
identity of the paid chronology, including the origin of each
event, on fully funded runs. The ordering argument allows any
number of columns to owe the same row, independently of whether
other groups already paid that row. It does not guarantee
admission at the same memory cap.

For column weight $v_j$, add $v_j$ once to the running mass that
is merged into each later active row. The unique unpaid cell is
temporarily included. Before any visit on the due row subtract
$v_j$ and one prepaid pair. Only its resumed answer can now
supply that cell. If the row exhausts, replace the entire subtotal
including all earlier credits by its exact forward answer. A
reverse tape that exhausts on its due job owes no new credits.
Every other future answer for the column was already paid.
Unlinking removes the column from both the group mass and the
singleton path. Every provisional addition counts at most one
copy of a target weight per row. All sums remain checked.

### Resource charges

For $m$ rows, $n$ columns, $V$ completed visits and $E$ paid
events, each cursor checks at most one old provisional miss,
one new provisional miss and one blocking miss per visit. An
expired group interior uses a preceding individual hit or
provisional miss from the same group. A successful whole-label
jump consumes a distinct reverse arrival for that column or
the unique column identity. The total number of such checks is
$O(m+n+E+V)$, apart from the cost of each membership lookup.
This is a bound on proof work. Finding the original verdict
and advancing a graph cursor have their own costs.

One provisional ordinal costs four bytes per column. The pending
queue and sorted ready list share a fixed buffer of one 12-byte
record per column. The queue is a min-heap. At row entry each
extracted job goes into the free tail, which is then read
backwards. Newly inserted jobs and all previously extracted
jobs together never exceed the original column count. With
$P\le n$ suspensions, the queue adds $O(P\log(2+P))$ work,
$16n$ bytes of charged array payload and constant control
state. The charge excludes allocator overhead and process RSS.
The independent replay separately counts logically live reverse
arrivals. A suspended tape remains live.

If reservation of the queue itself fails, the worker keeps
Mixed. A unit test checks both sides of the exact $16n$ boundary.
In ordinary execution the previous group table is released before
the queue is built, so later mandatory cursor growth can fail
even when admission succeeded. Any such refusal discards the
attempt. The [pressure ledger](../bench/results/crj-contact/park/report.md#all-synthetic-pressure-attempts)
includes partial work.

## Deterministic families and exact prices

The [generator](../bench/vldb/crj/contact_park_model.py) fixes all
numeric labels and posting order. Roots are disjoint between
shores. Some roots also serve as intermediate labels. Source
weights cycle through 1, 2, 3 and target weights through 1 to 5.
All costs below count private BFS events, including posting ends.
OPT is the minimum sum of prefixes under positive direct hits,
meeting and exhaustive negative proofs. These prices do not
value memory, preprocessing, wall time or a shared physical tape.

### One missing or deep source

For $n\ge4$, source $s_0$ has $2n+1$ sorted outgoing edges.
The third neighbor is $D$ and every other neighbor is a sink.
The $n-2$ ordinary sources lead to $X$. The last source leads to
$Y$, which is isolated in `missing` and goes to $X$ in `deep`.
Every target is a sink with ordered predecessors $P,X,D$. The
labels $P,X,D$ are distinct and $P$ has no predecessor.

The opening pays $2n$. Visiting all columns on the first row
uses two more rounds per column. Forward reaches $D$ on the
first visit and stays within its first posting. Every reverse
cursor reaches $X$ then $D$, proving all ordinary rows but
leaving one obligation. After two additional rounds in the last
row it either exhausts or reaches $X$. Total $6n+4$ events.
For `missing` the two plans make $n(n-1)+1$ and $n+1$
calls. For `deep` they make $n^2$ and $2n$ calls.

**Exact OPT is $4n+4$.** Buy three events on each reverse tape,
three on $s_0$, one on each ordinary row and three on the last
row. If $q>0$ reverse tapes stop before three, $s_0$ must reach
each affected target directly. Its posting, the first three list
ends and those $q$ distinct target arrivals cost at least
$2n+4+q\ge3+3q$. Otherwise a deficient $s_0$ requires a later
direct discovery of $s_0$ on every reverse tape. Each omitted
ordinary first event requires a distinct direct reverse arrival
past the first three. A deficient last row requires every
reverse tape to exhaust for `missing` or to reach $Y$ or the
last source for `deep`. Charge list ends in the first case and
those distinct arrivals in the second. They are disjoint from
the other charges.

In `alias` and `alias-deep` the first predecessor cycles through
three ordinary sources. $X$ itself is also an ordinary source
with a self-loop, distinct from those three. Take $n\ge6$.
The same missing source is owed by all three groups. Mixed saves
$n$ calls through its immutable direct groups. Park keeps the
same two call counts and both plans keep $6n+4$ events.
OPT drops by one to $4n+3$. Reverse depth two pays $X$ directly.
Every other omitted ordinary opening still needs a direct
arrival on a column outside its own group.

### The same source is already paid twice elsewhere

For `cross` and `cross-deep` take $n=4a\ge8$ and replace $P$
by four alternating first predecessors. Use a dummy, one
ordinary source, the last source and $Y$, in that order. Keep
the earlier first edge on each source. The last source now
reaches the third group directly and the fourth through $Y$.
The first two groups retain it as their sole unresolved key.
Thus exactly $2a$ columns are suspended. The other $2a$ close
immediately. An implementation merging all credits for a source
without separating the obligated columns would count it twice.

On `cross` the last forward tape has $2a+1$ reachable edges
and $2a+2$ list ends. It exhausts after $n+2$ additional rounds.
The first reverse still has work, having visited the ordinary
predecessors of $X$ but not completed all their postings. On
`cross-deep` the forward tape reaches $X$ after $a+2$ additional
rounds, before the reverse can reach $Y$. The event counts are
$8n+4$ and $6n+2a+4$. Park makes $n+1$ and $n+2a$ calls.
Mixed makes $2a(n-2)-a$ more in either case. The subtracted $a$
cells are the ordinary source's own direct group.

The previous price argument applies to $s_0$, reverse depths
and ordinary openings. The last forward contribution is now
$n+3$ for `cross` and $a+3$ for `cross-deep`. Any shortfall in
the former requires full exhaustion of all $2a$ missing reverse
columns. Their first four list ends alone suffice. In the latter
each of those columns needs $Y$ or the last source and an end
before either. The excess charges are again disjoint. Thus the
prices are $5n+4$ and $4n+a+4$.

### Interleaving live and suspended work

In `braid` let $n$ be a positive multiple of 12. The first source
has $4n+1$ successors, with $D$ fifth. The $n-3$ ordinary
sources reach $X$. The final two go through $Y$ and $Z$
respectively to $X$. For each of three first predecessors,
alternate four column types with reverse prefixes

$$
(P,X,Y,Q,D),\quad(P,X,Q,R,D),\quad
(P,X,Y,Q,D),\quad(P,X,Y,Z,D).
$$

$P,Q,R$ are dummy predecessors here. Half the columns owe only
the last row. A quarter owe both final rows and a quarter are
already resolved. The two extra rounds on the first unproved
cell of each final row meet through $X$. This yields $10n+8$
events, $n+(n-1)3n/4$ Mixed calls and $n+(n-1)n/4+n/2$ Park
calls. The unserved quarter still forces quadratic work.

OPT is $6n+8$. Buy every reverse prefix through $D$, five
events on the first source, each ordinary opening, and three
events on each final source. If $q$ reverse prefixes stop early,
the direct alternative costs at least $4n+6+q\ge5+5q$ on the
first source. Otherwise each missing first-source unit can be
paid by direct reverse discoveries. Any missing ordinary opening
requires a distinct later direct discovery. Either deficient
final source forces each of the $n/4\ge3$ second-type columns
to reach its private first label or the source itself. None of
these excess charges overlap.

## Verification and losses

The [independent replay](../bench/vldb/crj/contact_park_model.py)
keeps the full fixed pair order. It scans every remaining row
at each eligible pivot to decide whether to remove, suspend or
retain a column, checking that the cursor derives the same
decision. It keeps future payments as explicit sets and checks
that a replaced row contains all prepaid targets. Native
measurements use no such expanded structures. The tests also
include two four-row cases where a provisional miss gains a
new witness or expires, and compare the formulae with
[the exact cut oracle](crj-rectangle-proof.md) on small instances.

All 304 complete runs and 56 refusal prefixes matched the
ordered event and combined verdict digests. The verifier takes
the recorded stop position for a refusal and replays through
that event. It does not predict allocator failures. The initial
seven-family run had 336 controls, all identical after dropping
clocks to the corresponding final records with the two small
cases added. No interrupted run contributes an answer.

| Row sweep | Width | OPT | Events | Mixed visits | Park visits | Due | Canceled |
|---|---:|---:|---:|---:|---:|---:|---:|
| Missing | 127 | 512 | 766 | 16,003 | 128 | 127 | 126 |
| Deep | 127 | 512 | 766 | 16,129 | 254 | 127 | 0 |
| Alias | 127 | 511 | 766 | 15,876 | 128 | 127 | 126 |
| Alias deep | 127 | 511 | 766 | 16,002 | 254 | 127 | 0 |
| Cross | 120 | 604 | 964 | 7,171 | 121 | 60 | 59 |
| Cross deep | 120 | 514 | 784 | 7,230 | 180 | 60 | 0 |
| Braid | 120 | 728 | 1,208 | 10,830 | 3,750 | 60 | 0 |

All seven transposed cases saved **zero** calls at the tabulated
sizes. Two transposed alias cases still scheduled two jobs each
and the transposed deep cross scheduled one. All 14 ordinary hash
directory peaks increased by the full $16n$ bytes. For example,
on Missing the charge rose from 55,352 to 57,384 bytes. The
pressure comparison uses both measured peaks and one byte below
each one. Of 84 trials per plan, Mixed refused 14 and Park
refused 42. The directory allowing smaller growth completed
all 28 pressure trials in each plan. This sensitivity motivates
using shorter representations when the ordinal range allows.

### Weighted SPARQL

The two plans reproduce all 28
[previous weighted controls](crj-contact-mixed.md) each, including
graphs, factors, raw event traces and scalar counts. Each plan
uses 316 events against 204 optimal. No job was suspended in
these tiny cases. An initial audit incorrectly expected a
digest field on a worker emitting a full trace already checked
by its file hash. The corrected audit checks the complete trace
hash and the fields present in the dispatch.

For a direct exercise of the new mechanism, the native query
test constructs both eight-by-eight Cross graphs with independent
private branches of degree 1–3 and 1–5 on the two sides. The
source masses sum to 15, the last source weighs two and the
target masses sum to 21. In the negative case the last row
reaches mass 12, yielding $13\cdot21+2\cdot12=297$. In the
positive case the count is 315. Each plan runs both graphs
through ordinary and raw-ID query outputs. The verifier checks
the resulting factors and every event, decision, order and
multiplicity under an order-preserving relabeling of the test
dictionary. On the negative input four columns suspend, one
resumes and three are canceled. Visits fall from 31 to 9 while
68 events remain. On the positive input all four resume, visits
fall from 34 to 12 and both pay 56 events.

### Compact graph

All panels share the [prior queries and references](crj-contact-memory.md)
on a local copy of a 299,694-triple YAGO 4.5 slice. The
[archive report](../bench/results/crj-contact/park/report.md) preserves
every arm, orientation, surface, attempt, timeout and budget miss.
These are development measurements on a shared host. No conclusions
about speed, cold caches or billion-triple costs follow from them.
All visit comparisons below use the first embedded attempt per query.
They count dispatch occurrences and include repeated endpoints.

The class panel completed 1,456 of 1,472 requests. All 16 memory
refusals came from the nullable `zone-01-star` control on the ordinary
fallback. Of 92 labels, 81 supplied matched active traces per orientation.
Each arm paid 453,686 events in each sweep.

| Sweep | Mixed visits | Park visits | Improved labels | Higher peak | Provisional | Scheduled |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Row | 31,074 | 30,223 | 22 | 57 | 701 | 34 |
| Column | 31,093 | 30,177 | 23 | 58 | 706 | 39 |

The largest relative peak increases have Mixed/Park ratios 0.974 and
0.958 respectively. In `class-01-grand` both sweeps move from 7,029
to 6,757 visits. In `triangles-closure` the column sweep falls from
134 to 69. Only 32 row labels and 33 column labels scheduled jobs.

The eight degree probes paid 19,466,634 events per sweep in each
arm. Mixed to Park visits went from 608,330 to 608,325 by row and
604,624 to 604,623 by column. Of 35,280 and 64,784 provisional misses
only two and one jobs survived. Five of eight peaks rose per sweep.
At 128 MiB all 128 requests completed. The nearest-rank p99 over 16
calls is the maximum. Row and column HTTP maxima increased from 2,299
to 2,714 ms and 2,017 to 2,407 ms. Embedded maxima changed from
2,359 to 2,174 ms and 2,117 to 2,429 ms. Worker RSS also rose.
The Mixed HTTP row worker incurred 257 major faults.

The original 64 MiB panel completed 123 of 128. Park HTTP reached
the five-second timeout once on `subClassOf-in-in` by row and twice
each on `subClassOf-out-out` and `subClassOf-out-in` by column.
The host one-minute load average reached 40 in that interval. A
separate repeat at 64 MiB reverses the order of the two plans.
The repeat completed all 128 requests. Row HTTP p99 increased from
1,692 to 1,734 ms and column HTTP p99 decreased from 1,761 to
1,712 ms. Each successful 64 MiB request in both runs reproduced
all non-clock dispatch fields of its corresponding 128 MiB request.
A separate low-priority process was still active on the
shared development host. Its one-minute load averaged 6.65 at start
and 6.21 at finish. Both attempts remain separate. The repeat gives
no basis for attributing the original expiries to host load or
removing them from the denominator.

Across both graph panels the modest visitation savings and added
memory cost do not justify enabling the plan by default.

## Reproduction

The archive-only checks use a local Python 3.11+ installation.
They read the prior public evidence in the same checkout.

```sh
c=bench/vldb/crj
p=bench/results/crj-contact/park
python3 -B -m unittest discover -s "$c" -p 'test_contact_park.py'
python3 -B "$c/contact_park_report.py" "$p" | cmp - "$p/report.md"
```

The measured source is
[f894bd7a21d6c33810a32afcbbc031cb77f84fec](https://github.com/odysa/triplelight/tree/f894bd7a21d6c33810a32afcbbc031cb77f84fec)
on `codex/vldb-contact-park-measured`. Use a fresh directory `WORK`
and separate checkouts for that source (`SRC`), the present study
(`TOOLS` points at its `bench/vldb/crj` directory) and
[the earlier independent oracle](https://github.com/odysa/triplelight/tree/b2f3e2401ad5318c78a604e0b42acd0964bf21df)
(`ORACLE`). Use absolute paths, one worker at a time.

```sh
export CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0
export CARGO_PROFILE_DEV_DEBUG=0 CARGO_PROFILE_TEST_DEBUG=0
(
    cd "$SRC"
    for layout in control ordered limited; do
        if [ "$layout" = control ]; then
            unset TL_CRJ_FRONTIER
            export TL_CRJ_FRAME=control
        else
            export TL_CRJ_FRONTIER="$layout" TL_CRJ_FRAME=carry
        fi
        TL_CRJ_FRAME_ORDER=1 cargo +1.100.0 test --locked -p triplelight-exec --lib -- \
            path::crj::rectangle::tests::contact::park:: --test-threads 1 --nocapture \
            > "$WORK/$layout.log" 2>&1
    done
    unset TL_CRJ_FRAME TL_CRJ_FRONTIER
    cargo +1.100.0 test --locked --features server,async --test query paths::weighted::
)
python3 -B "$TOOLS/contact_park_units.py" "$WORK/units.json.gz" --capture \
    "$WORK/control.log" "$WORK/ordered.log" "$WORK/limited.log"
```

Set `QUERY` to the final Cargo test executable, `PROFILE` to its
debug profile directory and `LIBRARY` to its matching triplelight
rlib. The capture exports synthetic data only.

```sh
export SRC WORK QUERY PROFILE LIBRARY
(
    cd "$ORACLE"
    python3 -B - <<'PY'
import os
from pathlib import Path
from bench.vldb.crj.rectangle_proof.capture_weighted import capture
src, work, query, profile, library = (
    Path(os.environ[k]) for k in ("SRC","WORK","QUERY","PROFILE","LIBRARY")
)
for mode in ("mixed","park"):
    capture(src, work/mode, query, profile, library, "contact-"+mode)
PY
)
python3 -B "$TOOLS/contact_park_weighted.py" "$WORK/weighted.json.gz" --capture \
    "$QUERY" "$WORK/mixed" "$WORK/park"
```

For the real-graph panel follow the
[prior acquisition and worker instructions](crj-contact-memory.md#reproduction),
using the new `SRC`, the identical frozen inputs and a separate copy
of the compact store. Keep downloaded data and unnormalized
measurements private. The source is
[YAGO 4.5](https://yago-knowledge.org/downloads/yago-4-5) by the YAGO
team at Télécom Paris, licensed under
[CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/).
See [Suchanek et al., SIGIR 2024](https://doi.org/10.1145/3626772.3657876).

```sh
mkdir "$WORK/real"
for stage in classes 64 128; do
    python3 -B "$TOOLS/contact_park.py" "$WORK/real" \
        --stage "$stage" --release "$WORK/release" --inputs "$WORK/inputs"
done
python3 -B "$TOOLS/contact_park_repeat.py" "$WORK/real" "$WORK/release" "$WORK/inputs"
python3 -B "$TOOLS/contact_park.py" "$WORK/real"
```
