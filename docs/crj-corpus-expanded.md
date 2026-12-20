# Verifying the large reachability answer

[Per-query comparisons](../bench/results/crj-corpus/cohorts/mirrors.json) ·
[Work, memory and failure ledgers](../bench/results/crj-corpus/cohorts/summary.json) ·
[Independent HDT answers](../bench/results/crj-reference/independent-v1.json)

Both HTTP and embedded Rust returned complete typed answers for every
one of the ten observed WDBench queries under the expanded limits.
All eight policies matched the independent HDT answer for every
query on each interface. These 160 comparisons include 16 complete
answers for `c2rpqs/143`, the only missing result in the
[mirrored timing study](crj-corpus-mirror-results.md).

## Why the ordinary protocol cannot verify this answer

```mermaid
flowchart LR
  subgraph Standard diagnostic
    W["/143"] --> T["Main timeout"]
    W --> R["Rust row cap"]
    W --> B["HTTP byte cap"]
  end
  subgraph Expanded diagnostic
    A["Same ten queries"] --> E["8 policies × 2 interfaces"]
    E --> S["Complete typed bags"]
    H["Independent HDT traversal"] --> V["Compare 160 bags"]
    S --> V
  end
  T --> C["Retain original failures"]
  R --> C
  B --> C
  V --> D["Check counters on common policies"]
  C --> D
```

Each complete ten-query pass returned 732,075 rows in 155,710,041
serialized bytes. A single query, `/143`, contributed 709,993 rows
(96.98%) and 149,585,107 bytes (96.07%). Its answer is 7.10 times the
ordinary row budget and 4.46 times the byte budget. The typed bag
digest is `1c00a2aff66883811d5ffe6b484bfccb66e0db8884211b426db87b8d9ca61fe0`.
An earlier count match alone could not establish agreement on terms
or multiplicity. The new run checked the full digest.

| Diagnostic setting | Standard | Expanded |
| --- | ---: | ---: |
| Row limit | 100,000 | 1,000,000 |
| Response limit | 32 MiB | 512 MiB |
| Timeout | 60 s | 180 s |
| Query working budget | 1,024 MiB | 1,024 MiB |
| Cache | 6,144 MiB | 6,144 MiB |
| Worker cgroup | 12,288 MiB | 12,288 MiB |
| Frozen main | `8627e703` | `8627e703` |
| Candidate executable | `83c9f768` | `acdd32fc` |

The expanded runs kept the same Linux boot, four worker threads and
1,253,567,798-triple store. They selected the ten observed queries from
the [standard 28-case diagnostics](crj-corpus-cohorts.md). The status
comparison restricts the original run to these ten IDs. The selected
query sequence, predecessor work, release binary and limits differ.
No latency gain can be assigned to any one change.

| Policy | Rust peak MiB | HTTP peak MiB | Events per interface | Standard `/143` to expanded |
| --- | ---: | ---: | ---: | --- |
| main | 5,756 | 5,809 | — | timeout to complete |
| forward | 5,645 | 5,535 | 685,798 | capped to complete |
| reverse | 5,746 | 5,672 | 16,727,432 | capped to complete |
| heuristic | 5,612 | 5,699 | 607,655 | capped to complete |
| independent | 5,614 | 5,686 | 16,763,884 | capped to complete |
| paired | 5,639 | 5,645 | 668,034 | capped to complete |
| meeting | 5,603 | 5,732 | 666,578 | capped to complete |
| matching | 5,539 | 5,638 | 668,034 | absent to complete |

Every comparable policy completed the other nine queries in both
protocols. Each enabled standard arm exceeded the Rust row cap or
the HTTP byte cap on `/143`. The standard disabled control has no
expanded arm. The original capped requests and timeouts remain
failures in the standard reports.

## Work and limits of this comparison

All event, returned-edge, round, seek and degree-probe counts matched
per query between the two interfaces. Each of the six original CRJ
policies also retained those counts across the two diagnostics on each
interface despite the release change. Heuristic used the fewest events
but made another 41,740 degree probes. The table excludes these probes
from the event column. Main emitted no CRJ diagnostics.

Matching selected paired traversal on all ten queries in both
interfaces, emitted no factor records and matched paired event counts
query by query. This provides no evidence of a matching acceleration
on the observed cases. The [prefix oracle](crj-corpus-cohorts.md)
comparison remains about per-batch traversal certificates. Hash and
counter equality cannot establish equality of all internal states
or of the order of traversal.

There was one worker start per arm and no OOM kill. Each peak is
the lifetime maximum of one worker cgroup, rounded to the nearest
MiB. Controller and checker memory lie outside that scope. The 80
diagnostic requests took 464 whole-job seconds in Rust and 461 in
HTTP, or 0.172414 and 0.173536 completed requests per second. These
figures include worker readiness, diagnostics and verification.
Only the [separate timing runs](crj-corpus-mirrors.md) use mirrored
order with diagnostics disabled. The larger caps leave the primary
completion denominator unchanged.

## Reproduction

Use the frozen driver at `8f8aaa20735ca641b4b235cdbe62426b71db15de`,
the four-thread [delegated cgroup launcher](../bench/vldb/wdbench/cgroup.md)
with the entry point set to `bench/vldb/crj/trials.py`, and the exact
[active IDs](../bench/results/crj-reference/independent-v1.json) in
the observer order. The driver consumes a JSON list of query IDs
serialized with two-space indentation and a trailing newline. Its
SHA-256 is `24da727b357aa39bb82034a81be1f78abebbabf01238adf4b9a4ab5d554b287d`.
Run each interface serially on the campaign host.

```sh
export RAYON_NUM_THREADS=4 PYTHONDONTWRITEBYTECODE=1
python3 -B - "$active" <<'PY'
import json, sys
from pathlib import Path
ids = (234, 129, 133, 125, 126, 143, 124, 132, 127, 123)
Path(sys.argv[1]).write_text(json.dumps([f"c2rpqs/{i}" for i in ids], indent=2) + "\n")
PY
for mode in ids http
do
  tag="answers-crjmain-crj2-$mode"
  run_wdbench_delegated "$active" "$store" "$out/$tag" --wd "$wd" \
    --mode "$mode" --main "$main" --release "$candidate" \
    --cgroup-memory-mb 12288 --memory-mb 1024 --cache-mb 6144 \
    --warmups 0 --runs 1 --diagnostics --timeout 180 \
    --max-rows 1000000 --max-bytes 536870912 \
    --policies main forward reverse heuristic independent paired meeting matching
  python3 -B bench/vldb/crj/check_trials.py "$out/$tag" > "$out/$tag.json"
done
```

The projection below uses the original transfer archives, checksums,
installation receipts, observer ledger and start/end logs.

```sh
c=bench/vldb/crj
b=bench/results/crj-corpus
python3 -B "$c/corpus_cohort_pack.py" "$private" "$b" \
  answers-crjmain-crj2-ids answers-crjmain-crj2-http
python3 -B "$c/corpus_cohort.py" "$b" --complete > "$b/cohorts/summary.json"
python3 -B "$c/corpus_mirrors.py" "$b" --complete > "$b/cohorts/mirrors.json"
```

The public replay needs only the repository.

```sh
c=bench/vldb/crj
b=bench/results/crj-corpus
python3 -B "$c/corpus_cohort.py" "$b" --complete --verify "$b/cohorts/summary.json"
python3 -B "$c/corpus_mirrors.py" "$b" --complete --verify "$b/cohorts/mirrors.json"
python3 -B -m unittest discover -s "$c" -p 'test_corpus*.py'
```
