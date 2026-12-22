# Independent changes to sampled cycle interiors

At [registration](../../study/fixtures/turn-points.md)
`3a504799985de58cd7e32aae9854683a086d96ba`, all **154 of 154 stages**
completed between 02:29:58 and 02:30:51 UTC on 2026-12-22.
The [18 generated](turn-generated.jsonl) and
[four training](turn-training.jsonl) graphs each had one construction
and six private workers. Each worker independently reached all five
states and checked a complete reference stream in its requested
order after each change. All **660 strict comparisons** and all
132 restored image checks passed, with no retries or missing cases.
Every measured transition matched the [independent cycle oracle](../../study/fixtures/turn_oracle.py),
including repeated stores and unique changed lines. Canonical source
files retained identical hashes. The 187 Rust tests included all
permutations through length eight and literal all-order checks on
4,096 relations. These are structural diagnostics on repeated inputs.

## Training

Changing every group from Posting to Subject cuts SPO packed reads
by 74.76%, 78.21%, 72.09% and 73.04%. SOP has the same absolute
changes. With only one predicate PSO on citations also benefits.
All nine of these cases already win at **one scan** after charging the
round trip, including one invalidation per changed payload line.
The other 15 orders lose before considering any move cost. The sums
over six orders all regress when every scan uses Subject. Arbitrarily
reversing even-numbered anchors also loses to the better uniform
orientation in each of the 24 cases.

Changes in nominal packed scan bytes follow. Positive values are
regressions. See the [full records](turn-training.txt) for absolute
charges and break-even repetitions with and without invalidation costs.

| Graph | SPO | SOP | PSO | POS | OSP | OPS | All six |
|---|---:|---:|---:|---:|---:|---:|---:|
| Ontology | −29,018,632 | −29,018,632 | +3,518,664 | +32,537,296 | +32,537,296 | +32,537,296 | +43,093,288 |
| Citations | −144,723,304 | −144,723,304 | −144,723,304 | +162,099,000 | +162,099,000 | +162,099,000 | +52,127,088 |
| Compact | −122,945,464 | −122,945,464 | +33,561,912 | +137,705,912 | +137,705,912 | +137,705,912 | +200,788,720 |
| Expanded | −405,463,120 | −405,463,120 | +86,194,872 | +454,675,824 | +454,675,824 | +454,675,824 | +639,296,104 |

Citations PSO drops from 182,220,104 to 37,496,800 packed bytes.
This is still 2.56% above the [unrestricted visitor](slots.md), which
can materialize and sort that whole predicate. The improvement from
the [prior +398.40% gap](universal-points.md) costs writes and no
additional retained orientation bits in Subject mode.

## Movement and memory

One outward Posting → Subject switch changes almost every slot
field. The following counts use actual changed fragments, counted
with multiplicity in bytes. Several writes may affect one line.
All dirty lines are relative to 64-byte aligned column bases. T is the
sum of both uniform moves including temporary traffic and restoration
to Posting. I is 64 bytes per changed line over both moves. The
final column gives the saving for one SPO replay after paying T+I.
The registered scan heap traffic is identical across orientations.
Opening and separate restoration verification are excluded throughout.

| Graph | Fields | Stored B | Dirty lines | T | I | Net SPO B |
|---|---:|---:|---:|---:|---:|---:|
| Ontology | 71,492 | 690,112 | 2,374 | 16,347,424 | 303,872 | 12,367,336 |
| Citations | 352,799 | 3,521,328 | 13,093 | 81,805,432 | 1,675,904 | 61,241,968 |
| Compact | 299,688 | 2,973,608 | 11,122 | 69,486,776 | 1,423,616 | 52,035,072 |
| Expanded | 1,001,785 | 9,950,208 | 39,133 | 230,777,976 | 5,009,024 | 169,676,120 |

The next table charges **all four forced moves** including the Even
detour, excluding scans. The vector allowance covers the image, 16 MiB
reserve, mixed tags, a visited map and dirty-line measurement. Tags
are released on leaving Even. RSS includes opening and validation in
the same process. Independent reference generation and auditing
peaked separately at 631,144,448 resident bytes.

| Graph | Four moves B | Four dirty costs B | Tags B | Peak movement vectors B | Total allowance B | Peak worker RSS B |
|---|---:|---:|---:|---:|---:|---:|
| Ontology | 30,647,552 | 616,704 | 8,944 | 18,192 | 17,093,977 | 3,178,496 |
| Citations | 153,263,600 | 3,395,968 | 44,104 | 89,848 | 18,045,783 | 5,554,176 |
| Compact | 130,184,216 | 2,884,736 | 37,464 | 76,320 | 19,435,961 | 7,094,272 |
| Expanded | 432,114,112 | 10,143,296 | 125,224 | 255,344 | 28,997,969 | 16,760,832 |

## Counterexamples and an exploratory batch

The [generated receipts](turn-generated.txt) keep all 108 per-order
cases. Subject has 35 lower, 16 equal and 57 higher packed charges.
After paying both uniform moves and invalidations for one scan, it
has 22 lower, six equal and 80 higher cases. All six empty comparisons
tie. Across six scans together, 15 graphs lose and three tie in packed
reads. Even never beats the better uniform mode per order.

The `short` graph consists entirely of singleton and two-element
cycles. Reversal changes zero fields. The physical inverse is already
direct, but the sampled query algorithm still walks both positions
of a two-cycle in Posting. Changing the read mode alone saves 4,248
bytes on SPO and the charged move pair costs 43,616 bytes. The first
win is at eleven repeats. A specialized short-cycle reader was not
tested. The `hot-cold` fixture loses 9,716,384 bytes across six scans
even before moves. In `all-gaps` the Subject move changes 504 of 512
fields in 4,040 bytes of stores to nine lines.

**Exploratory calculation after the registered run.** Suppose a caller
can group SPO and SOP scans into one Subject residency, adding PSO only
if the predicate is constant. Other scans stay in Posting. Charge the
two moves and line invalidations once. The resulting six-scan model
costs are 118,180,192, 288,474,672, 577,017,488 and 2,515,819,464
bytes for the four graphs in table order. They are 25.94%, 54.87%,
23.27% and 18.61% below always Posting. This combines individual
charges. A combined execution, an arrival-order scheduler and
physical transfer rates remain untested. Fresh separate processes
would each pay startup and movement independently.

```sh
for arm in generated training
do
    python3 -B study/fixtures/turn_points.py "results/staircase/turn-$arm.jsonl" |
        cmp - "results/staircase/turn-$arm.txt"
done
```

The metered worker SHA-256 is
`bf83f9477fcabf2c765b2963eabab8294b9255de6eedd86269b5e587b4b7da36`.
Generated and training ledger hashes are
`3d58b39c59816ffb448285733bd9d84b72e8c2cd2c9617cf08153c8df54ba67f`
and `20c13572e76887e3e572a96a76dd6f117151051d445f69b2df00cb02b16049e9`.
