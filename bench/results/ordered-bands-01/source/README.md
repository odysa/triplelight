# Tied prefixes in ordered path joins

A weighted packer can combine complete sort keys. It still rebuilds the output order after a failed streaming check. This experiment asks two narrower questions. Can the join finish each tied prefix directly, including late inversions? Does a dense rank histogram help when the outer factor has many more rows than complete rank pairs?

## Offline checks

Start in this directory. CPython 3.12 and 3.14 work with the standard library and assertions enabled. The [guarded study](../../ordered-groups-05/guarded/source/README.md) supplies the [pinned shared files](guarded.sha256). Set `BAND_GUARDED` to its absolute `source` directory only when testing a separate installation.

```bash
python3.12 -IBS -Werror verify.py
python3.12 -IBS -Werror test_replay.py
python3.12 -IBS -Werror driver/test_driver.py
```

The first command works with a shallow checkout and no Git invocation. It reconstructs both six-file changes, the source fingerprints, all 73,976 synthetic triples, 12 queries, 179,577 ordered rows and the twelve ARQ byte commitments. It checks a second factor-based model against materialized order, the predicted counters and 610 worker assignments. The tests reject modified inputs and simulate the complete private driver with processes and sockets disabled.

For a full local clone containing [the pinned base](revisions.json), verify the original blobs and the recorded tables together. Omit `--repository` for shallow CI. The `--exhaustive` option adds the bounded two-group model checks.

```bash
python3.12 -IBS -Werror verify.py --repository "$(git rev-parse --show-toplevel)" \
    --measurements ../measurements --historical --exhaustive
python3.12 -IBS -Werror test_replay.py --measurements ../measurements
```

[Replay](replay_tables.py) reconstructs the 14,640 per-call commitments in schedule order, including the diagnostic and timed worker streams. It checks graph-derived answer hashes, typed row counts or HTTP receipt fields, exact traced counter sequences, duration totals, throughput and fourteen report hashes. `--historical` also requires the archived [row commitments](history/receipts.json). Canonical row hashes use sorted JSON keys, numeric CPU seconds and rates, LF endings and sorted reference rows. TSV quoting has no effect. The [receipt ledger](history/receipts.json) retains only hashes and counts for the two private worker tables. The public data omit process identities, raw bodies, absolute times and paths. The private seals detect drift but cannot prove the provenance of an executable.

## Source identity and failures

The base is `f81b2a0388d8c4965bda80ebb66141f4fbb8d17a` from #786. Both compressed patches are independent diffs against that commit. The [measured source fingerprint](history/source02.pin) covers 612 inputs. The measured [bands.patch.gz](bands.patch.gz) already contains the weighted and guarded comparators. Apply that one file to a clean base. The [initial draft](history/first.patch.gz) is archival.

| Revision | SHA-256 of uncompressed patch | Uncompressed bytes | Git tree after application |
| --- | --- | ---: | --- |
| Initial | `a7d7ba914de93547fb8dadc6104f568cffb0f10fa353c4d47666c2fdecd94bbc` | 85,897 | `b047f7304484db9cd8d874f84047a27d418f0bde` |
| Measured | `f232524f97fbf311bad4d60c51fdb7655b2d38b85f42094d0b5a2c3636627660` | 85,918 | `5fd19d11f55a9dfdaaf3664d939852829b8bbb7e` |

[revision.py](revision.py) opens the [base proof](base.json.xz) in memory. It checks the Git tree with unrelated directories represented by their tree IDs, applies every hunk to the six included base files, checks the before and after blob prefixes and recomputes both resulting Git trees. It also applies the earlier guarded patch to the same preimages and recovers the earlier 612-file source fingerprint. Five of the six applied files then differ. The outer projection module and both benchmark helpers are unchanged relative to that guarded build. A shallow check uses recorded SHA-256 values for untouched sources. The full Git check reads the public commit and rehashes every one of the 612 inputs, with lazy fetching disabled.

The initial draft passed formatting and 24 focused tests. Clippy rejected the indexed scatter loop with `needless_range_loop`, exit 101. It supplied no timings. The only revision was the loop in `project/lanes/mask.rs`. The measured code enumerates the same packed slice and checks cancellation at the absolute index `start + offset`. The verifier enforces this exact edit.

- [Recorded exits](history/checks.tsv) include the failed lint and measured build, formatting, checking, Clippy, tests and structure checks. The measured structure check retained one known finding.
- [Rust coverage](history/rust.tsv) records 24 focused passes per revision and 773 passes with 15 ignored in the measured executor suite. Cases cover hidden order, repeated positions, cancellation, capacity, the dense threshold and dispatch.
- [W3C outcomes](history/w3c.tsv) keep all 353 tests under each of five configurations. All reached the existing 352-pass floor. All five failed `cast/cast-decimal`. The base label is the baseline configuration of this QA run. A passing floor is insufficient evidence of full SPARQL conformance.

## What changes in the join

```mermaid
flowchart TD
    A[Admitted factors, endpoint hits and lexical ranks] --> Z{Guarded order check}
    Z -->|accept| Stream[Stream ordered groups]
    Z -->|decline| T[Weighted packing]
    A -->|T and S| T
    A --> C{B or D and inner fits 128 positions}
    C -->|capacity exceeded| T
    C -->|fits| O[Order the two factors]
    O -->|B or ineligible D| Sort[Comparison order]
    O -->|eligible D| Dense[Stable outer rank scatter]
    Dense --> G{Leading outer prefix}
    Sort --> G
    G -->|one complete key| Direct[Emit directly]
    G -->|several complete keys| Q[Stable partition by inner prefix]
    Q --> Drain[Drain in lexical order]
```

For the alternating order `(g,a,h,b)`, the outer factor supplies `(g,h)` and the inner factor supplies `(a,b)`. The output exposes `(g,a,b)`. Within a fixed `g`, the traversal visits increasing `h`, then ordered inner positions. Stable partition by `a` preserves `(h,b)` order in each bucket. Draining buckets by `a` restores the full order. Equal endpoint hits retain the product of their witness multiplicities. Coalescing is limited to adjacent projected rows. Sorting by the whole inner key first can move a repeated visible value across an intervening row. [The model](model/model.py) exercises that counterexample and the 127, 128 and 129 position boundary.

The implementation retains its lexical, representability and layout guards. The inner capacity bounds the number of buckets. It gives no constant bound on queued records within a tied prefix. A single long tie can buffer much of the result. Output expansion and transfer still scale with result size.

## Experimental boundary

Use the [fresh run instructions](driver/README.md) and [registered comparisons](driver/intent.json). Both synthetic cohorts informed the design. B and D used the partition route on eleven cases and recovered on `tightwide`. The [independent predictions](model/predictions.tsv) give zero direct emissions throughout this panel. Queued and peak live counts are predictions. The trace establishes activation only for the diagnostic calls. The bounded model covers 46,620 assignments with two groups per side, fixed small bag templates and up to four columns. It cannot establish correctness for arbitrary SPARQL queries.

Offline packaging verified the original source archive, binary hashes, twelve raw Jena replies, phase seals, assignments, sixteen private tables and complete summary. The historical report retains 13,397 slower matched comparisons and 8,917 slower block totals across overlapping contrasts. These counts are descriptive and correlated. The comparison uses opt-in selectors in one build, one snapshot and one boot. Neither a default change nor a claim about natural workload prevalence follows.
