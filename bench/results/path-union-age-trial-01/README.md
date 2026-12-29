# Recreate the successor-skipping trials

Which neighbor probes can a cycle search safely omit? These paired studies ask what happens when an older active vertex matters, yet paths to most younger vertices cannot change the answer. Each nested query asks whether a vertex can return to itself along a positive-length path. A singleton component needs a self-loop.

| Pair | Shared baseline | Candidate |
|---|---|---|
| G/H | G can skip visited ranks when the active root reaches slot zero | H checks older slots when the root slot is at most eight. For larger slots it skips only proved negatives. |
| G/E | A separate run of G | E indexes active ages to check older slots at every root |

The cutoff concerns an **active slot**, independent of the vertex's ID and DFS depth. With 256 children and eight ancestors, the model predicts 33,168 logical probes for G and 775 for both candidates. With nine ancestors the three forecasts are 33,170, 33,162 and 776. A logical probe can stop at its first predicate. The runtime records physical predicate probes. The reversed predicate order tests that distinction.

The [measurements](../path-union-age-01/README.md) and [source identities](../path-union-age-source-01/README.md) have separate verification paths. The [endpoint note](endpoint/README.md) explains eight missed forecasts in each study. The unchanged forecasts remain the scoring baseline. The experimental policies stay disabled by default.

## Rebuild without an engine

Run from this directory on macOS or Linux with CPython 3.12 or 3.14 and the standard library.

```sh
PYTHON=python3.12 sh verify.sh
```

This restores both original drivers in temporary directories, recreates all inputs, checks the nested positive walks and work models, and runs the original tests and independent endpoint checks. Pass `--source ../path-union-age-source-01 --results ../path-union-age-01` to cross-check the sibling manifests as well. No network, database, Git history or compiled program is needed.

To inspect an input set, choose a new directory outside this packet. Substitute E for H to recover the second assignment.

```sh
python3.12 -IBS -Werror verify.py H --emit "$NEW_INPUTS"
```

Each profile contains gzipped N-Triples, `cases.json` with exact queries and answer references, and `portable.json` with the original execution order and settings. The nested profile also contains the frozen `predictions.json`. Graph hashes apply to decompressed bytes. [Plan commitments](plans.json) cover the original registration and a portable copy with only executable paths replaced by relative names. Executable hashes are unchanged. The portable plans are for inspection.

| Profile | Triples | Queries | Timed | Memory per query | Assignments per pair |
|---|---:|---:|---:|---:|---:|
| Pressure | 184,852 | 5 | 0 | 1 MiB | 40 |
| Nested | 799,930 | 42 | 18 | 64 MiB | 1,320 |
| Ordinary | 6,547 | 27 | 11 | 64 MiB | 1,624 |

Pressure checks chain depths, wide domains and a star. The answer checks use independent graph models. The nested model parses the N-Triples and constructs transitive closure with an initially empty diagonal except for explicit loops. Nested cases vary depth, rank order, outsiders and return edges. The ordinary panel includes duplicate links, blank nodes and unsupported forms. The enabled programs use `TL_PATH_UNION=sparse`. Pressure and ordinary add U and W with that selector unset in the baseline and candidate builds respectively. Diagnostic processes enable tracing. Eight balanced timed blocks use separate embedded Rust and HTTP workers with first and repeat passes. Pages can be warm even on the first pass.

## Run a fresh campaign

[Shared files](common/) and two [small overlays](variants/) reproduce the original drivers byte for byte. Restore one into a fresh directory. The historical README labels the original collection private. The released files contain the generator and driver, without the local captures.

```sh
python3.12 -IBS -Werror restore.py H "$NEW_KIT"
python3.12 -IBS -Werror ../path-union-age-source-01/verify.py --patches "$NEW_PATCHES"
```

Follow the [original run instructions](common/README.md) from the restored kit. For G/H set `X=h`, use G and H source trees and separate release directories, and supply `G-to-H.diff` as the increment, `G.diff` and `H.diff` as the histories. For G/E restore E into another new directory, set `X=e` and use `G-to-E.diff`, `G.diff` and `E.diff`. Use the G [bridge identity](../path-union-gabow-source-01/identity.json) for `G_BRIDGE`. The source packet describes how to build the pinned trees.

Register each new experiment before measurement and retain its new seal and acquisition receipt. Run on an isolated machine. Each pair starts 116 serial workers and schedules 2,984 requests. A memory refusal remains a failed request. Keep raw work directories local because fresh acquisitions record command paths and machine details. Compare the two campaigns independently.
