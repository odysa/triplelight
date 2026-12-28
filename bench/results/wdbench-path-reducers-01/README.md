# Which path operators paid for themselves?

[Recompute the tables](records/README.md) · [Recover the exact trial tree](source/README.md) · [Exercise the revised operators](../../vldb/path-reducers/README.md)

Three selected long-running WDBench requests each admitted a different
specialization. The three controls measure exposure to unrelated changes
and to different prior work on the same worker. A separate diagnostic
records admissions. The timing sessions ran without traces.

| Sum of times with all operators, relative to historical main | Rust IDs, first | Rust IDs, repeat | HTTP, first | HTTP, repeat |
| --- | ---: | ---: | ---: | ---: |
| Three expensive queries | 2.49% | 1.49% | 2.96% | 1.60% |
| Three controls | 106.53% | 85.87% | 104.59% | 87.09% |

Lower is better. Each cell inverts the geometric mean of six paired
block ratios in [the report](records/README.md#main-divided-by-all).
Later requests in a first pass share the pages warmed earlier in the
same worker. There is no per-query eviction. These are two groups
of three cases chosen after earlier sweeps. They give no estimate for all
2,658 requests. The first-pass control loss matters for short requests.

The archive preserves records for 864 timed responses, 72 diagnostic
checks and an [earlier attempt that blocked timing](records/README.md#earlier-blocked-attempt).
The replay checks the recorded answer comparisons and timing arithmetic.
Independently rerunning result comparisons needs the queries, the mapped
dataset and reference results.

## What remains unconfirmed?

Four of six requests had strict full-graph Jena checks during measurement.
The [first later check](answers/followup.json) verified two controls and
174 rows for `c2rpqs/117`. The 1,800-second allowance expired on
`c2rpqs/222`. A [new attempt](answers/extension.json) with 10,800 seconds
per query retained exactly the same assignments. Both controls and the
174 rows matched again. The last request again ran out of time.

This leaves **five of six** full-graph Jena comparisons, covering 10,253
of 21,035 rows and 720 of 864 measured calls. The remaining 144 are
historical comparisons against the independent evaluator over HDT.
A timeout yields no answer credit regardless of the bytes written.
The six-case tables retain every measurement and use the frozen historical
references. They do not establish strict Jena equivalence for the whole
panel. No promotion decision follows from these tables. The released
[receipts](answers/README.md) omit response bodies and preserve both attempts.

## Can another evaluation confirm the bag for c2rpqs/222?

Yes, with a different query formulation. The [supplement](answers/memo/)
preserves three additional attempts on the same graph. The first stopped
at compilation checks without issuing any query. After correcting the
class inventory, a modified ARQ processor that cached fully bound star
checks passed three controls and timed out on the original request.
We cannot tell from this incomplete run whether the cache saved work.

A fresh stock ARQ run with the same 1,800-second limit passed the controls
and matched the independent HDT result on an equivalent query. It exposes
the four path lengths as bag union branches and keeps class reachability
set-valued. The result has **10,782 rows, 6,553 distinct bindings and a
maximum multiplicity of 28**. A check that discarded duplicates would
miss 4,229 copies. The rewrite tests the expected answer, while the
original spelling still lacks a complete stock run. The direct score
remains five of six. No supplemental run contributes time to the tables.

## Versions

See [the experiment metadata](records/experiment.json) for the exact
baseline and trial trees. The historical source check is optional and
requires Git history. The released source adds cancellation handling and
diagnostic coverage. No number here measures those edits. The revised
operators remain opt-in.

## Checks

Run the following from this directory with Python 3.12 or later.

```sh
shasum -a 256 -c SHA256SUMS
(cd answers && shasum -a 256 -c SHA256SUMS && python3.12 -IBS -Werror test.py && python3.12 -IBS -Werror verify.py)
(cd answers/memo && python3.12 -IBS -Werror test.py && python3.12 -IBS -Werror replay.py)
(cd records && shasum -a 256 -c SHA256SUMS && python3.12 -IBS -Werror replay.py --self-test)
python3.12 -IBS -Werror source/restore.py
```
