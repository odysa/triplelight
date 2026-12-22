# Correlation at missing and predicate-only path endpoints

This follow-up tests whether an endpoint supplied outside `EXISTS`
changes what a path can witness. The two audited rules here use
the same path-algebra reading as the [initial repair](../external/).
Scope is separate from the choice of how to interpret the first body
step of a positive repetition.

* **Substitution** uses [SPARQL 1.1 section 18.6](https://www.w3.org/TR/sparql11-query/#defn_substitute).
  Each already-bound path endpoint in the current existence test becomes
  an explicit term, even if the term occurs nowhere as a graph node.
* **Context** uses the [November 2026 SPARQL 1.2 draft](https://www.w3.org/TR/2026/WD-sparql12-query-20261119/).
  The context mapping joins with the path result. Variables remain columns.
  A two-column identity therefore requires a subject or object of the
  active graph.
* Both rules leave a nested projection's locally bound names in their own
  scope, consistent with TripleLight subquery isolation. These cases document
  a shadowing policy. The packet does not assume that unrestricted text
  replacement in a binder is legal.

For example, with an IRI `:gone` outside the active subject and object set,
`VALUES ?x { :gone } FILTER EXISTS { ?x :p* ?y }` retains one mapping
under substitution and none with a context join. Supplying `?x` **inside**
the filter pattern by an ordinary join leaves the path endpoint a column
under both rules. An additional inner `EXISTS` moves the binding to the
next correlation boundary.

```mermaid
flowchart LR
  subgraph Previous
    P[Path endpoint probe] --> U[Uncorrelated EXISTS]
  end
  subgraph Extension
    F[22 forms with hand-assigned identity counts] --> R[12 correlation settings]
    R --> G[Two anchors on two graphs]
    G --> Q[1056 SELECTs]
    Q --> N[Native and external engines]
    Q --> S[Substitution reference]
    Q --> C[Context reference]
    N --> V[Typed bag verification]
    S --> V
    C --> V
  end
```

## Method and observations

The [generator](../../../../docs/vldb/cardinality/volume_correlation.py)
uses the [same hand-assigned basis](../../../../docs/vldb/cardinality/volume_anchor.py)
as the first experiment. For each expression it derives the nonempty
test for two terms, one term or two columns. The twelve settings cover both
directions, repeated variables, both mixed directions, nesting, negation,
`BIND`, a local value observed from another inner test, a local join, a
projected shadow and an unbound context. Each response is a single-column
typed bag. Empty results, a singleton and duplicates have distinct hashes.

On the two-edge graph, one IRI is absent and one occurs only as a
predicate. Each graph gives 528 probes. The control graph adds a self-loop
under a different property for each anchor. On that graph **all** 528
answers agree with both rules in each arm. On the two-edge graph the
references agree on 364 probes and differ on 164.

| Configuration | Both | Substitution only | Context only | Neither |
|---|---:|---:|---:|---:|
| [Baseline, per interface](baseline.json) | 330 | 8 | 156 | 34 |
| [Initial path repair, per interface](corrected.json) | 364 | 0 | 164 | 0 |
| [Scope repair, default, per interface](sub.json) | 364 | 164 | 0 | 0 |
| [Scope repair, draft feature, per interface](ctx.json) | 364 | 0 | 164 | 0 |
| [ARQ 4.3.2, each of HDT and memory](peers.json) | 144 | 164 | 0 | 220 |
| [PyOxigraph 0.5.13](peers.json) | 304 | 0 | 164 | 60 |

Each row partitions the same 528 outside probes. The raw `statuses` and
`records_sha256` use substitution as a fixed reference even on a draft
build. The [offline verifier](../../../../docs/vldb/cardinality/test_volume_correlation.py)
regenerates both typed references and reconstructs each complete digest.
Every graph probe matched. All reported answers passed framing and
projected term validation. Each native build's embedded IDs, owned and
HTTP answers were identical. These are diagnostics on chosen forms.
The peer rows do not establish conformance or identify a version-wide
engine defect.

Two serial passes on each of the later default and draft builds returned
byte-identical receipts. Both repeated the [plain controls](../external/)
and [three WDBench images](../images/) on the small graphs.
All 792 plain outcomes and 3,597 image outcomes per interface were
identical to those of the initial path repair. None of these observations
changes the frozen billion-graph schedule, native status or timing.

### Sensitivity to the first positive step

This **post hoc** calculation substitutes the grounded first traversal
from the [earlier sensitivity analysis](../external/) and scores the
same output vectors again. On the outside graph 264 probes ignore both
choices, 164 depend only on correlation, 30 only on the positive body
step and 70 on both axes. For each engine the following numbers count
matches out of 528 against each interpretation. The four columns overlap.

| Configuration | Fresh substitution | Fresh context | Grounded substitution | Grounded context |
|---|---:|---:|---:|---:|
| Baseline | 338 | 486 | 298 | 516 |
| Initial path repair | 364 | 528 | 264 | 498 |
| Scope repair, default | 528 | 364 | 428 | 334 |
| Scope repair, draft | 364 | 528 | 264 | 498 |
| ARQ, each backend | 308 | 144 | 408 | 174 |
| PyOxigraph | 304 | 468 | 204 | 438 |

The 164 outside questions separating the default and draft builds
all distinguish the two correlation policies under **either** step
reading. The additional 70 questions involving both choices distinguish
the two correlation policies only under the grounded reading.
On all 264 invariant questions the baseline disagrees on four, both
path repairs agree on all, ARQ disagrees on 120 and PyOxigraph on 60.

### Initial regression

The [original CLI check](initial.jsonl) predates this matrix. It
identified a regression on an inverse sequence and a distinct change
under positive repetition. The [replayed controls](replayed.jsonl)
preserve the seven queries on each build, including both original
outputs. In query order each tuple gives the number of projected
`urn:missing` mappings.

| Build | Star | Fixed star | Plain join | Sequence | Inverse | Fixed inverse | Positive inverse |
|---|---:|---:|---:|---:|---:|---:|---:|
| Baseline | 0 | 1 | 0 | 0 | 1 | 1 | 1 |
| Initial repair | 0 | 1 | 0 | 0 | 0 | 1 | 0 |
| Scope repair, default | 1 | 1 | 0 | 1 | 1 | 1 | 0 |
| Scope repair, draft | 0 | 1 | 0 | 0 | 0 | 1 | 0 |

An initial replay used the separate `query` command and failed the
byte comparison. Its 28 answers and exit statuses were identical. That
command emits path and elapsed-time details on stderr. The exact replay
below restores the original in-memory shell invocation.

The first six involve no positive repetition. The last probe depends
on the acknowledged fresh-body reading and uses the same convention
on both builds.

## Replay

Prepare `base` and `fixed` as in the [initial capture](../external/),
and set `source`, `tool` and an empty `out` directory as in the
[image protocol](../images/). The two new binary directories `sub` and `ctx`
use revision `3637012a80b451af254efdb57ebb8f230d917b22`. The default builds use the previous
flags. The draft build adds `rdf-12` for the root CLI and
`triplelight/rdf-12` in the embedded harness. Keep independent revision
and binary receipts for each directory.

```bash
set -euo pipefail
umask 077
export RAYON_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
p=docs.vldb.cardinality
r=bench/results/wd-cardinality-paths/correlated
shasum -a 256 -c "$r/SHA256SUMS"
python3 -B -m unittest "$p.test_volume_correlation" "$p.test_volume_anchor"
for arm in base fixed sub ctx; do
    python3 -B -m "$p.volume_correlation" "$out/anchor-$arm" --native "${!arm}" \
      > "$out/anchor-$arm.json"
done
for arm in sub ctx; do
    python3 -B -m "$p.volume_anchor_check" "$out/$arm-plain" --native "${!arm}" \
      > "$out/$arm-plain.json"
    python3 -B -m "$p.volume_image_trial" "$source" "$out/$arm-images" --native "${!arm}" \
      > "$out/$arm-images.json"
done
uv run --isolated --with pyoxigraph==0.5.13 python -B -m "$p.volume_correlation" \
  "$out/peers" --tool "$tool" --pyoxigraph > "$out/peers.json"
python3 -B - "$r/initial.jsonl" "$out/cli" "$base" "$fixed" "$sub" "$ctx" \
    > "$out/replayed.jsonl" <<'PY'
from pathlib import Path
import json
import subprocess
import sys

from docs.vldb.cardinality import volume_anchor as packet, volume_probe

source, work, *builds = map(Path, sys.argv[1:])
work.mkdir()
graph = work / "two.nt"
graph.write_bytes(packet.serialized(packet.BASE))
rows = [json.loads(x) for x in source.read_text().splitlines()]
for label, binary in zip(("base01", "fixed01", "sub01", "ctx01"), builds, strict=True):
    volume_probe.verified(binary)
    for request in rows[::2]:
        q = request["q"]
        argv = [binary / "triplelight", "shell", ":memory:", "-c", f'.import "{graph}"',
                "-c", ".mode json", "-c", "PREFIX : <urn:> " + q]
        answer = subprocess.run(argv, text=True, capture_output=True, timeout=10)
        result = dict(q=q, arm=label, code=answer.returncode, out=answer.stdout, err=answer.stderr)
        print(json.dumps(result))
PY
cmp "$out/replayed.jsonl" "$r/replayed.jsonl"
```

Compare every `attempts` object to its captured counterpart. Retain
actual checksums and report any failures. See the [scope repair](../../../../docs/path-exists-substitution.md)
for implementation and limits.
