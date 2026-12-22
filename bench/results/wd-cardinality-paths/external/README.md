# External anchors and nested property paths

These are small, deterministic correctness runs. They supply no
large-graph answers or speed estimates. The [path registration](../)
remains fixed, including refusal of the originally observed nested
case. The [proof and implementation](../../../../docs/path-external-anchors.md)
state the reading of the initial positive repetition step.

```mermaid
flowchart LR
  subgraph Earlier
    A[One missing endpoint in a normalized query] --> B[One disagreement]
  end
  subgraph Diagnostic
    C[Hand-assigned endpoint counts] --> D[22 expressions and nine contexts]
    D --> E[Missing and predicate-only anchors]
    E --> F[Outside and isolated graph controls]
    F --> G[Native revisions, ARQ backends and PyOxigraph]
    H[Fresh and grounded first steps] --> I[Rebuild every typed result]
    G --> I
  end
```

## Counterfactuals and results

The [generator](../../../../docs/vldb/cardinality/volume_anchor.py)
uses the two-edge reproducer. A second graph adds one unrelated self-loop
to each of the two tested IRIs. This makes both members of the active
domain while still isolating them from the tested properties. With
each graph we test explicit source and destination, equal and different
constants, duplicate supplied bindings, variable-only bindings, a
same-term filter, an optional fallback and an **uncorrelated** existence
test. This packet excludes SPARQL-version differences in correlated
`EXISTS`.

All arms reproduced each input graph exactly. A number in the `values`
vector is admitted only if the complete response has the requested
columns, with every projected term equal to the intended IRI, every
multiplicity retained and the independently reported size checked where
available. An unexpected term or status remains an issue.
The [offline tests](../../../../docs/vldb/cardinality/test_volume_anchor.py)
reconstruct the complete typed-stream hash from the question labels,
vectors and typed bags. They also check identical native responses
across embedded IDs, owned bindings and HTTP.

| Configuration | Outside, both readings agree /314 | Fresh /82 | Grounded /82 | Neither /82 | Active /396 |
|---|---:|---:|---:|---:|---:|
| [6ff397896, per interface](baseline.json) | 282 | 0 | 82 | 0 | 396 |
| [7fffa6e48, per interface](corrected.json) | 314 | 82 | 0 | 0 | 396 |
| [ARQ 4.3.2, each of default model and HDT](peers.json) | 212 | 0 | 82 | 0 | 396 |
| [PyOxigraph 0.5.13](peers.json) | 178 | 70 | 0 | 12 | 336 |

The middle three columns partition **the same 82** outside probes.
Only those probes depend on whether the traversal of the first
positive body is evaluated to a fresh variable or by grounding
every intermediate step. This sensitivity analysis was added **after**
the observations. Of the 114 changes in native results per interface,
32 concern disagreements under both readings. Those consist of twelve
inverse cases, twelve four-witness cases and eight outer-alternative
cases. The revisions agree on every isolated-node control.
These are differences for these selected probes and versions.

The [original image design](../images/) supplies another 3,597
controls per interface. [The pinned main replay](base-images.json)
produced exactly the earlier revision's typed fingerprints. [The
successor](fixed-images.json) now matches 3,597/3,597 under the
fresh-endpoint reading. This includes the previously differing position
558. Both procedures were run twice, with byte-identical receipts.

## Reproduction

Use a fresh private output root. Prepare two binary folders and the
registered Java installation as in the [image replay](../images/).
Our local ARM builds used the dev profile with debug information
disabled at `6ff39789655a17563705c250f746296676e4a2e4` and
`7fffa6e4815e7811188465d9540e4bad6ceeedc5`. At each revision build
`triplelight` with `cargo +1.100.0 build --locked --features server
--bin triplelight`, then in `bench/vldb/wdbench` use
`cargo +1.100.0 build --locked --features owned --bin wdbench-ids
--bin wdbench-owned`. Set `CARGO_PROFILE_DEV_DEBUG=0`,
`CARGO_INCREMENTAL=0` and `CARGO_BUILD_JOBS=1`.
Call the folders `base` and `fixed`. Only the additional image commands
need the original WDBench checkout.

```bash
set -euo pipefail
umask 077
export RAYON_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
p=docs.vldb.cardinality
r=bench/results/wd-cardinality-paths/external
shasum -a 256 -c "$r/SHA256SUMS"
python3 -B -m unittest "$p.test_volume_anchor" "$p.test_volume_images"
for arm in base fixed; do
    label=baseline
    if [[ $arm == fixed ]]; then label=corrected; fi
    python3 -B -m "$p.volume_anchor_check" "$out/$label" --native "${!arm}" \
      > "$out/$label.json"
    python3 -B -m "$p.volume_image_trial" "$source" "$out/$arm-images" \
      --native "${!arm}" > "$out/$arm-images.json"
done
uv run --isolated --with pyoxigraph==0.5.13 python -B -m "$p.volume_anchor_check" \
  "$out/peers" --tool "$tool" --pyoxigraph > "$out/peers.json"
```

Check all `attempts` maps against the committed receipts. Retain the
actual binary checksums even when they differ on another platform.
