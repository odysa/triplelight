# Successor skipping in a nested return graph

Private, preregistered, paired synthetic comparison. The baseline G and the candidate in `binding.py` use identical selectors and trace grammar in separate executables. H inspects a bounded prefix of active slots, E uses an exact age test. Each kit compares only one of them with G. Never pool observations between kits.

## Run

Supply two release directories, each containing `wdbench-ids` and `triplelight`, four distinct hashes, identical build flags and compiler. Each source argument accepts a source root, preferred for individual file checks, or the matching overlay manifest for digest-only binding. `--diff` is the candidate increment against G. Repeat `--history` to bind both cumulative patches, the G identity bridge, build and test receipts or other immutable files. The registration hashes each history and checks the known G bridge if supplied. Retain build provenance separately. Registration alone cannot establish what was compiled.

```sh
set -eu
umask 077
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror tests.py
# In the H kit set X=h. In the E kit set X=e.
python3.12 -IBS -Werror study.py freeze --work "$WORK" \
  --g-bin "$G_BIN" --g-source "$G_SOURCE" \
  "--${X}-bin" "$TRIAL_BIN" "--${X}-source" "$TRIAL_SOURCE" \
  --diff "$INCREMENT" --history "$G_PATCH" --history "$TRIAL_PATCH" \
  --history "$G_BRIDGE" > "$WORK.seal"
PIN=$(cat "$WORK.seal")
rc=0
python3.12 -IBS -Werror study.py run --work "$WORK" --seal "$PIN" > "$WORK.receipt" || rc=$?
if test -s "$WORK.receipt"; then
  python3.12 -IBS -Werror study.py report --work "$WORK" --seal "$PIN" \
    --receipt "$(cat "$WORK.receipt")" > "$WORK.report.json"
else
  python3.12 -IBS -Werror study.py report --work "$WORK" --seal "$PIN" > "$WORK.partial.json" || true
fi
exit "$rc"
```

Use a fresh work path under an existing parent. Keep both external pins. Replay is offline without the source trees or programs. It rechecks launches, workers, clocks, request order, byte commitments, classifications, traces and all typed answers. Failure evidence is private. Never restart or overwrite a failed registration.

## Locked design

| Profile | Triples | MiB | Cases | Timed | Workers | Requests |
|---|---:|---:|---:|---:|---:|---:|
| stress | 184,852 | 1 | 5 | 0 | 8 | 40 |
| nested | 799,930 | 64 | 42 | 18 | 36 | 1,320 |
| ordinary | 6,547 | 64 | 27 | 11 | 72 | 1,624 |

The 2,984 assignments in 116 processes use 58,117,471 bytes of RDF per campaign. Each profile has one G-built four-order snapshot and a content-addressed response archive. The expected work tree fits within 110 MB per kit. All profiles include both embedded IDs and loopback HTTP. Stress and ordinary include two additional controls. U uses the baseline executable and W the candidate, both with the selector unset. Enabled workers set `TL_PATH_UNION=sparse`. Only the separate diagnostic processes enable tracing. There is no general closure control on the large dense family.

The eight timed blocks use cyclic Williams orders paired with mirrors. HTTP reverses the IDs order and API precedence alternates. Each block has identical query order across arms. Each mirror reverses its partner's digest-based query sequence. All scripts grade every assigned query. The first and repeat passes use the same fresh process and identical request order. No OS cache flush occurs. Startup verifies the graph count and can warm pages.

## Hypotheses

Take k ancestors feeding rank k from an external subject. Rank zero also has an external sink. Rank k reaches all m children. The first child reaches k. Each later child reaches its earlier siblings. The only positive returns are k and its children. Every query has a predicate-swapped partner. At k=1 the four scales have n=32, 128, 512 and 1,024 candidates.

G skips visited ranks only after merging with slot zero. H at c≤8 considers fresh ranks, active slots strictly before root slot c and the current singleton's own rank. Above the cutoff it skips only proved negatives. E handles all c by active age. The bound is a **slot index**, independent of rank and maximum DFS depth.

| Case | G logical | H logical | E logical |
|---|---:|---:|---:|
| k=1 | (n²−n+2)/2 | 3n−6 | 3n−6 |
| k=8, m=256 | 33,168 | 775 | 775 |
| k=9, m=256 | 33,170 | 33,162 | 776 |
| closed negative siblings | 33,169 | 776 | 776 |
| reverse rank | 255 | 255 | 255 |

Also time a gapped graph with noncandidate terms on both sides. Diagnostic-only pairs test 7, 10 and 33 ancestors, permuted prefix slots, older sibling returns, a back edge, root-first labeling and an omitted singleton loop. The six-rank slot trap exposes taking the first eligible slot instead of the minimum rank. In the physical-only trap all algorithms make seven logical calls. A first-predicate exact hit cuts physical seeks from 12 to 11, and swapping predicates erases the difference.

`witness.py` parses the actual triples, intersects endpoint domains, computes positive transitive closure independently by Warshall and verifies all sorted IRIs. A separate explicit slot walk counts logical calls, outside hits and exact-hit shortcuts. Predictions assume lexical local rank order. Each logical call touches two predicates except when the first exact hit suffices. Registration recomputes the entire table before any engine starts. The marker reports physical seeks only. `hypotheses` checks observed fill, edge, order, active and depth counters separately from answer credit. `probe_deltas` reports signed candidate minus G costs, whether the edge signature distinguishes the two rules and whether both measured values agree. A prediction mismatch remains visible. With identical ABI and shared page accounting, equal signatures cannot identify the rule. E may count additional bucket visits during successor selection.

## Measurement limits

Stress repeats the original 65,535/65,536-depth pair, two 179,616-candidate chains and the 64-node star. A classified memory failure on a chain remains a failure. Ordinary repeats the earlier skew, mixed, duplicate, empty, dense, blank-node and unsupported cases. The checker enforces typed unary bags, blank bijection, order where specified and embedded counts. An unexpected diagnostic failure blocks that profile's timings. Any timed failure withholds ratios for the whole profile.

Allow one Rayon worker, 32 MiB cache, 10 s per query plus 3 s grace, 30 s startup, 180 s per setup step, 100,000 rows and 32 MiB per response. IDs native time ends before typed export. HTTP native time includes connection and complete drain. Wall time covers client exchange. Grading and archive writes are outside these clocks. Compare APIs and passes separately. G over candidate above one favors the candidate. U/W checks build drift. Keep every block ratio, loss, nearest-rank percentile and worker RSS. Serial rates exclude inter-request work. Eight blocks make p95 and p99 maxima. Results are exploratory and cannot justify a default by themselves.
