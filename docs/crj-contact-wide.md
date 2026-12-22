# Extending row deadlines with checked bag bounds

A 16-bit linked queue needs no additional heap space up to
65,535 open rows and 65,535 columns. Two degree labels across both sweeps in
the earlier YAGO panel exceed at least one limit. We can widen
both ordinals to 21 bits by exploiting a bound already checked
for SPARQL bag semantics.

Write $m$ for the larger number of distinct endpoints, $n$ for
the smaller, and $r\le m$ for the number of open rows with a
nonempty first posting. Reachability orients the larger distinct
shore as rows internally. The forced sweep only breaks ties or
changes the physical direction. The producer supplies positive
masses on each shore. Call their sums $M$ and $N$. It validates
the Cartesian bag bound $MN\le 2^{64}-1$ before dispatch. The
flat endpoint path has unit occurrences and satisfies the same
bound.

Let $w$ be the smallest positive integer satisfying
$\max(r,n)<2^w$. For $17\le w\le21$,

$$
 M\ge m\ge\max(r,n)\ge2^{w-1},\qquad
 N\le\lfloor(2^{64}-1)/M\rfloor<2^{65-w}.
$$

Any future row holds positive contributions from distinct columns.
Its pending count fits in $w$ bits and its pending mass fits in
$65-w$ bits. At row entry add the global contributions, including
any provisional credit owed to this row. The same bounds hold
because no column is both individually and globally prepaid.
Thus adding a contribution can never carry from either numeric
field into metadata stored above it.

Set `TL_CRJ=meeting` and `TL_CRJ_FACTOR=contact-wide` to request
the extended representation. The comparison arm
`TL_CRJ_FACTOR=contact-thread` uses the earlier 16-bit cutoff.
Both require an eligible positive weighted path product.

## Packing

```mermaid
flowchart LR
  subgraph Earlier
    A[16-bit fits] --> B[Linked suffix words]
    C[Over 16 bits] --> D[16 B per column queue]
  end
  subgraph Extended
    E[16-bit fits] --> F[Linked suffix words]
    G[17 to 21 bits] --> H[Checked row count and mass]
    H --> I[Share row j metadata with column j]
    I --> F
    J[Over 21 bits] --> K[Explicit queue or coverage fallback]
  end
  B --> L[Merge in retained order]
  D --> L
  F --> L
  K --> L
```

Encode a linked list head $h$ by zero for end, $j+1$ for column
$j$. Store $h\gg1$ in the upper $w-1$ bits of that row's mass
and $h\bmod2$ in bit 31 of its pair count. This leaves at least
ten bits free in the pair count (bits 21 through 30).
Column $j$ exists only for $j<n\le m$, so it has a unique
auxiliary location in row $j$, even when that row has already
been processed or was never opened. The auxiliary bits do not
depend on the row's deadline, mass, or head. Row and column
indices refer to different roles and can even be equal.

The suffix position and tentative exception occupy two $w$-bit
ordinals. After a suspension the word encodes a group ordinal
and a next-column link of the same size. Store its low 32 bits
in the original suffix position and its high $2w-32\le10$ bits
in the auxiliary location just described. This gives a 42-bit
record without another allocation.

At row entry copy the scalar count and mass, clearing the
metadata on the copy. Clear the head on the original while
preserving the auxiliary bits. Process and sort the list, then
apply all withdrawals and any exact row replacement to the
copy. The original ledger stays available as scratch for every
column until final closure. Every update to a live column's
auxiliary field preserves that physical row's count, mass,
head and frozen ordering. An exhausted or unopened row may
therefore supply a stable scratch location without requiring
its traversal state to remain live.

## Width limit for this layout

Within this fixed-field representation the 21-bit limit is tight.
A row of $2^w-1$ columns may eventually count all of them,
so keep $w$ bits for its pair count. With $m=n=2^w-1$ unit
row weights, the maximum possible column mass is
$\lfloor(2^{64}-1)/(2^w-1)\rfloor$, strictly larger than
$2^{64-w}$ at these widths. The low mass therefore needs $65-w$
bits. Keep these two independent fields in their original
positions so ordinary entry and global merges still work.

Of the 96 bits originally occupied by count and mass, at most
31 are now free. A row head requires $w$ bits and a column
record requires $2w$ in this fixed-width scheme. Together with
the 32-bit cursor this gives the condition

$$
 w+2w \le 31+32.
$$

The construction attains equality at $w=21$. This is a limit of
the specified fixed-width representation. Separately compressed links, trading time for
space or changing the active column directory can behave
differently. Above the bound the explicit queue retains its
normal admission checks. A denied queue retains ordinary
grouped suffix coverage. A later mandatory denial discards the
speculative answer.

## Stable ordered service

Keys are $(g,j)$ as before, rendered as
$(g\ll w)+(j+1)$ and sorted by stable two-bit passes. At most
$w$ passes move a given job. Buckets now hold two 32-bit
links, totaling 32 bytes of fixed stack scratch across the four
buckets. This is distinct from the 16 bytes in the older compact
build. The measured claim concerns charged variable storage.
It does not imply lower process RSS, fewer cache lines or faster
completion. In particular a high-bit read now touches a second
location at column rank in the ledger.

## Extreme weighted family

Use $n\in\{65\,535,65\,536,65\,537\}$ rows and columns.
Start with [the one-exception graph](crj-contact-park.md#one-missing-or-deep-source)
and replace its common dummy first predecessor $P$ by one private
$P_j$ per column in ascending order. Each $P_j$ occurs before
$X$ and $D$ in its reverse posting and has no incoming edges.
This forces $n$ reverse groups and puts the largest group ordinal
and the largest link on the column that shares the final row's
ledger entry.

Rows have weight one. All columns except the last have weight one.
Give the final column weight $N-(n-1)$ with $N=\lfloor(2^{64}-1)/n\rfloor$.
The full formal product has $nN$ witnesses, exactly $2^{64}-1$
at both odd widths. The graph has $n^2$ distinct demanded endpoint
pairs, about 4.29 billion. These are compact, synthetic endpoint
factors. The graph itself has only linearly many edges.

In the disconnected case the final row fails once, then cancels
its other $n-1$ obligations. COUNT is $(n-1)N$ with $n+1$ visits.
In the deep case the same row reaches $X$ in two additional rounds
and serves every obligation. COUNT is $nN$ with $2n$ visits.
Every column is suspended after the first row and all $n$
withdrawals precede service at the final row. In particular one
list head must coexist with the maximum admitted column sum.
The larger widths exercise both the spilled bits of the
original group and the extended head, including the case where
both refer to physical entry $n-1$.

Both families pay $6n+4$ events including list ends. Distinct
dummy predecessors preserve the $4n+4$ meeting optimum. Buy
three events on every reverse tape, three on the first and
last forward tapes and one on each other forward tape.
If $q>0$ reverse tapes buy fewer than three events, the first
source must reach each of their targets directly. Its first
posting, three list ends and $q$ distinct target arrivals cost
$2n+4+q\ge3+3q$, paying its own quota and all those deficits.
Otherwise a deficient first source requires direct reverse hits
on every target. Any missing ordinary opening requires a direct
reverse hit beyond depth three as well. A deficient final source
requires exhaustion on every reverse tape or a new arrival to
its private first label or source. The list ends or these
arrivals pay its deficit and are disjoint from the other claims.

The [symbolic replay](../bench/vldb/crj/contact_wide_model.py) emits
every event and explicit verdict directly in linear time. For
$n=4$ through $10$ a full-grid ordered traversal checks each
prefix after matching, and an independent cut checks the price.
The separate Rust field tests enumerate every possible link and
ordinal for widths 16 through 21, exercise maximum mass and
pair counts simultaneously, and withdraw mixed lists on both
sides of every width change.

The first independent cutoff model assumed admission failure before the next event. It matched the paid digest and incorrectly closed the last cell of the first row (65,536 verdicts instead of 65,535). The native search records a delivered edge before attempting to append its new arrival to the discovery table. All eight interrupted runs reach 393,216 events and 65,535 parked cells. The corrected audit checks the cutoff at this delivery boundary, before settlement, and retains the ordinary prepayment cutoff in the exhaustive small-grid tests.

## Native breakpoint results

Source `e5c5be1d645820dd58c37ca7b6edf196f9fc79e8`, native tree
`a37e84d30c7ee5b62e37079074fc84935d71e904`, records 816 ordinary
attempts. These include 612 controls from the prior study and
204 new runs, preserving every earlier result, event hash, verdict
hash and charged allocation on the common 16-bit region.
The first overflow point adds six attempts across the three
directory choices. The 28-run matrix in the ordinary directory
retains its own repeated measurements. The repeated unrestricted
missing-source receipts agree exactly after removing timing fields.

| Distinct roles per side | Thread peak | Wide peak | Saving |
|---:|---:|---:|---:|
| 65,535 | 28,576,768 | 28,576,768 | 0 |
| 65,536 | 32,247,012 | 31,198,436 | 1,048,576 |
| 65,537 | 36,441,560 | 35,392,968 | 1,048,592 |

All numbers in the table are bytes charged to the operator. Each
unrestricted schedule has the same peak on both graphs at the same
width. The difference at each wider point is exactly 16 bytes per
column. At 65,536, test each observed peak and one byte below it on
each graph. Thread finishes 2 of those 8 requests and Wide 6 of 8.
The complete matrix has 20 successes and 8 capacity refusals.
A refused trace certifies a payment prefix only, never a count.

These are synthetic, preselected breakpoints designed to expose the
representation cost. There is no claim of a corresponding completion
rate improvement under an independently drawn memory budget. Directory
and allocator jumps dominate the change in both peaks across widths.
Within each width, the comparisons hold the discovery directory,
endpoint factors and BFS order fixed.

## Compact transfer

The [archive and reproducible tables](../bench/results/crj-contact/wide/report.md)
keep all attempts from the same 299,694-triple YAGO store. Thread
and Wide ran as explicit controls in the same candidate. Each used
both sweeps and both HTTP and embedded Rust ID workers. For each
question the worker received two consecutive requests. The 92 class
questions ran with a 128 MiB limit. The eight degree questions ran
under both 64 and 128 MiB. A completed response must match the
expected integer and RDF datatype.

The query set and prior results informed the implementation. Workers
ran in blocks on a shared development host. Other processes, earlier
queries and persistent filesystem caches can affect both calls.
Neither call measures a controlled cold start. The full report
includes memory failures, matched latency quantiles and completed
requests per elapsed second. Its RSS samples are limited to degree
workers. The internal high-water mark counts charged operator bytes.

Each plan returned 856 verified answers from 864 requests. Each
retained eight `zone-01-star` memory failures, all outside the
positive-closure optimization. No timeouts or wrong answers
occurred. Among first matched embedded calls at each degree limit,
two questions exercised 18 bits in both sweeps.

| Question | Sweep | Thread queue bytes | Wide queue bytes | Peak saving |
|---|---|---:|---:|---:|
| `subClassOf-out-in` | row | 651,680 | 0 | 651,680 |
| `subClassOf-out-in` | column | 651,680 | 0 | 651,680 |
| `subClassOf-out-out` | row | 2,126,032 | 0 | 0 |
| `subClassOf-out-out` | column | 2,126,032 | 0 | 732,736 |

The limits produced the same charged peaks for these four controls.
Only the first question suspended a column. The other allocated the
explicit queue in anticipation of a possible suspension. Enabling
a zero-allocation queue removed the reservation, but other phases
still set the peak on its row sweep. All class controls fit 16
bits where the operator ran.

Timing varies substantially. Of the twelve panel, interface and sweep
combinations, Wide had lower throughput in seven and higher p99 in six.
At 64 MiB, HTTP row throughput fell from 1.330 to 1.091 requests per
second and p99 increased from 2,380 to 2,924 ms. At 128 MiB, HTTP
column throughput rose from 1.293 to 1.455 and p99 decreased from
2,548 to 2,299 ms. Repeated-call p99 rose from 2,408 to 3,167 ms on
the 128 MiB HTTP row sweep. The degree strata have 16 calls per
worker, so both nearest-rank p95 and p99 equal the maximum. At
64 MiB the HTTP row worker's peak RSS increased from 73,629,696
to 78,659,584 bytes despite unchanged maximum operator charges.
This evidence supports a narrower claim about queue storage and
specific memory cutoffs. It does not establish a runtime or RSS
improvement. The extension remains opt-in.

## Reproduction

The archive-only checks use a local Python 3.11+ installation.
They read the prior public evidence in the same checkout.

```sh
c=bench/vldb/crj
p=bench/results/crj-contact/wide
python3 -B -m unittest discover -s "$c" -p 'test_contact_wide.py'
python3 -B "$c/contact_wide_report.py" "$p" | cmp - "$p/report.md"
```

The measured source is
[e5c5be1d645820dd58c37ca7b6edf196f9fc79e8](https://github.com/odysa/triplelight/tree/e5c5be1d645820dd58c37ca7b6edf196f9fc79e8)
on `codex/vldb-contact-wide-measured`. Use a fresh directory `WORK`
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
    TL_CRJ_FRAME=control TL_CRJ_FRAME_ORDER=1 cargo +1.100.0 test --locked -p triplelight-exec --lib -- \
        path::crj::rectangle::tests::contact::park::wide_boundary_matrix \
        --ignored --exact --test-threads 1 --nocapture > "$WORK/matrix.log" 2>&1
    cargo +1.100.0 test --locked -p triplelight-exec --lib -- path::crj::search::contact::parking:: path::crj::search::contact::ledger::packing::
    cargo +1.100.0 test --locked --features server,async --test query paths::weighted::
)
python3 -B "$TOOLS/contact_wide_units.py" "$WORK/units.json.gz" --capture \
    "$WORK/control.log" "$WORK/ordered.log" "$WORK/limited.log" "$WORK/matrix.log"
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
for mode in ("thread","wide"):
    capture(src, work/mode, query, profile, library, "contact-"+mode)
PY
)
python3 -B "$TOOLS/contact_wide_weighted.py" "$WORK/weighted.json.gz" --capture \
    "$QUERY" "$WORK/thread" "$WORK/wide"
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
    python3 -B "$TOOLS/contact_wide.py" "$WORK/real" \
        --stage "$stage" --release "$WORK/release" --inputs "$WORK/inputs"
done
python3 -B "$TOOLS/contact_wide.py" "$WORK/real"
```
