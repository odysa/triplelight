# Streaming construction supplement to the 100M relation study

The [primary relation matrix](scale.md) takes the same common input path
for eleven layouts. To distinguish the memory of that harness from the
memory required by a constructor, we also consume exactly the retained SPO
file through two dedicated streaming tools. This is a diagnostic with one
fixed-order start per constructor. Keep its rates out of the two-start matrix.

```mermaid
flowchart LR
 subgraph Before
 R[100M SPO projection] --> L[Read and sort] --> W[Common relation workers]
 end
 subgraph After
 S[Same input digest] --> T[Independent raw reference]
 S --> G[Paged grammar builder] --> V[Full SPO equality]
 S --> A[Four strip builders] --> D[Six external scans and prefix probes]
 T --> D
 end
```

* **Grammar.** Use the page journal, block size 65,536. Preserve its byte
  count and compare every reconstructed row to the original ordered
  file using the smaller of the bounded sweeps. An explicit refusal of
  that sweep allows a point-lookup verification, billed separately.
  The alternative does not repair a wrong answer, crash or timeout.
* **Strips.** Build `auto256`, `monge256`, `online256` and `rolling256`,
  in that order, with zero external spill. Each constructor validates SPO.
  Check the complete result in every logical order by ordered count
  and the tool's 64-bit fold against an independent tuple sort. Also
  validate 120 responses per arm on the first four registered draws.
  The negative object's bit 62 is flipped. A collision fails the reference
  without resampling. These diagnostic folds have a collision risk. The
  primary study separately requires SHA-256 for the complete scans.
* **Resources.** The 24 GiB address-space limit applies to every child.
  Require 10 GiB free before each arm. Allow 1,800 s per child and
  3,600 s for fallback. Verify cold file pages before each construction
  and file scan, including the first grammar check. Record user CPU,
  system CPU, process RSS, file size, faults, block counts, elapsed time
  and 10 ms temporary file samples. A spill file can be shorter-lived
  than the sampling interval. Its surviving length is charged separately.
  Keep all partial outputs. A failed arm cannot stop unrelated arms.
* **Scope.** The reference and the two physical constructors consume
  original IDs from the same systematic projection. These index bytes
  exclude the dictionary. None of these processes executes SPARQL.

Use Rust 1.100.0 and compile `scan` from
`e3fb10a31ad8f49b02e28e2bc20e8ffab5a00be9`, `tile` from
`c3f2c7695dc0356112540527e99b0a22976bf1c7`, each from its own
`bench/vldb/unified` directory. Run from the study's `trial` directory.

```sh
rustc +1.100.0 --edition=2021 --cfg 'feature="footprint"' -O -D warnings radical/study/ingest.rs -o "$suite/scan"
rustc +1.100.0 --edition=2021 -O -D warnings adaptive/panel.rs -o "$suite/tile"
# From trial/
FIELD_SUITE="$suite" python3 -B -m unittest test_field
ulimit -v 25165824
python3 -B field.py "$suite" "$primary_root" "$new_output"
```

The test uses a 5,000-triple generated relation and mocked page
observations. The Linux run uses real file residency. The group constructor
comparison in the primary protocol remains a separate experiment.
