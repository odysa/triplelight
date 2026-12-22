# Financing compressed scans under owner pressure

In [1,176 registered native calls](packed-budget-native-protocol.md)
on six generated V5 inputs, every ordered answer matched and every
admission, observed debit and source grouping forecast held. A one-frame
minimum admitted **76 of 84 calls**, up from 34 without narrowing.
All 42 extra admissions transferred more bytes than their scalar
fallbacks. They saved 93,537 read requests in total.

The reader remains opt-in. Allowing peer credit admitted all 84
calls. Reusing locally cached scalar blocks was preferable in some
repeats. This experiment isolates resource tradeoffs in the native
storage kernels. Its synthetic inputs cannot establish a WDBench
speedup or end-to-end SPARQL behavior.

## Controls and coverage

```mermaid
flowchart LR
    U[Common prefix discovery] --> V{Control}
    V --> A[Before · request full source buffer]
    V --> B[Opt-in · debit up to owner balance]
    V --> C[Peer control · borrow or split]
    A --> T{Admitted?}
    B --> T
    C --> T
    T -->|yes| F[Stream V5 masks]
    T -->|no| S[Seek and probe]
    V -->|Cursor| S
    F --> H[Ordered hash and count]
    S --> H
```

Each of 14 processes handled six cases at seven balances with two
calls per case and balance. One process handled each setting. Each
call began with the same prefix discovery. The first call followed
a logical cache clear. Each repeat used that arm's own resulting
cache, so prior routing could affect later traffic. The one-MiB
anchor used more packed credit while keeping cache capacity constant.
Each real owner started with 589,048 B. Pinned competition deducted
0–256 KiB. The two-way owner was the target, and the three-way
owner was the source.

All 14 processes succeeded. There were zero timeouts or incomplete
trials. No controls changed their answer or emitted before refusal.
The worker checked strict output order and full refunds, and the
replay matched each terminal digest and count. The disabled and
262,144 B settings had identical traces after removing their distinct
sizing diagnostics. Split and split with a one-frame floor had
identical full traces. The floor never takes effect in split mode.

## Sensitivity

Counts include prefix discovery and scalar fallback where applicable.
Source calls count the packed reader alone. The cursor bypassed
admission on all 84 calls. Its 84 scalar executions therefore include
zero refusals. Byte volumes are application-level requested payload,
so a page-cache hit still contributes bytes. Logical credit measures
the observed debit during checks and output, separately from the
temporary competing hold. It excludes process overhead and decoded
block caches.

| Setting | Direct | Refused | Source calls | All reads | All bytes | Scalar probes |
|---|---:|---:|---:|---:|---:|---:|
| Cursor | 0 | 0 | 0 | 135,226 | 108,821,790 | 2,372,608 |
| Disabled or 256 KiB | 34 | 50 | 34 | 114,571 | 111,913,497 | 1,980,416 |
| 240 KiB | 34 | 50 | 34 | 114,571 | 111,913,497 | 1,980,416 |
| 224 KiB | 42 | 42 | 44 | 95,912 | 113,086,274 | 1,651,712 |
| 192 KiB | 50 | 34 | 54 | 77,253 | 114,259,051 | 1,323,008 |
| 128 KiB | 58 | 26 | 64 | 58,594 | 115,431,828 | 994,304 |
| 64 KiB | 66 | 18 | 78 | 39,939 | 116,604,605 | 665,600 |
| 32 or 16 KiB | 74 | 10 | 100 | 21,292 | 117,777,382 | 336,896 |
| 8 KiB or one frame | 76 | 8 | 104 | 21,034 | 118,023,692 | 328,704 |
| Split with either floor setting | 84 | 0 | 84 | 2,345 | 119,196,469 | 0 |

The smallest floor rescued 42 of the 50 disabled-route refusals,
including ten successful empty results. Across the 34 shared direct
calls all read counts and bytes agreed. On the 76 calls admitted
by both the smallest floor and split, the smaller grants reduced
**summed** debit by 4,265,136 B at a cost of 28 additional source
reads. Identical payload on all 76 calls isolates the grouping
penalty. The peak under both settings was 610,304 B on the anchor.
On the real balances the smallest floor stayed within owner credit.
Split used peer credit on 50 calls and borrowed up to 330,416 B.

At 192 KiB pressure the smallest floor retained all 12 admissions
with 26 grouped source reads against 12 under split. At 256 KiB
pressure it retained four. The 326,904 B left after this pressure
cannot pay the fixed 348,160 B charge for a full-size target.
Those eight refusals account for 18,661 additional read requests
against split. The four remaining calls include two short sources
with small targets and two single-batch controls.

## Why additional admissions lose bytes

On all 38 first calls admitted by the one-frame policy, the scalar
cursor used more reads. But it reused the first frames touched during
prefix discovery. Boundary reuse was disabled in the streaming reader.
Its excess of 63,718 B on these calls exactly equals discovery volume.

The other 9,138,184 excess bytes relative to cursor come from repeats.
On 26 repeats the scalar route issued **zero** further reads. The
compressed route reread the complete clipped demand. On the other
12 repeats it used fewer reads while still rereading the source
that remained cached for the scalar route.

| Repeated case | Admitted | Zero-read cursor | Extra bytes each | Read delta summed |
|---|---:|---:|---:|---:|
| One | 7 | 7 | 61,100 | +14 |
| Short | 7 | 7 | 244,400 | +36 |
| Thin | 6 | 6 | 321,035 | +36 |
| Wide | 6 | 0 | 260,864 | −24,176 |
| Three | 6 | 0 | 122,240 | −24,183 |
| Empty | 6 | 6 | 462,475 | +108 |

For a descriptive sensitivity analysis, price every application
read by a nonnegative integer `c` in bytes. For totals `(B,N)`
choose the setting minimizing `B + cN`. Intersect all pairwise
linear inequalities to recover the exact inclusive integer intervals.
This analysis was added after capture. It assigns no cost to CPU,
credit, cache displacement, copying or concurrency. It does not
assign a time to any operation.

| Population | Cursor | 16 or 32 KiB | 8 KiB or one frame |
|---|---:|---:|---:|
| First, local only | 0 | 1–7 | ≥8 |
| Repeat, local only | 0–184 | ≥185 | Never |
| Paired, local only | 0–78 | 79–954 | ≥955 |

When peer credit is free and available, split minimizes this paired
score at every integer price from 79 onward, and cursor wins below
that point. This dependence on peer credit and cache history is a
reason to retain explicit controls. The thresholds describe this
particular matrix. They are unsuitable for a deployment cutoff.

## Replay without a graph

```sh
p=bench/vldb/packed_study
a=bench/results/vldb-packed-budget/observations.json.gz
shasum -a 256 "$a"
python3 -B "$p/budget_release.py" "$a" > report.json
shasum -a 256 report.json
python3 -B -m unittest discover -s "$p" -p 'test_budget*.py'
```

* Archive SHA-256 `cf05a5b6e74c51848bc5388edbc8aed4f5db2d8ff5539743b4c009986a83416c`
* Reconstructed report SHA-256 `457748a2f12599d88ab892f42dc85fde51cd93c8f4b24e314b6564caca7a96e8`
* Darwin worker SHA-256 `d4e74cc5f4680ebfb6ec8ffed86f7ae9253db7e02515eae86bd193dd36a731d0`

The replay uses the test source digest and original registration.
It verifies per-lane immutable file identities across workers, ordered
output digests, measured reservation debits, scalar coverage and
per-stage read volumes. The oracle inverts each target progression
for every generated source ID independently of the registered index
congruence formula. Negative tests alter row counts, ordering, stage
coverage and credit, and verify a missing process remains censored.

## Recollect

In the current checkout create an isolated disposable worktree at
`218754f8e36e7cb6860a709d6e4b44d979dd0f26`. Retain the original
archive alongside any new results. The preregistered probe is an
extra unit test module. The production engine files match
`bb85d4647e59329ed529484df74e6d232eeb692a`. Use Cargo and rustc
1.100.0 on a 64-bit machine with at least 15 GiB free. The recorded
run used a shared aarch64-apple-darwin machine with one low-priority
build worker, a previously populated target directory and no control
of the host page cache. Identity of executable bytes across build
directories and host platforms is outside this experiment.

```sh
set -eu
release=$(pwd)/bench/vldb/packed_study/budget_release.py
pin=218754f8e36e7cb6860a709d6e4b44d979dd0f26
out=$(mktemp -d)
git worktree add --detach "$out/worker" "$pin"
cd "$out/worker"
test "$(git rev-parse HEAD)" = "$pin"
test -z "$(git status --porcelain)"
p=bench/vldb/packed_study
s=crates/triplelight-storage/src/disk_index/packed
printf '%s\n' "$pin" > "$out/revision"
cp "$p/budget_probe.rs" "$s/tests/"
printf '\nmod budget_probe;\n' >> "$s/tests.rs"
export CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0 RAYON_NUM_THREADS=1
nice -n 15 cargo +1.100.0 test --offline --locked --release \
    -p triplelight-storage --lib --no-run --message-format=json > "$out/build.jsonl"
python3 -B - "$out" <<'PY'
import json
from pathlib import Path
import shutil
import sys
folder = Path(sys.argv[1])
objects = [json.loads(line) for line in (folder/"build.jsonl").read_text().splitlines()]
binary, = [r["executable"] for r in objects if r.get("reason") == "compiler-artifact"
           and r.get("executable") and r["profile"]["test"]
           and r["target"]["name"] == "triplelight_storage"]
shutil.copy2(binary, folder/"budget_probe")
PY
nice -n 15 python3 -B "$p/budget_collect.py" "$out" "$pin" "$out/private" "$out/copy.json.gz"
python3 -B "$release" "$out/copy.json.gz" > "$out/report.json"
shasum -a 256 "$out/report.json"
```
