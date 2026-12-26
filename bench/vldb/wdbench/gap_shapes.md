# W1 primary answers by path shape

This offline view joins the four [W1 slots](gap_roster.py) in collection order
to the [original path census](../../../docs/vldb/wd-funnel/README.md).
Use the independently published roster digest. From the repository root, with
Python 3.10+ and the public replay inputs available, run

```sh
set -- "$RUNS/A-ids.json.gz" "$RUNS/P-ids.json.gz" "$RUNS/P-http.json.gz" "$RUNS/A-http.json.gz"
python3 -B -m bench.vldb.wdbench.gap_shapes "$@" --roster "$ROSTER" --roster-sha256 "$LOCK" --output "$FRESH"
python3 -B -m bench.vldb.wdbench.gap_shapes "$@" --roster "$ROSTER" --roster-sha256 "$LOCK" --check "$REPORT" --sha256 "$SHA"
python3 -B -m unittest bench.vldb.wdbench.test_gap_shapes
```

Use a new path for `FRESH`. For replay, `REPORT` and `SHA` identify the published
shape report. The tool checks [gap_pack](gap_pack.py), the external W1 roster
and the [primary comparison](gap_compare.py) before grouping. The output
commits to the roster, primary answer report and every label inventory. A
primary conflict or issue keeps the report and returns 1. Invalid evidence or
different report bytes return 2. The dry tests use synthetic outcomes only.
No query text, RDF terms, store or running worker is required.

## Reading the tables

- `tables.all` and `tables.families` cover all 2,658 assignments per slot.
  Each status vector follows `status_order` (A IDs, P IDs, P HTTP, A HTTP).
  Missing status keys mean zero. Every incomplete attempt retains its raw
  reason, including timeouts, OOM, memory refusal and output caps.
- Both `ids` and `http` compare A to P, even though HTTP ran P first.
  Each vector gives matches gained, matches lost, completions gained and
  completions lost. A completion can be a match, mismatch or unverified
  answer. Match changes use only the 1,249 isolated V3 primary references.
  The report checks each change list against the primary comparison.
  `changes_or_conflicts` gives the IDs, site details and four statuses for
  any such change or answer or count conflict. The primary report retains
  failure-to-failure transitions and all pairwise fingerprint checks.
- In `tables.c2rpqs.partitions`, each axis separately totals 539 cases.
  The corresponding `paths` tables total 660. Written trees preserve
  repetition and site order, with anonymized predicate letters starting
  over at each site. Demand labels combine distinct written binding
  classes within one case. The [frozen algebra](../crj/classification/freeze.py)
  supplies lowered operators and endpoints and a historical cohort with
  selected controls. A dash denotes an absent label. Lowering can change
  the number of sites. The join uses case IDs only.
- `overlapping` groups can share cases. Each group counts a case once even
  if it contributes several `sites`. The pooled `shape_demand` groups
  require both attributes on the same site. For example, `p/q*` occurs
  463 times in 447 cases, with 298 single-bound and 161 dual-bound sites.
  Avoid adding case counts across these groups.
- The prefix product screen counts four independent and nine by-key
  cases. It excludes the coupled case. The anchor product screen counts
  eight cases. Their union covers 21. The separate projected reverse-star
  screen covers 182 cases, including ten forced by earlier delivery limits.
  The ten historical CRJ observations come from a separate earlier probe.

All screens are descriptive. Written demand uses the original mandatory
atom order. Historical eligibility cannot establish current runtime dispatch
or explain a change causally. The tables make no latency or speedup claim
and include no post-hoc supplementary grades.
