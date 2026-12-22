# Replaying the two ordered lookup arms

The [comparison tape](role-threshold.md) prices traversal from
the original SPO files. The [setup tape](role-lineup.md) recovers
the encounter order on each shore independently. The checker
requires both and the prior [Leaders controls](role-rank-replay.md).

```text
Before     Leaders output -> exact mask, alias, cursor and table checks
After      immutable weighted request -> same Leaders checks
           two independent tapes -> ordered probe and setup checks
           checked requests -> pair controls by image, path form and slot
```

## What is compared

Keep all 46 images, both path forms and every slot in the fixed
24-job order. The [specification](https://github.com/odysa/triplelight/blob/6b3e79afa5ff2a4aff5b211f5fc545e9fcc75f1a/docs/vldb/role-ordered-probes.md)
covers 4,416 attempts. The [checker](role_lookup.py) authenticates
each arm against its own pinned launch, the same images and the
same weighted packets. It verifies the plans, exact requests, clean
worker exits and successful verdicts. It fails the complete campaign
on an omitted or failed attempt. A partial private snapshot is
always reported as incomplete.

First require the exact fields for owner slots, bytes per slot,
setup moves and comparisons, all five outcome classes, boundary and
interior comparisons, interior equalities and issues. Then compute
the new rejection charge from the count of tested minima less first
registrations. On the 16 wide slots per arm only the earlier map
rule applies. These slots have zero setup and ordered charges.

After validating the new definition, translate rejected registrations
back to the count of tested minima outside the original owner demand.
Recheck every earlier forecast on the resulting row. Check unchanged
mass, starts, ends, rounds, directed events, fold decisions, logical
record and table peaks and selection payloads. Every non-timing field
must agree with the corresponding Leaders control under this mapping,
except for the allowed unordered meeting probes. Check those against
the independent per-slot rank interval and retain changed values
relative to Leaders. Comparing the two arms also checks every field
relative to each other. Matching totals cannot prove identical event
sequences in an unrecorded trace.

## Reading the output

The `groups` object separates ordinary and additional panels, each
policy, and a view omitting the two 10M skew images. Sum
`setup_comparisons`, `comparisons` and `probes` for the ID comparison
charge. Keep `setup_moves` separate. The slot payload is the exposed
factor width times 16 bytes for admitted requests. Those slots were
present before sorting. Summing per-request payloads does not give
a memory peak. The `repeat` count is the rejection increase due to
the new definition. It includes a registered owner even if a reduced
bracket rejects its ID before reaching the exact comparison.

The `dynamic/finger` contrast reports fewer, tied or more ID
comparisons for Finger among admitted requests. Wide fallbacks are
listed separately and excluded from ties. Separate policy and
sensitivity views overlap the main totals. Neither the comparison
price nor the setup price predicts elapsed time.

```sh
python3 -B -m unittest docs.vldb.test_role_lookup docs.vldb.test_role_rank_native
python3 -B -m docs.vldb.role_lookup "$ORDERED" "$RANKS" \
  --manifest "$ORDERED_SHA256" --reference-manifest "$RANKS_SHA256"
```

Provide the original folders without manifest flags for local
worker verification. Use `--builds-file` when testing against the
small image manifest outside the published artifact. The reference
must be complete, including when `--partial` is used on the
ordered workers.

## Measured comparison work

Both arms completed all 2,208 requests apiece and agreed with the
independent weighted answers. The [replay](../../bench/results/role-prefix-panels/lookup-audit.json)
charges `setup_comparisons + comparisons + probes`. Counts include both
bracket tests and binary search. The two paths do the same setup moves
(97,584 per arm on the panel, 54,264 on the extras). Those are moves,
so the table keeps them separate from comparisons.

| Set | Pairs | Dynamic | Finger | Reduction | Fewer | Equal | More | Wide |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Panel | 1,248 | 2,732,456,578 | 732,348,112 | 73.20% | 1,144 | 104 | 0 | 0 |
| Panel excluding skew | 1,152 | 762,607,574 | 237,137,316 | 68.90% | 1,048 | 104 | 0 | 0 |
| Extras | 960 | 9,839,088 | 6,281,652 | 36.16% | 270 | 674 | 0 | 16 |

The middle row is a sensitivity analysis. The apparent dominance is
specific to this panel. In a separate post hoc test the sorted roster
is 1, 3, 5, 7, 9 and one monotone row brings 2 then 5. Both spend four
ID comparisons on the first miss. The second arrival hits the original
midpoint after three comparisons. Resuming shifts that midpoint to 7
and costs four. The [regression test](../../bench/vldb/unified/hybrid/reach/guard/window.rs)
preserves this loss.

Changing the order of owners also changes the number of probes made
by Meeting. Relative to Leaders, each arm changes 48 ordinary slots.
Dynamic increases 15 (range of all changes −8,288 to +7,283) and
Finger increases 22 (−10,997 to +5,296). There are no changes on
the extras. These probes are a separate cost from ID comparisons.
The experiment settles neither elapsed time nor peak memory.

From the repository root, replay the exact published inputs and compare
every field with the recorded result.

```sh
d=bench/results
first=e0b3859359522f631191c78e77fa2450f079b1b67b4743241ce63f3b27f0de52
next=aeade0b80646b1da357e6e318f6b9a734fb558ce703abac02741fc905673a674
python3 -B -m unittest docs.vldb.test_role_lineup docs.vldb.test_role_lookup
python3 -B -m docs.vldb.role_lookup "$d/role-recovery-v11" "$d/role-recovery-v10" --manifest "$next" --reference-manifest "$first" | cmp - "$d/role-prefix-panels/lookup-audit.json"
```
