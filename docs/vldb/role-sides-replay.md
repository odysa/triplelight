# Carrying direction in the map type

The [registered comparison](https://github.com/odysa/triplelight/blob/d1f1bb28c8ada59db4bd6e5a75ec5b916bb7646c/docs/vldb/role-sides.md)
changes only where the worker obtains its traversal direction.
Each [cursor](https://github.com/odysa/triplelight/blob/695cc7f39f6cc77c58f9f61bd36651e020e91e82/bench/vldb/unified/hybrid/reach/search.rs)
belongs to exactly one endpoint map until retirement. Fixing
`BACK` in the element type therefore selects the same order for
every later read, even if the last paired step is about to retire
the cursor. This argument needs separate maps. It does not
justify changing order within a suspended cursor.

```text
Stored       map -> cursor -> private order -> open and resume
Specialized  typed map -> cursor with fixed order -> open and resume
```

## Comparison

On the [width inputs](role-front-replay.md), every one of 96
non-clock answers agreed field by field. Both workers also passed
the graph formulas. Each worker evaluated 48 trials per guard,
summing to 520,896 answer occurrences and 34,368 per-trial peak
records per guard. The 12 triple streams, 24 rebuilt images and
96 requests were byte-identical across workers. The 24 build
summaries agreed after excluding load, build and persistence time.

These are one-way hub requests without aliases. Paired searches,
overlap tests and refusal recovery are outside this denominator.
The captured register and aligned peaks exclude the enclosing
cursor. They cannot establish the change in type size.

On the registered 64-bit Rust 1.100.0 build, a cursor loses
one three-word order. The following widths in bytes distinguish
the register that owns the cut from the borrowed cut. Each
occupied key and cursor pair adds 16 bytes to the cursor entry
below. For the common fallback with more than 128 owners both
guards still use the separate pause and hash map.

| Maximum axis | Implicit stored | Implicit specialized | Borrowed stored | Borrowed specialized |
|---|---:|---:|---:|---:|
| 1–32 | 384 | 360 | 368 | 344 |
| 33–64 | 392 | 368 | 376 | 352 |
| 65–128 | 408 | 384 | 392 | 368 |
| Over 128 | 432 | 408 | 432 | 408 |

The specialized executable grew from 17,135,904 to 17,225,200
bytes, an increase of 89,296 bytes. File length and type size
measure different resources. No break-even claim about allocated
bytes, code residency or elapsed time follows.
Bucket count, control bytes, heap allocations and unused capacity
require separate measurements.

## Replay

```sh
python3 -B -m unittest docs.vldb.test_role_sides_width
python3 -B -m docs.vldb.role_sides_width "$SPECIALIZED" "$STORED" --pack sides-width.json.gz
python3 -B -m docs.vldb.role_sides_width sides-width.json.gz borrowed-width.json.gz
```

The [checker](role_sides_width.py) strips only `ns`, `open_ns`
and `prepare.ns` from each answer for the paired comparison.
It also verifies the full pinned answers including clocks, with
the same deterministic gzip protocol as the control. Input and
build checks require raw directories and are reported only where
available. An archive contains answers alone. The aggregate
digests hash the canonical JSON map from each basename to its
SHA-256, using clock-stripped JSON only for the build summaries.

| Digest | SHA-256 |
|---|---|
| 132 raw input and image files | `96d1218739e63dc6d1dc63e6976113d63624b93d0bf89b661f48ba3bb5d1556d` |
| 24 build records | `c94105448880759a9a94e6d995625ee80de90e7140b2bb18695ad958be90acec` |
| 96 specialized answers | `b79dd6f2085850881712844a548ad4f6fc411b1e0eb89b3406829245e5b89f42` |
| Specialized gzip bytes | `799496562d312eaf4ff4b2bd9bd87383be06607a8eb1576decd5fa49b64ac813` |
