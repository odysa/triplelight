# WDBench follow-up on two large reference answers

**The guard matched both answers on each interface. Stock timed out on both.** These two requests were selected because their V3 reference counts exceeded the original 100,000-row limit.

| Interface | Policy | Assigned | Verified | Worker timeout |
|---|---|---:|---:|---:|
| Embedded Rust IDs | Stock N | 2 | 0 | 2 |
| Embedded Rust IDs | Guard V | 2 | 2 | 0 |
| Loopback HTTP | Stock N | 2 | 0 | 2 |
| Loopback HTTP | Guard V | 2 | 2 | 0 |

The [frozen coverage study](../wdbench-guard-coverage-01/README.md) remains unchanged. On each interface, N matched 1,236 and V matched 1,247 of 2,658 requests. Of 1,249 V3 references, 1,247 fit its row limit. **This follow-up adds no primary credit.**

## What the larger limits allowed

This separate Linux check raised the response limits from 100,000 rows and 32 MiB to 2,000,000 rows and 512 MiB. Every verified response exceeded **both** original limits. Each matched the reference row count, typed multiset including duplicates, and isolated blank-label count. Each stock worker reported a timeout. Those attempts supplied no complete body for a typed check. They remain unresolved.

The follow-up used TripleLight #766. The frozen study used #762. Each of the eight assignments used a fresh worker with one attempt and no retry. The second request reversed the order of the policy and interface combinations. Both policies used the same executable per interface and retained the original query budget.

N left policy overrides unset. V requested the [same ten settings](../wdbench-guard-coverage-01/facts.json), including paid-pivot chains, anchor products, sideways information passing, path factoring and disjoint proofs. No path-reducer override or plan trace was enabled. This selected comparison cannot identify which operators ran, attribute the result to one setting or limit, estimate speed, or establish broader coverage.

## Public replay

Run `python3.12 -IBS replay.py` and `python3.12 -IBS test_replay.py` with the standard library. Check `SHA256SUMS` against an independently retained release digest first.

In `outcomes.tsv`, `skipped_check` counts failed transfers without a typed check. The last two columns count verified responses over each original limit. The zeros for stock describe an absence of verified responses. They reveal no result sizes. The uniform outcomes apply to both selected requests.

The public replay checks the four aggregates against the published table digest and reproduces the rows above. Restricted review checked the eight assignments and their transfer and answer commitments. The aggregates cannot authenticate the private inputs or reparse discarded response bodies.
