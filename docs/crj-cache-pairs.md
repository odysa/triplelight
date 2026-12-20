# Cold process, first request and warm repeat

The [runner](../bench/vldb/crj/trials.py) accepts `--cache-pair` with
`--warmups 1 --runs 1` and exactly one query. The first request is
preserved in slot −1. The [verifier](../bench/vldb/crj/cache_pairs.py)
reports its time separately and never pools it with the repeat.

```mermaid
flowchart LR
  subgraph Ordinary
    P[Policy] --> W[Fresh worker] --> Q[Queries in order]
  end
  subgraph Paired
    A[Policy] --> E[Evict six snapshot files]
    E --> R[Record resident bytes]
    R --> S[Start and check graph count]
    S --> C[First request] --> B[Same request again]
    B --> I[Check both starts and both answers]
  end
```

On a dedicated Linux host, every arm requests file-local eviction and
checks residency with `mincore`. It records up to three attempts, stopping
at the first zero. It never drops the host page cache. The measurement
concerns the six store files at the point just before worker startup.
It says nothing about device caches, the executable or pages read during
readiness checks. Run as the owner of the files. The embedded mode uses
the Rust ID worker through its pipe protocol. The HTTP startup includes
a cardinality query.

The raw records preserve every outcome. A nonzero final resident count,
a process restart or an incomplete answer makes a pair unavailable for
the latency comparison. The matched set intersects valid positions
(block and half of the mirrored order) across arms. First and repeat
status counts include the excluded positions. The three distributions
use elapsed client time including transport, and distinguish startup
plus the first request, the first request alone and its repeat. They
exclude verification and the eviction probe. Serial throughput divides
the number of samples by their total measured duration. Nearest-rank
percentiles on a small number of positions are descriptive.

Use the delegated cgroup launcher from the [WDBench protocol](../bench/vldb/wdbench/).
Select a one-element JSON array from the registered cohort, keep the
same worker and budget options as the paired study, and run each
interface separately. Set `--policies main disabled meeting` to include
a no-op control in the experimental binary. For disconnected BGP
experiments use `main disabled guard-star` or `main disabled guard-shared`
with a release supporting the requested guard. These two policies
leave path scheduling disabled. Always verify the worker revisions and
the independent answer ledger. A result can match even if an older
worker silently ignored the switch.

```sh
python3 -B -m unittest discover -s bench/vldb/crj -p test_cache_pairs.py
python3 -B bench/vldb/crj/check_trials.py "$RESULT"
```
