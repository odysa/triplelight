# Verified IRI membership and subject access

**The repaired build returned 648 exact disk answers in 666 attempts.**
The other 18 requests used `GRAPH`, which the disk CLI rejected in every
configuration. Each returned code 1 and empty stdout. The JSON grader
records those outputs as invalid. The same query failed in 18 of 666
separate EXPLAIN processes, with the [same diagnostic](../iri-semantics-01/evidence/graph-error.txt).
There were no other discrepancies.

All 18 modes used one build and the same 37 [synthetic cases](../iri-semantics-01/evidence/cases.tsv)
over 99,004 triples. The reference checks the full sequence of typed
bindings, including multiplicities and omitted variables. An independent
scan of the generated graph checks the reference. Aggregate results alone
cannot expose every possible object substitution.

[Two N-Quads checks](dataset.tsv) exercised another interface. Stock and
the repaired build with unset, ID, postings and ordered seeds all returned
the empty named-graph result on the default-only input. Adding four quads
in graph `x:A` with objects B, A, A, Q yielded exactly two rows, A then B.
The duplicate quad contributes one triple and Q fails the filter.
These 10 exact answers stay outside the disk score.

## What changed in the reads

With `TL_IRI_IN=ids`, the three subject access options activated on
the **same ten joins**. Each emitted 139,782 rows over 23 driver chunks. The table sums
EXPLAIN counters for those ten cases. It counts frame visits, including
repeated visits across chunks and cases.

| Subject access | Frames read | Projected | Fully decoded rows | Read calls | Bytes read |
|---|---:|---:|---:|---:|---:|
| Span decode | 1,227 | 0 | 314,112 | 97 | 525,673 |
| Masked decode | 932 | 0 | 238,592 | 89 | 442,188 |
| Masked gather | 932 | 600 | 84,992 | 89 | 442,188 |

The mask skipped 295 frame visits. On `merge_constant` it **increased**
read calls from 15 to 16 despite reading fewer bytes. Gather kept the
masked read pattern, extracted 69,120 matches directly and fully decoded
the remaining 332 frames. Read counts describe the reader's requests.
They do not measure physical device traffic or establish a speedup.

[Per-mode coverage](coverage.tsv) and [all 45 subject-access events](access.tsv)
retain the other controls. Ordered seeding kept 14 of 15 payload joins
on merge and activated gather on ten. Object-by-object postings kept
six on merge and activated gather on five. Activation here requires a
merge and at least 4,096 distinct driver keys with no repeats. The
separate fence option declined all 124 chunks in its 56 plans. The
verifier compares seed and payload choices to the [earlier panel](../iri-semantics-01/),
and checks jump and fence counters against the earlier ID-filter controls
where those options activated. Each SELECT and EXPLAIN ran in a separate
process. Only EXPLAIN supplied route evidence.

## Offline verification

Keep [iri-semantics-01](../iri-semantics-01/) alongside this directory
or pass `--sibling DIR`. Run here with standard-library Python 3.12 or
3.14. The second command also checks the published patch digest.

```sh
PYTHON=python3.12 sh verify.sh
PYTHON=python3.14 sh verify.sh --patch ../iri-lanes-01/second.diff
```

- [verify.py](verify.py) checks the [dependency hashes](sibling.sha256),
  rebuilds the graph and oracle, runs six graph and rejection tests,
  reconstructs both acquisition inventories and regrades every answer.
  Use `--extract NEW_DIR` outside both packets to retain the generated
  fixture, answers, plans and original Python drivers.
- [calls.tsv](calls.tsv) uses one row per mode and case. The two processes
  had equal return codes. Answer IDs and plan fragments refer to the
  sibling dictionaries plus [extensions.txt](extensions.txt). Dashes
  encode missing output. Recorded microseconds restore the plan bytes.
  [schedule.txt](schedule.txt) restores the CLI driver's final block and
  specifies every setting, including `TL_SUBJECT_ACCESS`. For a new
  acquisition, use the [earlier setup](../iri-semantics-01/REPLAY.md)
  with the repaired binary as `E` and the drivers extracted here.
- [frames.py](frames.py) predicts all 16 subject-access counts from the
  fixture. It assigns sorted IRI ranks, forms 256-row PSO frames and
  includes both ends of each fence interval to preserve split runs.
  Within chunks of up to 8,192 keys, each pull takes up to 16 selected
  frames, grouping adjacent reads up to 20 KiB. The finite model assumes
  valid V5 inputs with the recorded ordering. Projection requires one
  predicate, consecutive subjects, a strict lower fence and at most 16
  bits per object offset. [audit.py](audit.py) checks every event,
  including the conservative byte allowance. For these queries the slot
  width equals distinct variable names plus COUNT expressions. Summed
  allowances in `bytes` are accounting estimates. RSS was not measured.

The acquisition SHA-256 inventories cover 2,791 disk and 24 N-Quads
files. The replay uses original digests for private stderr. It cannot
recover omitted log text or attest which binary ran. See
[second.diff](../iri-lanes-01/second.diff) for the build patch.
Recorded build pin (SHA-256)
`3194757edbff31f56a2c4d68f3fd0a76c2645925ae7e116c629179f87e4ebbe8`.
