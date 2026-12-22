# Pricing the ordered rank maps before traversal

This is a separate setup prediction for Dynamic and Finger. It
uses the earlier [threshold tape](role-threshold.md) unchanged.
The experiment pays for learning the sorted owner indices before
the first search on either side. A new mask position can displace
an existing rank in that order. The held literal and original
factor order must stay intact.

```text
Before   source and target factors -> encounter-order ranks -> first-hit mask
After    same factors -> sorted-to-original and original-to-sorted bytes
                      -> remaining ranks in sorted order -> original payer
Replay   SPO + packet -> class minima -> ordinal permutations -> exact prices
```

## Scope and charges

Ignore zero weights. A factor appends a rank the first time it
encounters a class. A repeated ID, an alias or an identity promotion
never adds a second rank to an existing class. The empty class counts
toward the limit of 128 ranks per factor, but has no searchable key.
On wider requests leave both maps unused and retain the earlier
combined hash path. Map maintenance here includes neither a lookup
inside a traversal step nor a change to the static weight product.

In the admitted layout, the original key may take any 64-bit value.
Keep a separate presence flag. Two byte maps fit beside the key
and presence flag in a 16-byte slot with eight-byte alignment.
The maps hold ranks 0 through 127. A byte can also encode 128 as
a past-the-end position. Never use an ID as a sentinel. The old
48-byte mask has room for this position in its padding under the
measured layout. These size statements require the actual compiler
layout check. They make no claim about allocations or peak RSS.

For each factor with $n$ present ranks, insert the original
ordinals one at a time into a sorted array of indices. Insertion
uses a binary lower bound over $[l,r)$ with midpoint
$l+\lfloor(r-l)/2\rfloor$. Compare keys once per midpoint. Charge
one move per shifted byte, one for inserting the ordinal and one
for saving each inverse ordinal after sorting. Exclude sentinel
initialization. No sorted ID copies, comparison cache or early
exit on an already sorted prefix is assumed.

### Exact price

Write $a_i$ for the rank of the $i$th encountered key among all
present keys, starting at zero. Of its $i$ predecessors exactly
$b_i=|\{j<i:a_j<a_i\}|$ are smaller. The insertion shifts
$i-b_i$ indices. Thus moves total $2n+\mathrm{inv}(a)$ per
factor. The [audit](role_lineup.py) computes $b_i$ from a bitset
of earlier ordinals. It never sorts by moving these bytes.

To price comparisons, start with $i+1$ possible gaps and target
gap $b_i$. A binary comparison leaves the first $\lceil w/2\rceil$
gaps or the last $\lfloor w/2\rfloor$ among $w$ remaining gaps.
Adjust the target relative to the retained block. Count until one
gap remains. For each insertion the depth lies between
$\lfloor\log_2(i+1)\rfloor$ and $\lceil\log_2(i+1)\rceil$.
Increasing keys attain every lower bound and decreasing keys
attain every upper bound. At $n=128$ these are 649 and 769
comparisons per factor, alongside 256 and 8,384 moves.

Sorted endpoint IDs alone give no smaller worst case for the
projected factors. Make $n$ disjoint complete two-by-two products
under a single predicate with disjoint source and target ID sets.
In every block pick one high source ID and one high target ID for
the factors. Place the other source and target below all selected
IDs, in any desired relative orders. The two sources in each
block have identical successors and empty predecessor lists. The
targets share predecessors and have empty successor lists. This
works for the joint and separate equivalence classes. Each side
can therefore induce any permutation of owner minima even when
the selected IDs are sorted. For the Raw projection the minima
are the encountered IDs themselves.

## Independent experiment

The [raw observer](role_lineup.rs) recomputes the two sets of
classes and emits encounter permutations, retaining no RDF term
or original identifier. The [ledger](../../bench/results/role-prefix-panels/lineup.json)
stores the nonempty ordinal sequence and total class count per
factor for Raw and grouped projections. Check its two widths and
wide fallback against every registered threshold run before
using the prices. Both projections retain the same root keys
across plus and star. The non-Raw projections differ only in
which neighbors they deliver.

Each row covers one complete policy block, combining Forward,
Reverse, Paired and Meeting, plus and star, and six projections.
The columns count a single setup per request for either Dynamic
or Finger. Inversions measures the shifted bytes. Reordered counts
requests with at least one inversion. Wide cases issue no sorted
map operations.

| Group | Jobs | Wide | Reordered | Present entries | Inversions | Comparisons | Moves |
|---|---:|---:|---:|---:|---:|---:|---:|
| Ordinary | 1,248 | 0 | 560 | 39,072 | 19,440 | 93,376 | 97,584 |
| Additional | 960 | 16 | 80 | 26,992 | 280 | 125,568 | 54,264 |

Combining these comparisons with the pre-existing threshold prices
gives 2,732,456,578 for Dynamic and 732,348,112 for Finger on
ordinary inputs. The admitted additional schedules give 9,839,088
and 6,281,652. The shifts and writes remain separately priced.
These totals omit the costs of preparing a mask, probing a hash
table and interpreting the maps. They cannot predict elapsed time.

**Rejection changes meaning.** In Leaders a checked ID is rejected
when its owner is absent from the original demand. In the two
ordered modes, the demand shrinks with every first registration.
Charge a rejection on each checked minimum that issues no new
registration. A successful comparison on a previously reached
interior rank can still count as a rejection. For admitted jobs
the new count is minimum deliveries minus first registrations,
779,146,366 ordinary and 8,470,406 additional. It exceeds the
previous count by 677,630 and 176 respectively. Wide jobs retain
their old counters. Aliases still advance the cut at no registration
charge. Neither definition qualifies as a count of wrong answers.

## Replay

The tests independently insert into a byte array and reconstruct
the inverse map for every permutation through size eight. They also
check both width-128 extrema and an admission refusal caused solely
by an empty class.

```sh
python3 -B -m unittest docs.vldb.test_role_lineup
python3 -B -m docs.vldb.role_lineup
python3 -B -m docs.vldb.role_lineup "$ROW_ROOT" > lineup.json
cmp lineup.json bench/results/role-prefix-panels/lineup.json
```
