# A two-comparison deadline above a moving lower bound

Use the [worker](https://github.com/odysa/triplelight/commit/31d31d2a0573a1177d93bbef678a735ddb9b03f7)
and [independent prediction](https://github.com/odysa/triplelight/commit/04484e9196661df9bc458ef41b3a28651fa10e23)
as frozen. Run `--guard safe` over all 2,208 assignments of the
[Clipped trial](role-clipped-trial.md), with the same cap, options,
input order and independent answers. Keep timeouts and failed checks
in the denominator. This is an operation-count experiment.

```mermaid
flowchart LR
  subgraph Before
    L[Live suffix endpoints] --> C[Skip excluded pivots in the old interior]
  end
  subgraph After
    M[Unseen and live masks] --> K{At least three live ranks}
    K -->|No| F[Ordinary suffix lookup]
    K -->|Yes| D[Root indexed by both hull widths]
    D --> T[Ordered comparisons in a shared subtree DAG]
    T --> U[Publish only live matches and the same next cut]
    F --> U
  end
```

The [independent deadline derivation](https://github.com/odysa/triplelight/blob/e3b063eb57001b36570fcd5ee732eae2eac80bc2/docs/vldb/role-regret.md)
predicts, through width 128, at most Dynamic's number of ID tests and
at most two more than Finger **per valid arrival**. This bound includes
gaps and already-issued interior keys. It is not a bound on execution
time, memory traffic or total search cost relative to arbitrary schedules.
Check every valid cut against the plain strategies for all initial masks
through nine keys. For all 8,001 pairs of widths through 128, test hits
and gaps with dense and sparse masks. Also preserve the original hashed
fallback for wider inputs and pre-existing weighted path semantics.

## What to measure

Count actual roster comparisons as `lookup.comparisons + lookup.probes`.
The first field counts endpoint pivots, the second interior pivots.
A scheduled comparison can occur before either endpoint is visited.
Report the immutable plan separately from every query's mutable memory.
Its 8,001 two-byte roots refer to five-byte nodes including a null
sentinel. Charge two logical bytes per root and five per visited node.
Node comparisons are already in lookup work. These are nominal record
charges without cache-line or physical I/O inference. The plan is
compiled into the benchmark worker once, without any graph payload.

Verify all weighted answers, scheduled positions, certificate steps
and live-mask admission. Compare each request with Finger and Clipped.
Test the unconditional implementation even though the prior [profile](https://github.com/odysa/triplelight/blob/04484e9196661df9bc458ef41b3a28651fa10e23/docs/vldb/role-regret-profile.md)
predicts a loss against Clipped on 720 of 1,248 ordinary attempts.
The pre-measurement targets for these attempts are 821,626,380 ID
comparisons and 3,286,579,182 nominal plan bytes. Report all 960
additional controls separately.

```text
5de14066b2d7c06e548cac9a5fda1e7c576a99bc5608f639b12aabd2a5b3471c  source
c5157c8eec8bf7bb7dc4469508fe3fa182e19b8cba1d1c160d8cecf89aa307c0  launch
708b16abda0ec2cccff00c90082745c6224f832eb4aa7c6e3e2eb2236afa5ad6  roles.py
6577595c546cbdf92565be1b6d1c66997bd2c3eb83a2253f0a657955a6d94bc6  resources.py
672247fffc3da7ad2509597249c8d207f240797e7796a77724de26f61b950494  supervisor
5a7cf50cb361290d63cc6212bb320a7457e679a79cba5adf7a9ba12736b05f27  safe.bin
b7083271b94f0f8e258e98f5008fb39cc9e85c62c166859556b985523f297d15  schedule
```
