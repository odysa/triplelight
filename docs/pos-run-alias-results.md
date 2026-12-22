# Directory projection can remove POS storage without an extra request

A tagged start row in the existing logical directory would
permit **967,045 B** of POS payload savings on the
[1,253,567,798-row V5 snapshot](pos-wd-holdout.md) while
keeping the logical request count unchanged and requiring
fewer payload bytes at every selected use. This reverses
the [zero result](pos-run-calls-results.md) for a model
that must read a local descriptor before reading the donors.
The gain is small, 0.000771 B per triple or 0.00366% of the
26,451,598,094 B six-file store.

With **only** the call constraint, the maximum displacement
rises to 463,604,276 B, 10.20% of the POS body. That placement
always requests more payload. Its worst reset pattern adds
**72,835,249,606 B** in a single full sweep. Request equality
is a poor guide to byte cost on this source.

## Conditions and exact choices

Use the [resident-address design](pos-run-alias-proof.md)
with logical POS payload order and one independent OSP read
per alias use. No local descriptor payload is fetched.
An alias still reads its complete donor interval and checks
the descriptor. Each nonempty predicate-object key receives a
complete scan. Compare with inline POS using identical reset
choices at every terminal-frame boundary. Both matched primary
limits of 262,144 B and 249,802 B give the same selections and
storage totals.

| Requirement | Aliases | Tagged field B saved | 8 B per alias B saved | 22 B per alias B saved |
|---|---:|---:|---:|---:|
| No extra requests | 419,100 | 463,604,276 | 460,251,476 | 454,384,076 |
| Also no extra bytes per use | 863 | 967,045 | 960,141 | 948,059 |

No multi-rank key could pay for a reference in both endpoint
modes. Of 1,935,431 offers, 1,516,331 therefore fail the
necessary singleton test. Each of the remaining 419,100
touches only keys whose rows lie entirely in that frame.
Thus every admissible subset preserves calls. All of these
candidates save stored bytes at all three metadata charges,
making both rows exact under their stated conditions.

Of the call-neutral ranks, 419,097 contain several keys.
Only 863 have cheaper donor intervals and none tie.
The 863 cheaper choices all contain several keys. They
strictly reduce payload on every affected scan that must
fetch the rank. Per-use protection is stronger than an
aggregate sweep constraint, so the smaller row does not
claim an optimum for the latter objective.

## Read effects of the two choices

| Choice | Terminal state | Donor calls | Donor B | Requested change B |
|---|---|---:|---:|---:|
| Calls only | Separate starts | 105,309,296 | 189,297,678,368 | +72,788,167,408 |
| Calls only | Retain every boundary | 419,100 | 754,632,281 | +291,028,005 |
| Protect each use | Separate starts | 211,456 | 189,854,976 | −47,273,280 |
| Protect each use | Retain every boundary | 863 | 775,963 | −191,082 |

Every donor call replaces one primary call. Each also
requires a descriptor check. The first two rows omit the
interior extremes. The best mixed reset for the call-only
layout still adds 243,945,807 B. Its worst case exceeds
even the separately started charge. The two endpoint rows
for the byte-protected layout attain its actual minimum
and maximum changes.

## What the directory assumption costs

The proposed format reuses the logical-order V5 length
field. The nominal storage comparison assumes a shared
resident OSP block table and the same immutable snapshot.
Duplicating even the 16 B location, length and CRC records
for its 4,896,750 ranks adds **78,348,000 B of memory**.
The resident side-table controls instead charge 8 or 22 B
of extra storage per chosen alias, with corresponding
resident payload. At 22 B the strict byte-protected layout
costs 18,986 B for these records. Any mandatory extra
lookup request per use restores the zero bound under
strict request neutrality.

The address model changes the file representation. It
requires its own version and integrity path. These are
offline results using exact donor-length totals recorded by
the existing journal. The journal omits physical start rows,
so this study cannot instantiate a store or validate row
contents. It measures neither CPU nor elapsed query time.
The current readers and production defaults are unchanged.

## Validation

The [receipt](../bench/results/vldb-pos-wd-v1/run-alias.json)
retains all configurations. The public synthetic V5 control
has 204 call-neutral aliases and 203 that also protect bytes,
saving 76,937 B at zero surcharge. Generated tests enumerate
all available subsets and reset patterns on 200 small cases.
A specific shared-rank control exercises the adjacent-key
matching. A case permitting two calls retains its restricted
50 B witness and 100 B upper bound. No such ambiguity remains
in either main configuration.

```sh
p=bench/vldb/packed_study
python3 -B "$p/run_alias_check.py"
PYTHONPATH="$p" python3 -B -m unittest test_run_alias test_run_alias_receipts
```

Use worker `3b2b05b220ee5c477167869759ac15a0905df1c3`
or its identical files with the [original private journal](pos-wd-holdout.md#reproduction-and-retention)
to recompute the main aggregates.

```sh
r=$(mktemp -d)
nice -n 19 python3 -B "$p/run_alias_worker.py" "$s/journal/frames.gz" "$r/alias.json"
python3 -B "$p/run_alias_check.py" --compare "$r/alias.json"
```

A single low-priority Python 3.14.5 worker on shared Darwin
arm64 recorded 47.29 s elapsed, 46.13 user seconds and
112,623,616 B peak RSS.
