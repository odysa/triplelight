# Stop revisiting the rest of a finished row

This is a prospective four-arm control for the [ordered guard](role-guard-order.md).
All arms use the same selected representatives, payers and cursor clocks.
The reference schedule retains independent reverse cursors, pays complete
rounds for Paired and Meeting, and retires each outer cursor after the
last use of its class. There is no eager settlement or deferred opening.

```text
Before     arrival -> first generation for every owner -> next literal test

After      arrival -> update last, discovery and meeting evidence
                   -> first generation for demanded owners only
           next test -> if forward is exhausted and suffix is long
                        scan reached owners to pay exactly the suffix
                     -> otherwise test the next selected pair
```

The two changes have separate switches. They address different costs.
The first removes stored evidence that no test can use. The second
removes tests once the forward evidence is complete. Neither changes
the search events.

## Narrowing the first-generation map

Let F have the set of all demanded target classes as its domain of
interest. R uses all source classes instead. Use the original factor
dictionary, including classes whose first occurrence is in the past.
Discard zero-weight inputs when building it, as for ordinary selection.
A positive arrival is tested against that fixed dictionary. Only a
matching owner needs an entry in the direct-hit map.

Every direct check names a class in that dictionary. Each such class
therefore retains exactly the same first generation. Update the current
list generation on every end, and its last observed literal on every
positive arrival, even a rejected one. Discovery of continuations and
literal meeting tests also use all arrivals. Thus each decision and
each advance agrees by induction. At every instant the map is the
restriction of the old one. Each cursor saves exactly the number of
distinct reached owners outside its opposite factor, which can be much
smaller than the number of rejected registrations.

For example, take edges $5\to1,3,4$ and $9\to4$ in one predicate and
demand $(5,3)$. Owners of 1 and 3 agree. Marks emits 1 and 4 from 5.
A forward cursor proves 3 on the arrival of 4. Suppressing that clock
update would delay the proof to the list end.

## Accounting for a suffix without testing its pairs

Include a first positive-weight ID of each class. For star only, remove
original diagonal mass before the search and add active diagonal mass
to the scalar. A class pair has a unique payable selected pair if its
residual mass is positive. To see this, let $a,b$ be the two initial IDs.

* If the path is plus or $a\ne b$, pay on $(a,b)$. Other representatives
  may appear in this cell but none is payable.
* For star with $a=b$, positive residual mass requires a distinct ID on
  at least one side. Promote the second target $b'$ when available,
  otherwise the second source $a'$. Pay on $(a,b')$ or $(a',b)$
  respectively. A first ID occurs in exactly one class on each side,
  so neither class can require another promotion for a different
  collision.
* For a zero residual there is no payer. Equality alone never proves
  plus. A nonempty return path can prove it.

Consider an outer selected source $x$ and a cut before the remaining
selected targets. If its forward cursor is exhausted, it decides every
remaining nonidentity test by the direct-hit map alone. A reached
owner's first generation is strictly older than the current generation
after the final list end. No remaining test opens, advances or inspects
a reverse cursor. No generation, literal set or meeting changes. The
same is true at the start of a promoted source's row if its previous
occurrence exhausted the cursor. Test for this *before* its first target.

Scan the exhausted map. For each reached owner belonging to the target
factor, determine the payer above from the existing selection metadata.
Add its residual mass once if its source ID equals $x$ and its target
position is in the suffix. Compare positions in selected order even
when input IDs are unsorted. A promoted $x=a'$ cannot collect payments
of its class's first row. It can collect precisely the original
collision with $b=a$ when the target had no second ID. The initial
star identity there was skipped. Omitting this payment loses real mass.
The unit test with weights $3,2+5$ and target weight $2$ would return
only the diagonal 6 instead of 20.

These payments are exactly the successful payable tests of the
unvisited suffix. Every omitted nonidentity test would have counted
as reuse. Every omitted identity would have counted as no test.
Retire the cursor at the same final outer boundary as before. By
induction over boundaries the aggregate and all retained states
survive unchanged. Reverse-only traversal is excluded, including when
retirement is disabled. Its physical loop can group by reverse class,
as discussed in the [order audit](role-guard-order.md).

Use this rule only under the worker's overflow precheck, with all
factor products and sums known to fit. Otherwise preserve the original
order and checked operations. A budget refusal has no answer. Retrying
requires a fresh state and an explicit new attempt. The theorem compares
successful executions at sufficient budgets.
Earlier aggregate settlement would require subtracting any prepaid
cells before this calculation. That variant is outside the comparison.

## Charges

Let $L$ be remaining selected target slots, including identities.
Let $C$ be usable capacity of the first map. Fold only if $L>C+1$.
There is at most one identity because a selected ID occurs once.
Hence more than $C$ nonidentity tests disappear. Scanning all occupied
entries costs at most $C$ entry visits. This compares two logical
counters. A physical scan can still visit empty buckets, and reading
the table can require more bytes or time than testing the suffix.
With $X$ paid forward events and $P$ promoted sources, extra closed-row
lookups number at most $X+P$. Only check after an explicit test that
advanced F, or before a promoted row, with more than one slot left.

Use the measured append-only capacity curve for the forecast. It is
0, 3, 7, 14, 28 and continues doubling. It is not an API guarantee.
The narrowed map never crosses a larger threshold. If the rule fires
with the old map it therefore also fires with the restricted one.
When a check finds exhaustion but cannot fold, the remaining length
only decreases, and there is no more forward work in that row. This
gives the same number of extra closed-row lookups with either map.
Comparing peaks assumes the same fixed factor/selection state, no
additional logical records for folding and the same admission policy.
At each corresponding exposure the narrowed map is no larger. No RSS,
allocator, speed or disk bound follows.

## Frozen forecast and replay

The control is the corrected G14 ordered schedule. This [packet](../../bench/results/role-prefix-panels/fold.json)
extends the [G14 forecast](role-guard-forecast.md) on the same 26 ordinary
and 20 supplemental panels. Cross six projections, four policies and
both path forms. There are 2,208 settings per arm, with 1,248 ordinary
and 960 supplemental settings. Hold positions and retirement on.
Exclude the separate G14 collision fallback. The four G15 arms are
`selected`, `narrow`, `fold` and `combined` in that order.

```sh
python3 -B -m unittest docs.vldb.test_role_fold
python3 -B -m docs.vldb.role_fold
python3 -B -m docs.vldb.role_fold "$parent_of_snapshot_folders" > forecast.json
cmp forecast.json bench/results/role-prefix-panels/fold.json
```

The first two checks use only the repository. The last two require
the original sorted row files and Rust with the registered capacity
curve. Use the same snapshot paths and hashes as for [guard orders](role-guard-forecast.md).
No measured worker or compressed image enters the calculations.
The model enumerates every slot of the unchanged control and chooses
cuts by estimated capacity. At each cut it sums the *literal suffix*
with the independent payer definition instead of scanning owner keys.
A separate replay takes each pivot's advancement counts and simulates
FIFO lists, discovery state, admission of demanded owner keys and
temporary alias exposure. It uses the frozen G10 row model for both
Marks and Stream, which have equal logical events but can retain
different pending aliases. A promoted forward class stays live until
its final selected row. Reverse-only peaks are maxima over isolated
reverse classes in their preserved request subsequences.

In Python call `variants(receipt[family][panel])` from
[role_fold.py](role_fold.py) for each `panels` or `extras` entry.
Keys are (projection, policy, star as 0 or 1). Each value maps every
arm to (control fields, fold fields, independent suffix details).
`cells` counts explicit paying tests, including failed ones. `pairs`
counts explicit nonidentity tests. `slots` also includes skipped
identities. `credited` counts positive paid cells in folded suffixes.
`amount` records their total residual weight. `hits` is all scanned
first-generation entries. `capacity` counts usable slots. Both exclude
extra lookup checks. `tested` counts all positive registrations including
repeats when narrowing is on, and `rejected` counts registrations outside
the demanded dictionary. `peak_records` is the simultaneous logical
high-water mark, including temporary identity aggregation.

Expected work over the ordinary panels follows. Every arm pays
859,395,126 search events. The extra dictionary checks can greatly
outnumber the saved pair tests. A registration rejection need not save
a distinct live entry.

| Arm | Explicit tests | Rows folded | Slots skipped | Hits scanned | Usable slots | Positive credits |
|---|---:|---:|---:|---:|---:|---:|
| Selected | 305,616 | 0 | 0 | 0 | 0 | 0 |
| Narrow | 305,616 | 0 | 0 | 0 | 0 | 0 |
| Fold | 195,212 | 8,800 | 110,404 | 22,776 | 35,808 | 7,256 |
| Combined | 154,200 | 11,808 | 151,416 | 13,608 | 35,712 | 10,868 |

Both folding policies add 24,268 closed-row lookups. Narrow and
combined test 780,994,170 registrations and reject 780,229,384.
The supplemental panels pay 11,222,217 events each arm. There the
combined policy drops 338,028 tests to 328,799 by skipping 9,241
slots, including 12 identities. These are forecasts on the exact
registered inputs. Narrow and combined predict lower peak records
in 1,128 of 1,248 ordinary and 456 of 960 supplemental settings,
tying the rest. Fold alone predicts no peak change. Every claim about
agreement with a future worker requires its own receipt.
