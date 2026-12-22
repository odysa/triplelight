# Two masks with a shared search boundary

This is a **pre-run forecast** for 46 fixed weighted products,
independent of any measurements of the new implementation.
The [packet](../../bench/results/role-prefix-panels/implicit.json)
commits 2,208 predictions in the same six projections, four schedules
and two path forms as the [earlier compact trial](role-small.md).
It uses only the earlier raw replay of simultaneous table and
register cuts, selected owners and sorted ordinal maps.

```text
Before    sorted order -> prior, recent, literal and position   -> Finger probes
After     same order   -> seen, flags and literal               -> same probes
          same cuts    -> change only the header at each live k -> joint peaks
```

## Exact dispatch

Let $m$ be the larger of the two class counts, after zero weights
are removed and before promotions. Count a missing class for
dispatch even though it contributes no searchable minimum.
Use the same width for both directions.

| $m$ | Representation | Bytes per live cursor |
|---|---|---:|
| 0 to 32 | Two u32 masks and a u64 literal | 16 |
| 33 to 64 | Two u64 masks and a u64 literal | 24 |
| 65 to 128 | Two pairs of u64 lanes and a u64 literal | 40 |
| 129 or more | Combined hash guard plus separately priced first-hit entries | 16 |

The [two-mask proof](role-finger-state.md) keeps every
Finger comparison, including interior equality with an earlier
owner. With $S$ reached and $Q$ flags, $S\cap Q$ is the current
generation. $Q\setminus S$ records excluded unseen ranks.
Only minimum arrivals advance this boundary. Every positive
delivery advances the separate literal test on recent ranks.
At an end clear $Q$ alone. The fold reads exactly $S$.

The [tests](test_role_implicit.py) enumerate all four owner
labels through six positions, keeping only valid views. They
exercise direct tests including the equality boundary, list
ends, alias arrivals, high and low lanes, empty axes and width
transitions from adding just the missing owner. There is a
coverage gap in the measured-panel design. No frozen product
has maximum width 17 through 64. These tests and the model
exercise both intervening dispatch thresholds. No physical
result for those widths can be inferred from this packet.

## Prices and comparisons

Each packet line gives projection, schedule, star indicator and the
six integer fields named in the packet. A filter with no started
cursor reports zero `cursor_extra` regardless of dispatch.
For the remaining forecasts take the exact [joint envelopes](role-small.md)
over startup and all live cursor counts. This keeps the temporary
old selection buffers during growth separate from the table peaks.
At widths over 128 use both columns of the hash cost tape, which
include first-hit entries. The other widths use the mask columns.
Enclosing search objects, allocation overheads and elapsed time
are outside the price.

| Inputs | Attempts | No cursor | Wide hash | Lower occupied / usable vs Finger | Lower occupied / usable vs Small |
|---|---:|---:|---:|---:|---:|
| Ordinary | 1,248 | 0 | 0 | 1,248 / 1,144 | 0 / 0 |
| Additional | 960 | 48 | 16 | 896 / 896 | 192 / 192 |

In both comparisons all other attempts should tie. Every
ordinary product already uses a 16-byte header under Small.
The 192 improvements against Small all occur in the upper lane
band. Their occupied and usable peak reductions each sum to
99,840 bytes over separate trials. Of those 192, just 96 should
reduce the selection-only peak. As a separate reference,
the first-hit map can still cost less than these masks. Its
predicted occupied peak is smaller on 120 additional attempts
and usable peak on 24. These are payload comparisons across
identical search schedules.

Against both Finger and Small the expected traversal, verdict,
paid event count, owner setup, lookup transcript costs, table
payloads, rank widths and positive weighted answer remain fixed.
The header and aligned payload are recalculated in each arm.
For unordered Meeting tests require the earlier witnessed probe
envelope and preserve every observed cross-process probe change.
The probe order is not a planned treatment in this experiment.

```sh
python3 -B -m unittest docs.vldb.test_role_implicit docs.vldb.test_role_finger
python3 -B -m docs.vldb.role_implicit --generate > implicit.json
cmp implicit.json bench/results/role-prefix-panels/implicit.json
python3 -B -m docs.vldb.role_implicit
```

The [forecast generator](role_implicit.py) reads the pinned
[cut ledger](../../bench/results/role-prefix-panels/small.json),
checks both earlier price tapes and emits the predictions in
their original input order. Reconstruct those ledgers from the
raw SPO snapshots using the procedures linked above.
