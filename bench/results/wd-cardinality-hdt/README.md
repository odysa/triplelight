# WD2 independent cardinality registration

The fixed roster uses the [initial full-scan ledger](../wd-cardinality/README.md).
Questions are the pinned normalized `SELECT *` forms in corpus order.
The [method](../../../docs/vldb/cardinality/hdt.md) describes the independence
boundary, proofs and limitations. This registration contains syntax and
synthetic checks only.

| Family | All direct | Subject scan admits | Incomplete worker with known size | Of these, scan admits | Residual candidates | Historical typed controls |
|---|---:|---:|---:|---:|---:|---:|
| Single BGP | 280 | 280 | 74 | 74 | 0 | 2 |
| Multiple BGP | 681 | 578 | 146 | 126 | 20 | 6 |
| OPTIONAL | 498 | 290 | 164 | 143 | 21 | 6 |
| Total | 1,459 | 1,148 | 384 | 343 | 41 | 14 |

`registration.json` has SHA-256
`348243dee5081d8704251a0f13b029e0140748905dfb615ca3a2bc3b8e579c89`.
The focus is the 384 direct cases whose original main embedded ID outcome
was a row cap, byte cap or unsupported blank node with a reported size.
The subject pass receives all 1,459 direct questions, including every
rejection. The second pass receives all 41 remaining focus cases and 14
historical controls in original order. Within each family, select up to
two initial typed controls admitted as stars and up to four initial typed
controls rejected as stars. This keeps even a known unsupported algebra
control. No path family enters either pass. The scope was chosen after
inspecting completion status. A matching size alone leaves a failed
original request failed.

## Validation before reading the benchmark graph

`fixtures.json` records the synthetic 21-triple graph with shared and
role-specific terms, literals, language tags and a blank node. Python
explicitly enumerates 410 bags, including 384 seeded patterns. A final
constructed case has `4^32` solutions. Both Java methods run over all 411
inputs. The subject method agrees on 165 accepted counts and rejects 246
nonlocal shapes. The residual method agrees on 406 counts, refuses four
variable-predicate cases and reports overflow on the large product. The
subject method returns the exact large integer. Neither refusal is a zero.

The first plan assembly failed before any benchmark graph access. A duplicate
`controls` keyword collided with the control roster. The budget object was
renamed `limits`. The source of the failed Python step had SHA-256
`0451ccf3f08c7a6f548ccc4e79cd02b834f031aa14d265a25f6a0362430f827a`
and its private log had SHA-256
`664ead3cecff6ab41c3d72dd7fdd58a86cf02559898f9f7fdc6e3fd3f1a79b8f`.
The failed and both successful preparations emitted identical ARQ syntax
records with SHA-256
`db39f7a57d283042ad9f1088933f96fc479bca619ddcc98b3d180b47d67f81ea`.
Both complete registrations and the two synthetic captures reproduced
byte for byte.

## Replay

Use a fresh private `SCRATCH` directory and a pinned WDBench checkout in
`WDBENCH`. Set `TOOL` to the Jena tool directory containing the pinned
`lib/*.jar` files, `HDT` to the original HDT file and `INDEX` to the FOQ
directory with its receipt. Use OpenJDK 21.0.1, `javac --release 17` and
Python 3.11 or newer. Run at the repository root. The first block does not
open the benchmark graph or index.

```bash
set -euo pipefail
r=bench/results/wd-cardinality-hdt
shasum -a 256 -c "$r/SHA256SUMS"
python3 -B -m unittest docs.vldb.cardinality.test_hdt docs.vldb.cardinality.test_counts
python3 -B -m docs.vldb.cardinality.plan "$WDBENCH" "$TOOL" "$SCRATCH/registration" \
    --match "$r/registration.json" | cmp - "$r/registration.json"
python3 -B -m docs.vldb.cardinality.fixtures "$TOOL" "$SCRATCH/fixtures" | cmp - "$r/fixtures.json"
```

The second block uses read-only graph and index mappings. Keep the
diagnostic files private because failures may include input text or local
paths. Save the original directory even when any check fails.

```bash
umask 077
nice -n 10 python3 -B -m docs.vldb.cardinality.acquire \
    "$WDBENCH" "$TOOL" "$HDT" "$INDEX" "$SCRATCH/results"
python3 -B -m docs.vldb.cardinality.comparison "$SCRATCH/results" \
    > "$SCRATCH/results/verified.json"
```

Timeout and work refusals retain their stage and visit counters. Independent
replays can reach different wall-clock cutoffs. Compare numeric answers by
registered case and preserve differences in coverage. The `SHA256SUMS`
commitment covers the source and the two preflight files.
