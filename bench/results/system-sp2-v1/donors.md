# Reusing physical OSP frames on SP²Bench

**Perfect reuse still costs 29,998 extra payload bytes on the
existing shared layout.** Choosing a different subset changes the
answer. Two adjacent POS blocks would save 28 bytes together on a
full cold scan even though each loses in isolation. At a call price
of 64 byte-equivalents the optimal cold choice is all inline.

These are exact payload calculations on the [1,000,206-triple study](README.md).
The [proof and assumptions](../../vldb/sp2/donor-selection.md) define
what “cold” and “warm” mean. We have no wall-time result for the
optimal scheduler.

## Candidate completeness

The adaptive inline layout A occupies 17,788,846 bytes. The existing
AS layout occupies 17,716,215 bytes. The [probe](donor-prices.json.gz)
rebuilds and verifies both against their frozen digests. It enumerates
every exact whole-frame projection allowed by the 22-byte descriptor.
The 3,908 logical blocks admit 1,748 such projections. All candidates
are full 256-row blocks and each spans two complete OSP frames.

The independent enumeration agrees exactly with a separate native
build that unsets `TL_POS_CALL_BYTES`. That store occupies 17,542,109
bytes. It saves 246,737 bytes over A, with the same decoded POS digest.
Its six checks, Q5b and Q10 via HTTP, IDs and owned terms, all match
the original references. An earlier preflight passed a builder argument
twice and stopped before any build. The journal retains its graph and
release records. No timed query is attributed to that attempt.

## Complete OSP donors

Each fixed layout is scanned once. The Once column counts physical
donor frames needed by only one reference. Twice counts frames
needed by two. The last column assumes payloads fetched once in sorted
physical order, merging adjacent demands. The call price is 64.

| Descriptors | Once | Twice | Separate payload | Multiplicity bound | Unique payload | Calls |
|---|---:|---:|---:|---:|---:|---:|
| Existing AS, 1,232 | 46 | 1,209 | 198,675 | 99,338 | 102,629 | 17 |
| Unpriced, 1,748 | 426 | 1,535 | 609,753 | 304,877 | 402,283 | 73 |

On AS the multiplicity bound alone exceeds the 72,631 bytes saved
by 26,707 bytes. The exact unique payload exceeds that saving by
29,998 bytes. Charging 17 ideal reads raises the deficit to 31,086
byte-equivalents. Reading independently with the same price incurs
a 204,892 deficit. The unpriced build's 246,737 bytes of storage
savings incur a 160,218 deficit even with ideal batching.

## Two blocks on opposite sides of the writer's decision

For a cold, payload-only scan the [exact optimizer](donor-prices.json)
selects only the pair below. All frame numbers start at zero.

| POS | Selected by AS | Inline | Descriptor | Donors | Separate payload | Extra bytes alone |
|---:|:---:|---:|---:|---|---:|---:|
| 1,235 | No | 283 | 22 | 2,021 and 2,022 | 105 + 329 | 173 |
| 1,236 | Yes | 328 | 22 | 2,022 and 2,023 | 329 + 105 | 128 |

The two descriptors save 567 bytes and share the 329-byte middle
donor. Together they need 539 donor bytes. Their gain is 28 bytes
before the one call. Requiring selection from the existing AS subset
excludes the first descriptor and yields no cold improvement.
For all 1,748 candidates, independent selection would reject every
one in the cold condition, even at zero call price.

## Mixture of warm and cold donors

For the 64-byte call price, each table entry is the count of selected
references and expected savings in byte-equivalents against A. Both
policies may select any of the 1,748 exact projections. “Separate”
charges the unmodified reader's individual contiguous request for
each chosen descriptor on a cold scan. “Batched” gives the offline
scheduler ideal reuse. Both always read the POS payloads.

| Cold fraction | Separate | Batched |
|---:|---:|---:|
| 0 | 1,748 / 246,737 | 1,748 / 246,737 |
| 1/4 | 985 / 73,685 | 1,736 / 145,373.75 |
| 1/2 | 10 / 611.5 | 1,533 / 61,949 |
| 3/4 | 0 / 0 | 652 / 14,629.5 |
| 1 | 0 / 0 | 0 / 0 |

The [exact envelope](donor-frontier.csv) contains 165 breakpoints for
this batched model on the full candidate set. Each row starts a score
segment. At a boundary either adjacent line is optimal, with ties
resolved toward more storage savings. Beyond $63/67$ cold scans,
the all-inline policy is uniquely optimal. The fixed AS selection
breaks even at $72{,}631/103{,}717$ with ideal batching. These are
sensitivity parameters. No observed workload hit rate enters them.

## Strict logical order

A separate calculation forbids reordering. It only joins successive
logical POS blocks whose OSP start advances by exactly 256 rows.
With caps of 16 descriptors and 12,342 donor bytes per batch, the
first donor can be reread at each split or carried across the split.
All amounts below exclude POS payload bytes. The constant-key subset
omits 377 references whose donors cannot both provide the same
constant predicate and object under the checked physical lane tags.

| Existing AS scope | References | Separate bytes | Runs | Longest | Capped calls | Restart bytes | With carry |
|---|---:|---:|---:|---:|---:|---:|---:|
| All exact intervals | 1,232 | 198,675 | 23 | 404 | 91 | 107,900 | 102,629 |
| Constant key only | 855 | 114,931 | 23 | 334 | 68 | 62,716 | 59,935 |

These are structural opportunities before any runtime eligibility
failure. In particular, the subset excludes mixed-frame fallback.
Actual query execution can revisit a frame or stop early. The
[receipt replay](../../vldb/sp2/donor-selection.md#validation-and-limits)
also preserves the unpriced layout, the zero-call-price alternative,
and separate and batched optima on the AS candidate subset.
