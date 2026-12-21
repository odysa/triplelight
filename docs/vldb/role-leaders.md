# Count avoided registrations without changing the cursor clock

On top of the [popcount rule](role-popcount.md), avoid a demand
dictionary lookup whenever the delivered literal is not the first
ID of its direct class. This is a prospective forecast over the same
input grid. It concerns exact directed neighborhoods and a common
ascending ID order. A role class can be noncontiguous.

```text
Before   delivered ID -> advance clock -> look up direct owner

After    delivered ID -> advance clock
                        -> class minimum -> look up direct owner
                        -> alias         -> omit this lookup
         all delivered IDs remain available to discovery and Meeting
```

## Why this is safe

In a forward list every target with the same complete labeled incoming
neighborhood has an edge from that list's source. Its minimum therefore
appeared no later than any alias. All five grouped policies keep the
minimum. In particular it is the smallest ID in its joint cell, so
Coalesced keeps it. Raw maps each delivered ID to itself. The reverse
proof uses outgoing neighborhoods. No positive arrival can have an
absent direct owner, even when its continuation role is absent.

Thus the first time a positive direct owner can be registered occurs
on a minimum. If a later alias belongs to the demanded factor,
its owner is already registered. Otherwise the lookup would only
reject it. This argument needs no sorted query factors and no
reordering of the two selected IDs. The suffix rule, charges to
the query record budget, promotions and star corrections remain
unchanged. Keep the first-hit mask and update its comparison clock
on **every** delivered literal before taking the shortcut. Also keep
every discovery and meeting operation. The optimization eliminates
registration attempts only.

For example, store the arcs $5\to1,2,7,9$, $4\to2,9$ and $9\to10$
with one predicate. The requested target is 7. On the forward cursor
of 5, Marks emits 1, 2 and 9. The alias 7 has a dead continuation,
but 9 has a live continuation and compares above 7. Its terminal class
is that of 2. Even though the register rejects that entire class,
advancing the clock at 9 proves 7 before the end of the list.
Conversely the full-member Group schedule delivers 1, 2 and 7.
It skips a registration within the requested class itself. The
[tests](test_role_leaders.py) also transpose the graph and the query.

## Replay from final queues

The [oracle](role_leaders.rs) executes the unfolded selected control.
At termination it reconstructs the multiset of delivered IDs in each
cursor from queue state and the original SPO rows. Discovered origins
absent from the remaining queue were completely scanned, each once.
Only the head of the queue can be partially scanned. Reapply the local
filter to each such full list and the head prefix separately. The
end count must equal the number of completely scanned lists. Revisited
IDs still count as separate deliveries.

Partition the positive deliveries by two binary properties, direct
minimum or alias and demanded or outside. All four parts count toward
`fold.tested`. Mask rejects both outside parts. Leaders skips both
alias parts and rejects only outside minima. For the 131-owner Raw
fallback, retain both terminal lookups and charge zero shortcuts.
The [price checker](role_leaders.py) requires these sums and every
corresponding traversal counter to agree with both previous forecasts
before accepting the split. No worker timings or counters enter it.

```sh
python3 -B -m unittest docs.vldb.test_role_leaders
python3 -B -m docs.vldb.role_leaders
python3 -B -m docs.vldb.role_leaders "$ROW_ROOT" > leaders.json
cmp leaders.json bench/results/role-prefix-panels/leaders.json
```

As before, regeneration needs the [SPO snapshots](role-guard-forecast.md).
Expand each panel with `variants(leaders_lines, popcount_lines, fold_lines)`
from the three respective journals. It yields the projection, policy
and star bit as a key, the popcount price, then Mask and Leaders
predictions as pairs of `rank_mask` and `fold.rejected`. Other suffix
fields are shared.

## Predictions

The first four rows have 312 cases each, the last four 240. Changed
counts cases with any skipped alias. Outside counts skipped aliases
whose owners the earlier rank lookup rejected. The final column
still requires an unsuccessful demand lookup.

| Inputs | Policy | Tested | Changed | Aliases | Outside | Rejected |
|---|---|---:|---:|---:|---:|---:|
| Ordinary | Forward | 64,430,760 | 54 | 766,580 | 759,192 | 63,347,830 |
| Ordinary | Reverse | 635,320,020 | 48 | 157,248 | 146,524 | 635,026,148 |
| Ordinary | Paired | 66,912,840 | 90 | 766,338 | 762,988 | 65,920,010 |
| Ordinary | Meeting | 14,330,550 | 90 | 93,172 | 91,944 | 14,174,748 |
| Additional | Forward | 3,480,958 | 22 | 2,318 | 0 | 3,271,374 |
| Additional | Reverse | 1,010,090 | 12 | 2,302 | 0 | 800,522 |
| Additional | Paired | 2,479,354 | 22 | 2,579 | 0 | 2,399,857 |
| Additional | Meeting | 2,074,878 | 22 | 2,579 | 0 | 1,998,477 |

Across the ordinary panels, 1,783,338 of 780,994,170 positive
deliveries (0.228%) avoid a registration lookup, with Reverse
accounting for most of the denominator. All 9,778 additional
shortcuts address demanded owners. A change in lookup count
does not imply reduced traversal, output, or elapsed time.
