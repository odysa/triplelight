# Reusing retired cursor storage for weighted obligations

[The one-exception scheduler](crj-contact-park.md) removed almost
all visits from some sparse products. Its extra allocation made
28 previously completed pressure attempts fail. A suspended
column has just lost its last use for a suffix cursor. We can
store its scheduling information in that word. Future rows also
have free bits in their prepaid pair count before their first
visit. These two lifetimes suffice for many concurrent deadlines
without another heap allocation.

Set `TL_CRJ=meeting`. Compare `TL_CRJ_FACTOR=contact-thread` with
`contact-park` for identical scheduling using the explicit heap,
and `contact-mixed` with no suspension. All three remain opt-in
for positive single-predicate products under weighted COUNT.

## Representation

```mermaid
flowchart LR
  subgraph Heap
    A[4 B live ordinal] --> B[4 B tentative]
    B --> C[12 B deadline job]
    C --> D[Heap and sorted tail]
  end
  subgraph Thread
    E[Position and tentative in 4 B] --> F[Reuse same word on suspension]
    F --> G[Group and next job in 4 B]
    H[Upper bits of a future row count] --> G
    G --> I[Withdraw and sort linked records]
  end
  D --> J[Merge in fixed order]
  I --> J
```

Let $r$ be the number of opened rows with a first edge, and $n$
the number of columns. At $r,n\le65\,535$ use the following
layouts. All optional links use zero for the end and ordinal
plus one for a present node. Numeric counts and positions have
no sentinel.

| Word | Live high 16 | Live low 16 | After suspension |
|---|---|---|---|
| Column cursor | Tentative opening ordinal or zero | Next scan position in $[0,r]$ | Original reverse group and next column link |
| Future row count | Head of deferred column list | Addressed pair count | Same until entry |

An opening ordinal points through the frozen first-edge order to
the factor row. A physical position can therefore exceed the
16-bit boundary if enough rows were settled outside this pass.
The two counts may reach 65,535 even when a link also uses its
maximum code. A credited column cannot appear in the active
roster again. The union of addressed and global prepayments,
including the one provisional credit for each suspended job,
contains at most one contribution from each column. Thus addition
to the low half cannot carry into the head. Extract the head
before any withdrawal, replacement or scalar use of that count.
The linked list disappears after its row is served. Every job
occupies a different cursor word and belongs to one list, so
arbitrary insertion order cannot overwrite another live deadline.

For larger active domains, keep Park's explicit heap and its
admission checks. If a heap reservation fails before any job,
keep Mixed. Existing suffix and opening refusals are unchanged.

## Stable deadlines in linear work

A column's position in the original order is the key
$(g,j)$ consisting of its immutable reverse group and ordinal.
Insertion into a future row is a constant-time prepend. On entry
reverse the list while withdrawing the provisional credits. If
the resulting keys are increasing, this is the required order.
Otherwise sort the linked records by the 32-bit key
$(g\ll16)+(j+1)$ in stable least-significant two-bit passes.
Use four head and tail pairs, 16 bytes of constant stack scratch
for the buckets. Each pass reads the previous link before
changing it. Appending preserves order within each bucket.
Concatenating in digit order therefore sorts the current digit
while preserving the order of all lower digits.

The union of adjacent key XORs identifies every bit that varies
anywhere in the list. If a bit changes, some adjacent pair must
disagree at that bit. Conversely, a bit present in that union
cannot be constant. A pass with no varying bit is the identity
and may be dropped. At most 16 passes remain even for a maximal
list. With $P$ jobs, withdrawal visits each once and sorting
moves at most $16P$ records. Together with the earlier matched
opening and suffix analysis, the expected bookkeeping bound is
$O(m+n+E+V)$ plus the cost of membership and cursor operations.
There is no extra per-column or per-row heap allocation within
the stated limits. Constant control state, allocator overhead,
and RSS remain separate.

The resulting list is in exactly the order of the earlier heap's
ready suffix. Both are merged before outstanding live cells and
at the row boundary. Therefore for every fully funded run the
old schedule and the new representation make the same decisions,
pay the same events and retain the same bag semantics. If a row
exhausts, cancellation drains only this row's unread links.
Interrupted runs still publish no subtotal.

## Release order can matter

The [Braid family](crj-contact-park.md#interleaving-live-and-suspended-work)
left a quarter of its columns with two missing source witnesses.
For Weave, move the source whose first edge reaches $Y$ to
the second row. Keep the source reaching $Z$ last. Within each
of the three reverse predecessor groups, use the four prefixes

$$
(P,X,Y,Q,D),\quad(P,X,Q,R,D),\quad
(P,X,Z,Q,D),\quad(P,X,Y,Z,D).
$$

All four now acquire $X$ and $D$ from the same paid work as
Braid. The first and third types have one missing row apiece,
the second has both and the fourth is complete. Among the
first $n/2$ jobs, half are due on the second row, then the
second type creates $n/4$ further jobs for the last row.
A second-type posting precedes its neighboring third-type
withdrawal in each cycle. Hence $3n/4$ total jobs, peak
$n/2+1$ and two nonempty deadline lists. On the last row,
jobs created in two different passes interleave. Reversal
alone would produce the wrong order.

Mixed executes all $n$ visits in the first row, $3n/4$ in
the second, then $n/2$ on each of the remaining $n-2$ rows.
Park and Thread use $2n$ visits. Half of the second row is
either served at its deadline or visited in the live quarter.
The last row sees the remaining half. The tape price stays
$10n+8$ since both special rows require two extra rounds.
The Braid proof of OPT $6n+8$ carries over. The two deficient
special roots still charge their missing prefixes to distinct
arrivals in the $n/4$ columns of the second type. Their
position among ordinary sources does not affect that proof.

The synthetic matrix has controls at 12 and 120. A separate
65,535-slot structural test sorts seven interleaved lists,
compares every returned key with an independently sorted copy,
and checks the sentinel and maximum cursor together. Another
test uses a pair of active rows in a 70,000-row support and
confirms that a short saved ordinal can address the final row.
These boundary controls measure representability alone.

## Evidence and failures

The [independent Python replay](../bench/vldb/crj/contact_thread_units.py)
reconstructs all paid and explicit decisions by walking the original
Cartesian grid. A second observer on that replay rescans every future
row of each live column. It derives the list of jobs from reverse
arrivals alone and checks the required ordering passes via the set of
digits present in each list. Thus the ordering and movement counters
can be checked without relying on native links, row heads or a
reported scan position. The earlier 360 capture records for Park
and Mixed remain a strict subset after excluding clock fields.

In the Weave 120-row example, Mixed visited 7,290 cells, Park and
Thread 240. All paid 1,208 events against a minimum of 728. Under
the control directory their charged peaks were 75,512, 77,432
and 75,512 bytes respectively. The two ordered directories each
lowered all three peaks by 4,096 bytes. The 90 jobs had a peak
concurrency of 61. The unsorted list of 60 required five two-bit
passes, 300 total moves. The other list was already ordered.

The matrix includes 36 full cases per policy and directory, with
15,644 events per full sweep. Charged Thread peaks equaled Mixed
on all 108 matched cases. They were below Park on 98 and equal
on ten. An allocation made earlier can dominate the measured
peak, so freeing a scheduling payload need not lower it.

At the 96 matched pressure settings, 48 completed on all three
plans, 32 more completed on Mixed and Thread alone and 16 failed
on all three. The threshold was deliberately selected from the
measured high water marks and their immediate predecessors.
This is a boundary test and supplies no population failure rate.
Across all 612 runs the 80 declines incurred 10,256 events each
in aggregate for Mixed and Thread and 30,768 for Park. All
declined attempts discard their partial answer. The limited
directory completed every pressure attempt. Replay uses the
recorded event cut for an interruption and checks every earlier
settled decision. It makes no claim about allocator failures.

## Compact transfer

The [recomputed tables](../bench/results/crj-contact/thread/report.md)
separate class questions from degree stressors and preserve all 2,592
attempts. There were 92 class questions and eight degree questions.
Three forced plans used both physical sweeps, HTTP and the embedded ID
worker. Each label ran twice consecutively. The degree questions ran
at both 64 and 128 MiB. Every count must match its integer and RDF
datatype. Clocks are development signals from a shared host. Repetition
can benefit from process and filesystem caches. Neither call estimates
a true cold start.

The 24 class failures all exceeded the memory limit on
`zone-01-star`, with eight failures per plan. Of the remaining
91 class labels, ten completed without using the factor path.
Across the 81 active labels, first embedded calls used 453,686
events per axis. Thread and Park both used 30,223 row visits
and 30,177 column visits compared with 31,074 and 31,093 on
Mixed. Thread lowered the charged peak on 57 of 81 row labels
and 58 of 81 column labels relative to Park. All other peaks
matched Park. The compact panel exercised ordered lists only.
The sort stress results come from the synthetic controls.

Every degree attempt completed. The narrower representation
applied to six of eight labels at each budget. The two wide
labels still required a heap. For instance the `subClassOf-out-in`
row sweep made just one fewer visit than Mixed and increased
the charged peak by 651,680 bytes. For `subClassOf-out-out` the
column sweep saved zero visits and cost 732,736 extra bytes at
peak, despite holding 2,126,032 bytes of scheduler payload.
The peak includes other allocations that grow at different
points during execution.

The repeated class row p99 rose from 206.724 ms with Park to
233.733 ms with Thread on embedded calls and from 217.736 ms
to 247.904 ms over HTTP. The corresponding repeated medians
fell from 4.797 to 1.531 ms and 4.142 to 2.780 ms. At 128 MiB
the repeated degree row median on embedded calls rose from
18.591 ms to 114.210 ms. There were just eight degree labels,
so p95 and p99 are each a single maximum. The workers ran in
fixed blocks on a shared host. These samples give no basis for
a default change or a latency claim.
## Reproduction

The archive-only checks use a local Python 3.11+ installation.
They read the prior public evidence in the same checkout.

```sh
c=bench/vldb/crj
p=bench/results/crj-contact/thread
python3 -B -m unittest discover -s "$c" -p 'test_contact_thread.py'
python3 -B "$c/contact_thread_report.py" "$p" | cmp - "$p/report.md"
```

The measured source is
[f46d1be60081669f23b837a1d567f1ce2498fdf3](https://github.com/odysa/triplelight/tree/f46d1be60081669f23b837a1d567f1ce2498fdf3)
on `codex/vldb-contact-thread-measured`. Use a fresh directory `WORK`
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
    cargo +1.100.0 test --locked -p triplelight-exec --lib -- path::crj::search::contact::parking::
    cargo +1.100.0 test --locked --features server,async --test query paths::weighted::
)
python3 -B "$TOOLS/contact_thread_units.py" "$WORK/units.json.gz" --capture \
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
for mode in ("mixed","park","thread"):
    capture(src, work/mode, query, profile, library, "contact-"+mode)
PY
)
python3 -B "$TOOLS/contact_thread_weighted.py" "$WORK/weighted.json.gz" --capture \
    "$QUERY" "$WORK/mixed" "$WORK/park" "$WORK/thread"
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
    python3 -B "$TOOLS/contact_thread.py" "$WORK/real" \
        --stage "$stage" --release "$WORK/release" --inputs "$WORK/inputs"
done
python3 -B "$TOOLS/contact_thread.py" "$WORK/real"
```
