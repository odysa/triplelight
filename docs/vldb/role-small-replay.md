# Verifying the compact register at simultaneous cuts

The compact campaign changes one field layout on the same inputs
as [Finger](role-lineup.md). The [peak model](role-small.md)
precedes the measurements. [This checker](role_small_native.py)
reads each request, worker reply, exit status and verdict in both
arms. Neither the driver's verdict nor the control's largest
table by itself supplies the alignment oracle.

```text
Original SPO -> count eligible and missing demands -> register size
             -> simultaneous cut ledger          -> both combined peaks
Compact reply -> verify dispatch, headers and combined peaks
              -> restore old header charges -> Finger and Leaders checks
Original Finger reply ----------------------> paired structural comparison
```

## Controls

The compact worker source is `ddefb5d39539837e1625949ccd6fc0e40bd3f8fb`,
registered at `d62c1cb98ee3ab3f14c1428eae0c3a9dd4d422cf` against forecast
`4541120293140c1b32196486147079824b49605f`. There are 2,208 requested
attempts in 92 panels. Replay the original Finger half of the preceding
4,416-attempt campaign as the matched control. Require all 46
original images and packets, both path forms, six projections and
four policies in their registered positions. Complete sealed replay
authenticates every panel, including the unused Dynamic files.

Recompute the maximum nonempty plus missing owner count across
both endpoint factors. For up to 16 owners the expected direct
field shrinks from 48 to 16 bytes. For 17 through 128 keep the
old width. Beyond 128 keep both the 16-byte clock and the direct
hash tables. An unopened cursor has no field charge. Decode the
setup buffer and the cut ledger indexed by live cursor count.
Reprice both combined maxima before translating anything. The
wide fallback uses the map-inclusive columns. In particular a
replay that adds separately valid header and table maxima fails
on sixteen ordinary capacity checks.

Remove the two new rank fields only after proving both their JSON
types and exact values. Restore Finger's independent selection
charges. Require identical minimum arrivals, alias skips, issues,
comparisons, setup moves, folds, starts, events, records and masses
through the [existing ordered verifier](role_lookup.py). Compare
every remaining leaf between the two releases, excluding three
duration fields. An unordered Meeting probe count may differ
within the [overlap envelope](role-rank-replay.md). Preserve every
such pair by panel and slot. A difference on any other policy
or counter fails the replay.

The combined charge includes selected buffers, live direct fields
and table payloads. It omits other storage including cursor queues,
enclosing struct padding and allocator costs. No time claim follows.

## Replay

Supply the two archive roots and their independent manifest
SHA-256 values. Omit a manifest only for its corresponding raw
campaign directory with the pinned worker and launch files.
`--partial` supports development checks of a growing raw compact
campaign. The complete preceding control is still required.

```sh
python3 -B -m unittest docs.vldb.test_role_small docs.vldb.test_role_small_native
python3 -B -m docs.vldb.role_small_native "$COMPACT" "$ORDERED" \
  --manifest "$COMPACT_PIN" --reference-manifest "$ORDERED_PIN"
```

## Observed cuts

All 2,208 compact requests completed and agreed with the independent
answers. The [audit](../../bench/results/role-prefix-panels/small-audit.json)
preserves the 48 ordinary Meeting probe-count differences. There were
none on the supplemental requests. Every other non-clock field outside
the specified accounting changes reproduced the Finger control.

| Requests | Price | Lower | Tied | Compact sum B | Saved B | Reduction |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 1,248 ordinary | Occupied | 1,248 | 0 | 310,333,872 | 205,312 | 0.0661% |
| 1,248 ordinary | Capacity | 1,144 | 104 | 441,868,544 | 201,984 | 0.0457% |
| 960 supplemental | Occupied | 704 | 256 | 37,970,192 | 39,008 | 0.1026% |
| 960 supplemental | Capacity | 704 | 256 | 63,435,808 | 39,008 | 0.0615% |

Each sum adds separately measured request maxima. It is a weighted
description of the panel, with large traversals receiving more weight
than short ones. It cannot estimate the peak of a concurrent workload.
The useful information is how rarely a smaller register moves the
combined bill by much. Discovery storage and fixed selection often
dominate. A setup maximum can erase the entire reduction. Keep this
as an opt-in ablation.

From the repository root, replay the archived and pinned pair.

```sh
d=bench/results
old=aeade0b80646b1da357e6e318f6b9a734fb558ce703abac02741fc905673a674
new=83153c86a93b7d2e34dc1d631e6d774698cc84660ab59564b13431fd3869c29f
python3 -B -m unittest docs.vldb.test_role_small docs.vldb.test_role_small_native
python3 -B -m docs.vldb.role_small_native "$d/role-recovery-v12" "$d/role-recovery-v11" --manifest "$new" --reference-manifest "$old" | cmp - "$d/role-prefix-panels/small-audit.json"
```
