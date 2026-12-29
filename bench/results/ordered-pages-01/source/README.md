# Selecting pages of an ordered join

When a query returns only 32 rows, how many other occurrences must the join order? On the accepted path the implementation identifies the two complete sort keys at the boundaries. It emits the requested portions of those tied runs and sorts only the strict interior. Repeated witnesses and a hidden order field make the distinction between sorting and projecting important.

## Replaying the source

Run these checks in this `source` directory with CPython 3.12 or 3.14. The default verifier needs only the standard library and the files here. It never starts an engine. Assertions must stay enabled.

```bash
python3.12 -IBS -Werror verify.py
python3.12 -IBS -Werror test_replay.py
```

To check a full local Git history and link the measured source to the adjacent recording and [guarded reference inputs](../../ordered-groups-05/guarded/source/README.md), add the following options. Omit `--repository` in shallow CI.

```bash
python3.12 -IBS -Werror verify.py --repository "$(git rev-parse --show-toplevel)" \
    --measurements ../measurements --guarded ../../ordered-groups-05/guarded/source
```

[revision.py](revision.py) uses a compressed [base inventory](base.json.xz) containing the six edited files, source digests, Git blob IDs and unopened subtrees outside the build inputs. It applies each patch independently in memory, checks old and new hunk coordinates, compares context byte for byte and recomputes all three trees. The shallow check relies on the recorded SHA-256 values for untouched files. The optional full check reads the original commit object and all 612 source blobs. It disables replacement objects, network protocols and lazy fetching. Working tree changes do not affect the comparison.

The [measurement link](verify.py) checks the two binary digests, original driver inventory, source and archive commitments, registered order, stage seals and input inventories. The [recording replay](../README.md) covers graph, reference answers, traces and timings separately. The [fresh driver](driver/README.md) includes isolated build and acquisition instructions. Its portable input adapter permits independently regenerated guarded inputs with the original byte commitments.

## Exact source and previous failures

Base commit `a32935266b2dd45a19705d61f82cba5309238ea2` has tree `3a5ba839e708ac9701dbf78977c2f8cae34792a5`. Apply **only [rank-pages.patch.gz](rank-pages.patch.gz)** to that base. The measured change edits six existing files and adds `project/lanes/mask/page.rs`. Each intake includes the earlier experimental ordered-join implementation. The seven-file overlays are cumulative alternatives.

| Intake | Raw bytes | SHA-256 of the uncompressed patch | Resulting Git tree |
| --- | ---: | --- | --- |
| [First](history/intake01.patch.gz) | 116,665 | `7ff99269ab009c95843511cac337b6d4dbd5055b0ed21db3e31f7eb96d5bf69a` | `07a7034877c7458edd159a862912ccc1b393052d` |
| [Second](history/intake02.patch.gz) | 116,750 | `8db475f01e1018da93915a2b21953d556447dbd6d57390fc89bec8a7993aa723` | `f4d9ca55f8e5cd5b9ee939e177490951b8b19836` |
| [Measured](rank-pages.patch.gz) | 117,227 | `3e17d83ff8c5e559b3a96e38f98f6fde769ce010a273b7896699f5543aa42976` | `b4b269f9409fd2d58715c234fe8b7dea38f7fe9d` |

The measured [source fingerprint](history/source03.pin) is `d4d3315e38f6a952d1f92543bec2aa905241165a429187f143b9ced1119f5c83`. It covers 613 files. [The revision ledger](revisions.json) identifies each postimage and the two unchanged bench helpers. Packaging matched the complete recorded source ZIP, staged source files, both release binaries and copies, build log and [registered command](history/build03.cmd) against [their commitments](history/receipt.json). A digest links files. It cannot independently attest that a compiler created one from the other. The archive omits executables, private paths and original logs.

1. The first intake passed six focused tests. Clippy rejected a constant-size `chunks_exact` loop in a test, exit 101. The next intake changed that loop to `as_chunks` with an explicit remainder check.
2. The second passed six focused tests and Clippy. The structure check failed with two new findings, exit 1. `Output` and `Page` depended on one another. A test also changed `MaskBuilder.rows` from outside its owner.
3. The measured intake uses a module function to construct and emit the page. The bad-mass check now belongs to the page module. Seven focused tests passed. The structure check passed with one known finding remaining. Only this intake supplied campaign results.

See [recorded exits](history/checks.tsv), [executor cases](history/rust.tsv) and [W3C outcomes](history/w3c.tsv). The measured executor run passed 780 cases and ignored 15. The focused cases overlap the full suite. The W3C configurations labeled base, mask, binned and page-rank all passed 352 of 353 tests. **All four failed cast/cast-decimal.** Passing the 352-test floor leaves that failure unresolved. Base denotes a configuration of the QA build. The W3C records do not certify activation of this path. [checks.py](checks.py) rebuilds the private manifests from statuses and [retained hashes](history/other-hashes.json). It checks the recorded outcomes without rerunning the tests.

## What the experiment tests

```mermaid
flowchart TD
    S[Terminal slice over ordered projection] --> E{Page selector and guards}
    E -->|inactive| O[Ordinary bounded ordering]
    E -->|enabled| P[Factor bridge and lexical ranks]
    P --> M{Occurrence masks fit}
    M -->|decline| O
    M -->|admit| H[Count prefixes for boundary keys]
    H --> T[Clip tied boundary occurrences]
    T --> I[Order strict interior and emit page]
    H -->|invalid count or layout| O
```

A bit represents one inner occurrence, including duplicate witnesses. A histogram groups reachable occurrences by the next sort column inside the current prefix. The two ranks share that count while they share a prefix. For an inner-owned column, word-level carries accumulate separate counts for the inner positions. Once the two keys are known, equal keys yield one clipped run. Distinct keys delimit the occurrences whose ranks must still be ordered. Identical complete keys must project identically. The hidden key can change the projected sequence.

The guard requires a suitable raw-ID join, a terminal slice with limit 1 through 4,096 and compatible rank and projection layouts. At most 128 inner occurrences fit. The factors, masks, dictionary ranks and histogram storage still consume memory. Histogram passes can revisit the outer factor. A refusal can pay for speculative work before ordinary ordering. The 129-position case exercises this refusal.

The [registered intent](driver/intent.json) compares A, the ordinary configuration, with R, the full opt-in path, and S, an independent repetition of R. All three use the same modified binary pair. R/A includes the bridge and any refusal costs. S/R is a sham control. There is no separately built main arm or comparison with older clip, transfer and remap variants. Only traced diagnostic workers establish activation. The embedded timer traverses raw IDs and excludes serialization. HTTP includes loopback connection and response transfer. The first and second passes share a process after startup. OS cache state is uncontrolled.

[Page commitments](history/cases.json) come from 12 earlier full ordered ARQ answers and a separate factor expansion of 73,976 triples. The 179,577 reference rows include every occurrence. Pages are derived slices. Jena did not run the page texts. The sampled windows miss all five late inversions. Five stress windows expose those inversions. The [provenance](history/provenance.json) records the earlier inputs. This synthetic sample supports no conclusion about natural frequency or enabling the path by default.
