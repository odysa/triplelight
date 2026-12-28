# Secondary HDT comparison for WDBench

All 16 additional answer references agreed in each of the six full sweeps. The 96 comparisons cover 16 distinct query identities. The three embedded and three HTTP sweeps reuse those identities.

| Per sweep | Query identities |
|---|---:|
| Assigned | 2,658 |
| Matched in the registered primary analysis | 1,236 |
| Completed with the original unverified label | 16 |
| Incomplete | 1,406 |
| Post hoc HDT agreements among the 16 | 16 |

The registered primary results, eligibility decisions and performance populations are unchanged. All 1,252 completed answers per sweep have agreement evidence when the two disjoint checks are viewed together. The incomplete outcomes remain in the denominator. Their observed failure categories are retained in the receipt.

## Evidence and limits

The HDT evaluators used the same mapped graph and comparison conventions as the study. The first panel supplied two answers with 8,484 rows and retained one row-limit refusal. The second supplied fourteen answers with 328,318 rows. The panels used three and ten controls respectively. One first-panel answer recurred as a second-panel control and receives credit only once.

The comparison used query identity, row count, a typed multiset digest that preserves duplicates, and the blank-label count under the isolated-v1 convention. The 16 references total 336,802 rows and 454 blank labels counted separately within each answer. This convention permits at most one distinct blank label per row. The result establishes agreement of recorded signatures under that convention. No response bodies were regenerated and no more general blank-node comparison is claimed.

## Verification

Run `python3 check.py` to check the sealed summary and aggregate identities. The command `python3 check.py SUPPLEMENT FIRST_REGISTRATION SECOND_REGISTRATION` additionally reconstructs the reference commitment from the original HDT supplement and the two public registrations in panel order. The checker sorts complete reference tuples by query digest before hashing. It skips controls and requires the retained refusal.

The full checkout includes the [supplement](../../wd-hdt-witness/supplement.json), [first registration](../../wd-hdt-pairs/registration.json) and [second registration](../../wd-hdt-witness/registration.json). The parent check script uses all three.

This receipt contains aggregate commitments only. Verifying the six recorded answer streams independently requires the restricted campaign evidence. The private replay checked those streams against the registered inventory and confirmed the original score's replay report before comparing the supplementary tuples.
