# Recovering exact meetings from discovery records

The [terminal support forecast](role-support.md) preserves
separate sets of discovered classes, direct arrival keys and
literal term IDs. Here we price a further reduction. A cursor can
represent all literal meeting tests using one positive minimum
per live discovery class under a common ID order. The result is
for the exact existence and least witness of a meeting at every
pair of cuts. Other answers, such as the number of shared
literals, may differ.

```mermaid
flowchart LR
  subgraph old["Before · three sets per cursor"]
    A[Arrival] --> D[Visited expansion classes]
    A --> H[Pending direct keys]
    A --> L[All literal IDs]
    L --> T[Intersect literals]
  end
  subgraph new["After · minimum in each discovery entry"]
    B[Arrival] --> P[Pending direct keys]
    B --> M[Update minimum even for revisits]
    M --> Q[Compare ID via opposite class]
    Q --> V[Same least witness]
  end
```

## Fixed forecast

The [comparison grid](../../bench/results/role-prefix-panels/reuse.json)
uses the same original triples, 26 graph and partition pairs,
six projections and five policies as [G10](role-support.md).
Use first-occurrence factors, positions on, retirement on and
deferral off. One-way baselines use Trim, paired baselines use
Either. The new controls change state only.

| Column in each projection arm | What disappears from the logical record charge |
| --- | --- |
| `baseline` | Nothing beyond G10 |
| `leader` | Pending direct keys for Raw or Meeting, retaining all literal IDs in Meeting |
| `minimum` | All separate literal records, retaining the pending direct keys |
| `raw` | As minimum, plus Raw direct records |
| `joint` | As raw, plus live direct records in joint classes |
| `epoch` | As joint, plus remaining direct records in the sole outer cursor |

All prices include transient alias exposure, list-local marks,
two records per factor key and the current cursor record.
They model minima, root flags and epochs as values in existing
records. Those fields can cost bytes and change cache behavior.
The six columns are alternative implementations. In particular,
leader reuses a literal set which minimum removes.

Run from the repository root. The simulator reuses the fixed
G10 traversal through its accounting-module interface. The
compile command copies that driver into a temporary directory
beside the replacement [pricing module](role_reuse.rs) and
does not modify the G10 sources. Rebuilding the original
13-panel grid requires the same verified row snapshots.

```sh
python3 -B -m docs.vldb.role_reuse
python3 -B -m unittest docs.vldb.test_role_reuse
python3 -B -m docs.vldb.role_reuse --compile /tmp/role-reuse
python3 -B -m docs.vldb.role_reuse /tmp/role-reuse "$SNAPSHOTS" \
  | cmp - bench/results/role-prefix-panels/reuse.json
```
