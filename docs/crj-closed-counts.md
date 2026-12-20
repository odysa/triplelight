# Synthetic count fixtures for closed prefixes

The [generator](../bench/vldb/crj/workloads/closed_counts.py) writes the
`crj-workloads-v1` format. Each request is a global `COUNT(*)` of a
sequence with $k$ fixed forward links and a returning closure on the same
predicate. Each graph family and size gets its own predicate. The same
graph supports multiple prefix lengths. All fixed positions other than the
visible root are fresh, private slots. Count all assignments to those
slots before projecting. A successful closure contributes once, regardless
of the number of possible returns.

## Exact counts

Let $n$ be the vertex count, $a=\lfloor n/2\rfloor$, and $d=n-1$.
A successful positive prefix can only use internal edges of a strongly
connected component. This holds for a star suffix as well. Its zero-step
return requires the prefix itself to form a positive closed walk.

| Family | Edges | Expected count |
|---|---|---:|
| ring | One directed cycle on all vertices | $n$ |
| loops | Only self-loops | $n$ |
| hub | Both directions between hub and each leaf | $n d^{k/2}$ for even $k$, $2 d^{(k+1)/2}$ for odd $k$ |
| dense | All ordered pairs | $n^{k+1}$ |
| bridge | Two complete directed components with every possible forward bridge | $a^{k+1}+(n-a)^{k+1}$ |
| order | All pairs $x\le y$ | $n$ |
| dag | All pairs $x<y$ | 0 |

For the hub, two steps provide exactly $d$ choices from either kind of
vertex. An odd final step gives $d$ choices from the hub and one choice
from each of $d$ leaves. The two complete components cannot return after
taking a bridge. The order family preserves every vertex while retaining
only its loop. The directed acyclic family has no returning prefix.
The [tests](../bench/vldb/crj/workloads/test_closed_counts.py) compute a
separate transitive closure and enumerate all slot tuples on small graphs.

## Runs

Use separate directories for each setting. The smoke set checks every
arm on small graphs. The default set adds products that can exceed the
query budget when enumerated. The pressure set isolates the effect of
component filtering on dense graphs. The generator rejects formulas
outside the unsigned 64-bit range before writing a partial suite.

```sh
driver=bench/vldb/crj
python3 -B "$driver/workloads/closed_counts.py" "$work/small" --sizes 3 5 --links 1 2 3
python3 -B "$driver/workloads/closed_counts.py" "$work/default"
python3 -B "$driver/workloads/closed_counts.py" "$work/pressure" --sizes 128 256 \
    --links 2 6 --families dense bridge order dag
python3 -B -m unittest discover -s "$driver/workloads" -p test_closed_counts.py
```

For each `set` in `small`, `default` and `pressure`, use an immutable base
loaded once from that set. The driver chooses the arm in a new worker.
Keep diagnostic runs in separate output directories. Give every arm the
same cache cap, query budget, timeout and pinned store. Retain timeouts,
capacity refusals, mismatches and unsuccessful dispatches in the report.

```sh
suite="$work/$set"
"$main/triplelight" build-disk "$suite/graph.nt" "$suite/store" --build-external
"$main/triplelight" verify "$suite/store"
for mode in ids http; do
  python3 -B "$driver/trials.py" "$suite" "$suite/store" "$work/$set-$mode" \
    --main "$main" --release "$candidate" --mode "$mode" \
    --policies main disabled closed-domain closed-vertices closed-components closed-count \
    --warmups 1 --blocks 2 --runs 3 --memory-mb 128 --timeout 8
  python3 -B "$driver/check_trials.py" "$work/$set-$mode"
done
```

The [local checks](../bench/results/crj-closed/synthetic-counts.json)
used the trial driver's input and answer checks with a fresh worker
per arm, mode and set. The two interfaces ran serially. All 420 small
checks passed across the disabled worker and four opt-in arms. The
count arm passed the remaining 116 checks, including the pressure set.
Every invocation of the count arm logged zero enumerated prefixes and
the expected exact integer. The typed answer digest covers the compact
JSON array of `[case ID, typed answer]` entries in manifest order.
These are correctness checks with single requests and a 16 MiB query
budget. They do not establish a speedup or a safe default.
