# Does the HTTP loss on the empty bag depend on worker age?

[Measured controls](crj-corpus-worker-age-results.md) ·
[Per-pass ledger](../bench/results/crj-corpus/worker-age/summary.json)

The [mirrored study](crj-corpus-mirror-results.md) put `c2rpqs/124`
immediately after a large result. On HTTP that large result timed out
on main and disabled. Both workers survived. It exceeded the byte cap
on every enabled policy and caused process replacement. This placed
the empty result in different process slots across policies. Embedded
Rust kept its workers on both sides.

## The control

```mermaid
flowchart LR
  subgraph Original
    C["/143 timeout"] --> I["/124 in slot 7"]
    L["/143 HTTP byte cap"] --> R["Worker restart"]
    R --> J["/124 in slot 1"]
  end
  subgraph Controls
    F["New worker"] --> A["/124 in slot 1"]
    A --> B["/124 in slots 2 and 3"]
    G["New worker"] --> D["/234 in slots 1 to 3"]
    D --> E["/124 in slot 4"]
    E --> H["/124 in slots 5 and 6"]
  end
```

The fresh design runs only `/124` three times. The primed design
first executes `/234` three times, then `/124` three times. Both queries
are unchanged. They return zero and nine rows respectively. Independent
HDT bags are checked on all complete attempts, including every primer.
All policies use both designs with the same two mirrored blocks, workers,
control limits, store and boot as in the [timing study](crj-corpus-mirrors.md).
No request is discarded as warmup. Each design has 32 planned launches
per interface across the eight policies. The four jobs schedule 576
requests including 192 primers.

The first `/124` observation on each launch has no prior execution of
that query in that process. Repeats two and three have a previously
executed identical query, so the checker analyzes them separately.
Only uninterrupted successful histories qualify for the prescribed
new controls. Every status remains in the compressed ledgers. A restart
inside the three repeated calls creates a distinct worker segment even
when both segments end on the same query ID.

## A paired decomposition

For each policy \(a\) and mirror pass \(j\), let \(F_{aj}\) and
\(P_{aj}\) be the first target clocks in the fresh and primed designs.
Let \(O_{aj}\) be the corresponding clock in the original ten-query
run. Use the observed process slot to set \(M_{aj}=F_{aj}\) for the
first slot and \(M_{aj}=P_{aj}\) otherwise. Write \(D_X=X_a-X_c\)
for the difference against control \(c\), suppressing the pass index.
Positive is slower for the alternative. For HTTP when the alternative
restarted and the control survived,

\[
 D_M=F_a-P_c=D_P+(F_a-P_a)=D_F+(F_c-P_c).
\]

The interaction \(D_F-D_P\) tests how much the fresh-to-primed change
differs by policy. The residual \(D_O-D_M\) measures the gap between
the original and reconstructed comparisons. For Rust both sides of
the original contrast used an existing process, so \(D_M=D_P\).
Repeat effects subtract the first target clock within the same launch
from the second and third clocks separately. All differences keep their
four individual pass values in block and then pass order. Missing
terms stay unpaired. Cross-design totals may be subtracted only on
the same pass intersection.

The classification `generation_matched` matches first-in-process
versus later. A primed process is in slot four. The original continuing
worker was in slot seven following five other queries plus a timed-out
query. The new designs run in separate jobs on a retained kernel page
cache. They do not identify a pure cache effect, hold predecessor work
constant or include readiness time in a query clock. A difference
between the designs can reflect temporal drift, a primer-specific
effect or the combined costs of initializing process-local resources.
The campaign elapsed clock includes setup and all attempts. The peak
is cumulative over each worker cgroup.

## Reproducing the measurements

The transfer preparation receipt binds the original trial driver
archive, launcher preparation, ten-case selection and independent
HDT file. The archived trial and checker sources match the public
snapshot `8f8aaa20735ca641b4b235cdbe62426b71db15de`. The SHA-256 of
`bench/vldb/crj/trials.py` there is
`2b301ec3e56415624b4ce7781e99d683e1912d1f1e1a2a07f2b769d4aa95b88e`.
Build the two pinned [worker snapshots](crj-corpus.md) separately.
On the isolated benchmark host use the [delegated cgroup launcher](../bench/vldb/wdbench/cgroup.md)
with the entry point changed to `bench/vldb/crj/trials.py` in that
driver snapshot. Set `wd`, `store`, `main`, `release` and `out` to the
frozen sources, store, two binary directories and a new output folder.

```sh
export RAYON_NUM_THREADS=4 PYTHONDONTWRITEBYTECODE=1
printf '%s\n' '["c2rpqs/124"]' > first124.json
printf '%s\n' '["c2rpqs/234","c2rpqs/124"]' > after234.json
for design in first124 after234
do
  for mode in http ids
  do
    tag="$design-crjmain-crj1-$mode"
    run_wdbench_delegated "$design.json" "$store" "$out/$tag" \
      --wd "$wd" --mode "$mode" --main "$main" --release "$release" \
      --cgroup-memory-mb 12288 --memory-mb 1024 --cache-mb 6144 \
      --warmups 0 --blocks 2 --runs 3 \
      --policies main disabled forward reverse heuristic independent paired meeting
    python3 -B bench/vldb/crj/check_trials.py "$out/$tag" > "$out/$tag.json"
  done
done
```

Project the original verified transfers with the current packer.
The private transfer directory also supplies the observer receipt,
worker installation records, preparation checksum set, verified
tar archives and start/end logs. Each archive is checked before
publication. The public replay only needs the repository.

```sh
c=bench/vldb/crj
b=bench/results/crj-corpus
for design in first124 after234
do
  python3 -B "$c/corpus_cohort_pack.py" "$private" "$b" \
    "$design-crjmain-crj1-http" "$design-crjmain-crj1-ids"
done
python3 -B "$c/corpus_age.py" "$b" --complete > "$b/worker-age/summary.json"
```

```sh
c=bench/vldb/crj
b=bench/results/crj-corpus
python3 -B "$c/corpus_age.py" "$b" --complete --verify "$b/worker-age/summary.json"
python3 -B -m unittest discover -s "$c" -p 'test_corpus_age.py'
```
