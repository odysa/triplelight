# Wave 80 · Reusing work inside cyclic joins

Two constructed joins show where repeated intersections cost more than the answer itself. With four threads, the embedded ID time for 16,384 bindings of a triangle with an independent leaf fell from **174.700 to 3.204 ms**. For a symmetric four-cycle with one matching partner among 128 candidates, the time for 8,192 bindings fell from **170.200 to 1.263 ms**. Both comparisons use an 8 MiB query budget. These are mechanism tests on generated RDF graphs.

[Cases and operator diagrams](../bench/vldb/wdbench/cyclic.md) · [Raw observations](../bench/results/vldb-wave80) · [Build and driver identities](../bench/results/vldb-wave80/provenance.json)

## Accounting for the answer

```mermaid
flowchart LR
  subgraph Before
    A[Root keys] --> B[Accumulate task-local output]
    B --> C[Check combined size after parallel work]
  end
  subgraph After
    D[Root keys] --> E[Intersect until a binding is complete]
    E --> F{Room for complete rows across all tasks?}
    F -->|Yes| G[Append or replay in trie order]
    F -->|No| H[Interrupt expansion and return memory_limit]
  end
```

A partial binding can still fail its last intersection. Counting it against the output would reject valid small answers. Waiting for parallel tasks to finish before checking the sum allows each task to grow a large result. Commit `662f63d6` checks the full binding width at append time, sharing one logical limit across the traversal. Its regression cases cover 17 and 8,192 roots, a mix of misses and two-witness hits, a pre-existing charge, a budget one byte too small, and an empty intersection with no remaining space. All measured workers include this change. The experiment cannot isolate its timing effect. The limit applies to logical output IDs. Process RSS also includes indexes, allocator capacity, concurrent buffers and serialization.

Two optimizations build on this guard.

* **Independent suffix.** If binding a variable completes every triple that mentions it, no later intersection for this prefix can depend on the chosen value. Save the first answer range in the output itself. For each additional value, charge for and copy exactly those bindings, changing only its slot. Empty ranges remain empty. `COUNT(*)` multiplies the number of choices by the suffix cardinality.
* **Symmetric four-cycle.** Two identical arms join on a pair of attributes. A pair with `k` witnesses contributes `k²` ordered solutions, including self-pairs. Group indices by both attributes, sum the squares and merge partner ranges in traversal order. A budget is required. If the arms differ, a run exceeds 16 values, or the bounded witness table cannot coexist with an otherwise admissible result, resume the ordinary join. Only complete result size can prove a refusal.

Both preserve multiplicities even when projection hides the variable that distinguished two bindings.

## Measurement

Each of the 12 Linux x86-64 receipts contains four fresh workers in ABBA order. A process executes its fixed sequence twice for warmup and five times for measurement. Cells show the mean of the two process medians per arm in milliseconds, A → B. The timer covers parsing, evaluation and consuming all IDs. Serialization, transfer and answer checking follow the timer. The cache is 32 MiB per worker. The engine deadline is 20 seconds. The benchmark controls the Rayon thread setting. The OS page cache is uncontrolled. The rerun used one n2-highmem-4 on a single boot. The runner compared the SHA-256 of the Linux boot ID file before and after each report and recorded it with that report’s byte hash in [boots.json](../bench/results/vldb-wave80/boots.json). With two processes per arm, small differences on the controls warrant caution.

| Experiment | A | B |
|---|---|---|
| Suffix rows | `662f63d6` | `ee6e5b98` |
| Suffix COUNT | `ee6e5b98` | `e0fa259d` |
| Paired rows and COUNT | `662f63d6` | `6074e1ef` |

Of 2,296 attempts including warmups, 2,184 yielded typed bags and 112 yielded expected memory refusals, with no restarts. After warmup there are 1,560 answers and 80 refusals. All answers match the generated typed multisets. For each of the 27 distinct queries the wire SHA-256 is stable across successful reports, including the two thread settings. Whole-process peak RSS over all blocks ranges from 12.20 to 140.91 MiB.

### Complete answers

Rows use 8 MiB. COUNT uses 1 MiB and returns one typed integer. The 1 MiB row timings for smaller answers are available through the checker. The two suffix queries differing only in projection become the same COUNT query.

| Case | Rows, one thread | Rows, four threads | COUNT, one thread | COUNT, four threads |
|---|---:|---:|---:|---:|
| `suffix-5-abxcd` | 184.687 → 3.173 | 186.238 → 4.024 | 182.618 → 0.873 | 182.972 → 0.896 |
| `suffix-1-abxcd` | 174.070 → 2.632 | 174.700 → 3.204 | 173.383 → 0.814 | 173.543 → 0.829 |
| `suffix-1-acd` | 172.868 → 2.117 | 173.700 → 2.213 | — | — |
| `suffix-0-abxcd` | 171.945 → 1.492 | 172.323 → 1.504 | 173.223 → 0.787 | 173.168 → 0.809 |
| `dependent-skew` | 4.552 → 4.501 | 4.824 → 4.510 | 4.365 → 4.240 | 4.383 → 4.300 |
| `paired-g1-k1` | 5.943 → 0.825 | 3.562 → 0.964 | 6.336 → 0.648 | 3.747 → 0.640 |
| `paired-g16-k1` | 43.697 → 1.390 | 23.587 → 1.254 | 43.171 → 1.183 | 23.654 → 0.994 |
| `paired-g128-k1` | 309.198 → 1.338 | 170.200 → 1.263 | 304.341 → 1.068 | 169.380 → 0.921 |
| `paired-g128-k2` | 310.442 → 1.450 | 170.283 → 1.323 | 305.407 → 1.054 | 169.577 → 0.890 |
| `paired-g128-k8` | 314.777 → 3.655 | 171.270 → 3.641 | 306.585 → 1.051 | 169.523 → 0.864 |
| `projected-step1` | 333.988 → 2.979 | 179.257 → 3.783 | 326.580 → 1.291 | 176.555 → 1.035 |
| `projected-step2` | 98.211 → 1.166 | 52.225 → 1.308 | 96.417 → 0.858 | 96.005 → 0.772 |
| `skewed-source` | 43.842 → 42.478 | 23.583 → 22.567 | 43.266 → 42.235 | 23.913 → 22.618 |
| `asymmetric` | 44.074 → 42.627 | 23.730 → 22.636 | 43.435 → 42.482 | 23.778 → 22.737 |

The dependent leaf, skewed source and asymmetric arms are negative controls. A large candidate group helps the paired operator most when few partners survive both attributes. The suffix cases have only 64 roots, below the threshold for parallel root traversal. Adding threads need not reduce their latency.

### Time to return `memory_limit`

Both workers refused these row requests at 1 MiB. The same requests produced complete answers at 8 MiB.

| Case | One thread | Four threads |
|---|---:|---:|
| `suffix-5-abxcd` | 59.067 → 1.453 | 59.083 → 1.768 |
| `paired-g128-k8` | 157.800 → 2.090 | 85.832 → 2.181 |

## Check or repeat

From the repository root with Python 3.10 or later, verify the published files and regenerate all case timings.

```bash
(cd bench/results/vldb-wave80 && sha256sum -c SHA256SUMS)
python3 bench/vldb/wdbench/check_cyclic.py bench/results/vldb-wave80
python3 -m unittest discover -s bench/vldb/wdbench -p test_cyclic.py
```

The checker reconstructs the two source hashes, query bytes, expected logical widths and typed bags. It checks ABBA order, every warmup and measured sample, worker identity, required refusals, clocks, peaks and wire consistency.

To repeat the measurements, use Linux, Rust 1.100.0 and a checkout with the recorded commits. The original experiment rebuilt the first-party Rust files at each revision. This recipe uses separate source and target directories to prevent stale reuse. Rebuild hashes can differ, so it records the new hashes in a separate directory. The driver comes from `9c5083e5`. The standalone worker builds use the four revisions above.

```bash
set -euo pipefail
w=bench/vldb/wdbench
work=$(mktemp -d)
for item in base:662f63d6 suffix:ee6e5b98 count:e0fa259d paired:6074e1ef \
            builder:a421b583 driver:9c5083e5; do
    part=$work/${item%:*}
    mkdir "$part"
    git archive "${item#*:}" | tar -xf - -C "$part"
    case "${item%:*}" in
        driver) continue ;;
        builder) manifest=Cargo.toml; bin=triplelight ;;
        *) manifest=$w/Cargo.toml; bin=wdbench-ids ;;
    esac
    cargo build --locked --release --manifest-path "$part/$manifest" \
        --target-dir "$part/target" --bin "$bin"
    cp "$part/target/release/$bin" "$part/worker"
done
mkdir "$work/results"
python3 - "$work" <<'PY'
import hashlib, json, pathlib, sys
work = pathlib.Path(sys.argv[1])
def sha(label):
    return hashlib.sha256((work / label / "worker").read_bytes()).hexdigest()
info = dict(builder={"sha256": sha("builder")},
            binaries={k: sha(k) for k in ("base", "suffix", "count", "paired")})
(work / "results/provenance.json").write_text(json.dumps(info))
PY
boot=$(sha256sum /proc/sys/kernel/random/boot_id | cut -d' ' -f1)
for t in 1 4; do
    for suite in suffix paired; do
        for spec in rows:1 rows:8 count:1; do
            op=${spec%:*}
            mb=${spec#*:}
            a=base
            b=$suite
            if [[ $suite = suffix && $op = count ]]; then
                a=suffix
                b=count
            fi
            key=$suite-$op-$mb-$t
            python3 "$work/driver/$w/cyclic.py" "$work/$key" \
                --builder "$work/builder/worker" --baseline "$work/$a/worker" \
                --candidate "$work/$b/worker" --suite "$suite" --operation "$op" \
                --memory-mb "$mb" --threads "$t" --runs 5
            cp "$work/$key/measurements.json" "$work/results/$key.json"
            test "$boot" = "$(sha256sum /proc/sys/kernel/random/boot_id | cut -d' ' -f1)"
        done
    done
done
python3 - "$work/results" "$boot" <<'PYTHON'
import hashlib, json, pathlib, sys
out = pathlib.Path(sys.argv[1])
boots = {p.name: dict(boot_sha256=sys.argv[2], report_sha256=hashlib.sha256(p.read_bytes()).hexdigest())
         for p in out.glob("*-*.json")}
(out / "boots.json").write_text(json.dumps(boots, indent=2))
PYTHON
python3 "$w/check_cyclic.py" "$work/results"
```
