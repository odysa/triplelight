# WDBench intent and path audit

Offline replay covers **2,658 distinct intents per schedule**. The four
[original runs](../../crj-corpus-meeting.md) independently match the same
1,211 typed bags. The [six later runs](../three-results.md) have 1,209
matched IDs in common. Each column of [intents.tsv](intents.tsv) after
`observer` is a separate schedule. No timings or new execution results
enter this audit.

```mermaid
flowchart LR
    subgraph Before
        A[Run receipts] --> B[Per-run scores]
        C[Lowered sites] --> D[Observer cohorts]
    end
    subgraph After
        E[Pinned syntax] --> F[Written paths and endpoint demands]
        F --> G[Join by frozen case ID]
        B --> G
        D --> G
        G --> H[Per-intent reasons and shape counts]
    end
```

## Reconcile the denominator

The original GCP `n2-highmem-4` with zonal SSD ran the
[derived graph](../../crj-corpus.md) of 1,253,567,798 triples. The worker
had four Rayon threads, 6 GiB cache, a 1 GiB query budget and 12 GiB cgroup.
Limits were 60 s, 100,000 rows and 32 MiB. The original control, meeting and
observer revisions were `8627e703`, `83c9f768` and `25b1457a`. Later base
and integrated policies both used `ed33705a`. Full engine revisions, source
hashes, family splits and raw reasons are in [summary.json](summary.json).

| Run | Verified | Timeout | Worker OOM | Memory limit | Row cap | Byte cap | Blank node |
|---|---:|---:|---:|---:|---:|---:|---:|
| Original IDs control | 1,211 | 6 | 0 | 751 | 645 | 1 | 44 |
| Original IDs meeting | 1,211 | 4 | 0 | 752 | 646 | 1 | 44 |
| Original HTTP control | 1,211 | 4 | 0 | 752 | 116 | 531 | 44 |
| Original HTTP meeting | 1,211 | 3 | 0 | 752 | 116 | 532 | 44 |
| Later IDs base | 1,209 | 10 | 0 | 751 | 643 | 1 | 44 |
| Later IDs integrated | 1,214 | 7 | 0 | 748 | 644 | 1 | 44 |
| Later HTTP base | 1,211 | 5 | 0 | 752 | 116 | 530 | 44 |
| Later HTTP integrated | 1,215 | 4 | 0 | 748 | 116 | 531 | 44 |
| Owned base | 1,210 | 11 | 58 | 752 | 582 | 1 | 44 |
| Owned integrated | 1,214 | 10 | 57 | 748 | 584 | 1 | 44 |

`unsupported` groups the last four columns under **this execution and
comparison protocol**. Each cell preserves the reason after a slash.
Only a worker OOM counts as `oom`. `timeout` stands alone. Other execution
errors would retain their raw reason under `error`. Every run has zero
other errors, `mismatch` and `no_reference` among the applicable outcomes.

The [typed bag scorer](../rescore_full.py) assigns `verified_match` only
on independent fingerprint equality. Of the 1,211 original matches, 1,065
have Jena evidence and 146 use independent HDT evidence. Counts alone
remain incomplete. `no_reference` requires a complete typed bag. Availability
is tracked separately in `reference` even on failures. There are 1,219
ordinary reference IDs, one separate normalized blank-node reference
(`c2rpqs/526`) and 1,438 without a reference (`-`).

## Read the path inventory

[sites.tsv](sites.tsv) identifies each written path by case and one-based
atom position. The [source grammar](../injection/grammar.py) preserves
sequence, direction, alternatives, repetition and label equality. Predicate
letters start over at `p` for each site. The 660 `paths` and 539 `c2rpqs`
intents supply 660 and 648 sites respectively. [shapes.tsv](shapes.tsv)
covers all 73 trees. The leaders are `p/q*` (463 sites), `p*` (439) and
`p+` (90). There are 12 `p/q+`, seven `(p|q)+` and zero standalone
`^p+` sites. Case counts overlap across shapes. `active_overlap` counts
cases containing the shape and any observed eligible batch.

- Written demand uses constants (`fixed`) and variables supplied by earlier
  mandatory atoms (`bound`). Other variables are `new`. There are 765
  single-bound, 468 dual-bound, 63 unbound and 12 diagonal sites.
- Of the 468 dual-bound sites, 454 include a constant. For the 14 with
  distinct bound variables, the preceding variable graph separates four
  endpoint pairs outright (`independent`) and nine after fixing one other
  variable (`by_key`). One stays coupled. Separately, the [anchor screen](../anchors/scope.py)
  identifies eight cases with 16 independent anchored components. These
  static product opportunities can overlap binding classes. Execution
  depends on join order, actual bindings and budgets.
- [Lowering](../../../bench/vldb/crj/classification/classify.rs) can introduce
  intermediate variables or leave only triples. The 1,319 lowered sites
  include 21 with two bound variables, including ten simple plus and seven
  simple star sites. The independent observer recorded 280 decisions in
  240 cases. Only ten cases qualified, nine `p+` and one `p*`. The latter
  was `c2rpqs/234`, written as `p/q*`. Nine of ten had verified results in
  the control. A dash under `observer` means no recorded decision. Written,
  lowered and observed events align by case only.

## Verify locally

Run from the repository root with Python 3.10+ and the standard library.
The first two commands verify public receipts and the pinned site table.
The last command recomputes the table from the [five private source
files](../../../bench/vldb/wdbench/README.md) and compares all output bytes.
Use `--output NEW_DIRECTORY` to write a separate copy.

```sh
python3 -m unittest docs.vldb.test_wd_funnel
python3 -m docs.vldb.wd_funnel
python3 -m docs.vldb.wd_funnel --source "$WDBENCH"
```
