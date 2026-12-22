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
