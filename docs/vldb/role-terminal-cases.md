# Two products where the last list end affects completion

Use the [generator](role_terminal_cases.py) and its
[frozen predictions](../../bench/results/role-prefix-panels/terminal-cases.json).
Both role and joint images receive the same ordered packet.
Test positive closure, Raw projection, Meeting, position counters,
retirement on the last outer use and a forward-first pivot with a
full lockstep advance. Keep the fixed deadlines, selected tests
and folded suffix rule of the [borrowed control](role-front.md).
The new policy releases the traversal at exhaustion and preserves
its direct register. There is no early exit, deferral, trimming
or prepayment. The separating cap is 2,048 logical query records.
The two widths fit both direct masks in each policy.

```text
Prior       final list end -> retain discovery + direct -> final use
Candidate   final list end -> retain direct only         -> final use
```

## Graph and demands

Choose $n$ sources $S$, $n$ targets $T$, and two sets $U,V$ of
size $m$ each. Assign consecutive IDs from one, in that order.
The edges under predicate zero are exactly $S\times U$ and
$V\times T$. Add one loop on every vertex under predicate one.
The loops distinguish both roles and give no edges to the
positive closure under study. Use one unit occurrence per
source and per original target in increasing ID order.

In the positive variant append the largest element of $U$ with
weight two to the target list. Write $b=1$ in this variant
and $b=0$ otherwise. The positive answer count is $nb$ before
weighting and $2nb$ afterward. Every positive path has length
one. The generator checks the full matrix independently by BFS.

## Exact envelope

Row $i$ starts a fresh source and tests the first $i-1$ original
targets against their already exhausted reverse searches.
No forward event is needed at these tests. At column $i$ both
cursors must advance. The forward list contains exactly $U$ and
the reverse list exactly $V$. They are disjoint. All further
lists are empty. Hence neither a meeting nor a direct hit for
this pivot can interrupt the $2m+1$ paired rounds. Each side
reads $m$ positive arrivals, the root end and $m$ further ends.
No other reverse root opens on this row, since the forward
search has now exhausted. Induction gives exactly $n(2m+1)$
events on each side and $2n(m+1)$ list ends overall.

When $b=1$, the last arrival in the forward root list is also
a demanded target. Its one direct record is charged immediately,
at **forward** step $m$, even though the current demand is
negative. It is still present when **reverse** step $m$ reaches
the joint peak. This direct record also survives exhaustion and
supplies the eventual positive payment whether the last target
is visited explicitly or paid through a fold. The active pair
never needs any other direct record.

On either side just before the first list end, charge one cursor,
$m+1$ discovery keys including the seed, $m$ distinct positive
literals, $m$ pending keys and one open list. There are no alias
or marking records for Raw. This is $3m+3$ per side plus the
one possible forward direct record above. All later list events
can only reduce that price. Each older reverse search retains
$2m+2$ records before the intervention and one after it. The
selection costs $4(2n+b)$, since each positive-weight owner
has exactly one occurrence. The maximum is attained on the last
row, giving

$$P_{\rm stored}=4(2n+b)+(n-1)(2m+2)+2(3m+3)+b,$$
$$P_{\rm released}=4(2n+b)+(n-1)+2(3m+3)+b.$$

| Variant | $n$ | $m$ | Weighted | Events per side | Original peak | Released peak |
|---|---:|---:|---:|---:|---:|---:|
| Empty | 128 | 128 | 0 | 32,896 | 34,564 | 1,925 |
| Positive | 127 | 128 | 254 | 32,639 | 34,303 | 1,921 |

For each policy expect success at its peak and a refusal at one
less. At 2,048 expect only the candidate to finish, including
the positive case. These are predictions about logical records.
They do not bound unmetered bytes or response time.

## Reproduce the two registrations

```sh
python3 -B -m docs.vldb.role_terminal_cases "$NEW_DIRECTORY" > terminal-cases.json
cmp terminal-cases.json bench/results/role-prefix-panels/terminal-cases.json
python3 -B -m unittest docs.vldb.test_role_terminal_cases
```

Each subdirectory contains the sorted little-endian SPO stream
and the weighted matrix packet. Their exact hashes and the two
envelopes are recorded in the generated JSON. The [tests](test_role_terminal_cases.py)
also enumerate all smaller pairs of dimensions through 16 and
both demand variants using explicit charged sets.
