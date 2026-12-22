# Localize donor credit to primary cuts

The [priced chain calculation](pos-run-price-results.md)
granted every placement the full primary saving from choosing
all descriptors. At 256 B per call the loose allowance changed
the carried ceiling by over two orders of magnitude. This
retrospective follow-up asks whether a specific key could
earn enough cut credit to pay for its displaced payload.

## Scope and prices

Keep the same authenticated 1.25B V5 journal, synthetic V5
control, reset pattern, reader permissions, matched capacities
and independent, fresh and carried arms. Keep the existing
zero-price ceiling unchanged. For `c=64,256` test four
target slopes per call cost. Take the corresponding original
independent slope and `16,20,24`. Use the earlier aggregate
price objectives at each target. For extra local supporting
lines take that call's independent slope and the integers

```text
1 2 3 4 5 6 8 10 12 14 15 16 18 19 20 22 23 24
```

Use only support slopes at or below a target. Intersect with
the published ceilings. Do not infer an attainable saving.

## Local controls

At the [common reset](pos-whole-call-proof.md), enumerate the
number of primary requests saved on each over-cap key, capped
by selecting every eligible descriptor. If `A` requests were
originally necessary, saving `p` requires fitting into `A−p`
groups. Use three successive tests of the required private
displacement.

1. Require the entire key to fit the aggregate new capacity.
   Freely shorten any shared mixed endpoints.
2. Require the minimum total overflow over all partitions into
   at most `A−p` groups to be displaced. Continue to grant
   free selection at mixed endpoints.
3. Use the same overflow bound, charge or credit selected
   mixed endpoints exactly once and enforce common choices
   across neighboring keys.

Private ranks have a single key. Use their local support
scores to bound the price lost when a cut requires a minimum
amount of private displacement. Preserve the unrestricted
primary allowance as a control, plus any unresolved positive
credits. No grouping assumption is strengthened by an actual
donor identity.

## Checks and resource limits

Compare minimum overflow with explicit partitions, conditional
prices with exhaustive small layouts and mixed endpoint
consistency with independent choices. Replay the public V5
journal and retain the earlier commitments. Limit calculation
to 240 million rank and deficit pairs across both caps and
both call prices, sharing identical geometric profiles. Limit
the longest priced key to 160,000 ranks. Abort and preserve a
failure on excess.

Use one low-priority, read-only Python worker after freezing
the implementation. Limit it to 20 minutes, 120 MiB peak RSS
checked at phase boundaries and 100 KiB of aggregate evidence.
Keep actual ranks, positions, donor paths, private inputs and
labels outside the release.
