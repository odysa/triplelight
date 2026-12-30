# Checks and accounting

The checked programs use integer RDF IDs and standard-library Python.
They count scalar operations and serialized advice bytes. Dictionary
construction, cache behavior, allocating output, validation, input index
storage and engine timing are outside the model.

## The advice payload

For h signals per group, k=⌈n/h⌉ groups and w=⌈log₂(h+1)⌉ bits per
count, [family.py](scripts/family.py) packs u=⌊64/w⌋ consecutive counts
per 64-bit word. Each such word has a separate 64-bit cumulative base.
The payload is 16⌈k/u⌉ bytes. The reader loads at most four advice words,
including the total from the last group if needed.

[compact.py](scripts/compact.py) targets n<2³². For kw≤64 it stores
⌈kw/8⌉ bytes, with implicit zero base. Otherwise each little-endian
64-bit word holds a p=⌈log₂(n+1)⌉-bit cumulative base and
u=⌊(64−p)/w⌋ counts. The payload is 8⌈k/u⌉ bytes. Unused bits are zero.
At most two fields are read, each a short packed value or one 64-bit
word. The second read can revisit the same field. Adding preceding counts
within a field has computational cost.

The payloads exclude wrappers, inter-file alignment and fixed public
parameters such as n, h and the chosen profile. Any input-dependent
selector must be charged. The proof grants free access to advice.
The following numbers count only additional scalar base probes.

| Signals | Page length | h | Compact bytes | Lower bound on worst | Plan worst | Plan mean, rounded up | Fixed digits worst |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 16 | 4 | 8 | 1 | 1 | 4 | 2.49 | 8 |
| 64 | 4 | 8 | 4 | 1 | 4 | 2.50 | 32 |
| 4,096 | 127 | 32 | 128 | 2 | 16 | 8.50 | 3,072 |
| 4,096 | 127 | 64 | 80 | **6** | 32 | 16.50 | 3,456 |
| 4,096 | 127 | 128 | 48 | 6 | 64 | 32.50 | 3,712 |
| 4,096 | 127 | 256 | 32 | 11 | 128 | 64.50 | 3,840 |
| 4,096 | 127 | 512 | 16 | 26 | 256 | 128.50 | 3,968 |
| 4,096 | 127 | 1,024 | 6 | 87 | 512 | 256.50 | 4,048 |

The lower bounds allow arbitrary advice of the stated size. The fixed
digits column uses the same number of bits at predetermined positions.
[The general table](expected/bounds.json) records equation (2) of
[THEORY.md](THEORY.md) with c(q) rounded down to eighths using integer
arithmetic. At 80 bytes it gives three. [The rational certificate](expected/discount.json)
strengthens **only that entry** to six. Similarly the original single-page
central bounds remain visible beside [the layer refinement](expected/layers.json).

For the weighted join the scalar plan's exact mean over full-page starts is

    (2M Σ_groups ⌊(q+1)²/4⌋ − (L−1))/(T−L+1),

where q is the size of each group. Sum min(i,q−i+1) over positions, then
both halves. Every pair except the first is used by M starts. The first
is used by M−L+1 and the terminal virtual pair needs no reads. The
implementation does not exploit data-dependent early exits. For example,
at 16 signals h=16 and h=8 both occupy one byte but allow worst costs
of eight and four. A two-byte layout with h=4 takes two reads even
though storing the sixteen bits directly suffices with no base probes.

## Cross-checks

* [check.json](expected/check.json) covers every word of lengths 1–6.
  Directly sorted PSO and POS data give full reference tuples. Each
  access path matched 873,306 B pages and 35,868 C pages. The legacy
  C counter covers divisible lengths. The implementation checks all
  lengths, as does the independent audit. A 45,056-triple fixture with
  134,221,824 logical B rows was checked on 2,338 additional pages.
  The reference built cumulative degrees without expanding that join.
* [compact.json](expected/compact.json) checks both ends of each group
  and samples both halves. At 64 outer slots it covers 37,044 full pages.
  [selfjoin.json](expected/selfjoin.json) covers 421,266 positive-degree
  self-join pages per access path, including the tail and diagonal matches.
* [controls.json](expected/controls.json) links the 315 finite-certificate
  requests to the 80-byte decoder on a deterministic input with 4,096
  signals. It reads the returned marker subjects to recover the block
  sums on both joins, for both slot and posting access. It also checks
  the high-probe decoder and the exact C signal frequencies.
* [result.json](expected/result.json) comes from an independent direct
  expansion and advice search in [audit.py](scripts/audit.py). It checks
  42,894 B pages, 89,670 self-join pages, 258 self-join digit identities,
  40 C optimizations, 5,200 schedules and 1,476 high-probe recoveries.
  [tables.json](expected/tables.json) checks the arithmetic of 75
  codec and width entries against the supplied receipts.
* [History](expected/history/) retains three distinct earlier outputs.
  Initial endpoint samples understated scan peaks. Group midpoints and
  transitions were added in the final checks. The first bounds table
  predated the compact codec. Both preceding versions used weaker
  rounding on the one-sum query. The verifier checks those differences
  directly against the earlier results.

## Exact small oracles

For n≤4, [oracle.py](scripts/oracle.py) partitions inputs by actual page
tuples. For each request on a possible advice class U, the minimum
depth is zero for a constant answer. Otherwise it is one plus the
minimum over signal coordinates of the maximum of the two subproblem
depths. Take the maximum over requested starts. Admissibility is
preserved under restricting U, so an exact set cover of the maximal
admissible classes minimizes the number of advice strings.
[The resulting masks](expected/oracle.json) use lexicographically
ordered bit vectors, with bit zero indicating the first vector.

| n=4, minimum messages | 0 probes | 1 | 2 | 3 | 4 |
|---|---:|---:|---:|---:|---:|
| One final sum | 5 | 4 | 3 | 2 | 1 |
| All marker sums | 16 | 6 | 3 | 2 | 1 |
| All B starts, length 1 | 16 | 7 | 3 | 2 | 1 |
| All B starts, length 4 | 16 | 7 | 3 | 2 | 1 |
| All C starts, length 2 | 16 | 4 | 1 | 1 | 1 |

[mean.py](scripts/mean.py) minimizes the sum of path lengths instead.
At each nonconstant split add |U| to the two child costs, sum over starts
with multiplicity and find the minimum over partitions with at most 2^s
classes. [Exact means](expected/mean.json) cover all budgets through
n=3, then 0, 1 and 4 bits for n=4. At n=4,L=4,s=1 the optimum is
199/129 and the mean lower bound is 15/43.
These counts describe the synthetic inputs only.
