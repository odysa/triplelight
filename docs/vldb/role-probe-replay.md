# Verifying ordered comparisons and schedule reads

The original forecasts price [Clipped and Safe](role-regret-profile.md)
and two [selective layouts](role-selective.md). Each leader supplies
a query to a small ordered search tree. One physical hit can take
several comparisons. One recorded comparison can require several
separate table reads.

```text
before   leader frequencies -> comparison sums
after    leader frequencies -> ordered pivots -> endpoint and interior counts
                           \-> byte addresses -> reads, total and distinct bytes
         each worker reply -> check both -> restore Finger -> compare frozen run
```

## Independent address trace

The [decoder](role_probe_book.py) follows each equality and gap in
the [raw frequencies](../../bench/results/role-prefix-panels/regret-calls.json.gz).
It computes row offsets by summing preceding lengths. It reads bytes
from an exact table with a pinned digest. The live campaign check
also requires the table to occur in the named executable. Compact
archives instead bind the executable digest in every plan, and the
decoder regenerates the immutable data or reads the same named bytes
from disk. The decoder does not import the worker or its checker.

On a suffix containing at most two candidates use the known boundary
price. Otherwise a rank at either end of the initial suffix contributes
one comparison to `lookup.comparisons`. A rank strictly between them
contributes one to `lookup.probes`, including a previously issued
interior rank. For Clipped the terminal left or right result uses
at most two endpoint comparisons. With a scheduled tree, reaching
that same key or gap can involve interior ranks first. Changing only
the old probe count would misprice those paths.

Safe reads a two-byte root index and a five-byte record per visited
node. The selective searches can reject a shape with no lookup or
read a one-byte code that directs them back to Clipped. A positive
code selects a tree. Aligned reads its two-byte directory at entry
and on each nonempty right descent, then four bytes per visited
node. Dense reads a three-byte directory and a three-byte node at
each step. The verifier visits only the branch taken. A terminal
equality needs no child directory. A zero child index can be valid.

Total bytes count record width on **every** path traversal, multiplied
by its exact frequency. Distinct bytes are the union of the addressed
records in the same table over a specified set of requests. Those
records are disjoint or identical. Both quantities exclude operand
loads, instruction fetch, cache behavior and allocator costs.

## Two different denominators

The first table tests every rank span through 128 once at every
equality and gap, irrespective of attendance in an experiment.
There are 8,001 spans and 722,757 test inputs. All comparison
prices satisfy their registered pointwise deadlines.

| Rule | Scheduled | Comparisons | At endpoints | Table bytes read | Distinct bytes |
|---|---:|---:|---:|---:|---:|
| Clipped | 0 | 5,305,176 | 1,429,512 | 0 | 0 |
| Safe | 722,757 | 4,839,374 | 637,370 | 25,642,384 | 88,972 |
| Aligned | 660,621 | 4,941,192 | 810,850 | 23,726,017 | 63,693 |
| Dense | 660,621 | 4,941,192 | 810,850 | 28,084,777 | 49,745 |

The second table is a replay of **779,210,832 leader lookups over
1,248 ordinary requests**, including empty suffixes and early
decisions. No new data or runtime observations enter this table.

| Rule | Endpoint | Interior | Total comparisons | Table bytes read | Distinct bytes |
|---|---:|---:|---:|---:|---:|
| Clipped | 653,493,932 | 72,929,796 | 726,423,728 | 0 | 0 |
| Safe | 651,513,990 | 170,112,390 | 821,626,380 | 3,286,579,182 | 788 |
| Aligned | 651,043,586 | 125,824,224 | 776,867,810 | 648,310,716 | 227 |
| Dense | 651,043,586 | 125,824,224 | 776,867,810 | 760,459,708 | 198 |

The order reverses. Assigning equal weight to every rank and gap
favors Safe. The actual frequencies favor Clipped, with no table.
Even the **larger** selective encoding reads fewer bytes per ordinary
stream. It needs 63,700 stored bytes against Dense's 49,751. Only
a few hundred distinct bytes are referenced on these inputs. That
concentration gives no guarantee for another ordering or another
graph. The 960 supplemental requests give 8,505,894 calls and
6,156,084 comparisons for all four rules. Safe addresses 897 bytes
there, repeatedly reading 42,521,000 bytes. Neither selective layout
reads a table byte there.

## Reproduction

Run from the project root. All generated tables are deterministic.

```sh
python3 -B -m unittest docs.vldb.test_role_probe_book
for arm in clipped safe aligned dense
do
  python3 -B -m docs.vldb.role_probe_book "$arm"
done
```

For a full [receipt replay](role_probe_native.py), pass `g23` for
Clipped, `g24` for Safe or `g25` for both Aligned and Dense. Point
`ROOT` and `FINGER` at the corresponding archive and the G17 archive.
Use the published SHA-256 values of both `index.json` files.
For example, run the following with the G25 archive.

```sh
python3 -B -m docs.vldb.role_probe_native g25 "$ROOT" "$FINGER" \
    --manifest "$MANIFEST" \
    --reference-manifest aeade0b80646b1da357e6e318f6b9a734fb558ce703abac02741fc905673a674
```

With an uncompressed launch directory omit its manifest. The
`--partial` option checks every completed attempt under that
directory. It never declares a complete campaign. Optional
`--tables DIR` reads `safe.bin`, `aligned.bin` or `dense.bin`
from the given folder instead of rebuilding them.

A complete check binds all 46 images and query packets, the
requested policies, positive or reflexive closure, and every
recorded outcome. It compares the raw forecast against each
lookup field and table record total. Only after those checks
does it restore the earlier comparison counters, remove the
verified table receipt and rerun the independent Finger checks
on direct evidence, masks, folds, decisions, records and bytes.
It compares both selective layouts pairwise as well. Timing fields
are excluded. Unordered Meeting probes may differ within the
[previously checked bounds](role-overlap.md), and the report lists
every difference from Finger. The receipts expose aggregate
charges. Actual CPU load addresses and ordering are unobserved.
